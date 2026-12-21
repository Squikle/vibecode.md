"""gate.py's locks and CPU admission, with no git and no real CPU: `python3 -I -X utf8 -m unittest discover -s tools/ci/tests`."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("gate", Path(__file__).resolve().parents[1] / "gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
lock = sys.modules["lock"]  # gate.py's own import: its `Lock` and the gate files wait by `lock.WAIT_S`
# the gate's files, as gate.py imported them: a test gives its own function to the file that holds the name
core, gate_slots, gate_queue, gate_part, gate_base, gate_reds, gate_history, gate_ship = (
    sys.modules[m] for m in ("gate_core", "gate_slots", "gate_queue", "gate_part", "gate_base", "gate_reds",
                             "gate_history", "gate_ship"))


GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


class Repo:
    """A scratch repository on `main`; `commit` adds only the files it is given (`.work/` stays untracked)."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *args) -> str:
        return subprocess.run(["git", "-C", str(self.root), *GIT_ID, *args], capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(self, msg: str, files: dict | None = None) -> str:
        for name, text in (files or {}).items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8")
            self.git("add", name)
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.main = Path(self.tmp.name)
        self.config = {"main": str(self.main), "lock_minutes": 50, "wait_minutes": 0.001, "cpu_max": 90,
                       "cpu_slots": 3, "software_slots": 1, "gate_slots": 1, "gate_wait_minutes": 0.001,
                       "precheck": "", "precheck_minutes": 1, "wide_least": 20, "wide_share": 0.05,
                       "quiet_cpu": 60, "quiet_minutes": 0.001}
        self.hooks = (core.CPU, core.ALIVE, core.STARTED, lock.WAIT_S)
        core.CPU, core.ALIVE, core.STARTED, lock.WAIT_S = (lambda: 10.0), (lambda pid: True), (lambda pid: None), 0.01
        lock.SAY_LOG[:], lock.STOP_AT[:] = [], []

    def tearDown(self):
        core.CPU, core.ALIVE, core.STARTED, lock.WAIT_S = self.hooks
        lock.SAY_LOG[:], lock.STOP_AT[:] = [], []
        self.tmp.cleanup()

    def slot_file(self, room: str, k: int, text: str) -> Path:
        path = self.main / ".work" / "ci" / room / f"slot{k}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class Slots(Base):
    def test_dead_pid_and_reused_pid(self):
        path = self.slot_file("cpu", 1, "gate-aaaa 2026-01-01T00:00:00\npid 4242")
        self.assertTrue(core.live(path, lock.hold_text(path)))
        core.STARTED = lambda pid: time.time() + 60  # started after the slot was written: another process now
        self.assertFalse(core.live(path, lock.hold_text(path)))
        core.STARTED, core.ALIVE = (lambda pid: None), (lambda pid: False)
        self.assertFalse(core.live(path, lock.hold_text(path)))

    def test_one_liveness_rule_reads_a_crlf_pid_file(self):
        """`runs` is the slots' and `gate.pid`'s one rule; a file read as bytes keeps Windows' `\\r`."""
        t = time.time()
        self.assertTrue(core.runs("pid 4242\r\nsession s\r\n", t - 10, t))
        self.assertFalse(core.runs("pid 4242\r\n", t - 10, t, alive=lambda pid: False))
        self.assertFalse(core.runs("pid 4242\r\n", t - 10, t, started=lambda pid: t))          # the pid reused
        self.assertFalse(core.runs("pid 4242\n", t - core.SLOT_STALE_S - 1, t))                # too old
        self.assertTrue(core.runs("who\n", t - 5, t) and not core.runs("who\n", t - 120, t))   # no pid yet

    def test_the_default_base_is_local_main(self):
        import subprocess
        repo = self.main / "repo"
        repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, check=True)
        git("init", "-q", "-b", "trunk")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.assertEqual(core.default_base(str(repo)), "origin/main")                      # no local main
        git("branch", "main")
        self.assertEqual(core.default_base(str(repo)), "main")
        first = core.git("rev-parse", "HEAD", cwd=str(repo))
        self.assertEqual(core.merge_base(first, "main", cwd=str(repo)), core.EMPTY_TREE)  # a root commit in main
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "y")
        tip = core.git("rev-parse", "HEAD", cwd=str(repo))
        self.assertEqual(core.merge_base(tip, "main", cwd=str(repo)), first)    # a lane ahead of main: the fork
        git("branch", "-f", "main", tip)
        self.assertEqual(core.merge_base(tip, "main", cwd=str(repo)), first)    # already in main: its first parent

    def test_full_slots_wait_then_waited(self):
        self.slot_file("cpu", 1, f"gate-aaaa 2026-01-01T00:00:00\npid {os.getpid()}")
        slot = gate_slots.Slot(self.config, "cpu", 1, "gate-bbbb", "unit", top=90)
        waited = slot.take(time.monotonic() + 0.05)
        self.assertIn("1 of 1 cpu slots", waited)
        self.assertIsNone(slot.path)

    def test_dead_slot_taken_over(self):
        self.slot_file("cpu", 1, "gate-aaaa 2026-01-01T00:00:00\npid 4242")
        core.ALIVE = lambda pid: False
        slot = gate_slots.Slot(self.config, "cpu", 1, "gate-bbbb", "unit")
        self.assertIsNone(slot.take(time.monotonic() + 1))
        self.assertTrue(lock.hold_text(slot.path).startswith("gate-bbbb"))
        slot.release()
        self.assertFalse(slot.path and slot.path.exists())

    def test_cpu_holds_back_only_beside_another_run(self):
        core.CPU = lambda: 97.0
        first = gate_slots.Slot(self.config, "cpu", 3, "gate-aaaa", "unit", top=90)
        self.assertIsNone(first.take(time.monotonic() + 1))  # the first run is never held back
        second = gate_slots.Slot(self.config, "cpu", 3, "gate-bbbb", "unit", top=90)
        self.assertIn("the CPU under 90%", second.take(time.monotonic() + 0.05))
        first.release()

    def test_release_frees_only_its_own(self):
        slot = gate_slots.Slot(self.config, "cpu", 1, "gate-aaaa", "unit")
        self.assertIsNone(slot.take(time.monotonic() + 1))
        path = slot.path
        path.write_text("gate-cccc later\npid 1", encoding="utf-8")
        slot.release()
        self.assertEqual(lock.hold_text(path), "gate-cccc later\npid 1")

    def test_who_takes_a_slot(self):
        self.assertTrue(gate_slots.loads({"name": "unit"}))
        self.assertFalse(gate_slots.loads({"name": "types", "light": True}))
        # another machine's run is not this one's load
        self.assertFalse(gate_slots.loads({"name": "box", "remote": True}))
        self.assertTrue(gate_slots.software({"name": "e2e", "renderer": "software"}))
        self.assertFalse(gate_slots.software({"name": "e2e", "renderer": "gpu"}))
        self.assertFalse(gate_slots.software({"name": "box", "renderer": "software", "remote": True}))

    def test_waits_go_to_the_gate_log(self):
        log = self.main / "gate.log"
        lock.SAY_LOG[:] = [log]
        self.slot_file("software", 1, f"gate-aaaa 2026-01-01T00:00:00\npid {os.getpid()}")
        gate_slots.Slot(self.config, "software", 1, "gate-bbbb", "e2e").take(time.monotonic() + 0.03)
        lock.say("$ e2e", console=False)
        text = log.read_text(encoding="utf-8")
        self.assertIn("e2e: waiting for 1 of 1 software slots, held by gate-aaaa since 2026-01-01T00:00:00", text)
        self.assertTrue(text.endswith("$ e2e\n"))


class LiveRun(Base):
    """A second `run` of one commit while the first lives: refused, the first's logs and mark left whole."""

    def planted(self, text: str) -> Path:
        logs = self.main / ".work" / "ci" / "abcdef12"
        logs.mkdir(parents=True)
        (logs / "gate.log").write_text("the live gate's log\n", encoding="utf-8")
        (logs / "gate.pid").write_text(text, encoding="utf-8")
        return logs

    def run_main(self, checked=(False, ""), raised: Exception | None = None) -> tuple[int, str, bool]:
        ran, self.read = [], []  # `read`: each git call's cwd and each branch mark's args (the caller's tree's)

        def do_run(*a):
            ran.append(a)
            if raised:
                raise raised
            return {"verdict": "PASS"}

        def git(*a, cwd=None):
            self.read.append((a[0], cwd))
            return "abcdef12" * 5
        hooks = (core.load, core.git, core.caller, gate.build_plan, gate.do_run, gate_slots.PRECHECK, gate_slots.branch)
        core.load, core.git = (lambda path: {**self.config, "base": "main", "parts": []}), git
        core.caller = lambda repo=None: Path("caller-tree")
        gate.build_plan = lambda *a: {"sha": "abcdef12" * 5, "mode": "auto"}
        gate.do_run, gate_slots.PRECHECK = do_run, (lambda *a: checked)
        gate_slots.branch = lambda *a: self.read.append(("branch", a)) or "lane"
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = gate.main(["run"])
        finally:
            (core.load, core.git, core.caller, gate.build_plan, gate.do_run, gate_slots.PRECHECK,
             gate_slots.branch) = hooks
        return code, out.getvalue(), bool(ran)

    def test_a_run_refused_before_or_in_its_turn(self):
        """Each refusal's exit and line; the precheck's before the mark, the rest after it (its sha and branch)."""
        cases = (("the precheck", (True, "GATE abcdef12 PRECHECK - too long"), None, gate_slots.EXIT_PRECHECK,
                  "GATE abcdef12 PRECHECK - too long", False),
                 ("every gate slot taken", (False, ""), gate_queue.Held("1 of 1 gate slots taken"), gate_queue.EXIT_HELD,
                  "GATE abcdef12 HELD - 1 of 1 gate slots taken; nothing ran", True),
                 ("stopped in the line", (False, ""), lock.Stopped("a newer head bbbbbbbb of lane gates now"),
                  gate_queue.EXIT_HELD, "GATE abcdef12 STOPPED - a newer head bbbbbbbb of lane gates now", True))
        for name, checked, raised, want, said, marked in cases:
            with self.subTest(name):
                shutil.rmtree(self.main / ".work", ignore_errors=True)
                code, out, ran = self.run_main(checked, raised)
                self.assertEqual((code, ran), (want, marked))
                self.assertIn(said, out)
                pid = self.main / ".work" / "ci" / "abcdef12" / "gate.pid"
                self.assertEqual(pid.exists(), marked)
                self.assertIn(("rev-parse", Path("caller-tree")), self.read)  # the sha: the caller's tree's HEAD
                if marked:
                    self.assertIn(f"sha {'abcdef12' * 5}\nbranch lane\n", pid.read_text(encoding="utf-8"))
                    self.assertIn(("branch", ("abcdef12" * 5,)), self.read)  # marked only when that tree is at it

    def test_a_run_beside_a_live_gate_of_its_commit_is_refused_and_wipes_nothing(self):
        logs = self.planted("pid 4242\nsession s\n")
        code, out, ran = self.run_main()
        self.assertEqual((code, ran), (core.EXIT_LIVE, False))
        self.assertIn("GATE abcdef12 RUNNING", out)
        self.assertIn("pid 4242", out)
        self.assertEqual((logs / "gate.log").read_text(encoding="utf-8"), "the live gate's log\n")
        self.assertEqual((logs / "gate.pid").read_text(encoding="utf-8"), "pid 4242\nsession s\n")

    def test_a_dead_gates_mark_is_taken_over(self):
        core.ALIVE = lambda pid: False
        logs = self.planted("pid 4242\n")
        self.assertTrue(gate_ship.take(logs))
        self.assertIn(f"pid {os.getpid()}", (logs / "gate.pid").read_text(encoding="utf-8"))

    def test_a_mark_taken_after_it_was_judged_dead_stays(self):
        logs = self.planted("pid 4242\n")
        live = core.live

        def judged_dead(path, text):  # another run replaces the dead mark between this run's read and its drop
            path.write_text("pid 4343\n", encoding="utf-8")
            return False
        core.live = judged_dead
        try:
            self.assertFalse(gate_ship.take(logs))
        finally:
            core.live = live
        self.assertEqual((logs / "gate.pid").read_text(encoding="utf-8"), "pid 4343\n")

    def test_the_mark_is_made_once(self):
        logs = self.main / ".work" / "ci" / "abcdef12"
        self.assertTrue(gate_ship.take(logs))
        self.assertFalse(gate_ship.take(logs))  # its own live mark: a second taker is refused

    def test_the_run_clears_its_folder_but_keeps_its_mark(self):
        logs = self.planted(f"pid {os.getpid()}\n")
        (logs / "old").mkdir()
        gate_ship.clear(logs)
        self.assertEqual(sorted(p.name for p in logs.iterdir()), ["gate.pid"])


