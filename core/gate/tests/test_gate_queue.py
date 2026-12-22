"""gate_queue.py's ranks and the urgent gate: `kit selftest gate`."""
import contextlib
import io
import os
import sys
import time
from unittest import mock

from test_gate import Base, core, gate, gate_queue, gate_reds, gate_slots


class Urgent(Base):
    def setUp(self):
        super().setUp()
        self.out = self.main / ".work" / "ci"
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        super().tearDown()

    def ticket(self, who: str, ship: bool = False):
        line = gate_queue.Line(self.config, who, ship)
        line.join()
        time.sleep(0.002)
        return line

    def test_the_line_ranks_a_ship_gate_then_the_urgent_gate_then_by_start(self):
        plain = self.ticket("gate-plain")
        old = self.out / "line" / f"{time.time_ns():020d}-{os.getpid()}"  # a gate begun before the ranks
        old.write_text(f"gate-old 2026-01-01T00:00:00\npid {os.getpid()}", encoding="utf-8")
        with gate_queue.urgent(self.config, "a" * 40, "the build is red"):
            self.ticket("gate-hot")
        self.ticket("gate-ship", ship=True)
        last = self.ticket("gate-last")
        self.assertEqual([s.split()[0] for s in last.ahead()], ["gate-ship", "gate-old", "gate-hot", "gate-plain"])

    def test_one_urgent_gate_at_a_time_a_dead_ones_taken_over_freed_while_its_own(self):
        hold = self.out / "urgent"
        with gate_queue.urgent(self.config, "a" * 40, "fix  the\nbuild"):
            self.assertTrue(gate_queue.URGENT.is_set())
            with self.assertRaises(gate_queue.Taken) as e, gate_queue.urgent(self.config, "b" * 40, "me too"):
                pass
            self.assertRegex(str(e.exception), r"an urgent gate runs \(gate-aaaaaaaa since .*: fix the build\)")
            self.assertRegex(gate_queue.gate_view(self.config), r"; urgent: gate-aaaaaaaa since .*: fix the build$")
        self.assertEqual((hold.exists(), gate_queue.URGENT.is_set()), (False, False))
        hold.write_text("gate-dddddddd 2026-01-01T00:00:00\npid 99\nwhy old", encoding="utf-8")
        core.ALIVE = lambda pid: pid != 99
        with gate_queue.urgent(self.config, "c" * 40, "next"):
            self.assertIn("gate-cccccccc", hold.read_text(encoding="utf-8"))
            hold.write_text("gate-eeeeeeee 2026-01-01T00:00:00\npid 5\nwhy retaken", encoding="utf-8")
        self.assertIn("gate-eeeeeeee", hold.read_text(encoding="utf-8"))
        logged = (self.out / "urgent.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual([x.split(" why ")[1] for x in logged], ["fix the build", "next"])

    def test_a_dead_urgent_hold_that_cannot_be_deleted_ends_the_wait(self):
        """A program has the file open on Windows: the gate says so after `REFUSED_S`, it does not try for good."""
        self.out.mkdir(parents=True)
        (self.out / "urgent").write_text("gate-dddddddd 2026-01-01T00:00:00\npid 99\nwhy old", encoding="utf-8")
        core.ALIVE, tries = (lambda pid: pid != 99), []

        def refused(*a):
            tries.append(a)
            if len(tries) > 5:
                raise AssertionError("no end")
            return False
        with mock.patch.object(gate_queue, "REFUSED_S", 0.5), mock.patch.object(gate_queue, "drop_if", refused), \
                self.assertRaises(gate_queue.Taken), gate_queue.urgent(self.config, "a" * 40, "x"):
            pass

    def test_run_urgent_queues_and_do_run_hands_its_turn_the_ship_rank(self):
        """`run --urgent` implies `--queue` and holds `URGENT` while `do_run` runs; `do_run` hands `gate_turn`
        `gate_hold.ships`, so a ship gate's ticket ranks `0`."""
        seen, plan = [], {"sha": "abcdef12" * 5, "mode": "auto", "base": "main", "options": {}, "skipped": [],
                          "parts": []}

        def runs(*a):
            seen.append((a[3], gate_queue.URGENT.is_set()))
            raise gate_queue.Held("seen")
        with mock.patch.object(core, "load", lambda path: {**self.config, "base": "main", "parts": []}), \
                mock.patch.object(core, "git", lambda *a, **k: "abcdef12" * 5), \
                mock.patch.object(gate, "build_plan", lambda *a: plan), mock.patch.object(gate, "do_run", runs), \
                mock.patch.object(gate_slots, "PRECHECK", lambda *a: (False, "")), \
                mock.patch.object(gate_slots, "branch", lambda *a: "lane"):
            self.assertEqual(gate.main(["run", "--urgent", "--why", "main is red"]), gate_queue.EXIT_HELD)
        self.assertEqual(seen, [(True, True)])

        @contextlib.contextmanager
        def turn(config, sha, need, queue, ship=False):
            seen.append(ship)
            raise gate_queue.Held("seen")
            yield
        for ship in (True, False):
            with mock.patch.object(gate_queue, "gate_turn", turn), \
                    mock.patch.object(sys.modules["gate_hold"], "ships", lambda *a: ship), \
                    mock.patch.object(gate, "describe", lambda plan: "plan"), \
                    mock.patch.object(gate_reds, "load_known", lambda: []), self.assertRaises(gate_queue.Held):
                gate.do_run(self.config, plan, False, False, "lane")
        self.assertEqual(seen[1:], [True, False])

    def test_urgent_needs_a_reason(self):
        for why in ([], ["--why", "  "]):
            with self.subTest(why=why), contextlib.redirect_stderr(io.StringIO()) as err, \
                    self.assertRaises(SystemExit) as e:
                gate.main(["run", "--urgent", *why])
            self.assertEqual(e.exception.code, 2)
            self.assertIn("--urgent needs --why", err.getvalue())
