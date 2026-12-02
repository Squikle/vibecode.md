"""setups.json, the table /vibecode advises from: its three principles, and every setup deploys as picked."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
TABLE = json.loads((SKILL / "setups.json").read_text(encoding="utf-8"))
SEEDS = json.loads((SKILL / "templates/always/tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
SETUPS = TABLE["setups"]
TOP = {"top": 3, "mid": 2, "small": 1}


def modes(name):
    return {r: SETUPS[name]["modes"].get(r, SEEDS[r]["mode"]) for r in SEEDS}


def weeks(name):
    return {r: SETUPS[name]["budget_week"].get(r, SEEDS[r]["budget"]["week"]) for r in SEEDS}


def tier(name, role):
    return TOP[SETUPS[name].get("tiers", {}).get(role, TABLE["tiers"][role])]


def cap(name):
    return sum(w for r, w in weeks(name).items() if modes(name)[r] == "on")


def picks():
    for size, by_use in TABLE["advice"].items():
        for use, (rec, cheaper, more, more_is) in by_use.items():
            yield f"{size}/{use}", rec, cheaper, more, more_is


class Principles(unittest.TestCase):
    def test_every_name_is_a_setup_and_every_setup_is_whole(self):
        self.assertEqual(set(TABLE["sizes"]), set(TABLE["advice"]))
        for where, *names, more_is in picks():
            self.assertIn(more_is, ("checks", "hands"), where)
            for n in names:
                self.assertIn(n, SETUPS, where)
        for name, s in SETUPS.items():
            with self.subTest(setup=name):
                self.assertLessEqual({"scale", "executors", "reviewers", "tests", "gets", "risks", "speed"}, set(s))
                self.assertLessEqual(set(s["modes"]) | set(s["budget_week"]) | set(s.get("tiers", {})), set(SEEDS))
                self.assertLessEqual(set(s["modes"].values()), {"on", "on-request", "off"})

    def test_the_product_lead_and_the_reviewer_are_on_and_top_everywhere(self):
        for name, s in SETUPS.items():
            with self.subTest(setup=name):
                self.assertIn(s["reviewers"], ("all", "risky"))
                for role in ("product", "reviewer"):
                    self.assertEqual((modes(name)[role], tier(name, role)), ("on", TOP["top"]), role)

    def test_the_cheaper_one_cuts_executors_and_modes_before_a_judging_model(self):
        for where, rec, cheaper, _, _ in picks():
            with self.subTest(pick=where):
                self.assertLess(cap(cheaper), cap(rec))
                self.assertLessEqual(SETUPS[cheaper]["executors"], SETUPS[rec]["executors"])
                lowered = [r for r in TABLE["judging"] if tier(cheaper, r) < tier(rec, r)]
                if lowered:  # a judging model goes down only once nothing else is left to cut
                    self.assertEqual(SETUPS[cheaper]["executors"], 1, lowered)
                    self.assertTrue([r for r, m in modes(cheaper).items() if m == "on-request" != modes(rec)[r]])

    def test_more_executors_only_in_the_alternative_for_more_hands(self):
        for where, rec, cheaper, more, more_is in picks():
            with self.subTest(pick=where):
                self.assertEqual(SETUPS[more]["executors"] > SETUPS[rec]["executors"], more_is == "hands")
                self.assertGreaterEqual(cap(more), cap(rec))


class EverySetupDeploys(unittest.TestCase):
    def test_the_deployed_registry_holds_the_picked_modes_and_caps(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name in SETUPS:
            with self.subTest(setup=name):
                (tmp / "a.json").write_text(json.dumps(
                    {"PROJECT": "demo", "SETUP": name, "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top",
                     "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}),
                    encoding="utf-8")
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", tmp / name,
                                       tmp / "a.json"], capture_output=True, text=True, encoding="utf-8", timeout=180)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                reg = json.loads((tmp / name / "tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
                self.assertEqual({r: v["mode"] for r, v in reg.items()}, modes(name))
                self.assertEqual({r: v["budget"]["week"] for r, v in reg.items()}, weeks(name))
                self.assertEqual(SETUPS[name]["scale"] == "solo", (tmp / name / ".opencode/commands/builder.md").is_file())
                self.assertIn(f"setup {name}:", done.stdout)


if __name__ == "__main__":
    unittest.main()