class Wait(Base):
    """`wait`: silent while its gate lives, then the run's lines and exit; a stale, dead or missing run named."""
    SHA = "abcdef12" * 5

    def setUp(self):
        super().setUp()
        self.out = self.main / ".work" / "ci"
        self.now = time.time()

    def mark(self, name: str, ago: float) -> None:
        pid = self.out / name / "gate.pid"
        pid.parent.mkdir(parents=True, exist_ok=True)
        pid.write_text("pid 4242\n", encoding="utf-8")
        os.utime(pid, (self.now - ago, self.now - ago))

    def result(self, name: str, ago: float, verdict: str = "GREEN", text: str = "") -> None:
        path = self.out / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text or json.dumps({"sha": self.SHA, "verdict": verdict, "seconds": 7, "parts": [], "skipped": [],
                                            "logs": f".work/ci/{name}/"}), encoding="utf-8")
        os.utime(path, (self.now - ago, self.now - ago))

    def wait(self, only=False, on_sleep=None) -> tuple[str, int, int]:
        clock, slept = [self.now - 1], []

        def sleep(s):
            slept.append(s)
            clock[0] += s
            if on_sleep:
                on_sleep(len(slept))
        line, code = gate_ship.wait(self.out, self.SHA, only, sleep=sleep, clock=lambda: clock[0])
        return line, code, len(slept)

    def test_each_answer(self):
        dead = lambda pid: False  # noqa: E731
        cases = (  # name, alive, setup, on_sleep, only, (in the answer), exit, waited
            ("a live gate, then its result", None, lambda: self.mark("abcdef12", 5),
             lambda n: n == 3 and self.result("abcdef12", 0), False,
             ["GATE abcdef12 GREEN 0m07s", "log: .work/ci/abcdef12/"], 0, True),
            ("an older run's result is named", None, lambda: self.result("abcdef12", 661, "NEW-RED"), None, False,
             ["no live gate: the result of", "11 min ago", "GATE abcdef12 NEW-RED"], 1, False),
            ("stopped exits as run does", None, lambda: self.result("abcdef12", 0, "STOPPED"), None, False,
             ["GATE abcdef12 STOPPED"], gate_queue.EXIT_HELD, False),
            ("its gate died with no result", dead, lambda: (self.result("abcdef12", 600), self.mark("abcdef12", 0)),
             None, False, ["GATE abcdef12 DEAD", "abcdef12"], 1, False),
            ("no gate and no run", None, lambda: None, None, False, ["GATE abcdef12 NONE: no gate and no run"], 1, True),
            ("a json being written, then unreadable", None, lambda: self.result("abcdef12", 0, text="{"), None, False,
             ["GATE abcdef12 UNREADABLE"], 1, True),
            ("without --only: the later run", None,
             lambda: (self.result("abcdef12", 60, "NEW-RED"), self.result("abcdef12.only", 0)), None, False,
             ["GATE abcdef12 GREEN", ".work/ci/abcdef12.only/"], 0, False),
            ("--only: that run though older", None,
             lambda: (self.result("abcdef12", 0, "NEW-RED"), self.result("abcdef12.only", 0.5)), None, True,
             [".work/ci/abcdef12.only/"], 0, False))
        for name, alive, setup, on_sleep, only, said, want, waited in cases:
            with self.subTest(name):
                shutil.rmtree(self.out, ignore_errors=True)
                core.ALIVE = alive or (lambda pid: True)
                setup()
                line, code, slept = self.wait(only, on_sleep)
                for text in said:
                    self.assertIn(text, line)
                self.assertEqual((code, slept > 0), (want, waited), line)
                self.assertLessEqual(len(line.splitlines()), core.QUIET_LINES)

    def test_the_refusal_beside_a_live_gate_names_wait(self):
        for name, said in (("abcdef12", "gate.py wait abcdef12`"), ("abcdef12.only", "gate.py wait abcdef12 --only`")):
            with self.subTest(name):
                self.mark(name, 0)
                self.assertIn(said, gate_slots.refused(self.out / name, self.SHA))


class GateTurn(Base):
    """The gate slots and the gate line (`gate_turn`): a whole gate holds a slot from its first part to its end."""

    def ticket(self, name: str, text: str) -> Path:
        path = self.main / ".work" / "ci" / "line" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_which_gates_need_a_slot(self):
        for name, plan, need in (("whole", {"mode": "auto", "parts": [{"name": "unit"}]}, True),
                                 ("--only", {"mode": "only", "parts": [{"name": "unit"}]}, False),
                                 ("light parts", {"mode": "auto", "parts": [{"name": "types", "light": True}]}, False),
                                 ("remote parts", {"mode": "all", "parts": [{"name": "box", "remote": True}]}, False)):
            with self.subTest(name):
                self.assertEqual(gate_queue.needs_slot(plan), need)

    def test_a_free_slot_is_held_to_the_end_then_freed(self):
        with gate_queue.gate_turn(self.config, "a" * 40, True, False) as path:
            self.assertTrue(lock.hold_text(path).startswith("gate-aaaaaaaa"))
            self.assertIn("gate slots: 1 of 1 taken (gate-aaaaaaaa since", gate_queue.gate_view(self.config))
        self.assertFalse(path.exists())
        self.assertEqual(list((self.main / ".work" / "ci" / "line").iterdir()), [])
        self.assertEqual(gate_queue.gate_view(self.config), "gate slots: 0 of 1 taken; line: 0 waiting")

    def test_no_slot_when_not_needed_or_off(self):
        for name, need, slots in (("not needed", False, 1), ("0 slots", True, 0)):
            config = {**self.config, "gate_slots": slots}
            with self.subTest(name), gate_queue.gate_turn(config, "a" * 40, need, False) as path:
                self.assertIsNone(path)
        self.assertEqual(gate_queue.gate_view({**self.config, "gate_slots": 0}), "gate slots: off")

    def test_held(self):
        """Each refusal: no part ran, its ticket gone, no slot of its own left."""
        mine = f"2026-01-01T00:00:00\npid {os.getpid()}"
        cases = (("all slots taken, no --queue", False, True, False,
                  ["1 of 1 gate slots taken (gate-bbbbbbbb since", "or with --queue to wait in the line"], None),
                 ("all slots taken, the line's limit", True, True, False,
                  ["min in the gate line, 1 of 1 gate slots taken"], "queued: place 1 in the gate line"),
                 ("a free slot, a live ticket ahead", True, False, True,
                  ["min in the gate line, 0 of 1 gate slots taken"], "queued: place 2 in the gate line"))
        for name, queue, full, ahead, said, told in cases:
            with self.subTest(name):
                shutil.rmtree(self.main / ".work", ignore_errors=True)
                log = self.main / f"{len(name)}.log"
                lock.SAY_LOG[:] = [log]
                if full:
                    self.slot_file("gate", 1, f"gate-bbbbbbbb {mine}")
                if ahead:
                    self.ticket("00000000000000000001-1", f"gate-cccccccc {mine}")
                # the limit reached at the first look, as a loaded machine's first look outran 0.001 min (3 sightings)
                config = {**self.config, "gate_wait_minutes": 0}
                with self.assertRaises(gate_queue.Held) as e, gate_queue.gate_turn(config, "a" * 40, True, queue):
                    self.fail("ran")
                for bit in said:
                    self.assertIn(bit, str(e.exception))
                self.assertEqual(told is not None and told in log.read_text(encoding="utf-8"), told is not None)
                left = sorted(p.name for p in (self.main / ".work" / "ci" / "line").iterdir())
                self.assertEqual(left, ["00000000000000000001-1"] if ahead else [])
                self.assertEqual(lock.hold_text(self.main / ".work" / "ci" / "gate" / "slot1").split(" ")[0],
                                 "gate-bbbbbbbb" if full else "")

    def test_a_dead_ticket_ahead_is_dropped(self):
        core.ALIVE = lambda pid: pid != 4242
        dead = self.ticket("00000000000000000001-1", "gate-cccccccc 2026-01-01T00:00:00\npid 4242")
        with gate_queue.gate_turn(self.config, "a" * 40, True, True) as path:
            self.assertTrue(path.exists())
        self.assertFalse(dead.exists())

    def test_a_stop_ends_every_wait(self):
        stop = self.main / "stop"
        stop.write_text("bbbbbbbb lane", encoding="utf-8")
        lock.STOP_AT[:] = [stop]
        for room in ("gate", "cpu"):
            self.slot_file(room, 1, f"gate-x 2026-01-01T00:00:00\npid {os.getpid()}")
        long = {**self.config, "gate_wait_minutes": 5, "wait_minutes": 5, "quiet_minutes": 5, "cpu_slots": 1}
        waits = {"the gate line": lambda: gate_queue.gate_turn(long, "a" * 40, True, True).__enter__(),
                 "a CPU slot": lambda: gate_slots.Slot(long, "cpu", 1, "gate-a", "unit").take(time.monotonic() + 300),
                 "a quiet machine": lambda: gate_reds.quiet(long, "a" * 40)}
        for name, wait in waits.items():
            with self.subTest(name):
                with self.assertRaises(lock.Stopped) as e:
                    wait()
                self.assertEqual(str(e.exception), "a newer head bbbbbbbb of lane gates now")


