"""advise.py: a table, a registry and prices in, rule 10's lines out (rough $, two significant digits)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ADVISE = Path(__file__).resolve().parents[1] / "advise.py"
SETUP = {"scale": "team", "executors": 2, "reviewers": "all", "tests": "e2e", "gets": "g", "risks": "r", "speed": "s"}
TABLE = {"judging": ["a"], "tiers": {"a": "top", "b": "mid", "c": "small"}, "sizes": {"x": "a thing"},
         "advice": {"x": {"tokens": ["rec", "cheap", "more", "hands"], "cap": ["rec", "cheap", "more", "hands"]}},
         "setups": {"rec": {**SETUP, "modes": {}, "budget_week": {}},
                    "cheap": {**SETUP, "executors": 1, "modes": {"b": "on-request"}, "budget_week": {"a": 30}},
                    "more": {**SETUP, "executors": 3, "modes": {"c": "on"}, "budget_week": {"a": 2345}}},
         "typical": {"rec": {"usd": 412, "source": "one project's numbers", "date": "2026-11-30"},
                     "more": {"usd": 7.43, "source": "s", "date": "2026-12-01"}},  # under $10: still 2 digits
         "keys": [{"key": "M_A", "role": "Role a", "tier": "top", "effort": "high", "why": "judges"}]}
ROLES = {"roles": {"a": {"mode": "on", "budget": {"week": 150}}, "b": {"mode": "on", "budget": {"week": 40}},
                   "c": {"mode": "on-request", "budget": {"week": 5}}}}
PRICES = {"local": ["local"], "aliases": {"opus": "claude-opus-5-5"},
          "models": {"claude-opus-5-5": [{"input": 4}], "mid-model": [{"input": 1}]}}


class Advise(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for name, data in (("t.json", TABLE), ("r.json", ROLES), ("p.json", PRICES)):
            (self.tmp / name).write_text(json.dumps(data), encoding="utf-8")

    def advise(self, *args):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", ADVISE, *args, "--table", self.tmp / "t.json",
                               "--roles", self.tmp / "r.json", "--prices", self.tmp / "p.json"],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, done.stdout + done.stderr

    def test_the_lines_of_each_setup(self):
        for use, args, want, never in (
                ("tokens", ["--top", "claude-agent/opus#high", "--mid", "p/mid-model", "--small", "local/tiny"],
                 ["1. recommended: rec (team, 2 executors (builder sessions side by side), review: every batch, tests: unit + browser)",
                  "   cost: rough cap $190/week, the weekly caps of the 2 roles that are on",
                  "   typical: rough $410/week (one project's numbers, 2026-11-30)",
                  "2. cheaper: cheap (", "   cost: rough cap $30/week, the weekly caps of the 1 roles that are on",
                  "   typical: not measured", "3. more hands: more (", "   cost: rough cap $2,400/week",
                  "   typical: rough $7.4/week"],
                 ["price unknown", "your plan's limit decides"]),
                ("cap", [], ["   list-price equivalent; your plan's limit decides"], ["price unknown"]),
                ("tokens", ["--top", "p/new-model", "--mid", "p/mid-model"],
                 ["   price unknown: p/new-model (a), so the cap is a stop line, not a forecast"], [])):
            with self.subTest(use=use, args=args):
                rc, out = self.advise("x", use, *args)
                self.assertEqual(rc, 0, out)
                lines = out.splitlines()
                for w in want:
                    self.assertTrue(any(l.startswith(w) for l in lines), f"{w!r} not in:\n{out}")
                for n in never:
                    self.assertNotIn(n, out)
                cost = [l for l in lines if "cost:" in l or "typical: rough" in l]
                self.assertTrue(cost and all("rough" in l for l in cost), out)
                self.assertLess(out.index("cost:"), out.index("speed:"))

    def test_keys_and_a_wrong_pick(self):
        self.assertEqual(self.advise("keys"), (0, "M_A: top, high: Role a (judges)\n"))
        rc, out = self.advise("y", "tokens")
        self.assertEqual(rc, 2, out)
        self.assertIn("size: x", out)


if __name__ == "__main__":
    unittest.main()
