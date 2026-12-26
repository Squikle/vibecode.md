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
    ("builder", "a", (f"Remove-Item -Recurse -Force '{LANE}/__pycache__' -ErrorAction SilentlyContinue", OURS), True), ("builder", "a", (f"rm '{LANE}/x.py' -ea Ignore", "{shop}"), True),
    ("builder", "a", (f"New-Item '{LANE}/a' -WarningAction Stop -ErrorAction 'SilentlyContinue'", OURS), True),
    ("builder", "a", ("rm x.py -ErrorAction \"{shop}/app.py\"", LANE), False), ("builder", "a", ("rm -ea Stop '{shop}/app.py'", LANE), False),
    ("builder", "a", ("ls | tee -ia '{shop}/stop'", LANE), False), ("builder", "a", ("cd '{shop}'; ls | tee -ia stop", LANE), False),
    # what a refusal sends the owner to: "say it in your own `build` chat"
    *[("build", "", (c, OURS), True) for c in (f"git -C '{OURS}' stash push -u -- .kit .opencode", "git remote set-url origin https://git.example/shop.git", "git config pull.rebase false")],
    ("builder", "a", ('cp app.py "{home}/x.py"', LANE), False), ("builder", "a", ('$d = "{shop}"; Set-Content "$d/app.py" x', LANE), False),
]