class StopOlder(Base):
    """A whole run stops the live older whole gates of its branch (`stop_older`); the older one ends STOPPED."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root")
        self.repo.git("checkout", "-q", "-b", "lane")
        self.old = self.repo.commit("one")
        self.new = self.repo.commit("two")
        self.repo.git("checkout", "-q", "-b", "side", self.old)
        self.side = self.repo.commit("side")

    def plant(self, folder: str, sha: str, on: str = "lane", pid: int | None = None) -> Path:
        logs = self.main / ".work" / "ci" / folder
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "gate.pid").write_text(f"pid {pid or os.getpid()}\nsha {sha}\nbranch {on}\n", encoding="utf-8")
        return logs

    def test_a_newer_head_stops_its_branchs_older_gate(self):
        older = self.plant(self.old[:8], self.old)
        self.assertEqual(gate_slots.stop_older(self.config, self.main / ".work" / "ci" / self.new[:8], self.new, "lane"),
                         [self.old[:8]])
        self.assertEqual(lock.hold_text(older / "stop"), f"{self.new[:8]} lane")
        lock.STOP_AT[:] = [older / "stop"]
        with self.assertRaises(lock.Stopped):
            lock.check_stop()

    def test_what_is_never_stopped(self):
        core.ALIVE = lambda pid: pid != 4242
        cases = (("the ship gate on main", self.old[:8], self.old, "main", None, self.new[:8], "main"),
                 ("by an --only run", self.old[:8], self.old, "lane", None, self.new[:8] + ".only", "lane"),
                 ("an --only gate", self.old[:8] + ".only", self.old, "lane", None, self.new[:8], "lane"),
                 ("another branch's gate", self.old[:8], self.old, "side", None, self.new[:8], "lane"),
                 ("not an ancestor", self.side[:8], self.side, "lane", None, self.new[:8], "lane"),
                 ("a dead gate", self.old[:8], self.old, "lane", 4242, self.new[:8], "lane"),
                 ("by a detached run", self.old[:8], self.old, "lane", None, self.new[:8], ""),
                 ("its own sha", self.new[:8] + "x", self.new, "lane", None, self.new[:8], "lane"))
        for name, folder, sha, on, pid, mine, at in cases:
            with self.subTest(name):
                shutil.rmtree(self.main / ".work", ignore_errors=True)
                planted = self.plant(folder, sha, on, pid)
                self.assertEqual(gate_slots.stop_older(self.config, self.main / ".work" / "ci" / mine, self.new, at), [])
                self.assertFalse((planted / "stop").exists())

    def test_a_stop_read_before_a_part_ends_the_gate_stopped(self):
        logs = self.main / ".work" / "ci" / "abcdef12"
        plan = {"sha": "abcdef12" * 5, "mode": "auto", "base": "main", "options": {}, "skipped": [],
                "parts": [{"name": "types", "light": True}, {"name": "lint", "light": True}]}
        ran = []

        def part(spec, *a):
            ran.append(spec["name"])
            (logs / "stop").write_text("bbbbbbbb lane", encoding="utf-8")
            return {"name": spec["name"], "machine": "here", "passed": 1, "failed": 0}
        hooks = (gate_slots.export, gate_slots.remove, gate_part.run_part, gate.describe, gate_reds.load_known)
        gate_slots.export, gate_slots.remove, gate_part.run_part = (lambda *a: self.main), (lambda *a: None), part
        gate.describe, gate_reds.load_known = (lambda plan: "plan"), (lambda *a: [])
        try:
            result = gate.do_run(self.config, plan, False, False, "lane")
        finally:
            gate_slots.export, gate_slots.remove, gate_part.run_part, gate.describe, gate_reds.load_known = hooks
        self.assertEqual((result["verdict"], ran), ("STOPPED", ["types"]))
        self.assertIn("| stopped: a newer head bbbbbbbb of lane gates now |", result["line"])
        self.assertTrue(result["line"].startswith("GATE abcdef12 STOPPED "))


class StaleHead(Base):
    """gate-stale-head: a gate waiting in the line whose branch moved on or is gone is found (`stale_queued`) and stopped
    (`stop_stale`: its `stop`, read in its next wait); a seated gate, an `--only` run, `main` and a dead gate never are."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.root = self.repo.commit("root")
        self.repo.git("checkout", "-q", "-b", "lane")
        self.old = self.repo.commit("one")
        self.new = self.repo.commit("two")
        self.repo.git("checkout", "-q", "main")
        self.out = self.main / ".work" / "ci"
        core.ALIVE = lambda pid: pid != 4242

    def plant(self, folder: str, sha: str, on: str, pid: int, seated: bool = False) -> Path:
        logs = self.out / folder
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "gate.pid").write_text(f"pid {pid}\nsha {sha}\nbranch {on}\n", encoding="utf-8")
        ticket = f"gate-{sha[:8]} 2026-01-01T00:00:00\npid {pid}"
        for room, name in [("line", f"{pid:020d}-{pid}")] + ([("gate", f"slot{pid}")] if seated else []):
            (self.out / room).mkdir(parents=True, exist_ok=True)
            (self.out / room / name).write_text(ticket, encoding="utf-8")
        return logs

    def test_a_queued_gate_of_a_moved_or_gone_branch_is_cancelled(self):
        moved, gone = self.plant(self.old[:8], self.old, "lane", 101), self.plant(self.root[:8], self.root, "gone", 102)
        self.plant(self.new[:8], self.new, "lane", 103)                    # its branch's head
        seated = self.plant(self.old[:8] + "x", self.old, "lane", 104, seated=True)
        self.plant(self.old[:8] + ".only", self.old, "lane", 105)          # an --only run
        self.plant(self.root[:8] + "m", self.old, "main", 106)             # the ship gate
        self.plant(self.root[:8] + "d", self.old, "lane", 4242)            # a dead gate
        found = gate_slots.stale_queued(self.config)
        self.assertCountEqual(found, [(moved.name, self.old, "lane", self.new), (gone.name, self.root, "gone", "")])
        for folder, _, on, head in found:
            self.assertTrue(gate_slots.stop_stale(self.config, folder, head, on))
        self.assertFalse(gate_slots.stop_stale(self.config, seated.name, self.new, "lane"))
        self.assertFalse((seated / "stop").exists())
        for logs, said in ((moved, f"lane moved to {self.new[:8]}: gate the new head"), (gone, "its branch gone is gone")):
            lock.STOP_AT[:] = [logs / "stop"]
            with self.subTest(said), self.assertRaises(lock.Stopped) as e:
                lock.check_stop()
            self.assertEqual(str(e.exception), said)


class CallersTree(Base):
    """A gate script run from another worktree of its repo (main's `gate.py` from a lane's folder) reads that tree:
    its sha (`core.caller`) and its branch mark (`gate_slots.branch`); from a folder outside the repo, the script's."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main / "repo")
        self.m1 = self.repo.commit("m1", {"a.txt": "1"})
        self.repo.git("checkout", "-q", "-b", "lane")
        self.lane = self.repo.commit("l1", {"b.txt": "1"})
        self.other = self.main / "other"
        self.repo.git("worktree", "add", "-q", "-b", "side", str(self.other), self.m1)
        self.cwd = Path.cwd()

    def tearDown(self):
        os.chdir(self.cwd)
        super().tearDown()

    def test_each_folder(self):
        cases = ((self.other, self.other, ("side", "side", "")), (self.main, self.repo.root, ("lane", "", "lane")))
        for folder, tree, branches in cases:
            with self.subTest(str(folder)):
                os.chdir(folder)
                self.assertEqual(core.caller(self.repo.root).resolve(), tree.resolve())
                self.assertEqual(tuple(gate_slots.branch(sha, self.repo.root) for sha in ("", self.m1, self.lane)),
                                 branches)


class Precheck(Base):
    """`run`'s checks of seconds before it queues (`precheck`): one parameter per refusal, then what passes."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main / "repo")
        self.m0 = self.repo.commit("m0", {"a.txt": "0"})
        self.m1 = self.repo.commit("m1", {"a.txt": "1"})
        self.repo.git("checkout", "-q", "-b", "lane")
        self.lane = self.repo.commit("l1", {"b.txt": "1"})

    def check(self, sha=None, base="", only=False, **config) -> tuple[bool, str]:
        return gate_slots.precheck({**self.config, **config}, sha or self.lane, base, only, self.repo.root)

    def test_refused(self):
        red = f'"{sys.executable}" -c "import sys; print(\'a.py: 900 lines, over 800\'); sys.exit(1)"'
        cases = (("a base older than the fork", {"base": self.m0},
                  [f"--base {self.m0} is older than {self.lane[:8]}'s fork with main {self.m1[:9]}",
                   f"gate.py run {self.lane[:8]} --base {self.m1[:9]}"]),
                 ("a red precheck command", {"precheck": red},
                  [f"GATE {self.lane[:8]} PRECHECK - `{red}` exit 1; nothing queued", "a.py: 900 lines, over 800"]))
        for name, args, said in cases:
            with self.subTest(name):
                refused, lines = self.check(**args)
                self.assertTrue(refused)
                for bit in said:
                    self.assertIn(bit, lines)

    def test_passed(self):
        red = f'"{sys.executable}" -c "import sys; sys.exit(1)"'
        green = f'"{sys.executable}" -c "print(\'sizes ok\')"'
        self.repo.git("update-ref", "refs/remotes/origin/main", self.m0)
        cases = (("the fork as base", {"base": self.m1}, ""),
                 ("origin/main by name", {"base": "origin/main"}, ""),
                 ("a sha in main", {"sha": self.m1, "precheck": red}, ""),
                 ("--only", {"only": True, "precheck": red}, ""),
                 ("a green precheck", {"precheck": green}, "precheck: sizes ok"),
                 ("no worktree's HEAD", {"precheck": red, "detach": True},
                  f"precheck: skipped, {self.lane[:8]} is no worktree's HEAD (this tree's: {self.m1[:8]})"),
                 ("uncommitted changes", {"precheck": red, "dirty": True},
                  "precheck: skipped, uncommitted changes in this tree (?? c.txt)"))
        for name, args, said in cases:
            with self.subTest(name):
                detach, dirty = args.pop("detach", False), args.pop("dirty", False)
                if detach:
                    self.repo.git("checkout", "-q", "--detach", self.m1)
                if dirty:
                    (self.repo.root / "c.txt").write_text("x", encoding="utf-8")
                try:
                    self.assertEqual(self.check(**args), (False, said))
                finally:
                    self.repo.git("checkout", "-q", "lane")
                    (self.repo.root / "c.txt").unlink(missing_ok=True)

    def test_a_sha_checked_out_in_another_worktree(self):
        """main's gate.py run on a lane's sha from main's tree: the precheck runs in the lane's worktree."""
        green = f'"{sys.executable}" -c "print(\'sizes ok\')"'
        other = self.main / "other"
        self.repo.git("checkout", "-q", "--detach", self.m1)
        self.repo.git("worktree", "add", "-q", str(other), "lane")
        refused, said = self.check(precheck=green)
        self.assertFalse(refused)
        self.assertTrue(said.startswith("precheck: sizes ok (in "), said)
        self.assertEqual(Path(said[len("precheck: sizes ok (in "):-1]).resolve(), other.resolve())
        (other / "c.txt").write_text("x", encoding="utf-8")
        refused, said = self.check(precheck=green)
        self.assertEqual((refused, said[:41], said[-10:]), (False, "precheck: skipped, uncommitted changes in", "(?? c.txt)"))
        self.assertNotIn("this tree", said)

    def test_no_root_is_the_callers_tree(self):
        green, caller = f'"{sys.executable}" -c "print(\'sizes ok\')"', core.caller
        core.caller = lambda repo=None: self.repo.root
        try:
            said = gate_slots.precheck({**self.config, "precheck": green}, self.lane, "", False)
        finally:
            core.caller = caller
        self.assertEqual(said, (False, "precheck: sizes ok"))

    def test_main_ahead_in_tools_ci_then_its_floor(self):
        self.repo.git("checkout", "-q", "main")
        tools = self.repo.commit("Fix the gate", {"tools/ci/gate.py": "x"})
        self.repo.git("checkout", "-q", "lane")
        refused, lines = self.check()
        self.assertFalse(refused)
        self.assertIn(f"main has 1 tools/ci commit(s) {self.lane[:8]} lacks (newest {tools[:7]}", lines)
        self.repo.git("checkout", "-q", "main")
        self.repo.commit("Set the floor", {"tools/ci/floor.txt": f"# gates need it\n{tools}\n"})
        self.repo.git("checkout", "-q", "lane")
        refused, lines = self.check()
        self.assertTrue(refused)
        self.assertIn(f"lacks main's tools/ci floor {tools[:7]}", lines)


