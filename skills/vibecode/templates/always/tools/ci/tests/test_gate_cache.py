"""`gate_cache.py`: a part that ran whole and green on the same inputs is reused, never one red, capped or stale."""
import json
import sys
import time
import unittest

from test_gate import Base, Repo, core, gate, gate_reds

gate_cache = sys.modules["gate_cache"]

UNIT = """import sys
from pathlib import Path
ran = Path(sys.argv[1]) / "ran.txt"  # the test's main folder: the part runs in the sha's export
ran.write_text((ran.read_text() if ran.exists() else "") + "x")
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
red = (Path(sys.argv[1]) / "red.txt").exists()
out.write_text('<testsuite><testcase classname="t" name="a" file="t.py">' + ('<failure>boom</failure>' if red else '')
               + '</testcase></testsuite>')
sys.exit(1 if red else 0)
"""


class Reuse(Base):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"unit.py": UNIT, "src/a.py": "1", "docs/x.md": "1"})
        self.part = {"name": "unit", "cmd": f'"{sys.executable}" -I unit.py "{self.main}"', "paths": ["*"],
                     "inputs": ["src/*", "*.py"], "junit": ".work/junit/u.xml", "light": True, "timeout": 5}
        self.config = {**self.config, "name": "pc", "parts": [self.part], "remote": None, "stop_reds": 0}
        self.hook = gate_reds.load_known
        gate_reds.load_known = lambda: []

    def tearDown(self):
        gate_reds.load_known = self.hook
        super().tearDown()

    def gate(self, sha: str, config: dict | None = None, mode: str = "auto") -> dict:
        config = config or self.config
        plan = {"sha": sha, "base": "", "since": "", "mode": mode, "files": 1, "why": {}, "skipped": [], "options": {},
                "parts": [dict(p) for p in config["parts"]]}
        return gate.do_run(config, plan, False, False, "")

    def runs(self) -> int:
        ran = self.main / "ran.txt"
        return len(ran.read_text()) if ran.exists() else 0

    def test_a_green_part_on_the_same_inputs_is_reused(self):
        first = self.repo.git("rev-parse", "HEAD")
        self.assertEqual(self.gate(first)["verdict"], "GREEN")
        docs = self.repo.commit("docs only", {"docs/x.md": "2"})
        src = self.repo.commit("src", {"src/a.py": "2"})
        for name, sha, config, runs, reused in (
                ("the same sha", first, None, 1, f"reused {first[:8]} 0m"),
                ("a file outside its inputs", docs, None, 1, f"reused {first[:8]} 0m"),
                ("an input changed", src, None, 2, None),
                ("--fresh", src, {**self.config, "cache": "fresh"}, 3, None),
                ("cache off", src, {**self.config, "cache": False}, 4, None),
                ("another part config", src, {**self.config, "parts": [{**self.part, "timeout": 6}]}, 5, None)):
            with self.subTest(name):
                result = self.gate(sha, config)
                self.assertEqual((self.runs(), result["parts"][0].get("reused"), result["verdict"]),
                                 (runs, reused, "GREEN"))
                if reused:
                    self.assertIn(f"| unit 1/0 ({reused}) |", result["line"])

    def test_what_is_never_stored_or_reused(self):
        sha = self.repo.git("rev-parse", "HEAD")
        for name, part in (("a red", {"name": "unit", "passed": 0, "failed": 1, "reds": [{"id": "a"}]}),
                           ("capped", {"name": "unit", "passed": 3, "failed": 0, "capped": {"stopped": 5}}),
                           ("an error", {"name": "unit", "error": "exit 2"}),
                           ("waited", {"name": "unit", "waited": "180 min"}),
                           ("busy", {"name": "unit", "busy": True, "reason": "game"}),
                           ("remote", {"name": "unit", "passed": 1, "failed": 0, "where": "remote"}),
                           ("reused", {"name": "unit", "passed": 1, "failed": 0, "reused": "reused 1 0m"})):
            with self.subTest(name):
                cache = gate_cache.Cache(self.config, {"sha": sha, "mode": "auto", "parts": [self.part]})
                self.assertEqual(cache.keep([part]), [])
        cache = gate_cache.Cache(self.config, {"sha": sha, "mode": "auto", "parts": [self.part]})
        self.assertEqual(cache.keep([{"name": "unit", "passed": 1, "failed": 0, "where": "host"}]), ["unit"])

    def test_a_stale_entry_or_another_series_runs(self):
        sha = self.repo.git("rev-parse", "HEAD")
        plan = {"sha": sha, "mode": "auto", "parts": [self.part]}
        gate_cache.Cache(self.config, plan).keep([{"name": "unit", "passed": 1, "failed": 0}])
        path = next((self.main / ".work" / "ci" / "cache").glob("*.json"))
        entry = json.loads(path.read_text(encoding="utf-8"))
        for name, change, hit in (("fresh", {}, True), ("13 h old", {"at": time.time() - 13 * 3600}, False),
                                  ("another series", {"series": "f" * 40}, False), ("another version", {"v": 0}, False)):
            with self.subTest(name):
                path.write_text(json.dumps({**entry, **change}), encoding="utf-8")
                self.assertEqual("unit" in gate_cache.Cache(self.config, plan).hits, hit)

    def test_an_only_run_reuses_a_full_run_never_the_other_way(self):
        sha = self.repo.git("rev-parse", "HEAD")
        full, only = ({"sha": sha, "mode": m, "parts": [self.part]} for m in ("auto", "only"))
        gate_cache.Cache(self.config, only).keep([{"name": "unit", "passed": 1, "failed": 0}])
        self.assertNotIn("unit", gate_cache.Cache(self.config, full).hits)
        gate_cache.Cache(self.config, full).keep([{"name": "unit", "passed": 1, "failed": 0}])
        self.assertIn("unit", gate_cache.Cache(self.config, only).hits)

    def test_a_fault_is_a_miss(self):
        cache = gate_cache.Cache(self.config, {"sha": "0" * 40, "mode": "auto", "parts": [self.part]})
        self.assertEqual((cache.hits, cache.keep([{"name": "unit", "passed": 1, "failed": 0}])), ({}, []))

    def test_the_code_hash_leaves_the_judging_files_out(self):
        root = self.main / "ci"
        (root / "tests").mkdir(parents=True)
        (root / "gate.py").write_text("a")
        before = gate_cache.code_hash(root)
        for name, change, same in (("known-reds.json", "x", True), ("blind-ok.json", "x", True),
                                   ("tests/test_x.py", "x", True), ("gate_x.py", "x", False)):
            with self.subTest(name):
                (root / name).write_text(change)
                self.assertEqual(gate_cache.code_hash(root) == before, same)


if __name__ == "__main__":
    unittest.main()
