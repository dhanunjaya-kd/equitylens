"""Resumable download for immutable GitHub release assets. Never extract an unchecked ZIP."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import threading
import time

import requests


class MissingBase(ValueError):
    """An unchanged file cannot be reused. The regular installer ZIP is still valid."""


class NoRanges(Exception):
    pass


def fetch(url, expected, size, cache, archive, progress):
    if not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValueError("Invalid release identifier")
    # Windows can hand us a short (8.3) spelling of the trusted parent, especially TEMP.
    # Canonicalize only that parent. The download directory and part files must not redirect.
    cache = cache.resolve(strict=True) / (".download-" + expected)
    if cache.is_symlink() or cache.resolve() != cache:
        raise ValueError("Invalid download directory")
    cache.mkdir(exist_ok=True)
    lock = threading.Lock()
    count = 4 if size >= 4 * 1024**2 else 1

    def download(parts):
        spans = [(size*i//parts, size*(i+1)//parts) for i in range(parts)]
        files = [cache / f"{a}-{b}.part" for a, b in spans]
        if any(p.is_symlink() or p.resolve() != p or (p.exists() and not p.is_file()) for p in files):
            raise ValueError("Invalid update file")
        have = [p.stat().st_size if p.exists() else 0 for p in files]
        for index, (a, b) in enumerate(spans):
            if have[index] > b - a:
                have[index] = 0
        started = time.monotonic()
        initial = sum(have)
        progress(done=initial, size=size, resumed=initial, speed=None)

        def fill(index):
            a, b = spans[index]
            p = files[index]
            for attempt in range(3):
                start = a + have[index]
                if start == b:
                    return
                headers = {"Accept-Encoding": "identity"}
                ranged = parts > 1 or start > 0
                if ranged:
                    headers["Range"] = f"bytes={start}-{b-1}"
                try:
                    with requests.get(url, stream=True, headers=headers, timeout=(8, 60)) as response:
                        if ranged and response.status_code == 416:
                            raise NoRanges()
                        response.raise_for_status()
                        if ranged:
                            if response.status_code != 206 or response.headers.get("Content-Range") != f"bytes {start}-{b-1}/{size}":
                                raise NoRanges()
                        with p.open("ab" if have[index] else "wb") as output:
                            for block in response.iter_content(64 * 1024):
                                if have[index] + len(block) > b-a:
                                    raise ValueError("Unexpected update size.")
                                output.write(block)
                                with lock:
                                    have[index] += len(block)
                                    elapsed = time.monotonic() - started
                                    done = sum(have)
                                    progress(done=done, size=size,
                                             speed=round((done - initial) / elapsed) if elapsed >= 1 else None)
                    if have[index] == b-a:
                        return
                    raise requests.ConnectionError("Incomplete transfer")
                except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
                    if attempt == 2:
                        raise
                    time.sleep(1 + attempt)

        if parts == 1:
            fill(0)
        else:
            with ThreadPoolExecutor(parts) as pool:
                list(pool.map(fill, range(parts)))
        return files

    try:
        files = download(count)
    except NoRanges:
        # A host ignoring Range must never append a full reply to a partial file.
        (cache / f"0-{size}.part").unlink(missing_ok=True)
        files = download(1)
    digest = hashlib.sha256()
    with archive.open("wb") as output:
        for part in files:
            with part.open("rb") as source:
                for block in iter(lambda: source.read(512 * 1024), b""):
                    digest.update(block)
                    output.write(block)
    valid = archive.stat().st_size == size and digest.hexdigest() == expected
    for part in cache.iterdir():
        if re.fullmatch(r"\d+-\d+\.part", part.name) and part.is_file():
            part.unlink()
    try:
        cache.rmdir()
    except OSError:
        pass
    if not valid:
        raise ValueError("Incomplete or damaged update. Retry the download.")


def reuse_files(bundle, installed, dest, tag):
    """The verified patch lists every unchanged file. Never copy a whole installed tree."""
    plan = json.loads(bundle.read("reuse.json"))
    if plan.get("base") != installed.name or plan.get("target") != tag:
        raise MissingBase("Wrong base release")
    installed = installed.parent.resolve(strict=True) / installed.name

    def restore(item):
        name, digest = item
        if not name.startswith(("backend/", "runtime/")) or "\\" in name or ":" in name or ".." in name.split("/"):
            raise MissingBase("Unsafe file name")
        source, target = installed / name, dest / name
        if source.resolve() != source or not source.is_file():
            raise MissingBase("Missing base file")
        target.parent.mkdir(exist_ok=True, parents=True)
        check = hashlib.sha256()
        with source.open("rb") as reader, target.open("xb") as output:
            for block in iter(lambda: reader.read(512 * 1024), b""):
                check.update(block)
                output.write(block)
        if check.hexdigest() != digest:
            raise MissingBase("Base files have changed")

    # Keep rollback copies independent. Bound worker count and memory even for large libraries.
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(restore, plan["files"].items()))
    (dest / "reuse.json").unlink()