class Wide(Base):
    """The mass-red guard (`wide`): over the threshold, one whole quiet retry instead of a run alone per red."""

    def setUp(self):
        super().setUp()
        self.logs = self.main / "logs"
        self.logs.mkdir()
        (self.logs / "unit.log").write_text("first pass", encoding="utf-8")
        self.keep = gate_part.run_part

    def tearDown(self):
        gate_part.run_part = self.keep
        super().tearDown()

    def part(self, reds: int, **more) -> dict:
        return {"name": "unit", "machine": "here", "passed": 100, "failed": reds, "log": ".work/ci/x/unit.log",
                "reds": [{"id": f"t{i}", "name": f"t{i}", "classname": "c", "file": "f.py", "error": "boom"}
                         for i in range(reds)], **more}

    def judged(self, first: dict, retry: dict | None) -> dict:
        def run_part(*a):
            if retry is None:
                self.fail("retried under the threshold")
            return retry
        gate_part.run_part = run_part
        gate_reds.rerun([first], [{"name": "unit"}], self.config, self.main, self.logs, "a" * 40, [])
        return first

    def test_the_threshold(self):
        for passed, failed, want in ((10, 5, 20), (1000, 10, 51), (0, 0, 20)):
            with self.subTest(tests=passed + failed):
                self.assertEqual(gate_reds.threshold({"passed": passed, "failed": failed}, self.config), want)

    def test_each_outcome(self):
        cases = (("under the threshold", 20, None, "NEW-RED", 20, False, None),
                 ("still over after a quiet retry", 30, self.part(25), "NEW-RED", 25, True, None),
                 ("under after the retry", 30, self.part(3), "NEW-RED", 3, False, None),
                 ("the retry errored", 30, {"name": "unit", "machine": "here", "error": "exit 2"}, "ERROR", 0, False,
                  "quiet retry: exit 2"))
        for name, reds, retry, verdict, new, wide, error in cases:
            with self.subTest(name):
                part = self.judged(self.part(reds), retry)
                self.assertEqual((gate_reds.verdict([part]), len(part["new"]), bool(part.get("wide"))),
                                 (verdict, new, wide))
                self.assertEqual(part.get("error"), error)
                self.assertEqual(len(part.get("attempts", [])), 0 if retry is None else 2)
                if retry is not None:
                    self.assertEqual(part["attempts"][0]["log"], ".work/ci/x/unit-first.log")
                    self.assertEqual((self.logs / "unit-first.log").read_text(encoding="utf-8"), "first pass")
                if wide:
                    self.assertTrue(part["wide"].startswith("wide break: 25 new reds after a quiet retry (30 in the first pass; over 20"))
                    self.assertIn("WIDE unit: wide break: 25", "\n".join(gate_reds.details({"parts": [part]})))
                if error:
                    self.assertEqual(part["unjudged"], 30)

    def test_the_quiet_wait(self):
        self.assertEqual(gate_reds.quiet(self.config, "a" * 40), "quiet after 0 min (CPU 10%)")
        core.CPU = lambda: 97.0
        self.assertEqual(gate_reds.quiet(self.config, "a" * 40),
                         "not quiet after 0.001 min (CPU 97%, 0 other runs): retried anyway")


class Fold(Base):
    """One id failing twice in a run is one red, judged once; the classes count failed tests."""

    CASE = '<testcase classname="{c}" name="{n}"><failure message="boom {k}"/></testcase>'

    def test_a_second_failure_of_one_id_folds_and_still_counts(self):
        junit = self.main / "unit.xml"
        cases = [("t.a", "opens", 1), ("t.a", "opens", 2), ("t.b", "closes", 3)]
        junit.write_text("<testsuite>" + "".join(self.CASE.format(c=c, n=n, k=k) for c, n, k in cases)
                         + '<testcase classname="t.c" name="ok"/></testsuite>', encoding="utf-8")
        got = gate_part.parse_junit([junit])
        self.assertEqual((got["failed"], got["passed"], [r["id"] for r in got["reds"]]), (3, 1, ["t.a::opens", "t.b::closes"]))
        self.assertEqual([gate_part.tests(r) for r in got["reds"]], [2, 1])
        self.assertEqual(got["reds"][0]["error"], "boom 1")
        for name, known, want in (("listed", [{"test": "t.a::opens"}], "unit 1/3 (known 2, new 1)"),
                                  ("not listed", [], "unit 1/3 (known 0, new 3)")):
            with self.subTest(name):
                part = {"name": "unit", "machine": "here", **json.loads(json.dumps(got))}
                gate_reds.rerun([part], [{"name": "unit"}], self.config, self.main, self.main, "a" * 40, known)
                self.assertEqual(gate_reds.part_text(part), want)


class RedHistory(Base):
    """The red history read from the per-sha results: a NEW line says how often it was red and NEW before."""

    def result(self, sha: str, at, reds=(), new=(), name: str | None = None) -> None:
        folder = self.main / ".work" / "ci"
        folder.mkdir(parents=True, exist_ok=True)
        part = {"name": "unit", "reds": [{"id": r} for r in [*reds, *new]], "new": [{"id": r} for r in new]}
        body = {"sha": sha, "parts": [part], **({"at": at} if at is not None else {})}
        (folder / (name or f"{sha[:8]}.json")).write_text(json.dumps(body), encoding="utf-8")

    def test_gates_order_and_what_counts(self):
        self.result("b" * 40, 200, new=["t::a"])
        self.result("a" * 40, 100, new=["t::a", "t::b"])
        self.result("c" * 40, 300, reds=["t::a", "t::c"])
        self.result("d" * 40, 50, new=["t::x"], name="dddddddd.only.json")  # a lane's run: never a gate
        (self.main / ".work" / "ci" / "eeeeeeee.json").write_text("{not json", encoding="utf-8")
        (self.main / ".work" / "ci" / "ffffffff.json").write_text('{"sha": "f"}', encoding="utf-8")
        results = gate_history.gates(self.main / ".work" / "ci")
        self.assertEqual([g["sha"][:8] for g in results], ["aaaaaaaa", "bbbbbbbb", "cccccccc"])
        hist = gate_history.red_history(results)
        for test, want in (("t::a", "NEW in 2 gates since aaaaaaaa"), ("t::b", "NEW in 1 gate since aaaaaaaa"),
                           ("t::c", "red in 1 gate, never NEW"), ("t::z", "")):
            with self.subTest(test):
                self.assertEqual(gate_history.seen(hist, "unit", test), want)
        self.assertEqual(hist[("unit", "t::a")]["shas"], ["aaaaaaaa", "bbbbbbbb", "cccccccc"])
        self.assertEqual(gate_history.hot(hist, "unit"), ["t::a", "t::b", "t::c"])
        self.assertEqual(gate_history.hot(hist, "unit", within=gate_history.recent(results, 1)), ["t::a", "t::c"])
        self.assertEqual(gate_history.red_history(results, skip="c" * 8)[("unit", "t::a")]["red"], 2)
        with self.assertRaises(ValueError):
            gate_history.red_history(results, skip="cccc")

    def test_a_red_judged_old_says_so(self):
        """Review r2 nit 8: a red the base check made old in every gate reads `old in N gates`, not `never NEW`."""
        folder = self.main / ".work" / "ci"
        folder.mkdir(parents=True, exist_ok=True)
        for sha, at, old in (("1" * 40, 400, ["t::o", "t::m"]), ("2" * 40, 500, ["t::o"])):
            (folder / f"{sha[:8]}.json").write_text(json.dumps({"sha": sha, "at": at, "parts": [
                {"name": "unit", "reds": [{"id": i} for i in old], "new": [], "old": [{"id": i} for i in old]}]}),
                encoding="utf-8")
        self.result("3" * 40, 600, reds=["t::m"])
        hist = gate_history.red_history(gate_history.gates(folder))
        for test, want in (("t::o", "old in 2 gates"), ("t::m", "red in 2 gates, never NEW, old in 1")):
            with self.subTest(test):
                self.assertEqual(gate_history.seen(hist, "unit", test), want)

    def test_a_result_with_no_at_sorts_by_its_file_time(self):
        """And a tie in `at` by the file written later, never by sha (round 7: two gates ending in one second; the
        carry took the older red gate as the newest and ran the part whole, `KeyError: 'reused'` 7 of 30 alone)."""
        folder = self.main / ".work" / "ci"
        self.result("a" * 40, None, new=["t::a"])
        os.utime(folder / "aaaaaaaa.json", (10, 10))
        self.result("b" * 40, 5, new=["t::a"])
        for sha, written in (("c" * 40, 20), ("1" * 40, 30)):  # one `at`, the newer with the lower sha
            self.result(sha, 7, new=["t::a"])
            os.utime(folder / f"{sha[:8]}.json", (written, written))
        self.assertEqual([g["sha"][:8] for g in gate_history.gates(folder)],
                         ["bbbbbbbb", "cccccccc", "11111111", "aaaaaaaa"])

    def test_the_new_line_says_it_and_the_gate_itself_is_left_out(self):
        self.result("a" * 40, 100, new=["t::a"])
        self.result("c" * 40, 200, new=["t::a", "t::b"])  # the sha judged now: its old result does not count
        parts = [{"name": "unit", "log": "u.log", "new": [{"id": "t::a", "error": "boom"}, {"id": "t::b", "error": "x"}]}]
        gate_history.mark_seen(self.config, "c" * 40, parts)
        lines = gate_reds.details({"parts": parts})
        self.assertIn("  NEW unit t::a: boom [NEW in 1 gate since aaaaaaaa] (log u.log)", lines)
        self.assertIn("  NEW unit t::b: x (log u.log)", lines)


