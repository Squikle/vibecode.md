"""`gate_line.py`: each part's runs alone right after its own first pass; the remote machine's parts in a line beside
this machine's; the parts answered in the plan's order, a line's `Stopped` raised with the parts run so far kept."""
import sys
import threading
import unittest

from test_gate import Base, gate_part, gate_reds, lock

gate_line = sys.modules["gate_line"]


class Lines(Base):
    def setUp(self):
        super().setUp()
        self.seen, self.keep = [], (gate_part.run_part, gate_reds.rerun)
        self.met = threading.Event()  # the local line's first pass: a remote part waits for it, at most 5 s

        def run_part(p, *a):
            if p.get("remote"):
                self.seen.append(f"{p['name']} beside" if self.met.wait(5) else f"{p['name']} after")
            if p.get("stop"):
                raise lock.Stopped("a newer sha")
            self.seen.append(f"pass {p['name']}")
            self.met.set()
            return {"name": p["name"]}

        gate_part.run_part = run_part
        gate_reds.rerun = lambda parts, *a: self.seen.extend(f"alone {p['name']}" for p in parts)

    def tearDown(self):
        gate_part.run_part, gate_reds.rerun = self.keep
        super().tearDown()

    def test_each_part_judged_after_its_pass(self):
        for name, specs, hits, want in (
                ("one machine: pass, alone, next", [{"name": "unit"}, {"name": "e2e"}], {},
                 ["pass unit", "alone unit", "pass e2e", "alone e2e"]),
                ("a reused part judged in its place", [{"name": "unit"}, {"name": "e2e"}], {"unit": {"name": "unit"}},
                 ["alone unit", "pass e2e", "alone e2e"]),
                ("a remote part runs beside", [{"name": "box", "remote": True}, {"name": "unit"}], {},
                 ["pass unit", "box beside", "pass box", "alone box"])):
            with self.subTest(name):
                self.seen.clear()
                self.met.clear()
                parts = []
                gate_line.run({"sha": "a" * 40, "parts": specs}, self.config, self.main, self.main, [], hits, parts)
                self.assertEqual([p["name"] for p in parts], [s["name"] for s in specs])
                if "remote" in specs[0]:  # the two lines interleave: each in its own order
                    self.assertEqual([s for s in self.seen if "box" not in s][:1], ["pass unit"])
                    self.assertEqual([s for s in self.seen if "box" in s], want[1:])
                else:
                    self.assertEqual(self.seen, want)

    def test_a_stop_keeps_the_parts_run(self):
        for name, specs in (
                ("this machine's line", [{"name": "unit"}, {"name": "e2e", "stop": True}, {"name": "api"}]),
                ("the remote's line", [{"name": "unit"}, {"name": "box", "remote": True, "stop": True}])):
            with self.subTest(name):
                parts = []
                with self.assertRaises(lock.Stopped):
                    gate_line.run({"sha": "a" * 40, "parts": specs}, self.config, self.main, self.main, [], {}, parts)
                self.assertEqual([p["name"] for p in parts], ["unit"])


if __name__ == "__main__":
    unittest.main()
