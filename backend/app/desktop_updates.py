"""Updates from inside the app.

* Installed with EquityLens-Setup (versions folder): discover stable, published Windows releases (GitHub Releases,
  sha256-checked) and hand off to the local launcher.
* Running from a Git folder (git clone + start.bat / EquityLens.vbs): compare the folder with GitHub, list the new
  changes, and on "Update & restart" fast-forward the folder (git merge --ff-only), install new Python packages
  when requirements.txt changed, and restart the server with the new code. Nothing is overwritten that you
  changed yourself: an update that would touch a file you edited stops and says which file.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile

import requests

from desktop_runtime import BACKEND, PACKAGE, ROOT, version_key
from . import update_download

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


def release(info, installed, name=ASSET):
    if info.get("draft") or info.get("prerelease"):
        return None
    tag = info["tag_name"]
    if version_key(tag) <= version_key(installed):
        return None
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    for asset in info["assets"]:
        if asset["name"] != name:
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
        update_download.fetch(url, expected, size, versions, archive, progress)
        progress(step="checking")                # downloaded: now unpacking and checking it
        dest = Path(temp) / "unpacked"
        with ZipFile(archive) as bundle:
            if sum(item.file_size for item in bundle.infolist()) > 2 * 1024**3:
                raise ValueError("Unexpected package size.")
            for item in bundle.infolist():
                name = item.filename
                if "\\" in name or ":" in name or name.startswith("/") or ".." in name.split("/"):
                    raise ValueError("Invalid path in update.")
            bundle.extractall(dest)
            if "reuse.json" in bundle.namelist():
                update_download.reuse_files(bundle, PACKAGE, dest, tag)
        if (dest / "VERSION").read_text().strip() != tag or not all(
                (dest / name).is_file() for name in ("runtime/pythonw.exe", "backend/run.py", "backend/static/index.html")):
            raise ValueError("Incomplete Windows release.")
        (dest / ".release-sha256").write_text(expected)
        dest.rename(target)


def progress(**details):
    """Download progress for the top bar: bytes done of the release's size (from GitHub), then the check step."""
    with lock:
        if snapshot.get("phase") == "downloading":
            snapshot.update(details)


def set_state(phase, **details):
    with lock:
        snapshot.clear()
        snapshot.update(phase=phase, **details)


def changes(installed, tag):
    """What's new between two versions, from GitHub's own list of commits ([] when it can't be read)."""
    try:
        r = requests.get(f"https://api.github.com/repos/{REPO}/compare/{installed}...{tag}", timeout=(5, 15),
                         headers={"Accept": "application/vnd.github+json"})
        if r.status_code != 200:
            return []
        out = []
        for c in reversed(r.json().get("commits") or []):
            msg = (c.get("commit") or {}).get("message") or ""
            out.append({"sha": (c.get("sha") or "")[:7], "title": msg.splitlines()[0][:200] if msg else "",
                        "date": ((c.get("commit") or {}).get("committer") or {}).get("date", "")})
        return out[:30]
    except Exception:  # noqa: BLE001
        return []


def check(installed):
    global next_check
    try:
        reply = requests.get(LATEST, timeout=(5, 15), headers={"Accept": "application/vnd.github+json"})
        if reply.status_code == 404:
            set_state("idle", checked=time.time())
            return
        reply.raise_for_status()
        info = reply.json()
        candidate = release(info, installed)
        if not candidate:
            set_state("idle", checked=time.time())
            return
        delta = release(info, installed, f"EquityLens-Update-from-{installed}-x64.zip")
        marker = PACKAGE.parent / candidate[0] / ".release-sha256"
        if delta and (delta[3] >= candidate[3] or (marker.is_file() and marker.read_text() == candidate[2])):
            delta = None
        selection = delta or candidate
        set_state("downloading", target=selection[0], done=0, size=selection[3], full_size=candidate[3])
        try:
            stage(*selection)
        except update_download.MissingBase:
            if not delta:
                raise
            set_state("downloading", target=candidate[0], done=0, size=candidate[3])
            stage(*candidate)
        set_state("ready", target=candidate[0], commits=changes(installed, candidate[0]))
    except Exception as exc:
        with lock:
            next_check = time.monotonic() + 300
            set_state("error", message=str(exc), checked=time.time())