EMIT = """import sys
from pathlib import Path
out = Path(".work/junit/r.xml")
out.parent.mkdir(parents=True, exist_ok=True)
log = Path("order.txt")
log.write_text((log.read_text() if log.exists() else "") + " ".join(sys.argv[1:]) + "\\n")
files = [a for a in sys.argv[1:] if not a.startswith("--")]
cap = next((int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--cap=")), 0)
bad = [f for f in files if "bad" in f]
if cap and len(bad) >= cap:  # a runner's own stop: the tests after the cap-th red never run
    files = files[:files.index(bad[cap - 1]) + 1]
cases = "".join(f'<testcase classname="{f}" name="t" file="{f}">' + ('<failure message="boom"/>' if "bad" in f else "")
                + "</testcase>" for f in files)
out.write_text(f"<testsuite>{cases}</testsuite>")
sys.exit(1 if any("bad" in f for f in files) else 0)
"""


class Order(Base):
    """`"order": true`: the files of the last gates' reds and of the diff run first, as their own run; the rest after."""

    def test_fail_first(self):
        files = ["t/a.py", "t/b.py", "t/c.py", "t/d.py"]
        for name, red, changed, want in (
                ("red then changed then rest", ["t/c.py"], ["t/b.py"], [["t/c.py", "t/b.py"], ["t/a.py", "t/d.py"]]),
                ("each once", ["t/b.py"], ["t/b.py", "x.md"], [["t/b.py"], ["t/a.py", "t/c.py", "t/d.py"]]),
                ("all first: one run", files, [], [files]),
                ("nothing first: the plain cmd", [], ["x.md"], [])):
            with self.subTest(name):
                self.assertEqual(gate_history.fail_first(files, red, changed), want)

    def test_file_of_a_red(self):
        files = ["tests/test_x.py", "e2e/login.spec.ts"]
        for name, red, want in (("its file", {"file": "e2e/login.spec.ts"}, "e2e/login.spec.ts"),
                                ("a relative file", {"file": "login.spec.ts"}, "e2e/login.spec.ts"),
                                ("a dotted classname", {"classname": "tests.test_x.TestY"}, "tests/test_x.py"),
                                ("none fits", {"classname": "other.Thing"}, "")):
            with self.subTest(name):
                self.assertEqual(gate_history.file_of(red, files), want)

    def test_the_plan_puts_last_reds_and_the_diff_first(self):
        repo = Repo(self.main)
        tests = {f"t/{n}.py": "x" for n in "abcd"}
        base = repo.commit("base", {**tests, "emit.py": EMIT})
        sha = repo.commit("lane", {"t/b.py": "y", "README": "z"})
        folder = self.main / ".work" / "ci"
        folder.mkdir(parents=True)
        (folder / "11111111.json").write_text(json.dumps({"sha": "1" * 40, "at": 5, "parts": [
            {"name": "unit", "reds": [{"id": "t/d.py::t", "file": "t/d.py"}], "new": []}]}), encoding="utf-8")
        part = {"name": "unit", "order": True, "match": ["t/*.py"], "junit": ".work/junit/*.xml", "light": True,
                "cmd": f'"{sys.executable}" -I emit.py t/a.py t/b.py t/c.py t/d.py',
                "files_cmd": f'"{sys.executable}" -I emit.py {{files}}'}
        config = {**self.config, "parts": [part], "name": "dev"}
        here = os.getcwd()
        os.chdir(self.main)  # the plan's git runs where `gate.py` runs: the main tree
        try:
            plan = gate.build_plan(config, sha, base, None, None)
            whole = gate.build_plan({**config, "parts": [{**part, "order": False}]}, sha, base, None, None)
            unset = gate.build_plan({**config, "parts": [{**part, "junit": ""}]}, sha, base, None, None)
        finally:
            os.chdir(here)
        got = plan["parts"][0]
        self.assertEqual(got["runs"], [["t/d.py", "t/b.py"], ["t/a.py", "t/c.py"]])
        self.assertIn("order=(1 red before, 1 changed first of 4 files; 2 then 2 files)", gate.describe(plan))
        self.assertNotIn("runs", whole["parts"][0])
        self.assertNotIn("runs", unset["parts"][0])
        self.assertIn("order=(not ordered: `order` needs `files_cmd`, `match` and `junit`", gate.describe(unset))

    def run_ordered(self, runs: list[list[str]], **more) -> dict:
        (self.main / "emit.py").write_text(EMIT, encoding="utf-8")
        logs = self.main / ".work" / "ci" / "x"
        logs.mkdir(parents=True, exist_ok=True)
        part = {"name": "unit", "junit": ".work/junit/*.xml", "light": True, "cmd": "never",
                "files_cmd": f'"{sys.executable}" -I emit.py {{files}}', "runs": runs, "ordered": "words", **more}
        return gate_part.run_part(part, {**self.config, "name": "dev"}, self.main, logs, "a" * 40)

    def test_the_runs_add_up_to_one_part(self):
        got = self.run_ordered([["t/bad1.py", "t/b.py"], ["t/a.py", "t/bad2.py"]])
        self.assertEqual((self.main / "order.txt").read_text().split("\n")[:2], ["t/bad1.py t/b.py", "t/a.py t/bad2.py"])
        self.assertEqual((got["passed"], got["failed"], [r["id"] for r in got["reds"]], got.get("error")),
                         (2, 2, ["t/bad1.py::t", "t/bad2.py::t"], None))
        self.assertEqual((got["rc"], got["ordered"]), (1, "words"))
        self.assertTrue((self.main / ".work" / "ci" / "x" / "unit.run2.log").exists())


class DocsOnly(Base):
    """a part with `"docs": false` is skipped when every changed file is `docs_only`; any other file runs it,
    and a part without the key runs on docs as before."""

    def test_a_docs_only_diff_skips_a_part_that_says_so(self):
        repo = Repo(self.main)
        base = repo.commit("base", {"src/a.py": "a", "docs/x.md": "x"})
        docs = repo.commit("docs", {"docs/x.md": "y", "README.md": "r"})
        code = repo.commit("code", {"src/a.py": "b"})
        parts = [{"name": "unit", "cmd": "u", "paths": ["*"], "docs": False}, {"name": "doc-check", "cmd": "d", "paths": ["*"]}]
        config = {**self.config, "parts": parts, "docs_only": ["docs/*", "*.md"], "name": "dev"}
        here = os.getcwd()
        os.chdir(self.main)
        try:
            for sha, ran, off in ((docs, ["doc-check"], ["unit"]), (code, ["unit", "doc-check"], [])):
                plan = gate.build_plan(config, sha, base, None, None)
                with self.subTest(sha=sha[:8]):
                    self.assertEqual([p["name"] for p in plan["parts"]], ran)
                    self.assertEqual([s["name"] for s in plan["skipped"]], off)
                    for s in plan["skipped"]:
                        self.assertTrue(s["off"] and s["reason"].startswith("docs only"), s)
            picked = gate.build_plan(config, docs, base, ["unit"], None)  # `--parts` names it: it runs
            self.assertEqual([p["name"] for p in picked["parts"]], ["unit"])
        finally:
            os.chdir(here)


class ListsAtBase(Base):
    """The gate reads `known-reds.json` and `blind-ok.json` at the branch's merge base: a branch that lists its own
    red, or an uncommitted edit, never judges its own gate; main's own commit reads its own lists."""

    def test_a_branchs_own_list_edit_never_judges_its_gate(self):
        repo = Repo(self.main)
        red = lambda i: json.dumps({"reds": [{"part": "unit", "id": i}]})
        blind = lambda i: json.dumps({"blind": [{"id": i, "reason": "r", "date": "d"}]})
        base = repo.commit("base", {"tools/ci/known-reds.json": red("t::old"), "tools/ci/blind-ok.json": blind("b::old")})
        repo.git("checkout", "-q", "-b", "lane")
        lane = repo.commit("list my red", {"tools/ci/known-reds.json": red("t::mine"),
                                           "tools/ci/blind-ok.json": blind("b::mine")})
        repo.git("checkout", "-q", "main")
        own = repo.commit("main lists a red", {"tools/ci/known-reds.json": red("t::main")})
        (self.main / "tools/ci/known-reds.json").write_text(red("t::dirty"), encoding="utf-8")  # never committed
        config = {**self.config, "parts": [{"name": "unit", "cmd": "u", "paths": ["*"]}], "name": "dev"}
        here = os.getcwd()
        os.chdir(self.main)
        try:
            for sha, lists, red_id, blind_id in ((lane, base, "t::old", "b::old"), (own, own, "t::main", "b::old")):
                for only in (None, ["unit"]):
                    with self.subTest(sha=sha[:8], only=only):
                        plan = gate.build_plan(config, sha, "main", None, only)
                        self.assertEqual(plan["lists"], lists)
                        self.assertEqual([r["id"] for r in gate_reds.load_known(plan["lists"])], [red_id])
                        self.assertEqual(sys.modules["skips"].listed(ref=plan["lists"]), {blind_id})
            self.assertEqual(gate_reds.load_known(core.EMPTY_TREE), [])  # a commit without the file lists none
        finally:
            os.chdir(here)


