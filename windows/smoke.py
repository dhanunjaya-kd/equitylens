"""Install under a path with spaces, boot offline, then switch a running desktop release."""
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import Mock


def serve_fixture(backend, target):
    # Stage a second copy locally so the real HTTP apply, drain and restart work offline.
    sys.path.insert(0, str(backend))
    from app import desktop_updates as updates
    digest = "a" * 64
    (backend.parent.parent / target / ".release-sha256").write_text(digest)
    release = {"tag_name": target, "assets": [{"name": updates.ASSET, "size": 1, "digest": "sha256:" + digest,
               "browser_download_url": f"https://github.com/{updates.REPO}/releases/download/{target}/{updates.ASSET}"}]}
    updates.requests = Mock()
    updates.requests.get.return_value.json.return_value = release
    runpy.run_path(str(backend / "run.py"), run_name="__main__")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "EquityLens smoke"
        setup = Path("dist/EquityLens-Setup-x64.exe").resolve()
        log = Path(tmp) / "install.log"
        result = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                 f"/LOG={log}", f"/DIR={root}"], timeout=180)
        if result.returncode:
            if log.exists():
                print(log.read_text(encoding="utf-8-sig", errors="replace")[-6000:])
            result.check_returncode()
        tag = (root / "current.txt").read_text().strip()
        old = root / "versions" / tag
        target = "v" + tag[1:].rsplit(".", 1)[0] + "." + str(int(tag.split(".")[-1]) + 1)
        new = old.with_name(target)
        shutil.copytree(old, new)
        (new / "VERSION").write_text(target)
        profile = root / "profile"
        profile.mkdir(exist_ok=True)
        with socket.socket() as sock:
            sock.bind(("localhost", 0))
            port = sock.getsockname()[1]
        (profile / ".env").write_text(f"EQL_PORT={port}\nEQL_DEMO=1\nEQL_HOST=127.0.0.1\n")
        env = dict(os.environ, EQL_PROFILE=str(profile), EQL_AUTO_RESTART="0")
        url = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen([old/"runtime/python.exe", Path(__file__).resolve(), "--serve-fixture",
                                 old/"backend", target], cwd=profile, env=env)
        def stop():
            with urlopen(Request(url + "/api/shutdown", data=b""), timeout=5): pass
        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise RuntimeError("Packaged server exited before startup")
                try:
                    with urlopen(url + "/api/health", timeout=2) as resp:
                        assert json.load(resp)["desktop_version"] == tag
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError("Packaged server did not become healthy")
            with urlopen(url, timeout=5) as resp:
                assert 'id="root"' in resp.read().decode()
            db = profile / "data" / "equitylens.sqlite3"
            with sqlite3.connect(db) as con:
                con.execute("CREATE TABLE smoke_watchlist(symbol TEXT)")
                con.execute("INSERT INTO smoke_watchlist VALUES ('TCS')")
            con.close()
            for _ in range(20):
                with urlopen(url + "/api/desktop-update", timeout=5) as resp:
                    if json.load(resp)["phase"] == "ready":
                        break
                time.sleep(0.5)
            else:
                raise RuntimeError("Update did not become ready")
            apply = url + "/api/desktop-update/apply"
            try:
                urlopen(Request(apply, data=b""), timeout=5).close()
                raise AssertionError("Cross-origin guard did not reject the request")
            except HTTPError as exc:
                assert exc.code == 403
            with urlopen(Request(apply, data=b"", headers={"Origin": url, "X-EquityLens-Update": "1"}), timeout=5) as resp:
                assert json.load(resp)["phase"] in ("waiting", "restarting")
            proc.wait(timeout=60)
            for _ in range(90):
                if (root / "current.txt").read_text() == target:
                    break
                time.sleep(1)
            with urlopen(url + "/api/health", timeout=5) as resp:
                assert json.load(resp)["desktop_version"] == target
            assert (root / "current.txt").read_text() == target
            with sqlite3.connect(db) as con:
                assert con.execute("SELECT symbol FROM smoke_watchlist").fetchone() == ("TCS",)
            con.close()
        finally:
            try: stop()
            except OSError: pass
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=20)
            time.sleep(2)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve-fixture"]:
        serve_fixture(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
