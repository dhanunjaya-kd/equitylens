"""Release selection, integrity, scan handover and rollback regression tests."""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_runtime as runtime
from app import desktop_updates as updates


class DeskTests(unittest.TestCase):
    def test_stable_release_and_exact_asset(self):
        tag = "v1.10.0"
        url = f"https://github.com/{updates.REPO}/releases/download/{tag}/{updates.ASSET}"
        asset = dict(name=updates.ASSET, browser_download_url=url, digest="sha256:" + "a"*64, size=8)
        info = dict(tag_name=tag, assets=[asset])
        self.assertEqual(updates.release(info, "v1.2.0")[0], tag)
        self.assertIsNone(updates.release(info, tag))
        self.assertIsNone(updates.release(dict(info, prerelease=True), "v1.0.0"))
        self.assertIsNone(updates.release(dict(info, draft=True), "v1.0.0"))
        self.assertIsNone(updates.release(dict(info, assets=[]), "v1.0.0"))
        asset["browser_download_url"] = "https://example.org/package.zip"
        with self.assertRaises(ValueError):
            updates.release(info, "v1.0.0")

    def test_only_verified_complete_zip_becomes_visible(self):
        tag = "v2.0.0"
        data = io.BytesIO()
        with ZipFile(data, "w") as z:
            for path in ("runtime/pythonw.exe", "backend/run.py", "backend/static/index.html"):
                z.writestr(path, "fixture")
            z.writestr("VERSION", tag)
        body = data.getvalue()
        digest = hashlib.sha256(body).hexdigest()
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def raise_for_status(self): pass
            def iter_content(self, size): return [body]
        with tempfile.TemporaryDirectory() as tmp, patch.object(updates, "PACKAGE", Path(tmp)/"v1.0.0"), patch.object(updates.requests, "get", return_value=Reply()) as get:
            target = Path(tmp)/tag
            with self.assertRaises(ValueError):
                updates.stage(tag, "test", "0"*64, len(body))
            self.assertFalse(target.exists())
            updates.stage(tag, "test", digest, len(body))
            self.assertEqual((target/"VERSION").read_text(), tag)
            updates.stage(tag, "test", digest, len(body))
            self.assertEqual(get.call_count, 2)

    def test_no_new_scan_during_handover(self):
        with patch.object(updates, "draining", False):
            with updates.admit() as allowed:
                self.assertTrue(allowed)
                self.assertEqual(updates.in_flight, 1)
                updates.draining = True
                with updates.admit() as another:
                    self.assertFalse(another)
            self.assertEqual(updates.in_flight, 0)

    def test_download_reports_progress(self):
        with patch.dict(updates.snapshot, {"phase": "downloading", "target": "v2.0.0", "done": 0, "size": 400}, clear=True):
            updates.progress(done=100, size=400)
            self.assertEqual((updates.snapshot["done"], updates.snapshot["size"]), (100, 400))
            updates.progress(step="checking")
            self.assertEqual(updates.snapshot["step"], "checking")
        with patch.dict(updates.snapshot, {"phase": "idle"}, clear=True):
            updates.progress(done=5)                       # only while downloading
            self.assertNotIn("done", updates.snapshot)

    def test_check_now_asks_github_right_away(self):
        started = []
        with patch.object(updates, "current", return_value="v1.0.4"), patch.object(
                updates.threading, "Thread", side_effect=lambda target, args=(), daemon=None: type(
                    "T", (), {"start": lambda self: started.append(args)})()), patch.dict(updates.snapshot, {"phase": "idle"}):
            updates.next_check = updates.time.monotonic() + 3600       # next hourly check is far away
            got = updates.check_now()
        self.assertEqual(started, [("v1.0.4",)])
        self.assertEqual(got["phase"], "checking")
        self.assertEqual(got["installed"], "v1.0.4")

    def test_update_pauses_scans_and_never_waits_for_them(self):
        events = []
        with patch.object(updates, "scans_running", return_value=True), patch.object(
                updates, "pause_for_update", side_effect=lambda: events.append("pause")), patch.object(
                updates.subprocess, "Popen", side_effect=lambda *a, **k: events.append("switch")), patch.object(
                updates, "shutdown", lambda: events.append("stop")), patch.dict(updates.snapshot):
            updates.handover("v2.0.0")
        self.assertEqual(events, ["pause", "switch", "stop"])

    def test_pause_waits_only_briefly_for_open_requests(self):
        from app import service
        with patch.object(updates, "QUIET_WAIT_S", 0.3), patch.object(updates, "in_flight", 1), patch.object(
                service, "stop_scan") as stop:
            t = updates.time.monotonic()
            updates.pause_for_update()
            self.assertLess(updates.time.monotonic() - t, 2)
            stop.assert_called_once_with(for_update=True)

    def test_failed_candidate_restarts_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "ROOT", Path(tmp)), patch.object(
                runtime, "start", side_effect=[RuntimeError("bad package"), Mock()]) as start, patch.object(
                runtime.socket, "socket") as sock:
            sock.return_value.__enter__.return_value.connect_ex.return_value = 1
            pointer = Path(tmp)/"current.txt"
            pointer.write_text("v1.0.0")
            with self.assertRaisesRegex(RuntimeError, "bad package"):
                runtime.switch("v1.0.0", "v2.0.0", 8600)
            self.assertEqual(pointer.read_text(), "v1.0.0")
            self.assertEqual([c.args[0] for c in start.call_args_list], ["v2.0.0", "v1.0.0"])