class StopCap(Base):
    """A lane's first pass stops at `stop_reds` plus the part's listed reds; stopped with none new, it runs whole."""

    run_ordered = Order.run_ordered

    def test_which_parts_a_gate_caps(self):
        part = {"name": "unit", "junit": "j.xml", "stop_flag": "--maxfail={n}"}
        known = [{"part": "unit", "test": "a"}, {"part": "any", "test": "b"}, {"part": "e2e", "test": "c"}]
        for name, branch, more, cfg, want in (
                ("a lane: 5 plus its 2 listed", "lane-x", {}, {}, 7),
                ("main", "main", {}, {}, None),
                ("a detached tree", "", {}, {}, None),
                ("no stop_flag", "lane-x", {"stop_flag": ""}, {}, None),
                ("a remote part", "lane-x", {"remote": True}, {}, None),
                ("no report", "lane-x", {"junit": ""}, {}, None),
                ("stop_reds 0: off", "lane-x", {}, {"stop_reds": 0}, None)):
            with self.subTest(name):
                plan = {"sha": "a" * 40, "since": "b" * 40, "parts": [{**part, **more}]}
                gate_reds.mark_stop(plan, {**core.DEFAULTS, **cfg}, branch, known)
                self.assertEqual(plan["parts"][0].get("stop"), want)
        merged = {"sha": "a" * 40, "since": "a" * 40, "parts": [dict(part)]}
        gate_reds.mark_stop(merged, core.DEFAULTS, "lane-x", known)
        self.assertNotIn("stop", merged["parts"][0])

    def test_the_cap_carries_over_the_ordered_runs(self):
        got = self.run_ordered([["t/bad1.py", "t/b.py", "t/bad2.py", "t/c.py"], ["t/bad3.py"]],
                               stop=2, stop_flag="--cap={n}")
        self.assertEqual((self.main / "order.txt").read_text().splitlines(), ["t/bad1.py t/b.py t/bad2.py t/c.py --cap=2"])
        self.assertEqual((got["failed"], got["passed"], got["stopped"], got.get("error")), (2, 1, 2, None))
        (self.main / "order.txt").unlink()
        got = self.run_ordered([["t/bad1.py", "t/b.py"], ["t/bad2.py", "t/bad3.py"]], stop=2, stop_flag="--cap={n}")
        self.assertEqual((self.main / "order.txt").read_text().splitlines(), ["t/bad1.py t/b.py --cap=2", "t/bad2.py t/bad3.py --cap=1"])
        self.assertEqual((got["failed"], got["stopped"]), (2, 2))

    def test_stopped_with_none_new_runs_whole_once_more(self):
        logs = self.main / ".work" / "ci" / "x"
        logs.mkdir(parents=True)
        (logs / "unit.log").write_text("capped pass", encoding="utf-8")
        whole = {"name": "unit", "machine": "dev", "passed": 9, "failed": 0, "reds": [], "log": ".work/ci/x/unit.log"}
        specs = []
        keep = gate_part.run_part
        gate_part.run_part = lambda spec, *a: specs.append(spec) or dict(whole)
        try:
            for name, new, want in (("none new: whole, no cap", [], "unit 9/0"),
                                    ("a new red: stands, said", [{"id": "t::x"}], None)):
                with self.subTest(name):
                    specs.clear()
                    parts = [{"name": "unit", "machine": "dev", "passed": 1, "failed": 2, "stopped": 2, "new": new,
                              "reds": [], "log": ".work/ci/x/unit.log"}]
                    gate_reds.uncapped(parts, [{"name": "unit", "stop": 2, "stop_flag": "--cap={n}"}], self.config,
                                       self.main, logs, "a" * 40, [])
                    if want:
                        self.assertEqual([("stop" in s) for s in specs], [False])
                        self.assertEqual(gate_reds.part_text(parts[0]), want)
                        self.assertEqual(parts[0]["capped"], {"stopped": 2, "failed": 2, "log": ".work/ci/x/unit-capped.log"})
                        self.assertEqual((logs / "unit-capped.log").read_text(encoding="utf-8"), "capped pass")
                    else:
                        self.assertEqual(specs, [])
                        self.assertIn("  CAP unit: stopped at 2 reds (a lane's first pass); the tests after them never ran",
                                      gate_reds.details({"parts": [{**parts[0],
                                                                    "new": [{"id": "t::x", "error": "e"}]}]}))
        finally:
            gate_part.run_part = keep

    def test_a_capped_part_whose_reds_turn_old_runs_whole(self):
        """Review r2's `5fb89980`: `stop_reds` 1, a red old at the base stopped the run before `t::unrun`. Once the base
        check makes it old the part runs whole: `t::unrun` is judged (NEW-RED, never KNOWN-RED), the old red is carried,
        not run at the base again, and the capped pass's flake is kept."""
        old, unrun = {"id": "t::old", "at": "t.py:3", "error": "boom"}, {"id": "t::unrun", "at": "u.py:5", "error": "bang"}
        capped = {"name": "unit", "machine": "dev", "passed": 0, "failed": 2, "stopped": 2,
                  "reds": [dict(old), {"id": "t::flaky"}], "log": "u.log"}
        whole = {"name": "unit", "machine": "dev", "passed": 7, "failed": 2, "reds": [dict(old), dict(unrun)], "log": "u.log"}
        specs, at_base = [], []

        def rerun(parts, *a):
            for p in parts:
                p.update(known=0, green_alone=0, new=[dict(r) for r in p["reds"] if r["id"] != "t::flaky"],
                         new_flaky=[r["id"] for r in p["reds"] if r["id"] == "t::flaky"])

        def old_reds(parts, plan_parts, config, logs, sha, minutes, setup_s, names=None):
            news = [(p, i) for p in parts if names is None or p["name"] in names for i in p.get("new", [])]
            at_base.append([i["id"] for _, i in news])
            for p, i in news:
                if i["id"] == "t::old":
                    p["new"].remove(i)
                    p.setdefault("old", []).append({**i, "why": "red at the base", "listing": {}})
            return {"base": "b" * 40, "reds": len(news), "old": sum(i["id"] == "t::old" for _, i in news), "faults": []} if news else {}

        keep = gate_part.run_part, gate_reds.rerun, gate_base.old_reds
        gate_part.run_part, gate_reds.rerun, gate_base.old_reds = (
            lambda spec, *a: specs.append(spec) or dict(whole), rerun, old_reds)
        try:
            parts = [dict(capped)]
            gate_reds.rerun(parts, [], self.config, self.main, self.main, "a" * 40, [])  # in its line (`gate_line`)
            got = gate_reds.judged(parts, [{"name": "unit", "stop": 1, "stop_flag": "--maxfail={n}"}], self.config,
                                   self.main, self.main, "a" * 40, [], lambda: 60, 0)
        finally:
            gate_part.run_part, gate_reds.rerun, gate_base.old_reds = keep
        self.assertEqual([("stop" in s) for s in specs], [False])
        self.assertEqual(at_base, [["t::old"], ["t::unrun"]])
        self.assertEqual(([i["id"] for i in parts[0]["new"]], [i["id"] for i in parts[0]["old"]]), (["t::unrun"], ["t::old"]))
        self.assertEqual((gate_reds.verdict(parts), parts[0]["new_flaky"]), ("NEW-RED", ["t::flaky"]))
        self.assertEqual(got, {"base": "b" * 40, "reds": 2, "old": 1, "faults": []})

    def test_two_base_checks_read_as_one(self):
        b, wait = "b" * 40, {"part": "unit", "waited": "9 min"}
        ran = {"base": b, "reds": 1, "old": 1, "faults": []}
        for name, first, second, want, line in (
                ("both ran: summed", ran, {**ran, "old": 0, "faults": [wait]}, {**ran, "reds": 2, "faults": [wait]},
                 "  BASE bbbbbbbb: 2 NEW red(s) run there alone, 1 old; unit waited: 9 min"),
                ("no second", ran, {}, ran, "  BASE bbbbbbbb: 1 NEW red(s) run there alone, 1 old"),
                ("the second not run", ran, {"why": "4 NEW reds"}, {**ran, "also": "4 NEW reds"},
                 "  BASE bbbbbbbb: 1 NEW red(s) run there alone, 1 old; a second check not run: 4 NEW reds"),
                ("neither ran", {"why": "x"}, {"why": "y"}, {"why": "x; then y"}, "  BASE not run: x; then y")):
            with self.subTest(name):
                got = gate_reds.joined(first, second)
                self.assertEqual(got, want)
                self.assertIn(line, gate_reds.details({"parts": [], "base_run": got}))


# the base check's runner: `case.txt` in its tree says `red <line> <error>` or `green`; its one test is `x::a` in x.py
BASE_RUN = """import sys
from pathlib import Path
case = Path("case.txt").read_text().split()
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
bad = f'<failure message="{case[2]}">x.py:{case[1]}: AssertionError</failure>' if case[0] == "red" else ""
out.write_text(f'<testsuite><testcase classname="x" name="a" file="x.py">{bad}</testcase></testsuite>')
sys.exit(1 if bad else 0)
"""