RULE = "an AGENTS.md or CLAUDE.md is in it, and OpenCode gives such a file to each role that reads a file beside it, so it is a rule and no doc"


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

    def test_what_a_refusal_names_as_the_way_is_one(self):
        """For some settings the `build` chat refused with "ask for it in the `build` chat", and a bare yes there says nothing."""
        ask = lambda agent, *commands: self.judge({"agent": agent, "batch": "", "tool": "shell", "input": {"command": c}, "dir": str(self.top)} for c in commands)
        sets = [f"git config {x}" for x in ("pull.rebase false", "branch.main.remote origin", "--unset fetch.prune", "safe.directory /x", "core.longpaths true", "credential.helper x", "alias.co checkout")]
        for command, role, his in zip(sets, ask("coordinator", *sets), ask("build", *sets), strict=True):
            with self.subTest(command):
                self.assertEqual("own `build` chat" in role, not his, role)
                self.assertNotIn("`build` chat", his)
        said, model = ask("coordinator", "python tools/kit/kit.py gate take-over --yes", "python tools/kit/kit.py owner model opus work/x")
        self.assertEqual(ask("build", said.partition(" chat: run ")[2] or "none"), [""], said)
        self.assertNotRegex(model or "--words", "--words|owner set")  # `kit owner model` takes none

    def test_a_role_writes_in_its_own_places_alone(self):
        away = self.away if os.name == "nt" else Path("/home/someone")  # only named: the box may lie in /tmp, and there each role writes
        def full(text):
            for name, at in (("shop", self.shop), ("temp", self.temp), ("home", away)):
                text = text.replace(f"{{{name}}}", at.as_posix())
            return text
        rows = [{"agent": who, "batch": job, **({"tool": "edit", "input": {"path": full(what)}} if isinstance(what, str) else
                                                {"tool": "shell", "input": {"command": full(what[0]), "workdir": full(what[1])}})} for who, job, what, _ in ROWS]
        said = self.judge(rows)
        self.assertEqual([(*row[:3], why) for row, why in zip(ROWS, said) if (why == "") != row[3]], [])

    def test_a_folder_of_hooks_that_other_projects_share_is_not_the_kits(self):
        """The owner's git has a global `core.hooksPath`: v3.0.0 wrote its hooks in there, and refused a merge in every project of theirs."""
        shared, globals_ = self.box / "my hooks", self.box / "gitconfig"
        self.put(globals_, f'[core]\n\thooksPath = "{shared.as_posix()}"\n'), self.put(self.top / ".kit/kit.json", '{"mails": "noreply"}')
        env = {"GIT_CONFIG_GLOBAL": str(globals_), "GIT_CONFIG_NOSYSTEM": "1"}
        his, kits = {"pre-commit": "#!/bin/sh\n# his, names tools/kit/guard/main_hook.mjs\n", "commit-msg": "#!/bin/sh\n# his\n"}, ("reference-transaction", "pre-push", "pre-commit")
        there = lambda: {at.name: at.read_text(encoding="utf-8") for at in shared.iterdir()}  # noqa: E731

        def node(code, *words):
            done = subprocess.run([NODE, "--input-type=module", "-e", code, (self.top / "tools/kit/guard").as_uri(), *map(str, words)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, **env})
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.strip()
        start = lambda at: node('const g = await import(process.argv[1] + "/git_guard.mjs"); console.log(g.start(process.argv[2]))', at)  # noqa: E731
        texts = json.loads(node('console.log(JSON.stringify((await import(process.argv[1] + "/main_hook.mjs")).TEXT))'))
        lines = texts["pre-push"].replace("exit 0", "exit 0  # his line")
        for what, stands, want in (
                ("his own alone", his, his), ("no such folder", None, None),
                ("the kit wrote its three", {**his, **texts, "pre-commit.main-chained": his["pre-commit"]}, his),
                ("with lines of his in one", {**texts, "pre-push": lines, "commit-msg": his["commit-msg"]}, {"pre-push.kit-removed": lines, "commit-msg": his["commit-msg"]}),
                ("the older kit's was there first", {**texts, "pre-push.older-kit": "#!/bin/sh\n# vibecode-main-guard\n", "pre-push.main-chained": his["pre-commit"]},
                 {"pre-push": "#!/bin/sh\n# vibecode-main-guard\n", "pre-push.main-chained": his["pre-commit"]})):
            with self.subTest(what):
                shutil.rmtree(shared, True)
                subprocess.run(["git", "-C", str(self.top), "config", "--unset", "core.hooksPath"])
                for name in kits:
                    (self.top / ".git/hooks" / name).unlink(missing_ok=True)
                for name, text in (stands or {}).items():
                    self.put(shared / name, text), (shared / name).chmod(0o755)
                said = start(self.top)
                self.assertEqual(there() if shared.exists() else None, want, said)
                self.assertIn(f'git -C "{self.shop}" config core.hooksPath "{(self.shop / ".git/hooks").as_posix()}"', said)  # the project's own git is the owner's to change
                self.assertIn("a private mail is not held back", said)
                self.assertEqual("kept as pre-push.kit-removed" in said, "pre-push.kit-removed" in (want or {}), said)
                self.assertEqual(subprocess.run(["git", "-C", str(self.shop), "config", "--local", "core.hooksPath"], capture_output=True, text=True).stdout, "")
                self.assertEqual([(self.top / ".git/hooks" / name).is_file() for name in kits], [True] * 3)
                other = Path(tempfile.mkdtemp(dir=self.box))
                self.git(other, "init", "-q", "-b", "main", **env)
                self.git(other, "commit", "-q", "--allow-empty", "-m", "a", **env), self.git(other, "checkout", "-q", "-b", "x", **env)
                self.put(other / "app.py", "x\n"), self.git(other, "add", "-A", **env), self.git(other, "commit", "-q", "-m", "b", **env)
                self.git(other, "checkout", "-q", "main", **env), self.git(other, "merge", "-q", "--no-ff", "--no-edit", "x", **env)
                self.put(self.top / "tools/kit/guard/outside.mjs", "broken")  # the hidden folder keeps its guard, in a job of it too
                self.assertIn("kit own", self.git(self.top, "commit", "-q", "-am", "by hand", code=1, **env))
                self.git(self.top, "checkout", "-q", "--", "tools/kit/guard/outside.mjs", **env)
                self.assertNotIn("installed", start(self.top))
        subprocess.run(["git", "-C", str(self.top), "config", "--unset", "core.hooksPath"]), self.put(globals_, "[core]\n\thooksPath = .githooks\n")
        start(self.top)  # one in every project's own files: the kit's folder keeps its own here too
        self.assertEqual((Path(self.git(self.top, "config", "core.hooksPath", **env)), (self.top / ".githooks").exists()), (self.top / ".git/hooks", False))
        moved = self.box / "moved"
        self.shop.rename(moved)  # the way to its hooks is written out whole: the next start writes it anew
        self.top = moved / ".vibecode"
        start(self.top)
        self.assertEqual(Path(self.git(self.top, "config", "core.hooksPath", **env)), self.top / ".git/hooks")
        first, self.top = self.top, self.box / "copy/.vibecode"
        shutil.copytree(moved, self.top.parent), start(self.top), (self.top / ".kit/kit.json").unlink()  # the copy still names the hooks of the first one: they stay
        self.assertEqual([(at / ".git/hooks" / name).is_file() for at in (first, self.top) for name in kits], [True] * 6)
        self.put(globals_, f'[core]\n\thooksPath = "{shared.as_posix()}"\n'), shutil.rmtree(shared, True)
        for name, text in {**texts, **his, "pre-push": texts["pre-push"], "pre-push.main-chained": his["pre-commit"]}.items():
            self.put(shared / name, text)
        start(self.top)  # another project, still on v3.0.0, wrote them again: this one has its own folder by now, and looks all the same
        self.assertEqual(there(), {**his, "pre-push": his["pre-commit"]})
        self.git(self.top, "config", "--unset", "core.hooksPath"), shutil.rmtree(self.top / ".git/hooks")
        (shared / "pre-push").unlink(), (shared / "pre-push").mkdir()  # it cannot be read: no reason to leave the hidden folder without its guard
        self.assertIn("may still stand in", start(self.top))
        self.assertEqual([(self.top / ".git/hooks" / name).is_file() for name in kits], [True] * 3)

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
        def merges(name, file, **more):
            self.git(self.top, "switch", "-q", "-c", name), self.put(self.top / file, "x\n")
            self.git(self.top, "add", file), self.git(self.top, "commit", "-q", "-m", name), self.git(self.top, "switch", "-q", "main")
            return self.git(self.top, "merge", "-q", "--no-ff", "-m", name, name, **more)
        merges("a-pass", "notes/kit/b.md")
        self.assertIn("a merge that changes more than `notes/kit`", merges("no-pass", "docs/b.md", code=1))
        self.git(self.top, "merge", "--abort")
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

    def test_a_rule_file_among_the_docs_goes_by_a_job(self):
        """OpenCode gives it to each role that reads a file beside it, so a commit of the docs could tell the reviewer to skip its review."""
        subprocess.run([NODE, str(self.top / "tools/kit/guard/main_hook.mjs"), "install", str(self.top)], check=True, capture_output=True)
        text = self.git(self.top, "rev-parse", "main:docs/plan.md")
        for path in "docs/AGENTS.md", "docs/deep/agents.MD", "docs/CLAUDE.md", "docs/a b/Claude.md":
            with self.subTest(path):
                self.git(self.top, "update-index", "--add", "--cacheinfo", f"100644,{text},{path}")
                said = self.git(self.top, "commit", "-q", "-m", "a plan", code=1)
                self.assertRegex(said, f"moves to [0-9a-f]+: {RULE}; fix: take it out of this commit, the other docs may go by hand, and change it by a job, `kit own <id>`(\n|$)")
                side = self.git(self.top, "commit-tree", self.git(self.top, "write-tree"), "-p", "main", "-m", "on a side")
                self.git(self.top, "reset", "-q", "--hard")
                both = self.git(self.top, "commit-tree", f"{side}^{{tree}}", "-p", "main", "-p", side, "-m", "a merge of docs")
                self.assertRegex(self.git(self.top, "update-ref", "refs/heads/main", both, code=1), f"moves to {both}: {RULE}; fix: merge it by `kit merge` out of a job, `kit own <id>`(\n|$)")
        self.git(self.top, "update-index", "--add", "--cacheinfo", f"100644,{text},docs/about-AGENTS.md")
        self.git(self.top, "commit", "-q", "-m", "a doc about them")


if __name__ == "__main__":
    unittest.main()
