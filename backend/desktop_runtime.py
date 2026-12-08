"""Windows release launcher and handover. Uses only the bundled standard library."""
import argparse
import contextlib
import ctypes
import json
import os
from pathlib import Path
import re
import hashlib
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener
import webbrowser

VERSION = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
BACKEND = Path(__file__).resolve().parent
PACKAGE = BACKEND.parent
ROOT = PACKAGE.parent.parent
LOCAL = build_opener(ProxyHandler({}))


def version_key(tag):
    match = VERSION.fullmatch(tag)
    if not match:
        raise ValueError("Invalid release version")
    return tuple(map(int, match.groups()))


def atomic_text(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(value, encoding="utf-8")
    tmp.replace(path)


def profile():
    chosen = (ROOT / "profile.txt").read_text(encoding="utf-8-sig").strip()
    return Path(chosen) if chosen else ROOT / "profile"


def environment():
    folder = profile().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    return dict(os.environ, EQL_PROFILE=str(folder), EQL_AUTO_RESTART="0")


def listen_port():
    os.environ.update(environment())
    from app import config
    return config.PORT


def health(port):
    try:
        with LOCAL.open(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
            return json.load(response).get("desktop_version")
    except (OSError, ValueError):
        return None


SHARED = ROOT / "runtime"          # one fixed place for the server's Python, the same path after every update


def _stamp(pkg):
    h = hashlib.sha256()
    for f in (pkg / "backend/requirements.txt", pkg / "runtime/python313.dll", pkg / "runtime/pythonw.exe"):
        try:
            h.update(f.read_bytes() if f.suffix == ".txt" else str(f.stat().st_size).encode())
        except OSError:
            h.update(b"-")
    return h.hexdigest()[:20]


def server_python(pkg):
    """The server always runs from ROOT/runtime, so Windows Firewall's "Allow" for phones on the same Wi-Fi
    (which Windows remembers per program path) survives updates. The folder is refreshed only when the Python
    packages change. Anything going wrong falls back to the release's own copy, exactly as before."""
    own = pkg / "runtime/pythonw.exe"
    want = _stamp(pkg)
    try:
        if (SHARED / ".eql-runtime").read_text(encoding="utf-8").strip() == want and (SHARED / "pythonw.exe").is_file():
            return SHARED / "pythonw.exe"
    except OSError:
        pass
    new, old = ROOT / "runtime.new", ROOT / "runtime.old"
    try:
        shutil.rmtree(new, ignore_errors=True)
        shutil.copytree(pkg / "runtime", new)
        (new / ".eql-runtime").write_text(want, encoding="utf-8")
        shutil.rmtree(old, ignore_errors=True)
        if SHARED.exists():
            SHARED.rename(old)
        new.rename(SHARED)
        shutil.rmtree(old, ignore_errors=True)
        return SHARED / "pythonw.exe"
    except OSError:
        shutil.rmtree(new, ignore_errors=True)
        if not SHARED.exists() and old.exists():
            with contextlib.suppress(OSError):
                old.rename(SHARED)
        return own


def prune(keep):
    """Old releases are ~280 MB each: keep the running one and the one before it (for rollback)."""
    folder = ROOT / "versions"
    for d in folder.iterdir() if folder.is_dir() else []:
        if d.is_dir() and VERSION.fullmatch(d.name) and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)


def start(tag, port):
    version_key(tag)
    pkg = ROOT / "versions" / tag
    proc = subprocess.Popen([str(server_python(pkg)), str(pkg / "backend/run.py")],
                            cwd=profile(), env=environment(), close_fds=True)
    for _ in range(120):
        if proc.poll() is not None:
            break
        if health(port) == tag:
            return proc
        time.sleep(0.5)
    if proc.poll() is None:
        proc.terminate()
        proc.wait(10)
    raise RuntimeError(f"EquityLens {tag} could not start on port {port}. Check the profile's data/logs folder.")


@contextlib.contextmanager
def launcher_lock():
    import msvcrt
    with (ROOT / "launcher.lock").open("a+b") as lock:
        for _ in range(180):
            try:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Another EquityLens launch or update is still running.")
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def open_window(port):
    url = f"http://localhost:{port}"
    if os.environ.get("EQL_OPEN", "app").lower() == "app":
        for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            edge = Path(os.environ.get(name, "")) / "Microsoft/Edge/Application/msedge.exe"
            if edge.is_file():
                subprocess.Popen([str(edge), "--app=" + url, "--window-size=1440,900"])
                return
    webbrowser.open(url)


def switch(old, new, port):
    version_key(new)
    # Wait for uvicorn's graceful shutdown before touching its port or opening the DB.
    for _ in range(180):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                break
        time.sleep(0.5)
    else:
        raise RuntimeError("The old server is still running. Restart EquityLens and retry.")
    proc = None
    try:
        proc = start(new, port)
        atomic_text(ROOT / "current.txt", new)
    except Exception:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(10)
        start(old, port)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("open", "background", "switch"))
    parser.add_argument("target", nargs="?")
    parser.add_argument("--parent-pid", type=int)
    args = parser.parse_args()
    pruned = None
    with launcher_lock():
        tag = (ROOT / "current.txt").read_text(encoding="utf-8-sig").strip()
        version_key(tag)
        port = listen_port()
        if args.action == "switch":
            if PACKAGE.name != tag:
                raise RuntimeError("The active release changed. Reopen EquityLens.")
            if args.parent_pid:
                wait_for_parent(args.parent_pid)
            switch(tag, args.target, port)
            pruned = (args.target, tag)
        else:
            if health(port) != tag:
                with socket.socket() as sock:
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        raise RuntimeError(f"Port {port} is occupied. Stop the older EquityLens server and reopen the desktop shortcut.")
                start(tag, port)
            if args.action == "open":
                open_window(port)
    if pruned:
        prune(set(pruned))


def wait_for_parent(pid):
    # A draining server releases the listening socket before all database work finishes.
    from ctypes import wintypes
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    api.OpenProcess.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = api.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        if ctypes.get_last_error() == 87:  # process already exited
            return
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if api.WaitForSingleObject(handle, 60000) != 0:
            # It stopped serving (the port is free) but a background thread keeps the process alive: end it.
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", listen_port())) == 0:
                    raise RuntimeError("The old server is still running. Reopen EquityLens to retry.")
            term = ctypes.WinDLL("kernel32", use_last_error=True)
            h2 = term.OpenProcess(0x0001 | 0x00100000, False, pid)   # PROCESS_TERMINATE | SYNCHRONIZE
            if h2:
                term.TerminateProcess(h2, 0)
                term.WaitForSingleObject(h2, 15000)
                term.CloseHandle(h2)
    finally:
        api.CloseHandle(handle)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "EquityLens", 0x10)
        sys.exit(1)
