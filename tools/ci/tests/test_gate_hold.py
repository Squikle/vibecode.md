"""`gate_hold.py`: a ship gate and a lane's gate never run their heavy parts at once; the gate begun first goes first,
and a held part waits, then runs as planned or is WAITED, never GREEN."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Base, Repo, core, gate, gate_base, gate_reds, gate_queue, gate_slots

gate_hold = sys.modules["gate_hold"]
lock = sys.modules["lock"]

RUN = """import sys
from pathlib import Path
ran = Path(sys.argv[1]) / "ran.txt"  # the test's main folder: the part runs in the sha's export
ran.write_text((ran.read_text() if ran.exists() else "") + sys.argv[2] + "\\n")
"""
SHIP = "abcdef12 2026-12-09T10:00:00"


def end_ship(path) -> None:
    """The ship gate's end: its marker gone (`lock.drop` gives up after its tries; this end must not)."""
    while not lock.drop(path):
        pass


class Hold(Base):
    def setUp(self):
        super().setUp()
        self.config = {**self.config, "busy": {"processes": []}}

    def tearDown(self):
        gate_hold.BEGUN.clear()
        super().tearDown()

    def ship_marker(self, begun: int = 0, pid: int = 4242) -> None:
        path = core.out_dir(self.config) / gate_hold.NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{SHIP}\npid {pid}\nbegun {begun}", encoding="utf-8")


class Holder(Hold):
    def test_who_holds_this_gate(self):
        held = f"abcdef12 since {SHIP.split()[1]}"
        for name, text, alive, want in (
                ("no ship gate", None, True, None),
                ("begun before this gate", f"{SHIP}\npid 4242\nbegun 999", True, held),
                ("begun the same moment", f"{SHIP}\npid 4242\nbegun 1000", True, held),
                ("begun after: it waits for this gate", f"{SHIP}\npid 4242\nbegun 1001", True, None),
                ("no begun line", f"{SHIP}\npid 4242", True, held),
                ("this process's own", f"{SHIP}\npid {os.getpid()}\nbegun 1", True, None),
                ("its pid gone: dropped", f"{SHIP}\npid 4242\nbegun 1", False, None)):
            with self.subTest(name):
                path = core.out_dir(self.config) / gate_hold.NAME
                path.parent.mkdir(parents=True, exist_ok=True)
                path.unlink(missing_ok=True)
                if text:
                    path.write_text(text, encoding="utf-8")
                core.ALIVE, gate_hold.BEGUN[:] = (lambda pid: alive), [1000]
                self.assertEqual(gate_hold.holder(self.config), want)
                self.assertEqual(path.exists(), bool(text) and alive)

    def test_what_the_block_holds(self):
        repo = Repo(self.main)
        sha = repo.commit("root", {"x.py": "1"})
        heavy = [{"name": "perf", "heavy": True}, {"name": "unit"}]
        ticket = core.out_dir(self.config) / gate_hold.ROOM / f"{1:020d}-4242"
        for name, plan, setup, want in (
                ("a ship gate holds the marker", {"mode": "auto", "sha": sha, "parts": heavy}, None, gate_hold.NAME),
                ("a lane's gate keeps a ticket", {"mode": "auto", "sha": "1" * 40, "parts": heavy}, None, "ticket"),
                ("--only of main's head too", {"mode": "only", "sha": sha, "parts": heavy}, None, "ticket"),
                ("no heavy part: nothing", {"mode": "auto", "sha": sha, "parts": heavy[1:]}, None, None),
                ("its heavy part reused: nothing", {"mode": "auto", "sha": sha, "parts": heavy, "skip": ["perf"]},
                 None, None),
                ("a gate begun before the ship gate", {"mode": "all", "sha": sha, "parts": heavy}, "ticket",
                 "0.001 min waiting for 1 gate that runs (gate-11111111 since t)"),
                ("another ship gate", {"mode": "all", "sha": sha, "parts": heavy}, "marker",
                 f"0.001 min waiting for the ship gate abcdef12 since {SHIP.split()[1]}")):
            with self.subTest(name):
                ticket.parent.mkdir(parents=True, exist_ok=True)
                if setup == "ticket":
                    ticket.write_text("gate-11111111 t\npid 4242", encoding="utf-8")
                if setup == "marker":
                    self.ship_marker()
                try:
                    with gate_hold.hold(self.config, plan, skip=plan.get("skip", ())) as path:
                        got = path.name if path and path.name == gate_hold.NAME else "ticket" if path else None
                        self.assertTrue(path is None or "begun" in path.read_text() or path.parent.name == "hold")
                except gate_queue.Held as e:
                    got = str(e)
                self.assertEqual(got, want)
                ticket.unlink(missing_ok=True)
                (core.out_dir(self.config) / gate_hold.NAME).unlink(missing_ok=True)
                self.assertEqual(sorted(ticket.parent.iterdir()), [])
                self.assertEqual(gate_hold.BEGUN, [])


    def test_a_refused_delete_of_its_own_marker_never_fails_the_gate(self):
        """A lane gate reading the marker can make the ship gate's delete refused: the block still ends cleanly, the
        delete tried again; refused every time, the marker stays for `holder` to drop once this pid is gone."""
        sha = Repo(self.main).commit("root", {"x.py": "1"})
        plan, real = {"mode": "auto", "sha": sha, "parts": [{"name": "perf", "heavy": True}]}, Path.unlink
        for refusals, left in ((2, False), (10 ** 6, True)):
            with self.subTest(refusals=refusals):
                count = [0]

                def unlink(p, missing_ok=False):
                    if p.name == gate_hold.NAME and count[0] < refusals:
                        count[0] += 1
                        raise PermissionError(13, "in use by another process", str(p))
                    return real(p, missing_ok=missing_ok)

                try:
                    with mock.patch.object(Path, "unlink", unlink):
                        with gate_hold.hold(self.config, plan) as path:
                            self.assertEqual(path.name, gate_hold.NAME)
                    self.assertEqual((path.exists(), gate_hold.BEGUN), (left, []))
                    self.assertGreater(count[0], 0)
                finally:  # a failed end leaves its marker and BEGUN: the next gate would wait on them
                    (core.out_dir(self.config) / gate_hold.NAME).unlink(missing_ok=True)
                    gate_hold.BEGUN.clear()