class OldReds(Base):
    """A NEW red red at the base 2 of 2 alone, at its `at` with its error, is old: listed ready, never a re-gate."""

    def test_the_at_of_a_red(self):
        for name, attrs, text, want in (
                ("pytest: its module's last line", 'classname="tests.test_x.C"',
                 "assert 1 == 2\nsrc/app.py:10: in f\ntests/test_x.py:42: AssertionError", "test_x.py:42"),
                ("Playwright: the spec's line", 'classname="login.spec.ts"',
                 "Error: expect\n  at r\\e2e\\login.spec.ts:12:5\n  at helper.ts:3:1", "login.spec.ts:12"),
                ("its file's, not a helper's", 'classname="t" file="tests/test_y.py"',
                 "tests/helper.py:5: in h\ntests/test_y.py:7: in t\ntests/helper.py:9: AssertionError", "test_y.py:7"),
                ("no line: none", 'classname="t" file="t.py"', "boom", None)):
            with self.subTest(name):
                path = self.main / "j.xml"
                path.write_text(f'<testsuite><testcase {attrs} name="a"><failure>{text}</failure></testcase></testsuite>',
                                encoding="utf-8")
                self.assertEqual(gate_part.parse_junit([path])["reds"][0].get("at"), want)

    def test_classify(self):
        item = {"id": "x::a", "at": "x.py:3", "error": "boom"}
        red = {"red": {"id": "x::a", "at": "x.py:3", "error": "boom"}}
        for name, it, runs, want in (
                ("red 2 of 2, same line and error: old", item, [red, red], "red at the base bbbbbbbb 2 of 2 alone"),
                ("green once: new", item, [red, {"green": True}], "run 2: green: new"),
                ("another line: new", item, [{"red": {**red["red"], "at": "x.py:9"}}, red], "red at x.py:9, not x.py:3"),
                ("another error: new", item, [red, {"red": {**red["red"], "error": "bang"}}], "another error: bang"),
                ("not run: new", item, [{"error": "exit 2, its red not in the report"}, red], "did not run: exit 2"),
                ("one run: new", item, [red], "1 of 2 runs"),
                ("a bare timeout: new", {**item, "error": "Test timeout of 30000ms exceeded."}, [red, red], "bare test timeout"),
                ("no at: new", {"id": "x::a", "error": "boom"}, [red, red], "no `at` line")):
            with self.subTest(name):
                got = gate_base.classify(it, runs, "b" * 40)
                self.assertEqual(got["old"], name.endswith("old"))
                self.assertIn(want, got["why"])

    def test_when_the_base_cannot_spare_a_regate(self):
        spec = {"unit": {"rerun": "r", "junit": "j.xml"}}
        red = {"id": "x::a", "at": "x.py:3", "alone_s": 60}
        part = {"name": "unit", "new": [red]}
        for name, news, parts, specs, minutes, want in (
                ("fit", [(part, red)], [part], spec, 60, ""),
                ("4 NEW reds", [(part, red)] * 4, [part], spec, 60, "4 NEW reds, more than 3"),
                ("a part's ERROR", [(part, red)], [part, {"name": "e2e", "error": "x"}], spec, 60, "ERROR or wide break (e2e)"),
                ("no at", [(part, {"id": "x::b"})], [part], spec, 60, "no `at` line to compare (x::b)"),
                ("no rerun", [(part, red)], [part], {"unit": {"junit": "j.xml"}}, 60, "part unit has no `rerun`"),
                ("a remote part", [(part, red)], [part], {"unit": {**spec["unit"], "remote": True}}, 60, "part unit"),
                ("dearer than a third", [(part, red)], [part], spec, 5, "base runs of 2 min dearer than 1/3"),
                ("a gate under a minute: seconds", [(part, {**red, "alone_s": 2})], [part], spec, 0.05,
                 "base runs of 4 s dearer than 1/3 of the gate's 3 s")):
            with self.subTest(name):
                got = gate_base.unfit(news, parts, specs, minutes, gate_base.base_cost(news, 0))
                self.assertIn(want, got) if want else self.assertEqual(got, "")

    def test_a_known_red_with_at_holds_at_that_line_only(self):
        part = {"name": "unit", "machine": "dev"}
        known = [{"test": "x::a", "at": "x.py:3"}]
        for name, at, want in (("that line", "x.py:3", True), ("another", "x.py:9", False), ("none", None, False)):
            with self.subTest(name):
                item = {"id": "x::a", "file": "x.py", "classname": "x", **({"at": at} if at else {})}
                self.assertEqual(core.listed(item, part, known) is not None, want)

    def test_reds_judged_at_the_base(self):
        for name, at_base, moved in (("red there too: old", "red 3 boom", True),
                                     ("green there: stays new", "green", False)):
            with self.subTest(name):
                root = self.main / name.split(":")[0].replace(" ", "-")
                repo = Repo(root)
                base = repo.commit("base", {"run.py": BASE_RUN, "case.txt": at_base, "x.py": "x"})
                repo.git("checkout", "-q", "-b", "lane")
                sha = repo.commit("lane", {"case.txt": "red 3 boom"})
                logs = root / ".work" / "ci" / sha[:8]
                logs.mkdir(parents=True)
                item = {"id": "x::a", "name": "a", "classname": "x", "file": "x.py", "at": "x.py:3", "error": "boom",
                        "alone_s": 1}
                parts = [{"name": "unit", "machine": "dev", "passed": 0, "failed": 1, "known": 0, "green_alone": 0,
                          "reds": [item], "new": [item], "log": "u.log"}]
                plan = [{"name": "unit", "junit": ".work/junit/*.xml", "light": True,
                         "rerun": f'"{sys.executable}" -I run.py {{id}}'}]
                got = gate_base.old_reds(parts, plan, {**self.config, "main": str(root), "name": "dev"}, logs, sha, 60, 0)
                self.assertEqual(got, {"base": base, "reds": 1, "old": int(moved), "faults": []})
                self.assertFalse((root / ".work" / "ci" / "src" / f"{base[:8]}-base-{sha[:8]}").exists())
                lines = gate_reds.details({"parts": parts, "base_run": got})
                self.assertIn(f"  BASE {base[:8]}: 1 NEW red(s) run there alone, {int(moved)} old", lines)
                if moved:
                    self.assertEqual((parts[0]["new"], gate_reds.part_text(parts[0])),
                                     ([], "unit 0/1 (known 0, old 1, new 0)"))
                    listing = parts[0]["old"][0]["listing"]
                    self.assertEqual({k: listing["entry"][k] for k in ("part", "test", "at", "kind", "machines")},
                                     {"part": "unit", "test": "x::a", "at": "x.py:3", "kind": "red", "machines": ["dev"]})
                    self.assertIn(f"- old red `x::a` at {base[:8]}", listing["row"])
                    self.assertTrue(any(l.startswith("  OLD unit x::a: red at the base") for l in lines))
                else:
                    self.assertEqual(parts[0]["new"][0]["base"], f"at the base {base[:8]} run 1: green: new")
                    self.assertIn(f"; at the base {base[:8]} run 1: green: new (log u.log)", lines[0])

    def test_no_base_under_main_s_own_tip(self):
        repo = Repo(self.main)
        sha = repo.commit("only", {"x.py": "x"})
        item = {"id": "x::a", "at": "x.py:3", "alone_s": 1}
        got = gate_base.old_reds([{"name": "unit", "new": [item]}], [{"name": "unit", "rerun": "r", "junit": "j"}],
                                 self.config, self.main, sha, 60, 0)
        self.assertEqual(got, {"why": f"no base under {sha[:8]}"})


class TryOf(Base):
    def test_the_ships_try_is_the_specs_then_the_reports(self):
        tools, tree = Path(SPEC.origin).resolve().parents[1], self.main / "tree"
        for sub, name in (("kmap", "kmap_parse.py"), ("work", "cause.py")):
            (tree / "tools" / sub).mkdir(parents=True)
            shutil.copy(tools / sub / name, tree / "tools" / sub / name)
        report = self.main / ".work" / "b1" / "report.md"
        report.parent.mkdir(parents=True)
        report.write_text("# b1\n\n## Try it\n\nthe report's try\n", encoding="utf-8")
        specs = tree / "docs" / "specs"
        for name, where, text, want in (("the spec", "b1.md", "**Try:** the spec's try", "the spec's try"),
                                        ("a done spec", "done/b1.md", "**Try:** the done try", "the done try"),
                                        ("a spec's dash", "b1.md", "**Try:** -", "the report's try"),
                                        ("no spec", None, "", "the report's try")):
            with self.subTest(name):
                shutil.rmtree(specs, ignore_errors=True)
                if where:
                    (specs / where).parent.mkdir(parents=True, exist_ok=True)
                    (specs / where).write_text(f"# b1\n\n{text}\n", encoding="utf-8")
                self.assertEqual(gate_ship.try_of("b1", tree, self.main), want)


class MissingSetting(Base):
    """`docs/workflow/tools.md`'s adapt settings: one missing says the fix, never a silent pass."""

    def test_each_missing_setting_names_its_fix(self):
        import autodeploy
        logs = self.main / ".work" / "ci" / "x"
        part = lambda: gate_part.run_part({"name": "unit", "cmd": " "}, {**self.config, "name": "dev"}, self.main, logs,
                                          "a" * 40)
        for name, got, want in (("a part's cmd", lambda: part()["error"],
                                 "no cmd in tools/ci/ci.json: set this part's `cmd` to the project's test command"),
                                ("ship.deploy", lambda: autodeploy.off({"autodeploy": True, "ship": {"deploy": ""}}),
                                 "no ship.deploy in tools/ci/ci.json")):
            with self.subTest(name):
                self.assertIn(want, got())


class Commands(unittest.TestCase):
    def test_printable_on_a_cp1252_console(self):
        class Cp1252:
            encoding = "cp1252"
        self.assertEqual(lock.printable("GREEN → ✓ café", Cp1252()), "GREEN ? ? café")

    def test_docker_tmpdir_and_bounded_ssh(self):
        args, _, _ = core.command({"docker": True}, {"docker": {}}, Path("tree"), "make test")
        self.assertEqual(args[args.index("TMPDIR=/tmp") - 1], "-e")
        self.assertLess(args.index("TMPDIR=/tmp"), args.index("ci"))  # a `run` option: before the service
        args, _, _ = core.command({"remote": True}, {"remote": {"ssh": "box"}, "_sha": "a" * 40}, Path("tree"), "make")
        self.assertIn("BatchMode=yes", args)
        self.assertIn("ConnectTimeout=20", args)
        self.assertLess(args.index("ConnectTimeout=20"), args.index("box"))

    def test_git_over_ssh_is_bounded(self):
        cmd = core.git_env({"PATH": "x"})["GIT_SSH_COMMAND"]
        self.assertTrue(cmd.startswith("ssh ") and "BatchMode=yes" in cmd and "ConnectTimeout=20" in cmd)
        self.assertEqual(core.git_env({"GIT_SSH_COMMAND": "mine"})["GIT_SSH_COMMAND"], "mine")
        calls = {}
        step = lambda name, args, **kw: calls.setdefault(name, kw) and ""
        self.assertEqual(gate_ship.remote_ff({"remote": {"git": "box:repo", "ssh": "box"}}, step, "abcd1234"), "ok")
        self.assertIn("GIT_SSH_COMMAND", calls["remote-push"]["env"])


class Locks(Base):
    def test_drop_if_keeps_a_hold_taken_since(self):
        path = self.main / "x.lock"
        path.write_text("new 2", encoding="utf-8")
        self.assertFalse(lock.drop_if(path, "old 1"))
        self.assertEqual(lock.hold_text(path), "new 2")
        self.assertTrue(lock.drop_if(path, "new 2"))
        self.assertFalse(path.exists())
        self.assertEqual([p.name for p in self.main.iterdir()], [])

    def test_stale_lock_taken_over_and_release_frees_only_its_own(self):
        held = lock.Lock(self.config, ["e2e"], "gate-aaaa", tag="e2e")
        path = held.paths[0]
        path.write_text("old 1", encoding="utf-8")  # one format on every OS (lock.py)
        os.utime(path, (time.time() - 3600 * 2,) * 2)
        self.assertIsNone(held.take(time.monotonic() + 1))
        self.assertTrue(lock.hold_text(path).startswith("gate-aaaa"))
        held.stop.set()
        path.write_text("other 3", encoding="utf-8")
        held.release()
        self.assertEqual(lock.hold_text(path), "other 3")

    def test_full_gate_takes_any_free_stack(self):
        self.config.update({"parts": [{"name": "e2e", "lock": ["e2e", "e2e2"], "paths": ["*"]}]})
        keep = core.changed_files, core.merge_base
        core.changed_files, core.merge_base = (lambda sha, since: ["a.py"]), (lambda sha, base: "e" * 40)
        try:
            full = gate.build_plan(self.config, "f" * 40, "origin/main", None, None)
            pinned = gate.build_plan(self.config, "f" * 40, "origin/main", None, None, stack=2)
        finally:
            core.changed_files, core.merge_base = keep
        self.assertIn("since eeeeeeee (origin/main)", gate.describe(full).splitlines()[0])
        self.assertEqual(full["parts"][0]["try_locks"], ["e2e", "e2e2"])
        self.assertEqual(pinned["parts"][0]["try_locks"], ["e2e2"])


