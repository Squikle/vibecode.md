"""deploy.py on a scratch target: what it warns about (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deploy.py"


def deploy(**models):
    tmp = Path(tempfile.mkdtemp())
    try:
        answers = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                   "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model", **models}
        (tmp / "a.json").write_text(json.dumps(answers), encoding="utf-8")
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(DEPLOY), str(tmp / "p"), str(tmp / "a.json")],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        return done.returncode, done.stdout + done.stderr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class PlanReviewerModel(unittest.TestCase):
    def test_a_plan_reviewer_on_the_authors_model_warns_and_deploys(self):
        rc, out = deploy()  # both blank: both fall back to M_REVIEW
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in out.splitlines() if l.startswith("WARN")],
                         ["WARN: the plan reviewer runs on the product lead's model (top/model): set M_PLANREV "
                          "to another model when you have one, so the review sees other blind spots"])

    def test_different_models_do_not_warn(self):
        rc, out = deploy(M_PLANREV="other/model")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("WARN", out)


if __name__ == "__main__":
    unittest.main()