class GitFolderTests(unittest.TestCase):
    """The update button on a git clone: built pages changed here and loose files in the way don't block it."""

    def _sh(self, cwd, *a):
        import subprocess
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)

    def test_update_clears_built_pages_and_loose_files(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            origin, work, clone = d / "origin.git", d / "work", d / "clone"
            self._sh(d, "init", "-q", "--bare", "-b", "main", str(origin))
            self._sh(d, "clone", "-q", str(origin), str(work))
            (work / "backend/static").mkdir(parents=True)
            (work / "backend/static/index.html").write_text("v1")
            (work / "backend/app.py").write_text("one")
            self._sh(work, "add", "-A"); self._sh(work, "commit", "-qm", "v1"); self._sh(work, "push", "-q", "origin", "HEAD:main")
            self._sh(d, "clone", "-q", str(origin), str(clone))
            (work / "backend/static/index.html").write_text("v2")
            (work / "backend/new.py").write_text("new")
            self._sh(work, "add", "-A"); self._sh(work, "commit", "-qm", "v2"); self._sh(work, "push", "-q", "origin", "HEAD:main")
            (clone / "backend/static/index.html").write_text("built here")      # a local build
            (clone / "backend/new.py").write_text("my loose copy")              # a loose file where the update adds one
            with patch.object(updates, "git_root", return_value=clone), patch.object(updates, "BACKEND", clone / "backend"), \
                    patch.dict(os.environ, {}, clear=False):
                updates.git_check()
                self.assertEqual(updates.snapshot["phase"], "ready", updates.snapshot.get("message"))
                _, _, _, up = updates._upstream()
                moved = updates._clear_the_way(up)
                updates._git("merge", "--ff-only", up)
            self.assertEqual(moved, ["backend/new.py"])
            self.assertEqual((clone / "backend/static/index.html").read_text(), "v2")
            self.assertEqual((clone / "backend/new.py").read_text(), "new")
            kept = list((clone / "backend/data/update-backup").rglob("new.py"))
            self.assertEqual(kept[0].read_text(), "my loose copy")
            self.assertFalse(updates.updating())


if __name__ == "__main__":
    unittest.main()


class SharedRuntime(unittest.TestCase):
    def _pkg(self, root, tag, req="fastapi\n"):
        pkg = root / "versions" / tag
        (pkg / "runtime").mkdir(parents=True)
        (pkg / "backend").mkdir(parents=True)
        (pkg / "runtime/pythonw.exe").write_bytes(b"exe")
        (pkg / "runtime/python313.dll").write_bytes(b"dll")
        (pkg / "backend/requirements.txt").write_text(req)
        return pkg

    def test_server_python_keeps_one_path_across_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(runtime, "ROOT", root), patch.object(runtime, "SHARED", root / "runtime"):
                a = runtime.server_python(self._pkg(root, "v1.0.0"))
                b = runtime.server_python(self._pkg(root, "v1.0.1"))
                self.assertEqual(a, root / "runtime/pythonw.exe")
                self.assertEqual(a, b)
                c = runtime.server_python(self._pkg(root, "v1.0.2", req="fastapi\nreportlab\n"))   # new packages: refreshed
                self.assertEqual(c, a)
                self.assertFalse((root / "runtime.new").exists() or (root / "runtime.old").exists())

    def test_prune_keeps_running_and_previous_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for t in ("v1.0.1", "v1.0.2", "v1.0.3"):
                self._pkg(root, t)
            with patch.object(runtime, "ROOT", root):
                runtime.prune({"v1.0.3", "v1.0.2"})
            self.assertEqual(sorted(p.name for p in (root / "versions").iterdir()), ["v1.0.2", "v1.0.3"])