class History(Base):
    RUN = {"sha": "c389b513" * 5, "verdict": "NEW-RED", "mode": "full", "seconds": 241, "new_flaky": [],
           "parts": [{"name": "e2e", "machine": "box", "passed": 40, "failed": 1,
                      "new": [{"id": "a::opens", "name": "opens the menu", "file": "e2e/a.spec.ts"}]}]}

    def test_each_run_appends_its_lines_under_one_header(self):
        gate_history.history(self.config, self.RUN)
        gate_history.history(self.config, self.RUN)
        text = (self.main / ".work" / "log" / "gate.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("# Gate runs"), 1)
        self.assertEqual(text.count(" GATE verdict=NEW-RED sha=c389b513 mode=full seconds=241 new=1 flaky=0"), 2)
        self.assertEqual(text.count(' RED test="opens the menu" part=e2e machine=box sha=c389b513 file="e2e/a.spec.ts"'), 2)

    def test_a_write_that_fails_never_fails_the_gate(self):
        (self.main / ".work").mkdir()
        (self.main / ".work" / "log").write_text("a file where the folder goes", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            gate_history.history(self.config, self.RUN)
            gate_history.history({}, self.RUN)
        self.assertEqual(err.getvalue().count("gate history not written"), 2)


class Run(unittest.TestCase):
    def test_a_timeout_kills_the_children_that_hold_the_pipes(self):
        """A plain timeout kills the command alone; its child (`git-remote-https`, `ssh`) kept the pipes and the read."""
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            pid = Path(tmp) / "child.pid"
            child = f"import os, time; open({str(pid)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
            parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
            started = time.monotonic()
            done = core.run([sys.executable, "-c", parent], timeout=3)
            self.assertEqual((done.returncode, done.stderr), (-9, "timed out"))
            self.assertLess(time.monotonic() - started, 20)
            for _ in range(50):
                if not core.alive(int(pid.read_text())):
                    break
                time.sleep(0.1)
            self.assertFalse(core.alive(int(pid.read_text())))

    def test_a_git_call_is_bounded(self):
        """`git()` had no timeout: a test's local `git clone` hung 28 min, and kept every Git bash's `/tmp` pinned."""
        import subprocess
        from unittest import mock
        seen = []

        def hung(args, cwd=None, timeout=None, **kw):
            seen.append(timeout)
            return subprocess.CompletedProcess(args, -9, "", "timed out")
        with mock.patch.object(core, "run", hung):
            with self.assertRaises(SystemExit) as stop:
                core.git("clone", "-q", "origin.git", "tree")
            with self.assertRaises(SystemExit):
                core.git("status", timeout=5)
        self.assertEqual(seen, [core.GIT_S, 5])
        self.assertIn("git clone -q origin.git tree: timed out", str(stop.exception.code))

    def test_an_empty_stdin_never_waits(self):
        import subprocess
        import sys
        done = core.run([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], timeout=20,
                        stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0"))


class FarmOff(unittest.TestCase):
    def test_with_no_ci_farm_a_host_part_never_runs_here_and_a_split_one_runs_whole(self):
        """farm_off (no tools/ci/hosts.py): a part that names a host, a split too, is refused or, with --no-remote, left
        out; one split alone runs whole here, its split dropped."""
        cases = (  # (the part's extra keys, --no-remote, the refusal's text or the parts that run, the parts left out)
            ({}, False, [{"name": "a"}], []),
            ({"host": "box"}, False, "part a: `host` needs the ci-farm pack", []),
            ({"split": ["box", "box2"]}, False, "part a: `split` needs the ci-farm pack", []),
            ({"host": "box"}, True, [], ["a"]),
            ({"split": ["box", "box2"]}, True, [{"name": "a"}], []),
            ({"host": "box", "split": ["box", "box2"]}, True, [], ["a"]),
        )
        for extra, no_remote, want, out in cases:
            with self.subTest(extra=extra, no_remote=no_remote):
                parts, skipped = [{"name": "a", **extra}], []
                if isinstance(want, str):
                    with self.assertRaises(SystemExit) as stop:
                        gate.farm_off(parts, {"no_remote": no_remote}, skipped)
                    self.assertIn(want, str(stop.exception.code))
                    continue
                gate.farm_off(parts, {"no_remote": no_remote}, skipped)
                self.assertEqual((parts, [s["name"] for s in skipped]), (want, out))


class ThisOs(unittest.TestCase):
    """The calls that branch by OS, run on the OS the suite runs on (Windows, macOS, Linux)."""

    def test_the_cpu_load_is_a_percent(self):
        self.assertTrue(0 <= core.cpu_percent(0.2) <= 100)

    def test_the_process_list_holds_this_interpreter(self):
        self.assertTrue(any("python" in name for name in core.processes()), sorted(core.processes())[:20])

    def test_a_spawned_command_runs_on_after_the_call(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import autodeploy
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / "ran"  # renamed in once closed: a child still holding it would fail the cleanup (WinError 32)
            autodeploy.spawn([sys.executable, "-c", f"import os, time; time.sleep(0.3); open({str(mark)!r} + '.part', 'w')"
                                                    f".close(); os.replace({str(mark)!r} + '.part', {str(mark)!r})"])
            self.assertFalse(mark.exists())  # detached: the call did not wait
            for _ in range(100):
                if mark.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(mark.exists())

    def test_a_spawned_command_gets_no_git_vars_of_the_hook(self):
        """A post-merge hook's `GIT_DIR` would send the child's git into the hook's tree."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import autodeploy
        seen = []
        real = autodeploy.subprocess.Popen
        autodeploy.subprocess.Popen = lambda args, **kw: seen.append(kw.get("env"))
        old = {k: os.environ.get(k) for k in ("GIT_DIR", "KIT_HOOK_TEST")}
        os.environ.update(GIT_DIR="/elsewhere/.git", KIT_HOOK_TEST="kept")
        try:
            autodeploy.spawn([sys.executable, "-c", "0"])
        finally:
            autodeploy.subprocess.Popen = real
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual(len(seen), 1)
        self.assertFalse([k for k in seen[0] if k.upper().startswith("GIT_")])
        self.assertEqual(seen[0]["KIT_HOOK_TEST"], "kept")


class ShipTry(unittest.TestCase):
    """`ship --dry-run`'s merge-log step takes the default Try from tools/work/cause.py `try_in`, merge-log.py's reader:
    the spec's `**Try:**`, else the report's."""
    CASES = [  # (name, the spec's text or None, the report's or None, what the ship line or merge-log step holds)
        ("spec only", "# x\n\n**Try:** open the spec's page\n", None, "--try open the spec's page --from"),
        ("spec before report", "# x\n\n**Try:** the spec's\n", "**Try it:** the report's\n", "--try the spec's --from"),
        ("report only", "# x\n", "From: `docs/specs/x.md`\n\n**Try it:** the report's\n", "--try the report's --from"),
        ("neither", "# x\n", None, "FAIL cause: NO TRY"),
    ]

    def test_the_spec_try_then_the_reports(self):
        tools = Path(__file__).resolve().parents[2]
        for name, spec, report, want in self.CASES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                origin, tree = Path(tmp) / "origin.git", Path(tmp) / "tree"
                g = lambda *a: core.git(*a, cwd=tree)  # noqa: E731
                core.git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
                core.git("clone", "-q", str(origin), str(tree), cwd=tmp)
                for rel, text in [("tools/work/cause.py", (tools / "work/cause.py").read_text(encoding="utf-8")),
                                  ("tools/vault/vault_parse.py", (tools / "vault/vault_parse.py").read_text(encoding="utf-8")),
                                  ("tools/vault/vault_text.py", (tools / "vault/vault_text.py").read_text(encoding="utf-8")),
                                  ("tools/work/merge-log.py", "# the step's tool: a dry run never runs it\n"),
                                  ("docs/MERGES.md", "# Merges\n"), ("docs/specs/x.md", spec)]:
                    (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                    (tree / rel).write_text(text, encoding="utf-8")
                g("add", "-A")
                g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
                g("push", "-q", "origin", "HEAD:main")
                (tree / "a.txt").write_text("a\n", encoding="utf-8")
                g("add", "a.txt")
                g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
                sha = g("rev-parse", "HEAD")
                if report:
                    (tree / ".work/x").mkdir(parents=True)
                    (tree / ".work/x/report.md").write_text(report, encoding="utf-8")
                config = {"main": str(tree), "docs_only": ["docs/*"], "ship": {"tree": str(tree)}}
                (tree / ".work/ci").mkdir(parents=True, exist_ok=True)
                (tree / f".work/ci/{sha[:8]}.json").write_text(
                    f'{{"sha": "{sha}", "verdict": "GREEN", "mode": "auto"}}', encoding="utf-8")
                a = type("A", (), {"batch": "x", "dry_run": True, "what": "w", "up": None, "from_": None, "try_": None,
                                   "no_roadmap": False})()
                out = io.StringIO()
                sys.modules.pop("cause", None)  # the tree's own cause.py, as a ship imports it
                with contextlib.redirect_stdout(out):
                    line = gate_ship.ship(sha, a, config)
                self.assertIn(want, out.getvalue() + line, line)

    def test_old_reds_ship_only_judged_where_origin_main_meets_the_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, tree = Path(tmp) / "origin.git", Path(tmp) / "tree"
            g = lambda *a: core.git(*a, cwd=tree)  # noqa: E731
            core.git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
            core.git("clone", "-q", str(origin), str(tree), cwd=tmp)
            g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start")
            g("push", "-q", "origin", "HEAD:main")
            shipped = g("rev-parse", "HEAD")
            g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
            sha = g("rev-parse", "HEAD")
            (tree / ".work/ci").mkdir(parents=True)
            a = type("A", (), {"batch": "x", "dry_run": True, "what": "w", "up": None, "from_": None, "try_": "t",
                               "no_roadmap": False})()
            for name, old_base, want in (("judged at local main's tip", "f" * 40,
                                          f"SHIP {sha[:8]} NOT-GREEN: 1 old red(s) judged at ffffffff, not at origin/main's "
                                          f"{shipped[:8]}: gate it again"),
                                         ("judged there", shipped, "old=unit:x::a (list each: its `listing` in")):
                with self.subTest(name):
                    (tree / f".work/ci/{sha[:8]}.json").write_text(json.dumps(
                        {"sha": sha, "verdict": "KNOWN-RED", "mode": "auto", "old_base": old_base,
                         "parts": [{"name": "unit", "old": [{"id": "x::a"}]}]}), encoding="utf-8")
                    with contextlib.redirect_stdout(io.StringIO()):
                        line = gate_ship.ship(sha, a, {"main": str(tree), "docs_only": ["docs/*"],
                                                       "ship": {"tree": str(tree)}})
                    self.assertIn(want, line)

    def test_no_remote_refuses_with_its_fix_and_changes_nothing(self):
        for dry in (False, True):
            with self.subTest(dry_run=dry), tempfile.TemporaryDirectory() as tmp:
                tree = Path(tmp) / "tree"
                tree.mkdir()
                g = lambda *a: core.git(*a, cwd=tree)  # noqa: E731
                g("init", "-q", "-b", "main")
                (tree / "a.txt").write_text("a\n", encoding="utf-8")
                g("add", "a.txt")
                g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
                sha = g("rev-parse", "HEAD")
                (tree / ".work/ci").mkdir(parents=True)
                (tree / f".work/ci/{sha[:8]}.json").write_text(
                    f'{{"sha": "{sha}", "verdict": "GREEN", "mode": "auto"}}', encoding="utf-8")
                a = type("A", (), {"batch": "x", "dry_run": dry, "what": "w", "up": None, "from_": None, "try_": "t",
                                   "no_roadmap": False})()
                before = g("status", "--porcelain")
                line = gate_ship.ship(sha, a, {"main": str(tree), "docs_only": ["docs/*"], "ship": {"tree": str(tree)}})
                self.assertIn(f"SHIP {sha[:8]} NO REMOTE", line)
                self.assertIn("`git remote add origin <url>`", line)
                self.assertEqual((g("rev-parse", "HEAD"), g("status", "--porcelain")), (sha, before))


if __name__ == "__main__":
    unittest.main()
