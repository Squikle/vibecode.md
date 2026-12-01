"""deploy.py on a scratch target: what it warns about (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deploy.py"


def run(*args, cwd=None):
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return done.returncode, done.stdout + done.stderr


def deploy(then=None, **models):
    """Deploys into a scratch folder; `then(target)` runs on the deployed tree before it is removed."""
    tmp = Path(tempfile.mkdtemp())
    try:
        answers = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                   "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model", **models}
        (tmp / "a.json").write_text(json.dumps(answers), encoding="utf-8")
        rc, out = run(DEPLOY, tmp / "p", tmp / "a.json")
        return (rc, out) if then is None or rc else then(tmp / "p")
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


class DeployedDocsFit(unittest.TestCase):
    """A fresh deploy passes its own budget check: AGENTS.md went over its 10 KB by 0.3 KB, seen only on a real run."""
    NAMES = {"PROJECT": "household-budget-tracker", "OWNER": "Alexandra Petrova", "M_HELPER": "claude-agent/haiku#low"}

    def test_each_scale_passes_check_docs(self):
        for scale, rev, tests, remote in (("solo", "all", "e2e", False), ("team", "all", "e2e", False),
                                          ("fleet", "all", "perf", True)):  # the vault and reviewers add the most
            with self.subTest(scale=scale):
                rc, out = deploy(lambda p: run(p / "tools/work/check-docs.py", cwd=p), SCALE=scale, REVIEWERS=rev,
                                 TESTS=tests, REMOTE=remote, REMOTE_HOST="mac" if remote else "", VAULT=True,
                                 **self.NAMES)
                self.assertEqual(rc, 0, out)


class MainBranch(unittest.TestCase):
    """The workflow's tools want `main`; a git with no init.defaultBranch (the Mac's) made `master` on a real run."""

    def test_every_git_init_names_main(self):
        rc, out = deploy(VAULT=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("git init -b main", out)
        for doc in (DEPLOY.parents[1] / "SKILL.md", DEPLOY.parents[3] / "README.md"):
            text = doc.read_text(encoding="utf-8")
            self.assertIn("`git init -b main`", text, doc.name)
            self.assertNotIn("`git init`", text, doc.name)


if __name__ == "__main__":
    unittest.main()
