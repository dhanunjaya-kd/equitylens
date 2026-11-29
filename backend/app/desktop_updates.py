"""Discover stable, published Windows releases and hand off to the local launcher."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile

import requests

from desktop_runtime import BACKEND, PACKAGE, ROOT, version_key

REPO = "dhanunjaya-kd/equitylens"
ASSET = "EquityLens-Windows-x64.zip"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
LIMIT = 512 * 1024 * 1024
lock = threading.RLock()
draining = False
in_flight = 0
next_check = 0
snapshot = {"phase": "idle"}
shutdown = None


def current():
    if os.name != "nt" or PACKAGE.parent.name != "versions" or not os.environ.get("EQL_PROFILE"):
        return None
    try:
        version_key(PACKAGE.name)
        if (PACKAGE / "VERSION").read_text().strip() == PACKAGE.name:
            return PACKAGE.name
    except (OSError, ValueError):
        pass
    return None


@contextmanager
def admit():
    global in_flight
    with lock:
        allowed = not draining
        if allowed:
            in_flight += 1
    try:
        yield allowed
    finally:
        if allowed:
            with lock:
                in_flight -= 1


def release(info, installed):
    if info.get("draft") or info.get("prerelease"):
        return None
    tag = info["tag_name"]
    if version_key(tag) <= version_key(installed):
        return None
    url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    for asset in info["assets"]:
        if asset["name"] != ASSET:
            continue
        digest = asset.get("digest") or ""
        if (asset.get("browser_download_url") != url or not re.fullmatch("sha256:[0-9a-f]{64}", digest)
                or not 0 < asset["size"] <= LIMIT):
            raise ValueError("The published Windows package could not be verified.")
        return tag, url, digest[7:], asset["size"]
    return None


def stage(tag, url, expected, size):
    versions = PACKAGE.parent
    target = versions / tag
    marker = target / ".release-sha256"
    if marker.is_file() and marker.read_text() == expected:
        return
    if target.exists():
        raise ValueError("A different package already uses this version number.")
    with tempfile.TemporaryDirectory(dir=versions) as temp:
        archive = Path(temp) / "release.zip"
        total = 0
        digest = hashlib.sha256()
        with requests.get(url, stream=True, timeout=(8, 60)) as response, archive.open("wb") as output:
            response.raise_for_status()
            for block in response.iter_content(256 * 1024):
                total += len(block)
                if total > size:
                    raise ValueError("Unexpected update size.")
                digest.update(block)
                output.write(block)
        if size != total or digest.hexdigest() != expected:
            raise ValueError("Incomplete or damaged update. Retry the download.")
        dest = Path(temp) / "unpacked"
        with ZipFile(archive) as bundle:
            if sum(item.file_size for item in bundle.infolist()) > 2 * 1024**3:
                raise ValueError("Unexpected package size.")
            for item in bundle.infolist():
                name = item.filename
                if "\\" in name or ":" in name or name.startswith("/") or ".." in name.split("/"):
                    raise ValueError("Invalid path in update.")
            bundle.extractall(dest)
        if (dest / "VERSION").read_text().strip() != tag or not all(
                (dest / name).is_file() for name in ("runtime/pythonw.exe", "backend/run.py", "backend/static/index.html")):
            raise ValueError("Incomplete Windows release.")
        (dest / ".release-sha256").write_text(expected)
        dest.rename(target)


def set_state(phase, **details):
    with lock:
        snapshot.clear()
        snapshot.update(phase=phase, **details)


def check(installed):
    global next_check
    try:
        reply = requests.get(LATEST, timeout=(5, 15), headers={"Accept": "application/vnd.github+json"})
        if reply.status_code == 404:
            set_state("idle")
            return
        reply.raise_for_status()
        candidate = release(reply.json(), installed)
        if not candidate:
            set_state("idle")
            return
        set_state("downloading", target=candidate[0])
        stage(*candidate)
        set_state("ready", target=candidate[0])
    except Exception as exc:
        with lock:
            next_check = time.monotonic() + 300
            set_state("error", message=str(exc))


def scans_running():
    from . import automation, fno_scanner
    with fno_scanner.lock:
        if fno_scanner.state["running"]:
            return True
    return any(automation._state(job)["running"] for job in automation.IDS)


def status():
    global next_check
    installed = current()
    if not installed:
        return {"phase": "disabled"}
    with lock:
        if snapshot["phase"] in ("idle", "error") and time.monotonic() >= next_check:
            next_check = time.monotonic() + 3600
            set_state("checking")
            threading.Thread(target=check, args=(installed,), daemon=True).start()
        result = dict(snapshot, installed=installed)
    if result["phase"] == "ready":
        result["busy"] = scans_running()
    return result


def handover(tag):
    global draining
    try:
        while True:
            with lock:
                active = in_flight
            if not active and not scans_running():
                break
            time.sleep(1)
        subprocess.Popen([sys.executable, str(BACKEND / "desktop_runtime.py"), "switch", tag,
                          "--parent-pid", str(os.getpid())],
                         cwd=ROOT, close_fds=True)
        set_state("restarting", target=tag)
        shutdown()
    except Exception as exc:
        with lock:
            draining = False
            set_state("error", message=str(exc))


def apply():
    global draining
    with lock:
        if draining:
            return dict(snapshot)
        if not current() or not shutdown or snapshot["phase"] != "ready":
            raise ValueError("The update is not ready.")
        tag = snapshot["target"]
        draining = True
        set_state("waiting", target=tag)
        threading.Thread(target=handover, args=(tag,), daemon=True).start()
        return dict(snapshot)