def check_now():
    """Settings -> App version & updates -> Check for updates: ask GitHub right away instead of within the hour."""
    global next_check
    with lock:
        if snapshot.get("phase") in ("idle", "error", None):
            next_check = 0
    return status()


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
        return git_status()
    with lock:
        if snapshot["phase"] in ("idle", "error") and time.monotonic() >= next_check:
            next_check = time.monotonic() + 3600
            set_state("checking")
            threading.Thread(target=check, args=(installed,), daemon=True).start()
        result = dict(snapshot, installed=installed)
    if result["phase"] == "ready":
        result["busy"] = scans_running()
    return result


QUIET_WAIT_S = 15        # wait at most this long for open page requests; scans are paused, never waited for


def pause_for_update():
    """Let open requests finish (a few seconds at most) and pause the running scans. Nothing is lost: a Top Picks
    scan carries on after the restart from the companies it already has, and a price download keeps the candles it
    saved and fetches the rest. The app is never blocked while a long scan runs."""
    from . import service
    try:
        service.stop_scan(for_update=True)
    except Exception:  # noqa: BLE001
        pass
    end = time.monotonic() + QUIET_WAIT_S
    while time.monotonic() < end:
        with lock:
            if not in_flight:
                break
        time.sleep(0.5)


def handover(tag):
    global draining
    try:
        pause_for_update()
        own = PACKAGE / "runtime" / "pythonw.exe"         # not the shared runtime: that folder may be refreshed during the switch
        subprocess.Popen([str(own if own.is_file() else sys.executable), str(BACKEND / "desktop_runtime.py"), "switch", tag,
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
    if not current() and git_root():
        return git_apply()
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


# ------------------------------------------------------------------ Git folder
GIT_EVERY = 3600            # look for new changes on GitHub hourly (and on the first status after start)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git_root():
    """The folder holding .git when the app runs from a Git checkout (not the installed package), else None."""
    if os.environ.get("EQL_PROFILE") or os.environ.get("EQL_NO_GIT_UPDATE") == "1":
        return None
    root = BACKEND.parent
    if (root / ".git").exists() and shutil.which("git"):
        return root
    return None


def _git(*args, timeout=90):
    # GIT_ASK_YESNO=false: Git for Windows otherwise waits for a "try again? (y/n)" answer nobody can give when a
    # file is busy; stdin from nowhere so no other prompt can hang the update either.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="echo", GIT_ASK_YESNO="false", LC_ALL="C")
    done = subprocess.run(["git", "-C", str(git_root()), *args], capture_output=True, text=True, timeout=timeout,
                          env=env, creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise RuntimeError((done.stderr or done.stdout or f"git {args[0]} failed").strip().splitlines()[-1][:300])
    return done.stdout.strip()


def _upstream():
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        raise RuntimeError("This folder is not on a branch, so it can't follow GitHub. Run: git checkout main")
    try:
        up = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except RuntimeError:
        up = f"origin/{branch}"
    remote, _, rbranch = up.partition("/")
    return branch, remote, rbranch, up


def git_check():
    global next_check
    try:
        branch, remote, rbranch, up = _upstream()
        _git("fetch", "--quiet", remote, rbranch, timeout=120)
        behind = int(_git("rev-list", "--count", f"HEAD..{up}"))
        ahead = int(_git("rev-list", "--count", f"{up}..HEAD"))
        if not behind:
            set_state("idle", mode="git", checked=time.time())
            return
        if ahead:
            set_state("error", mode="git", message=f"This folder has {ahead} commit(s) that are not on GitHub, so it "
                      "can't update by itself. Push them, or update with git yourself.")
            return
        log = _git("log", "--format=%h%x1f%s%x1f%cI", "-n", "30", f"HEAD..{up}")
        commits = [dict(zip(("sha", "title", "date"), line.split("\x1f"))) for line in log.splitlines() if line]
        changed = [f for f in _git("diff", "--name-only", "HEAD", up).splitlines() if f]
        mine = [f for f in _git("diff", "--name-only", "HEAD").splitlines() if f]          # files edited here (staged or not)
        clash = sorted(f for f in set(mine) & set(changed) if not f.startswith(BUILT))     # built files are put back
        head = _git("rev-parse", "--short", up)
        if clash:
            set_state("error", mode="git", target=head, behind=behind, commits=commits,
                      message="You changed files that this update also changes: " + ", ".join(clash[:5]) +
                      ". Undo or commit them, then update.")
            return
        set_state("ready", mode="git", target=head, behind=behind, commits=commits, branch=branch,
                  packages="backend/requirements.txt" in changed, checked=time.time())
    except Exception as exc:  # noqa: BLE001 - offline, git missing: try again later
        with lock:
            next_check = time.monotonic() + 600
        set_state("error", mode="git", message=f"Couldn't check GitHub for updates: {exc}"[:300])


def git_status():
    global next_check
    if not git_root():
        return {"phase": "disabled"}
    with lock:
        if snapshot["phase"] in ("idle", "error", "ready") and time.monotonic() >= next_check and not draining:
            next_check = time.monotonic() + GIT_EVERY
            if snapshot["phase"] != "ready":
                set_state("checking", mode="git")
            threading.Thread(target=git_check, daemon=True).start()
        result = dict(snapshot, mode="git")
    try:
        result["installed"] = "commit " + _git("rev-parse", "--short", "HEAD", timeout=10)
    except Exception:  # noqa: BLE001
        pass
    if result["phase"] == "ready":
        result["busy"] = scans_running()
    return result


def _restart_server():
    """Start a fresh run.py that waits for the port, then end this one (the same hand-over as after a git pull)."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([sys.executable, str(BACKEND / "run.py"), "--wait-port"], cwd=str(BACKEND),
                     creationflags=flags, close_fds=True,
                             start_new_session=os.name != "nt")   # Mac/Linux: keep running after this process ends
    os._exit(0)


BUILT = "backend/static/"      # the app's built pages: made by the build, never edited by hand


def _clear_the_way(up: str) -> list:
    """What would stop a fast-forward on someone's laptop, cleared without losing anything:
    built pages (backend/static) changed here are put back as committed, and loose files where the update adds a
    file of the same name are moved into data/update-backup/<time>/. Returns the moved paths."""
    root = git_root()
    mine = [f for f in _git("diff", "--name-only", "HEAD").splitlines() if f]
    if any(f.startswith(BUILT) for f in mine):
        _git("checkout", "--", BUILT.rstrip("/"))
    added = set(_git("diff", "--name-only", "--diff-filter=A", "HEAD", up).splitlines())
    loose = [f for f in _git("ls-files", "--others", "--exclude-standard").splitlines() if f in added]
    moved = []
    if loose:
        dest = BACKEND / "data" / "update-backup" / time.strftime("%Y%m%d-%H%M%S")
        for f in loose:
            src = root / f
            tgt = dest / f
            tgt.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(tgt))
            moved.append(f)
    return moved


def git_handover():
    global draining
    try:
        pause_for_update()
        set_state("installing", mode="git", target=snapshot.get("target"))
        _, _, _, up = _upstream()
        before = _git("rev-parse", "HEAD")
        moved = _clear_the_way(up)
        try:
            _git("merge", "--ff-only", up, timeout=180)
        except RuntimeError as exc:
            raise RuntimeError(f"Git could not apply the update: {exc}" + (f" (moved aside first: {', '.join(moved[:3])})" if moved else ""))
        changed = _git("diff", "--name-only", before, "HEAD").splitlines()
        if "backend/requirements.txt" in changed:
            req = BACKEND / "requirements.txt"
            done = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(req)],
                                  capture_output=True, text=True, timeout=900, creationflags=_NO_WINDOW)
            if done.returncode:
                raise RuntimeError("New code is in place but its packages did not install: " +
                                   (done.stderr or done.stdout or "").strip()[-300:] + " Run start.bat once to finish.")
            stamp = BACKEND / "venv" / "eql_req.txt"
            if stamp.parent.exists():
                shutil.copyfile(req, stamp)
        set_state("restarting", mode="git", target=snapshot.get("target"))
        time.sleep(1.5)                 # the page sees "Restarting…" before the server goes away
        _restart_server()
    except Exception as exc:  # noqa: BLE001
        with lock:
            draining = False
        set_state("error", mode="git", message=str(exc)[:400])


def updating() -> bool:
    """True while an in-app update is replacing files (the file watcher in run.py must not restart meanwhile)."""
    return draining


def git_apply():
    global draining
    with lock:
        if draining:
            return dict(snapshot)
        if snapshot.get("phase") != "ready":
            raise ValueError("The update is not ready.")
        draining = True
        set_state("waiting", **{k: v for k, v in snapshot.items() if k != "phase"})
        threading.Thread(target=git_handover, daemon=True).start()
        return dict(snapshot)
