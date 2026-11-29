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


if __name__ == "__main__":
    unittest.main()
