"""`kit gate cancel <sha>` (`gate_cancel.py`): a live gate's tree killed, only its own holds and tickets freed, its run
`CANCELLED` for `status` and `wait`; an ended gate's `status`, nothing changed."""
import io
import json
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from test_gate import Base, core, gate, gate_ship

import gate_cancel  # noqa: E402 - test_gate put core/gate on the path
import lock  # noqa: E402

SHA = "abcdef1234567890abcdef1234567890abcdef12"
OURS, NEAR = 4242, 4_242_421  # NEAR: a live gate whose pid's digits hold ours, never taken for it


class Cancel(Base):
    def setUp(self):
        super().setUp()
        self.dead, self.killed, self.ran = set(), [], []
        self.hooks2 = (gate_cancel.KILL, gate_cancel.RUN)
        core.ALIVE, core.STARTED = (lambda pid: pid not in self.dead), (lambda pid: time.time() - 3600)
        gate_cancel.KILL = lambda pid: (self.killed.append(pid), self.dead.add(pid))
        gate_cancel.RUN = lambda args, timeout=120: self.ran.append(args)
        self.out = core.out_dir(self.config)

    def tearDown(self):
        gate_cancel.KILL, gate_cancel.RUN = self.hooks2
        super().tearDown()

    def held(self, rel: str, pid: int, under=None) -> object:
        path = (under or self.out) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"gate-x 2026-12-14T10:00:00\npid {pid}", encoding="utf-8")
        return path

    def locked(self, name: str, pid: int) -> lock.Lock:
        """A real `lock.Lock` of `.work/<name>.lock` taken by the gate process `pid` (its parts run as its threads)."""
        held = lock.Lock(self.config, [name], "gate-abcdef12", tag=name)
        with mock.patch.object(lock.os, "getpid", return_value=pid):
            self.assertIsNone(held.take())
        self.addCleanup(held.release)
        return held

    def live_gate(self, name: str, pid: int = OURS) -> None:
        (self.out / name).mkdir(parents=True, exist_ok=True)
        (self.out / name / "gate.pid").write_text(f"pid {pid}\nsession ses_g\n", encoding="utf-8")

    def test_cancel_kills_its_gate_frees_only_its_holds_and_says_cancelled(self):
        """Its slots, ship marker, hold and line tickets and lock freed, another gate's kept; `status` and `wait` say
        `CANCELLED`; no `<sha8>.json`; a second cancel changes nothing; the next run's `take` clears the mark."""
        sha8, work = SHA[:8], self.main / ".work"
        self.live_gate(sha8)
        ours = [self.held("gate/slot1", OURS), self.held("cpu/slot2", OURS), self.held("ship-gate", OURS),
                self.held("hold/00000000000000000001-4242", OURS), self.held("line/00000000000000000002-4242", OURS),
                self.locked("e2e", OURS).path, self.held("urgent", OURS)]
        theirs = [self.held("gate/slot2", NEAR), self.held("line/00000000000000000003-4242421", NEAR),
                  self.locked("e2e2", NEAR).path]
        text, code = gate_cancel.cancel(self.config, SHA, by="ses_x (someone)")
        self.assertEqual((code, self.killed), (0, [OURS]))
        self.assertTrue(text.startswith(f"GATE {sha8} CANCELLED: by ses_x (someone) at "), text)
        self.assertIn(f"pid {OURS} killed, 7 holds freed (the ship gate)", text)
        self.assertIn("The tick runs the gate of a job once more by itself; kit drop <job> stops the job", text)
        self.assertEqual([p for p in ours if p.exists()], [])
        self.assertEqual([p for p in theirs if p.exists()], theirs)
        self.assertFalse((self.out / f"{sha8}.json").exists())
        self.assertTrue((self.out / sha8 / "gate.pid").exists())
        logged = (self.out / gate_cancel.LOG).read_text("utf-8")
        self.assertIn(f" {sha8} pid {OURS} by ses_x (someone) ship-gate yes freed ", logged)
        self.assertIn("gate/slot1", logged)
        said, exit_code = gate_ship.status(self.config, SHA)
        self.assertTrue(said.startswith(f"GATE {sha8} CANCELLED: by ses_x (someone) at "), said)
        self.assertEqual(exit_code, 1)
        never = mock.Mock(side_effect=AssertionError("a cancelled run is not waited for"))
        self.assertEqual(gate_ship.wait(self.out, SHA, False, sleep=never), (said.splitlines()[0], 1))
        self.assertEqual(gate_cancel.cancel(self.config, SHA), (said, 1))
        self.assertEqual(self.killed, [OURS])
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(core, "load", return_value=self.config), \
                mock.patch.object(core, "git", return_value=SHA):
            self.assertEqual(gate.main(["status", SHA]), 1)
            self.assertEqual(gate.main(["cancel", SHA]), 1)  # ended: its status again
        self.assertEqual(out.getvalue().count(f"GATE {sha8} CANCELLED: by ses_x"), 2)
        (self.out / sha8 / "gate.pid").unlink()
        self.assertTrue(gate_ship.take(self.out / sha8))  # the next run of the sha
        self.assertFalse((self.out / sha8 / gate_ship.CANCELLED).exists())

    def test_a_process_not_known_to_be_the_gate_is_left_alone(self):
        """The gate died and its number is in use again: by a process begun after the mark, or at a time not known."""
        self.live_gate(SHA[:8])
        for name, born, says in (("younger than the mark", time.time() + 60, " DEAD: "), ("not known", None, " NOT CANCELLED: ")):
            with self.subTest(name):
                core.STARTED = lambda pid: born
                text, code = gate_cancel.cancel(self.config, SHA)
                self.assertEqual((code, self.killed, says in text), (1, [], True), text)
                self.assertFalse((self.out / SHA[:8] / gate_ship.CANCELLED).exists())

    def test_another_gates_ship_marker_and_a_hold_retaken_since_stay(self):
        """The ship marker of another gate: no `(the ship gate)`, `ship-gate no`. A hold read as the gate's, then taken
        by another before the drop: `drop_if` puts it back."""
        self.live_gate(SHA[:8])
        ship = self.held("ship-gate", NEAR)
        text, code = gate_cancel.cancel(self.config, SHA, by="b")
        self.assertEqual((code, ship.exists()), (0, True))
        self.assertNotIn("(the ship gate)", text)
        self.assertIn("ship-gate no freed none", (self.out / gate_cancel.LOG).read_text("utf-8"))
        slot = self.held("gate/slot1", NEAR)
        ours = slot.read_text("utf-8").replace(f"pid {NEAR}", f"pid {OURS}")
        with mock.patch.object(gate_cancel, "hold_text", lambda path: ours if path == slot else ""):
            self.assertEqual(gate_cancel.free(self.config, OURS), [])
        self.assertEqual(slot.read_text("utf-8"), f"gate-x 2026-12-14T10:00:00\npid {NEAR}")

    def test_cancel_of_an_ended_gate_or_none_says_its_status_and_changes_nothing(self):
        for ended in (True, False):
            with self.subTest(ended=ended):
                self.live_gate(SHA[:8], OURS)
                self.dead.add(OURS)
                if ended:
                    (self.out / f"{SHA[:8]}.json").write_text(json.dumps(
                        {"sha": SHA, "verdict": "GREEN", "seconds": 60, "parts": [], "skipped": [], "at": time.time()}), encoding="utf-8")
                before = sorted((p, p.stat().st_mtime) for p in self.out.rglob("*"))
                self.assertEqual(gate_cancel.cancel(self.config, SHA), gate_ship.status(self.config, SHA))
                self.assertEqual((self.killed, self.ran), ([], []))
                self.assertEqual(sorted((p, p.stat().st_mtime) for p in self.out.rglob("*")), before)
                (self.out / f"{SHA[:8]}.json").unlink(missing_ok=True)

    def test_gate_cancel_of_a_live_only_run_beside_an_ended_whole_one(self):
        """`kit gate cancel` kills the live `--only` gate; `status` shows its `CANCELLED` line over the whole run's
        GREEN, exit 1."""
        sha8 = SHA[:8]
        (self.out / f"{sha8}.json").parent.mkdir(parents=True, exist_ok=True)
        (self.out / f"{sha8}.json").write_text(json.dumps(
            {"sha": SHA, "verdict": "GREEN", "seconds": 60, "parts": [], "skipped": [], "at": time.time()}),
            encoding="utf-8")
        self.live_gate(sha8 + ".only")
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(core, "load", return_value=self.config), \
                mock.patch.object(core, "git", return_value=SHA):
            self.assertEqual(gate.main(["cancel", SHA]), 0)
        self.assertEqual(self.killed, [OURS])
        self.assertIn(f"GATE {sha8} CANCELLED: by ", out.getvalue())
        self.assertTrue((self.out / (sha8 + ".only") / gate_ship.CANCELLED).is_file())
        said, code = gate_ship.status(self.config, SHA)
        self.assertTrue(said.startswith(f"GATE {sha8} CANCELLED: by "), said)
        self.assertEqual(code, 1)
        self.assertIn(f"GATE {sha8} GREEN", said)

    def test_a_json_newer_than_the_mark_wins(self):
        """A run after the cancel wrote its json: `cancelled` is quiet, `status` shows the run."""
        folder, path = self.out / SHA[:8], self.out / f"{SHA[:8]}.json"
        folder.mkdir(parents=True)
        (folder / gate_ship.CANCELLED).write_text(f"by a\nat {int(time.time()) - 60}\n", encoding="utf-8")
        self.assertTrue(gate_ship.cancelled(folder, path, SHA).startswith(f"GATE {SHA[:8]} CANCELLED: by a at "))
        path.write_text("{}", encoding="utf-8")
        import os
        os.utime(folder / gate_ship.CANCELLED, (time.time() - 60,) * 2)
        self.assertIsNone(gate_ship.cancelled(folder, path, SHA))


if __name__ == "__main__":
    sys.exit(unittest.main())
