"""Install under a path with spaces, boot offline, then switch a running desktop release."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "EquityLens smoke"
        setup = Path("dist/EquityLens-Setup-x64.exe").resolve()
        subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={root}"],
                       check=True, timeout=180)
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
        proc = subprocess.Popen([old/"runtime/python.exe", old/"backend/run.py"], cwd=profile, env=env)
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
            # Retain a profile value across the process and version change.
            marker = profile / "data" / "profile-marker"
            marker.write_text("kept")
            stop()
            proc.wait(timeout=30)
            subprocess.run([old/"runtime/python.exe", old/"backend/desktop_runtime.py", "switch", target],
                           cwd=profile, env=env, check=True, timeout=160)
            with urlopen(url + "/api/health", timeout=5) as resp:
                assert json.load(resp)["desktop_version"] == target
            assert (root / "current.txt").read_text() == target
            assert marker.read_text() == "kept"
        finally:
            try: stop()
            except OSError: pass
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=20)
            time.sleep(2)


if __name__ == "__main__":
    main()
