"""lock.py, the machine lock, in a scratch repository: `kit selftest gate`."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

LOCK_PY = Path(__file__).resolve().parents[1] / "lock.py"
SPEC = importlib.util.spec_from_file_location("lock", LOCK_PY)
lock = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lock)
PY = [sys.executable, "-c"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.main = Path(self.tmp.name)
        self.config = {"main": str(self.main), "lock_minutes": 50, "wait_minutes": 0.001}
        self.keep = lock.WAIT_S
        lock.WAIT_S = 0.01

    def tearDown(self):
        lock.WAIT_S = self.keep
        self.tmp.cleanup()

    def hold(self, name: str, text: str, minutes_ago: float) -> Path:
        path = self.main / ".work" / f"{name}.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (time.time() - minutes_ago * 60,) * 2)
        return path


class Hold(Base):
    def test_drop_if_keeps_a_hold_taken_since(self):
        path = self.main / "x.lock"
        path.write_text("new 2", encoding="utf-8")
        self.assertFalse(lock.drop_if(path, "old 1"))
        self.assertEqual(lock.hold_text(path), "new 2")
        with mock.patch.object(lock, "hold_text", lambda at: path.write_text("newer 3", encoding="utf-8") and "new 2"):  # taken while it was away
            self.assertFalse(lock.drop_if(path, "old 1"))
        self.assertEqual(lock.hold_text(path), "newer 3")
        self.assertTrue(lock.drop_if(path, "newer 3"))
        self.assertFalse(path.exists())
        self.assertEqual([p.name for p in self.main.iterdir()], [])

    def test_a_hold_past_the_stale_age_is_taken_over_and_release_frees_only_its_own(self):
        young = lock.Lock(self.config, ["e2e"], "gate-aaaa", tag="e2e")
        for name, text in (("no pid", "old 1"), ("its process runs", f"old 1\npid {os.getpid()}")):
            with self.subTest(name):
                self.hold("e2e", text, 0 if "pid" in text else 49)
                self.assertIn("for e2e, held by old since 1", young.take(time.monotonic() + 0.05))
        path = self.hold("e2e", "old 1", 51)
        taker = lock.Lock(self.config, ["e2e"], "gate-aaaa", tag="e2e")
        self.assertIsNone(taker.take(time.monotonic() + 1))
        self.assertTrue(lock.hold_text(path).startswith("gate-aaaa "))
        taker.stop.set()
        path.write_text("other 3", encoding="utf-8")
        taker.release()
        self.assertEqual(lock.hold_text(path), "other 3")

    def test_a_hold_whose_process_is_gone_is_taken_at_once(self):
        """It ended, or its number is a younger process's; and Windows refuses to delete the file: the wait ends then."""
        ended = subprocess.Popen(PY + [""])
        ended.wait()
        for name, pid, minutes, refused in (("ended", ended.pid, 0, False), ("another's number", os.getpid(), 40, False),
                                            ("not deleted", ended.pid, 0, True)):
            with self.subTest(name):
                self.hold("e2e", f"old 1\npid {pid}", minutes)
                taker, tries = lock.Lock(self.config, ["e2e"], "one", tag="e2e"), []
                with mock.patch.object(lock, "STARTED", lambda pid: time.time() - 60), \
                        mock.patch.object(lock, "WAIT_S", 0.1), \
                        mock.patch.object(lock, "drop_if", (lambda *a: tries.append(a)) if refused else lock.drop_if):
                    said = taker.take(time.monotonic() + 0.3)
                taker.release()
                self.assertEqual(said is None, not refused, said)
                self.assertLessEqual(len(tries), 5)

    def test_when_a_process_started(self):
        before = time.time()
        child = subprocess.Popen(PY + ["input()"], stdin=subprocess.PIPE)
        born = lock.started(child.pid)
        child.communicate(b"\n")
        self.assertIsNotNone(born)
        self.assertLess(abs(born - before), 5)
        if os.name != "nt":  # there it can be asked as long as `child` holds it
            self.assertIsNone(lock.started(child.pid))
        self.assertLess(lock.started(os.getppid()), before)

    def test_a_wait_ends_with_the_gates_time(self):
        self.hold("e2e", f"old 1\npid {os.getpid()}", 0)
        waits = lock.Lock({**self.config, "wait_minutes": 1}, ["e2e"], "one", tag="e2e")
        with mock.patch.object(lock, "END_AT", [time.time() - 1]), self.assertRaises(lock.Stopped):
            waits.take(time.monotonic() + 5)

    def test_the_second_of_two_runs_waits_for_the_first(self):
        first, second = (lock.Lock(self.config, ["e2e"], who, tag="e2e") for who in ("one", "two"))
        self.assertIsNone(first.take())
        self.assertIsNotNone(second.take(time.monotonic() + 0.05))
        first.release()
        self.assertIsNone(second.take(time.monotonic() + 1))
        self.assertTrue(lock.hold_text(second.path).startswith("two "))
        second.release()

    def test_a_folder_lock_of_the_old_format_is_named_not_honoured(self):
        (self.main / ".work" / "e2e.lock.d").mkdir(parents=True)
        lock.SAY_LOG[:] = [self.main / "say.log"]
        try:
            taker = lock.Lock(self.config, ["e2e"], "one", tag="e2e")
            self.assertIsNone(taker.take())
            taker.release()
        finally:
            lock.SAY_LOG[:] = []
        said = (self.main / "say.log").read_text(encoding="utf-8")
        self.assertIn("a lock of the old format, not honoured: delete it", said)


class Command(unittest.TestCase):
    """The command line, in a git repository of its own: the lock lands in that repository's `.work`."""

    def repo(self, where: str) -> Path:
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = Path(tmp) / where
        (root / "tools" / "ci").mkdir(parents=True)
        shutil.copy(LOCK_PY, root / "tools" / "ci" / "lock.py")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        return root

    def run_lock(self, root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(root / "tools" / "ci" / "lock.py"), *args], cwd=root,
                              capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=60)

    def test_then_runs_the_next_command_only_after_a_success(self):
        for where in ("plain", "with space", "Мой проект"):
            root = self.repo(where)
            (root / ".work").mkdir()
            (root / ".work" / "lock-env.json").write_text(json.dumps({"LOCK_T": "from env"}), encoding="utf-8")
            mark = root / "marker"
            write = f"import os; open({str(mark)!r}, 'w').write(os.environ['LOCK_T'])"
            for first, code in (("raise SystemExit(3)", 3), ("pass", 0)):
                with self.subTest(where=where, first=first):
                    done = self.run_lock(root, "e2e", "t-1", "--dir", str(root), "--", *PY, first, "--then", *PY, write)
                    self.assertEqual(done.returncode, code, done.stderr)
                    self.assertEqual(mark.read_text() if mark.exists() else None, "from env" if code == 0 else None)
                    self.assertFalse((root / ".work" / "e2e.lock").exists())

    def test_a_caller_that_holds_the_lock_neither_waits_nor_frees(self):
        root = self.repo("held")
        (root / ".work").mkdir()
        (root / ".work" / "e2e.lock").write_text("gate-aaaa 2026-01-01T00:00:00", encoding="utf-8")
        started = time.monotonic()
        done = self.run_lock(root, "e2e", "t-1", "--", *PY, "pass", env={"CI_LOCK_HELD": "e2e"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(time.monotonic() - started, 9)
        self.assertEqual((root / ".work" / "e2e.lock").read_text(encoding="utf-8"), "gate-aaaa 2026-01-01T00:00:00")

    def test_no_command_is_a_usage_error(self):
        done = self.run_lock(self.repo("usage"), "e2e", "t-1")
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
