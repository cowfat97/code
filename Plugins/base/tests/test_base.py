"""Contract tests run against an installed package; all state lives in temp dirs."""
import json
import multiprocessing as mp
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugin_base import API_VERSION, BaseError, JsonStore, Workspace, result_json


def contender(root, revision, ready, start, output):
    store = JsonStore(Workspace(root))
    ready.put(True)
    start.wait(10)
    try:
        store.save("state.json", {"writer": os.getpid()}, expected_revision=revision)
        output.put("saved")
    except BaseError as exc:
        output.put(exc.code)


def hold_lock(root, ready):
    import fcntl
    import hashlib
    lock = Path(root) / (".plugin-base-" + hashlib.sha256(b"state.json").hexdigest() + ".lock")
    with lock.open("a+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        ready.send(True)
        ready.recv()


class Contract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = Workspace(self.root)
        self.store = JsonStore(self.workspace)

    def error(self, code, call):
        with self.assertRaises(BaseError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)

    def test_roundtrip_and_revision(self):
        data = {"中文": [None, True, 2, 1.5, "文字\n"]}
        first = self.store.save("state.json", data, expected_revision=None)
        self.assertEqual(self.store.load("state.json"), first)
        self.assertEqual(first.data, data)
        second = self.store.save("state.json", {}, expected_revision=first.revision)
        self.assertNotEqual(first.revision, second.revision)
        self.error("conflict", lambda: self.store.save("state.json", data, expected_revision=first.revision))
        self.error("conflict", lambda: self.store.save("state.json", data, expected_revision=None))
        self.error("conflict", lambda: self.store.save("absent.json", data, expected_revision=first.revision))

    def test_configuration_is_readonly(self):
        path = self.root / "config.json"
        path.write_text('{"user": "manual"}')
        self.assertEqual(self.workspace.read_json("config.json"), {"user": "manual"})
        self.error("unknown_format", lambda: self.store.save("config.json", {}, expected_revision=None))
        self.assertEqual(path.read_text(), '{"user": "manual"}')

    def test_bad_json_and_unknown_format_preserved(self):
        for content in (b'{', b'\xff', b'{"a":1,"a":2}', b'NaN', b'1e999',
                        b'"\\ud800"', b'{"format":"future","data":{}}',
                        b'{"format":"plugin-base/json-v1","data":{},"extra":1}'):
            path = self.root / "state.json"
            path.write_bytes(content)
            with self.assertRaises(BaseError):
                self.store.load("state.json")
            with self.assertRaises(BaseError):
                self.store.save("state.json", {}, expected_revision=None)
            self.assertEqual(path.read_bytes(), content)

    def test_invalid_inputs(self):
        cyclic = []
        cyclic.append(cyclic)
        for value in ({1: "bad"}, (1, 2), {"x": float("inf")}, {"x": object()}, cyclic):
            self.error("invalid_json", lambda: self.store.save("new.json", value, expected_revision=None))
        self.assertFalse((self.root / "new.json").exists())
        for revision in ("bad", 3, True):
            self.error("invalid_revision", lambda: self.store.save("new.json", {}, expected_revision=revision))

    def test_paths(self):
        for root in ("", None, self.root / "missing"):
            self.error("invalid_path", lambda: Workspace(root))
        (self.root / "not-directory").write_text("x")
        self.error("invalid_path", lambda: Workspace(self.root / "not-directory"))
        for path in ("../escape", self.root / "absolute", ".", "", "a/../../x", "bad\0name", ".plugin-base-lock"):
            self.error("invalid_path", lambda: self.workspace.read_json(path))
        self.error("not_found", lambda: self.store.load("missing.json"))
        self.error("not_found", lambda: self.store.save("missing/state.json", {}, expected_revision=None))
        with tempfile.TemporaryDirectory() as outside:
            (self.root / "link").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(BaseError):
                self.store.save("link/state.json", {}, expected_revision=None)
            self.assertEqual(list(Path(outside).iterdir()), [])
            target = Path(outside) / "target"
            target.write_text('{}')
            (self.root / "file.json").symlink_to(target)
            with self.assertRaises(BaseError):
                self.store.save("file.json", {}, expected_revision=None)
            self.assertEqual(target.read_text(), '{}')
        (self.root / "directory").mkdir()
        self.error("invalid_path", lambda: self.workspace.read_json("directory"))
        os.mkfifo(self.root / "fifo")
        self.error("invalid_path", lambda: self.workspace.read_json("fifo"))

    def test_hardlink_refused(self):
        (self.root / "original").write_text('{}')
        os.link(self.root / "original", self.root / "alias")
        self.error("invalid_path", lambda: self.workspace.read_json("alias"))

    def test_atomic_failure_preserves_original(self):
        first = self.store.save("state.json", {"old": True}, expected_revision=None)
        original = (self.root / "state.json").read_bytes()
        # Inject failures at the actual persistence boundaries, not a fake store.
        for operation in ("os.replace", "os.fsync"):
            with patch("plugin_base.storage." + operation, side_effect=OSError("injected")):
                self.error("io_error", lambda: self.store.save("state.json", {}, expected_revision=first.revision))
            self.assertEqual((self.root / "state.json").read_bytes(), original)
            self.assertFalse(list(self.root.glob("*.tmp")))

    def test_post_commit_sync_failure_is_explicit(self):
        original_sync = os.fsync
        def sync(fd):
            import stat
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("injected directory sync failure")
            original_sync(fd)
        with patch("plugin_base.storage.os.fsync", side_effect=sync):
            self.error("durability_error", lambda: self.store.save("state.json", {"saved": True}, expected_revision=None))
        self.assertEqual(self.store.load("state.json").data, {"saved": True})

    def test_create_failure_and_committed_read(self):
        with patch("plugin_base.storage.os.replace", side_effect=OSError("injected")):
            self.error("io_error", lambda: self.store.save("state.json", {}, expected_revision=None))
        self.assertFalse((self.root / "state.json").exists())
        self.assertFalse(list(self.root.glob("*.tmp")))
        replace = os.replace
        observed = []
        def commit(*args, **kwargs):
            replace(*args, **kwargs)
            # A reader immediately after commit must see a complete ordinary file.
            observed.append(self.store.load("state.json").data)
        with patch("plugin_base.storage.os.replace", side_effect=commit):
            self.store.save("state.json", {"ready": True}, expected_revision=None)
        self.assertEqual(observed, [{"ready": True}])

    def test_manual_edit_changes_revision(self):
        first = self.store.save("state.json", {}, expected_revision=None)
        path = self.root / "state.json"
        path.write_bytes(path.read_bytes() + b' ')
        self.error("conflict", lambda: self.store.save("state.json", {}, expected_revision=first.revision))

    def test_reader_keeps_snapshot_during_replace(self):
        first = self.store.save("state.json", {"old": True}, expected_revision=None)
        fstat = os.fstat
        replaced = False
        def inspect(fd):
            nonlocal replaced
            if not replaced:
                replaced = True
                self.store.save("state.json", {"new": True}, expected_revision=first.revision)
            return fstat(fd)
        # Interleave a real save after the reader opens the old inode, before fstat.
        with patch("plugin_base.storage.os.fstat", side_effect=inspect):
            self.assertEqual(self.store.load("state.json"), first)
        self.assertEqual(self.store.load("state.json").data, {"new": True})

    def test_process_lock_and_crash_release(self):
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        process = ctx.Process(target=hold_lock, args=(str(self.root), child))
        process.start()
        try:
            self.assertTrue(parent.poll(10))
            self.assertTrue(parent.recv())
            self.error("locked", lambda: self.store.save("state.json", {}, expected_revision=None))
        finally:
            process.terminate()
            process.join(10)
            parent.close()
            child.close()
        self.store.save("state.json", {}, expected_revision=None)

    def test_competing_writers(self):
        first = self.store.save("state.json", {}, expected_revision=None)
        ctx = mp.get_context("spawn")
        ready, output, start = ctx.Queue(), ctx.Queue(), ctx.Event()
        processes = [ctx.Process(target=contender, args=(str(self.root), first.revision, ready, start, output)) for _ in range(4)]
        try:
            for process in processes:
                process.start()
            for _ in processes:
                self.assertTrue(ready.get(timeout=10))
            start.set()
            results = [output.get(timeout=10) for _ in processes]
            self.assertEqual(results.count("saved"), 1)
            self.assertTrue(set(results) <= {"saved", "locked", "conflict"})
        finally:
            for process in processes:
                process.join(10)
                if process.is_alive():
                    process.terminate()
                    process.join()
            ready.close()
            output.close()
        self.assertIn("writer", self.store.load("state.json").data)

    def test_response(self):
        self.assertEqual(API_VERSION, 1)
        self.assertEqual(json.loads(result_json({"x": 1})),
                         {"api_version": 1, "ok": True, "data": {"x": 1}, "error": None})
        response = json.loads(result_json(error=BaseError("conflict", "Reload")))
        self.assertEqual(response["error"], {"code": "conflict", "message": "Reload"})
        self.assertIsNone(response["data"])
        self.error("invalid_json", lambda: result_json(float("nan")))


if __name__ == "__main__":
    unittest.main()
