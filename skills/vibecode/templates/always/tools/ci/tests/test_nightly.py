"""`nightly.py`: when a tick starts the whole run of `main` (hours, a moved `main`, a day, idle), what `--dry` says,
and that its result is a whole gate's `<sha8>.json` the red history reads, with the trip wire's misses."""
import json
import os
import sys
import unittest

from test_gate import Base, Repo, core

sys.path.insert(0, str(core.HERE))
import gate_history  # noqa: E402
import nightly  # noqa: E402

NIGHT = dict(nightly.NIGHT)
NOW = 1_800_000_000.0


class Due(Base):
    def test_due(self):
        out = core.out_dir(self.config)
        out.mkdir(parents=True)
        last = {"runs": [{"sha": "a" * 40, "started": NOW - nightly.DAY_S}]}
        for name, state, hour, hours, ended, gates, cpu, want in (
                ("outside the hours", {}, 12, [1, 7], None, [], 0, "12h is outside nightly.hours 01-07h"),
                ("the hours wrap midnight", {}, 23, [22, 4], None, [], 0, ""),
                ("main has not moved", {"runs": [{"sha": "c" * 40, "started": NOW - nightly.DAY_S}]}, 3, [1, 7], None,
                 [], 0, "main has not moved since cccccccc"),
                ("under a day", {"runs": [{"sha": "b" * 40, "started": NOW - 3600}]}, 3, [1, 7], None, [], 0,
                 "the last began 1.0 h ago"),
                ("a gate lives", last, 3, [1, 7], None, ["c0ffee00"], 0, "a gate lives (c0ffee00)"),
                ("a gate ended lately", last, 3, [1, 7], NOW - 600, [], 0,
                 "the last gate ended 10 min ago, under nightly.idle_minutes 30"),
                ("the CPU is busy", last, 3, [1, 7], NOW - 3600, [], 55,
                 "the CPU is at 55%, not under nightly.idle_cpu 40%"),
                ("due", last, 3, [1, 7], NOW - 3600, [], 5, "")):
            with self.subTest(name):
                for f in out.glob("*.json"):
                    f.unlink()
                if ended:
                    (out / "deadbeef.only.json").write_text(json.dumps({"at": ended}), encoding="utf-8")
                night = {**NIGHT, "hours": hours}
                why = nightly.due(state, "c" * 40, NOW, hour, night,
                                  lambda: nightly.idle(out, NOW, night, lambda o, n: gates, lambda: cpu))
                self.assertEqual(why, want)

    def test_bad_hours_refused_with_the_fix(self):
        with self.assertRaisesRegex(SystemExit, r"set two local hours \[start, end\), e.g. \[1, 7\]"):
            nightly.settings({"nightly": {"hours": "1-7"}})


class Tick(Base):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.root = self.repo.commit("root", {"tests/test_a.py": "1", "tests/test_b.py": "1", "x.py": "1"})
        self.repo.git("checkout", "-q", "-b", "lane")
        self.repo.commit("lane", {"tests/test_a.py": "2"})
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
        self.head = self.repo.git("rev-parse", "main")
        self.config = {**core.DEFAULTS, **self.config, "base": "main", "cache": False, "parts": [
            {"name": "unit", "paths": ["tests/*"], "pick": True, "files_cmd": "x {files}", "match": ["tests/*.py"],
             "junit": "u.xml"},
            {"name": "docs", "paths": ["docs/*"]}]}
        self.spawned, self.cwd = [], os.getcwd()
        os.chdir(self.main)

    def tearDown(self):
        os.chdir(self.cwd)
        super().tearDown()

    def tick(self, **kw) -> str:
        return nightly.tick(self.config, NOW, 3, spawn=self.spawned.append, live=lambda o, n: [], cpu=lambda: 5.0, **kw)

    def test_dry_then_tick_then_a_red_in_the_history(self):
        out = core.out_dir(self.config)
        self.assertEqual(self.tick(dry=True), f"nightly --dry: due, would start {self.head[:8]} (no nightly yet, idle)")
        before = {"runs": [{"sha": self.root, "old": self.root, "merges": 0, "started": NOW - 2 * nightly.DAY_S,
                            "result": {"verdict": "GREEN", "at": NOW - nightly.DAY_S, "new": [], "missed": []}}]}
        nightly.save(out / nightly.STATE, before)
        self.assertEqual(self.tick(dry=True),
                         f"nightly --dry: due, would start {self.head[:8]} (main moved since {self.root[:8]}, idle)")
        self.assertEqual((self.spawned, nightly.load(out / nightly.STATE)), ([], before))
        self.assertTrue(self.tick().startswith(f"nightly: started {self.head[:8]}, merges "))
        argv = self.spawned[0]
        self.assertEqual(argv[argv.index("run"):], ["run", self.head, "--all", "--fresh", "--queue"])
        run = json.loads((out / nightly.STATE).read_text(encoding="utf-8"))["runs"][-1]
        self.assertEqual((run["sha"], run["old"], run["merges"]), (self.head, self.root, 1))
        self.assertEqual(self.tick(), f"nightly: not due, main has not moved since {self.head[:8]}")
        self.assertEqual(nightly.status(self.config, NOW + 60).splitlines()[0],
                         f"NIGHTLY {self.head[:8]} RUNNING merges {run['old'][:8]}..{self.head[:8]} (1)")
        reds = [{"id": "tests/test_b.py::T::t", "file": "tests/test_b.py"},
                {"id": "tests/test_a.py::T::t", "file": "tests/test_a.py"}]
        run["picked"] = {"unit": ["tests/test_a.py"]}  # the lanes' pick held test_a only
        (out / nightly.STATE).write_text(json.dumps({"runs": [run]}), encoding="utf-8")
        (out / f"{self.head[:8]}.json").write_text(json.dumps({
            "sha": self.head, "at": NOW + 3600, "verdict": "NEW-RED", "mode": "all",
            "parts": [{"name": "unit", "new": reds}, {"name": "docs", "new": [{"id": "docs/x.md"}]}]}), encoding="utf-8")
        self.assertEqual(nightly.status(self.config, NOW + 4000).splitlines()[0],
                         f"NIGHTLY {self.head[:8]} NEW-RED 3 (test_b.py, test_a.py, docs/x.md) merges "
                         f"{run['old'][:8]}..{self.head[:8]} (1)")
        hist = gate_history.red_history(gate_history.gates(out))
        self.assertEqual(sorted(k for k in hist), [("docs", "docs/x.md"), ("unit", "tests/test_a.py::T::t"),
                                                   ("unit", "tests/test_b.py::T::t")])
        got = nightly.settle(run, json.loads((out / f"{self.head[:8]}.json").read_text(encoding="utf-8")), NOW + 4000)
        self.assertEqual(got["missed"], ["unit:tests/test_b.py", "docs:docs/x.md"])
        self.assertEqual(nightly.trip([{"result": got}], NOW + 4000), [])  # 2: not over TRIP
        self.assertEqual(nightly.trip([{"result": got}, {"result": {**got, "missed": ["unit:x"]}}], NOW + 4000),
                         ["NIGHTLY trip: 3 NEW reds this week in tests the lanes' plans did not run"])

    def test_the_range_plan_picked(self):
        f = nightly.facts(self.config, self.head, self.root, NOW)
        self.assertEqual(f["merges"], 1)
        self.assertEqual(sorted(f["picked"] or {}), ["unit"])  # docs: no file of its paths changed


if __name__ == "__main__":
    unittest.main()
