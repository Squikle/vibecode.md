"""deploy.py on a scratch target: what it warns about (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import hashlib
import json
import os
import re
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


CARD = ".opencode/skills/this-project/SKILL.md"
CARD_DIRS = [".opencode/", ".opencode/skills/", ".opencode/skills/this-project/"]


def git(cwd, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def snap(root):
    """Every folder, and every file with its bytes' hash and write time, under root, `.git/` included."""
    out = {}
    for d, dirs, files in os.walk(root):
        rel = Path(d).relative_to(root).as_posix()
        pre = "" if rel == "." else rel + "/"
        out.update({pre + x + "/": "dir" for x in dirs})
        out.update({pre + f: (hashlib.sha256((Path(d) / f).read_bytes()).hexdigest(), (Path(d) / f).stat().st_mtime_ns)
                    for f in files})
    return out


def changed(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


class Lite(unittest.TestCase):
    """`deploy.py --lite`: one hidden card, nothing else written; `--lite-check`, `--lite-detach`; growing it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def target(self, kind, repo=False):
        p = Path(tempfile.mkdtemp(dir=self.tmp)) / kind
        p.mkdir()
        files = {"empty": {},
                 "own": {"README.md": "# Mine\n", "AGENTS.md": "# Mine\n", "CLAUDE.md": "# Mine too\n",
                         ".gitignore": "node_modules/\n", ".opencode/opencode.json": "{}\n"},
                 "foreign": {CARD: "---\nname: this-project\ndescription: mine\n---\n"},
                 "claude": {"CLAUDE.md": "# Mine too\n", "main.py": "print(1)\n"},
                 "deployed": {"docs/BACKLOG.md": "# Backlog\n"},
                 "ignored": {".gitignore": ".opencode/\n", "main.py": "print(1)\n"},
                 "sub": {"sub/main.py": "print(1)\n", "main.py": "print(1)\n"}}[kind]
        for rel, text in files.items():
            (p / rel).parent.mkdir(parents=True, exist_ok=True)
            (p / rel).write_text(text, encoding="utf-8")
        if repo:
            git(p, "init", "-q", "-b", "main")
            if files:
                git(p, "add", "-A")
                git(p, "commit", "-q", "-m", "start")
        return p

    def lite(self, mode, folder, **answers):
        if mode != "--lite":
            return run(DEPLOY, mode, folder)
        a = self.tmp / "answers.json"
        a.write_text(json.dumps({"PROJECT": "demo", "DATE": "2026-12-01", **answers}), encoding="utf-8")
        return run(DEPLOY, "--lite", folder, a)

    def test_attach_writes_the_card_alone(self):
        for kind, repo, rc_want, made in (("empty", False, 0, CARD_DIRS + [CARD]),
                                          ("own", True, 0, CARD_DIRS[1:] + [CARD]),
                                          ("foreign", False, 1, []), ("deployed", False, 0, [])):
            with self.subTest(kind=kind):
                p = self.target(kind, repo)
                before = snap(p)
                rc, out = self.lite("--lite", p)
                self.assertEqual(rc, rc_want, out)
                self.assertEqual(changed(before, snap(p)), sorted(made), out)
                rc, out = self.lite("--lite", p)  # a second run writes nothing
                self.assertEqual(rc, rc_want, out)
                self.assertEqual(changed(before, snap(p)), sorted(made), out)

    def test_the_card_keeps_its_sizes(self):
        p = self.target("empty")
        self.assertEqual(self.lite("--lite", p)[0], 0)
        card = (p / CARD).read_bytes()
        desc = re.search(rb'^description: "(.*)"$', card, re.M).group(1)
        standing = card[card.index(b"## Standing lines"):]
        self.assertLessEqual(len(desc), 157)
        self.assertLessEqual(len(card), 1200)
        self.assertLessEqual(len(standing), 600)
        self.assertIn(b'vibecode/scale: "lite"', card)
        rc, out = self.lite("--lite-check", p)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"description: {len(desc)} B (cap 157)", out)

    def test_check_fails_over_a_cap(self):
        for what, grow in (("card", lambda p: (p / CARD).write_bytes((p / CARD).read_bytes().ljust(4097, b"x"))),
                           ("folder", lambda p: (p / CARD).with_name("more.md").write_bytes(b"x" * 21 * 1024))):
            with self.subTest(what=what):
                p = self.target("empty")
                self.lite("--lite", p)
                grow(p)
                rc, out = self.lite("--lite-check", p)
                self.assertEqual(rc, 1, out)
                self.assertIn(f"{what}: {4097 if what == 'card' else (p / CARD).stat().st_size + 21 * 1024} B", out)
                self.assertIn("OVER", out)

    def test_this_machine_only_excludes_it_once(self):
        for kind, folder, line in (("empty", "", "/.opencode/skills/this-project/"),
                                   ("sub", "sub", "/sub/.opencode/skills/this-project/"), ("ignored", "", None)):
            with self.subTest(kind=kind):
                p = self.target(kind, repo=True)
                (p / "start.txt").write_text("x\n", encoding="utf-8")
                git(p, "add", "-A")
                git(p, "commit", "-q", "-m", "start")
                exclude = p / ".git/info/exclude"
                old = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
                for _ in range(2):
                    rc, out = self.lite("--lite", p / folder, GIT="machine")
                    self.assertEqual(rc, 0, out)
                lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
                self.assertEqual([l for l in lines if "this-project" in l], [line] if line else [])
                self.assertEqual(git(p, "status", "--short"), "")
                before = snap(p)
                rc, out = self.lite("--lite-detach", p / folder)
                self.assertEqual(rc, 0, out)
                self.assertEqual((exclude.read_text(encoding="utf-8") if exclude.exists() else ""), old)
                gone = set(changed(before, snap(p))) - {".git/info/exclude"}
                self.assertEqual(gone, {f"{folder}/{x}".lstrip("/") for x in CARD_DIRS + [CARD]})

    def grow(self, kind, repo=False, **lite):
        """Attach lite, then a solo deploy whose answers name neither the project nor the idea."""
        p = self.target(kind, repo)
        self.assertEqual(self.lite("--lite", p, WHAT="A budget app for two.", **lite)[0], 0)
        card = (p / CARD).read_bytes()
        a = self.tmp / "solo.json"
        a.write_text(json.dumps({"SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                                 "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model"}),
                     encoding="utf-8")
        rc, out = run(DEPLOY, p, a)
        self.assertEqual(rc, 0, out)
        return p, card, out

    def test_growing_keeps_the_card_and_asks_nothing_twice(self):
        for source, idea in (("owner", '"A budget app for two."'),
                             ("inferred", '"(inferred from the folder) A budget app for two."')):
            with self.subTest(source=source):
                p, card, out = self.grow("empty", SOURCE=source)
                want = re.sub(rb"^- Work of several sessions.*\n", b"", card, flags=re.M)
                self.assertEqual((p / CARD).read_bytes(), want.replace(b'scale: "lite"', b'scale: "solo"'))
                self.assertIn(CARD, (p / "docs/PROMPTS.md").read_text(encoding="utf-8"))
                vision = (p / "docs/VISION.md").read_text(encoding="utf-8")
                self.assertIn("# demo: the vision", vision)
                self.assertIn(idea, vision)
                self.assertNotIn("⚠️", out)
                rc, docs = run(p / "tools/work/check-docs.py", cwd=p)  # the deployed budget holds over a card
                self.assertEqual(rc, 0, docs)
        rc, prompts = deploy(lambda q: (0, (q / "docs/PROMPTS.md").read_text(encoding="utf-8")))
        self.assertNotIn(CARD, prompts)

    def test_growing_over_an_own_agents_or_claude_md_warns(self):
        for kind, warn in (("own", "⚠️ your own AGENTS.md is kept"), ("claude", "no longer reads your CLAUDE.md")):
            with self.subTest(kind=kind):
                p, _, out = self.grow(kind)
                self.assertEqual((p / "CLAUDE.md").read_text(encoding="utf-8"), "# Mine too\n")
                self.assertEqual(len([l for l in out.splitlines() if l.startswith("⚠️")]), 1, out)
                self.assertIn(warn, out)
                if kind == "own":
                    self.assertEqual((p / "AGENTS.md").read_text(encoding="utf-8"), "# Mine\n")

    def test_growing_a_card_of_this_machine_only_brings_it_into_git(self):
        p, _, out = self.grow("sub", repo=True, GIT="machine")
        self.assertNotIn("this-project", (p / ".git/info/exclude").read_text(encoding="utf-8"))
        self.assertIn("lite card: removed /.opencode/skills/this-project/ from", out)
        self.assertIn(f"?? {CARD.split('/')[0]}/", git(p, "status", "--short", "--untracked-files=normal"))

    def test_a_foreign_card_is_never_detached(self):
        p = self.target("foreign")
        before = snap(p)
        rc, out = self.lite("--lite-detach", p)
        self.assertEqual(rc, 1, out)
        self.assertEqual(changed(before, snap(p)), [])


if __name__ == "__main__":
    unittest.main()
