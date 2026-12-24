"""The kit in the hidden folder of a project: where a role writes, by a tool and by the shell, and what moves `main` there. The project `shop` has the jobs `a`
and `b`, and `own`, a job on vibecode itself."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE, TABLE

RUN = """import { readFileSync } from "node:fs"
const [rules, table, lane] = await Promise.all(["outside.mjs", "git_guard.mjs", "lane.mjs"].map((f) => import(process.argv[2] + "/" + f)))
const { root, roles, rows } = JSON.parse(readFileSync(0, "utf8")), known = table.guarded(roles, ""), said = []
for (const { agent, batch, tool, input, dir } of rows) {
  const call = { tool, agent, input, session: batch ? lane.sessionIds(root, agent, batch)[0] : "ses_other", dir: async () => dir ?? root, chat: async () => agent === "build" }
  said.push(await rules.judge(known, { root, kit: "" }, call) || (tool === "shell" ? await table.judge(known, root, { ...call, ...input }) : ""))
}
console.log(JSON.stringify(said))"""
LANE, OURS = "{shop}/.vibecode/jobs/a", "{shop}/.vibecode"
ROWS = [  # (role, its job, the file it writes or its shell command, does it pass)
    ("builder", "a", LANE + "/app.py", True), ("builder", "a", LANE + "/opencode.json", True), ("builder", "a", OURS + "/.work/a/report.md", True),
    ("builder", "a", "{temp}/x.txt", True), ("builder", "a", OURS + "/jobs/b/app.py", False), ("builder", "a", OURS + "/.work/b/report.md", False),
    ("builder", "a", "{shop}/app.py", False), ("builder", "a", "{shop}/.git/config", False), ("builder", "a", "{shop}/opencode.json", False),
    ("builder", "a", OURS + "/docs/plan.md", False), ("builder", "a", OURS + "/tools/kit/kit.py", False), ("builder", "a", LANE + "/../../tools/kit/kit.py", False),
    ("builder", "a", "{home}/project/app.py", False), ("builder", "a", LANE + "/.git", True),
    ("builder", "own", OURS + "/jobs/own/tools/kit/kit.py", True), ("builder", "own", OURS + "/tools/kit/kit.py", False),
    ("reviewer", "a", LANE + "/app.py", False), ("reviewer", "a", OURS + "/.work/a/review-1.md", True),
    ("coordinator", "", OURS + "/.work/new/brief.md", True), ("coordinator", "", OURS + "/docs/plan.md", True), ("coordinator", "", "{shop}/app.py", False),
    ("coordinator", "", OURS + "/.work/kit/owner.json", False), ("coordinator", "", LANE + "/app.py", False),
    ("build", "", "{shop}/app.py", True), ("build", "", OURS + "/tools/kit/kit.py", False),
    ("builder", "a", ("echo x > app.py", LANE), True), ("builder", "a", ("rm app.py", LANE), True), ("builder", "a", ("git restore app.py", LANE), True),
    ("builder", "a", ('echo x > "{shop}/app.py"', LANE), False), ("builder", "a", ('rm "{shop}/app.py"', LANE), False),
    ("builder", "a", ('rm "' + OURS + '/jobs/b/app.py"', LANE), False), ("builder", "a", ('git -C "{shop}" restore app.py', LANE), False),
    ("builder", "a", ("ls > /dev/null 2>&1", LANE), True), ("builder", "a", ("ls > $null", LANE), True), ("builder", "a", ("Remove-Item env:FOO", LANE), True),
    ("builder", "a", ('cp app.py "{home}/x.py"', LANE), False), ("builder", "a", ('$d = "{shop}"; Set-Content "$d/app.py" x', LANE), False),
]


class Hidden(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.box = Path(box.name).resolve()
        self.shop, self.temp, self.away = self.box / "shop", self.box / "temp", self.box / "home"
        self.top = self.shop / ".vibecode"
        for at in (self.top, self.temp, self.away):
            at.mkdir(parents=True)
        for at, files in ((self.shop, {"app.py": "x\n", ".gitignore": "/.vibecode/\n"}), (self.top, {".gitignore": "/jobs/\n/.work/\n", "docs/plan.md": "x\n"})):
            self.git(at, "init", "-q", "-b", "main")
            for name, text in files.items():
                self.put(at / name, text)
        shutil.copytree(GUARD, self.top / "tools/kit/guard", ignore=shutil.ignore_patterns("tests"))
        for at in (self.shop, self.top):
            self.git(at, "add", "-A")
            self.git(at, "commit", "-q", "-m", "first")
        for of, name in ((self.shop, "a"), (self.shop, "b"), (self.top, "own")):
            self.git(of, "worktree", "add", "-q", "--detach", str(self.top / "jobs" / name))
            self.put(self.top / ".work" / name / "batch.json", json.dumps({"id": name, "tree": str(self.top / "jobs" / name)}))

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def git(self, at, *words, code=0, **env):
        done = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-C", str(at), *words], capture_output=True, text=True,
                              env={**os.environ, **env})
        self.assertEqual(done.returncode != 0, code != 0, done.stdout + done.stderr)
        return (done.stdout if not code else done.stderr).strip()

    def judge(self, rows):
        temp = {name: str(self.temp) for name in ("TEMP", "TMP", "TMPDIR")}
        self.put(self.box / "run.mjs", RUN)
        done = subprocess.run([NODE, str(self.box / "run.mjs"), (self.top / "tools/kit/guard").as_uri()], capture_output=True, text=True, encoding="utf-8", timeout=300,
                              env={**os.environ, **temp}, input=json.dumps({"root": str(self.top), "roles": str(TABLE), "rows": list(rows)}))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_role_writes_in_its_own_places_alone(self):
        def full(text):
            for name, at in (("shop", self.shop), ("temp", self.temp), ("home", self.away)):
                text = text.replace(f"{{{name}}}", at.as_posix())
            return text
        rows = [{"agent": who, "batch": job, **({"tool": "edit", "input": {"path": full(what)}} if isinstance(what, str) else
                                                {"tool": "shell", "input": {"command": full(what[0]), "workdir": full(what[1])}})} for who, job, what, _ in ROWS]
        said = self.judge(rows)
        self.assertEqual([(*row[:3], why) for row, why in zip(ROWS, said) if (why == "") != row[3]], [])

    def test_only_docs_reach_main_of_the_hidden_folder_by_hand(self):
        subprocess.run([NODE, str(self.top / "tools/kit/guard/main_hook.mjs"), "install", str(self.top)], check=True, capture_output=True)
        guard, was = self.top / "tools/kit/guard/outside.mjs", self.git(self.top, "rev-parse", "main")
        lane = self.top / "jobs/own"  # on no branch: a script moves `main` onto a commit that nobody has read
        self.put(lane / "tools/kit/guard/outside.mjs", "broken")
        self.git(lane, "commit", "-q", "-am", "work")
        onto = "import subprocess, sys; sys.exit(subprocess.run(['git', '-C', *sys.argv[1:]]).returncode)"
        done = subprocess.run([sys.executable, "-I", "-c", onto, str(self.top), "update-ref", "refs/heads/main", self.git(lane, "rev-parse", "HEAD")], capture_output=True, text=True)
        self.assertIn("kit own", done.stderr)
        self.assertEqual(self.git(self.top, "rev-parse", "main"), was)
        self.put(guard, "broken")
        self.assertIn("kit own", self.git(self.top, "commit", "-q", "-am", "by hand", code=1))
        self.git(self.top, "commit", "-q", "-am", "a landing", VIBECODE_MAIN="1")
        self.git(self.top, "revert", "--no-edit", "HEAD")  # a landed guard that does not load goes back without the kit
        self.assertEqual(self.git(self.top, "diff", "--name-only", was, "main"), "")
        self.put(self.top / "docs/plan.md", "y\n")
        self.git(self.top, "commit", "-q", "-am", "a plan")
        self.put(self.top / ".kit/kit.json", '{"engine": "x", "docs_folder": "notes/kit"}')
        self.git(self.top, "add", ".kit"), self.git(self.top, "commit", "-q", "-m", "a landing", VIBECODE_MAIN="1")
        self.put(self.top / "notes/kit/plan.md", "y\n")
        self.git(self.top, "add", "notes"), self.git(self.top, "commit", "-q", "-m", "a plan in the project's own docs folder")
        self.put(self.top / "docs/plan.md", "z\n")
        self.git(self.top, "commit", "-q", "-am", "no docs any more", code=1)

    def test_no_word_of_git_from_outside_changes_what_docs_are(self):
        """`git --literal-pathspecs commit` hands that on to its hooks: each commit that the kit itself made of the docs was refused."""
        subprocess.run([NODE, str(self.top / "tools/kit/guard/main_hook.mjs"), "install", str(self.top)], check=True, capture_output=True)
        code = self.git(self.top, "rev-parse", "main:tools/kit/guard/outside.mjs")
        for n, name in enumerate(("", "GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS")):
            more = {name: "1"} if name else {}
            with self.subTest(set=name):
                self.put(self.top / "docs/plan.md", f"{n}\n")
                self.git(self.top, "commit", "-q", "-am", "a plan", **more)
                self.git(self.top, "switch", "-q", "-c", f"pass-{n}")
                self.put(self.top / f"docs/pass-{n}.md", "x\n")
                self.git(self.top, "add", "docs"), self.git(self.top, "commit", "-q", "-m", "a pass")
                self.git(self.top, "switch", "-q", "main")
                self.git(self.top, "merge", "-q", "--no-ff", "-m", "docs alone", f"pass-{n}", **more)
                for path in "tools/kit/new.mjs", "DOCS/new.mjs":  # the second is no docs folder, whatever its letters
                    self.put(self.top / "docs/plan.md", f"{n} {path}\n")
                    self.git(self.top, "add", "docs"), self.git(self.top, "update-index", "--add", "--cacheinfo", f"100644,{code},{path}")
                    self.assertIn("more than the docs", self.git(self.top, "commit", "-q", "-m", "and code", code=1, **more))
                    side = self.git(self.top, "commit-tree", self.git(self.top, "write-tree"), "-p", "main", "-m", "on a side")
                    self.git(self.top, "reset", "-q", "--hard")
                    both = self.git(self.top, "commit-tree", f"{side}^{{tree}}", "-p", "main", "-p", side, "-m", "a merge with code")
                    self.assertIn("a merge that changes more", self.git(self.top, "update-ref", "refs/heads/main", both, code=1, **more))


if __name__ == "__main__":
    unittest.main()