class Lane(Hold):
    """A lane's gate beside a ship gate: its heavy part runs after the rest, once the ship gate ends, or is WAITED."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"run.py": RUN, "x.py": "1"})
        self.repo.git("checkout", "-q", "-b", "lane")
        self.sha = self.repo.commit("lane", {"x.py": "2"})
        run = f'"{sys.executable}" -I run.py "{self.main}"'
        parts = [{"name": "perf", "cmd": run + " perf", "paths": ["*"], "heavy": True, "timeout": 5},
                 {"name": "unit", "cmd": run + " unit", "paths": ["*"], "light": True, "timeout": 5}]
        self.config = {**self.config, "name": "dev", "parts": parts, "remote": None, "stop_reds": 0, "cache": False}
        self.hook, self.here, self.deferred = gate_reds.load_known, os.getcwd(), gate_hold.deferred
        gate_reds.load_known = lambda *a: []
        os.chdir(self.main)  # the plan's git runs where `gate.py` runs: the main tree

    def tearDown(self):
        gate_reds.load_known, gate_hold.deferred = self.hook, self.deferred
        os.chdir(self.here)
        super().tearDown()

    def test_a_held_part_runs_last_or_waits(self):
        for name, begun, minutes, free, ran, verdict in (
                ("the ship gate ends: it runs last", 0, 0.2, True, ["unit", "perf"], "GREEN"),
                ("it outlasts the wait: WAITED", 0, 0.001, False, ["unit"], "WAITED"),
                ("a ship gate begun after: not held", time.time_ns() * 2, 0.001, False, ["perf", "unit"], "GREEN")):
            with self.subTest(name):
                (self.main / "ran.txt").unlink(missing_ok=True)
                self.ship_marker(begun)
                marker = core.out_dir(self.config) / gate_hold.NAME
                gate_hold.deferred = self.deferred  # an earlier subtest's timer never frees this one's marker
                if free:  # the ship gate ends once the lane's gate has put its part off
                    gate_hold.deferred = lambda *a: self.deferred(*a) and threading.Timer(
                        0.3, end_ship, (marker,)).start() is None
                config = {**self.config, "wait_minutes": minutes}
                plan = gate.build_plan(config, self.sha, "main", None, None)
                result = gate.do_run(config, plan, False, False, "lane")
                perf = next(p for p in result["parts"] if p["name"] == "perf")
                self.assertEqual(((self.main / "ran.txt").read_text().split(), result["verdict"]), (ran, verdict))
                if verdict == "WAITED":
                    self.assertEqual(perf["waited"], f"0.001 min for the ship gate abcdef12 since {SHIP.split()[1]}")
                log = (self.main / result["logs"] / "gate.log").read_text(encoding="utf-8")
                self.assertEqual("held: perf waits for the ship gate abcdef12" in log, begun == 0)
                marker.unlink(missing_ok=True)

    def test_the_base_check_waits_too(self):
        self.ship_marker()
        item = {"id": "x::a", "name": "a", "classname": "x", "file": "x.py", "at": "x.py:3", "error": "boom",
                "alone_s": 1}
        parts = [{"name": "perf", "machine": "dev", "new": [item], "reds": [item]}]
        plan = [{"name": "perf", "heavy": True, "junit": "j.xml", "rerun": "r {id}"}]
        logs = self.main / ".work" / "ci" / self.sha[:8]
        logs.mkdir(parents=True)
        got = gate_base.old_reds(parts, plan, self.config, logs, self.sha, 60, 0)
        waited = f"0.001 min for the ship gate abcdef12 since {SHIP.split()[1]}"
        self.assertEqual((got["old"], got["faults"]), (0, [{"part": "perf", "waited": waited}]))


if __name__ == "__main__":
    unittest.main()
