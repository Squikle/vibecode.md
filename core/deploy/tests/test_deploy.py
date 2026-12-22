"""`kit deploy` and `kit status`, from a made-up kit into a scratch project with the fake engine. `kit start` and `kit ready`
are stubs that do the least the real ones do."""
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

CORE = Path(__file__).resolve().parents[2]
GUARD = 'import {{ word }} from "./word.mjs"\nexport default {{ id: "{0}", async setup() {{ word() }} }}\n'
THROWS = "export const word = () => { throw new Error('no table') }\n"
ROLES = """import json, common
def main(argv):
    roles = json.loads((common.HERE / "roles/roles.json").read_text())["roles"]
    print("ROLES", len(common.engine().write_agents(roles)), "written")
    if common.write.__module__ == "common":  # as the real one: a role that is gone, and only the kit's own file
        for at in (common.root() / ".fake/agents").glob("*.json"):
            if at.stem not in roles and not common.engine().foreign_agents([at.stem]):
                at.unlink()
    return 0
"""
BRANCH = """import json, sys, common
def main(argv):
    top, folder = common.main_tree(), common.work() / argv[1]
    if argv[0] == "ready" and top.with_name("red").exists():
        print("gate: stand-in refuses", file=sys.stderr)
        return 1
    with open(top.with_name("calls.txt"), "a") as calls:
        calls.write(" ".join(argv[:2] + argv[-1:]) + "\\n")
    if argv[0] == "start":
        lane = top.with_name(top.name + "-wt") / argv[1]
        common.git("worktree", "add", "-q", "-b", argv[1], lane, "main")
        common.write(folder / "batch.json", {"tree": lane.as_posix()})
    return 0
"""


def git(at, *args):
    return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=at, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def commit(at, text="x"):
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", text)


class Deploy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        top = Path(temp.name).resolve()
        self.kit, self.main = top / "the kit", top / "pro ject"
        self.kit.mkdir(), self.main.mkdir()
        git(self.kit, "init", "-q", "-b", "main")
        for name in ("kit.py", "common.py", "selftest.py", "VERSION", "engine/fake.py", "engine/said.py", "deploy/stub.js",
                     *(f"deploy/{at.name}" for at in (CORE / "deploy").glob("*.py"))):
            put(self.kit / "core" / name, (CORE / name).read_bytes().decode("utf-8"))
        put(self.kit / ".gitignore", "__pycache__/\n")
        put(self.kit / "core/VERSION", "0.1.0\n")
        put(self.kit / "core/engine/tests/test_a.py", "never copied\n")
        put(self.kit / "core/guard/word.mjs", "export const word = () => {}\n")
        for name in ("git-guard", "outside", "alarm"):
            put(self.kit / f"core/guard/{name}.js", GUARD.format(name))
        put(self.kit / "core/roles/roles.json", '{"roles": {"builder": {"text": "é"}}}\n')
        put(self.kit / "core/roles/cli.py", ROLES)
        put(self.kit / "core/branch/cli.py", BRANCH)
        commit(self.kit)
        git(self.main, "init", "-q", "-b", "main")
        put(self.main / ".kit/kit.json", '{"engine": "fake"}\n')
        put(self.main / "his.txt", "one\n")
        commit(self.main)

    def run_kit(self, *argv, code=0, env=None, at=None):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(at or self.kit / "core/kit.py"), *map(str, argv)],
                              cwd=self.main.parent, capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout.strip() if code == 0 else (done.stdout + done.stderr).strip()

    def deploy(self, *argv, **more):
        return self.run_kit("deploy", self.main, *argv, **more)

    def dirt(self):
        return git(self.main, "status", "--porcelain")

    def change_kit(self, path, text):
        put(self.kit / "core" / path, text) if text is not None else (self.kit / "core" / path).unlink()
        commit(self.kit, f"Change {path}")
        return git(self.kit, "rev-parse", "HEAD")

    def test_what_the_agent_files_warn_of(self):
        put(self.kit / "core/roles/cli.py", ROLES.replace('== "common":  # as', '== "common":\n        print("kit: no such effort", file=__import__("sys").stderr)  # as'))
        commit(self.kit)
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.kit / "core/kit.py"), "deploy", str(self.main)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((done.returncode, done.stderr.count("kit: no such effort")), (0, 1), done.stderr)

    def test_first_deploy(self):
        put(self.main / "his.txt", "his open edit\n")
        put(self.main / "new.txt", "staged by him\n")
        git(self.main, "add", "new.txt")
        mine = self.dirt()
        self.assertRegex(self.deploy("--dry-run"), r"^WOULD DEPLOY 0\.1\.0 to .*pro ject: \d+ files$")
        self.assertEqual((self.dirt(), (self.main / "tools").exists()), (mine, False))
        self.assertRegex(self.deploy(), r"^DEPLOYED 0\.1\.0 to .*pro ject: \d+ files$")
        self.assertEqual(self.dirt(), mine)
        got = git(self.main, "show", "--name-only", "--format=", "HEAD").splitlines()
        for path in ("tools/kit/kit.py", "tools/kit/manifest.json", ".fake/plugins/outside.js", ".fake/agents/builder.json",
                     ".gitignore", ".kit/ci.json"):
            self.assertIn(path, got)
        self.assertFalse([p for p in got if "tests" in p or p in ("his.txt", "new.txt", ".kit/kit.json")])
        head = git(self.main, "rev-parse", "HEAD")
        self.assertEqual((self.deploy(), self.run_kit("status", self.main)), ("KIT 0.1.0 in sync",) * 2)
        self.assertEqual((git(self.main, "rev-parse", "HEAD"), self.dirt()), (head, mine))

    def test_an_empty_repository_gets_its_first_commit(self):
        self.main = self.main.with_name("empty")
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        put(self.main / ".kit/kit.json", '{"engine": "fake"}\n')
        self.deploy()
        self.assertEqual(self.dirt(), "?? .kit/kit.json")

    def test_refused_before_a_byte_is_written(self):
        def tool(name, says):  # in place of the real one, first on the path
            folder = self.main.with_name(f"no {name}")
            put(folder / f"{name}.py", f"print({says!r})\n")
            if sys.platform == "win32":
                put(folder / f"{name}.bat", f'@"{sys.executable}" -I "%~dp0{name}.py"\r\n')
            else:
                put(folder / name, f'#!/bin/sh\nexec "{sys.executable}" -I "$0.py"\n')
                (folder / name).chmod(0o755)
            return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}
        python = "python" if sys.platform == "win32" else "python3"
        for what, env, path, text, words in (
                ("a store stub", tool(python, "Python was not found"), None, None, "not Python 3.10"),
                ("his file in the kit's folder", None, "tools/kit/kit.py", "his\n", "in its way: tools/kit/kit.py"),
                ("his plugin", None, ".fake/plugins/outside.js", "his\n", "in its way: .fake/plugins/outside.js"),
                ("his agent", None, ".fake/agents/builder.json", "{}\n", "in its way: .fake/agents/builder.json"),
                ("open edits in .gitignore", None, ".gitignore", "his\n", "open edits in .gitignore"),
                ("his file the core has no use for", None, "tools/kit/notes.md", "his\n", "in its way: tools/kit/notes.md"),
                ("his manifest", None, "tools/kit/manifest.json", "{}\n", "in its way: tools/kit/manifest.json"),
                ("a file for a folder", None, "tools/kit/guard", "his\n", "in its way: tools/kit/guard"),
                ("a file for the first folder", None, "tools", "his\n", "in its way: tools")):
            with self.subTest(what=what):
                if path:
                    put(self.main / path, text)
                before = self.dirt()
                self.assertIn(words, self.deploy(code=2 if env else 1, env=env))
                self.assertEqual((self.dirt(), (self.main / ".work").exists()), (before, False))
                if path:
                    self.assertEqual((self.main / path).read_text(), text)
                    (self.main / path).unlink()
                    shutil.rmtree(self.main / "tools", ignore_errors=True)
        away = self.main.with_name("away")
        for path in ("tools/kit", ".fake/plugins"):
            with self.subTest(link=path):
                shutil.rmtree(self.main / path, ignore_errors=True)
                away.mkdir(exist_ok=True), (self.main / path).parent.mkdir(exist_ok=True)
                self.link(away, self.main / path)
                self.assertIn(f"in its way: {path}", self.deploy(code=1))
                self.assertEqual(os.listdir(away), [])
                os.rmdir(self.main / path) if sys.platform == "win32" else (self.main / path).unlink()
        git(self.main, "switch", "-q", "-c", "side")
        put(self.main / "b.txt", "x\n"), commit(self.main)
        git(self.main, "switch", "-q", "main")
        git(self.main, "merge", "-q", "--no-ff", "--no-commit", "side")
        self.assertIn("a merge is open", self.deploy(code=1))
        self.assertFalse((self.main / "tools/kit").exists())
        git(self.main, "merge", "--abort")
        for what, path, text, words in (
                ("a guard with a broken import", "guard/word.mjs", "export const other = 1\n", "guard alarm"),
                ("a guard that ends the program", "guard/git-guard.js", "process.exit(0)\n", "guard git-guard: it ends"),
                ("a guard of another name", "guard/outside.js", GUARD.format("inside"), "guard outside"),
                ("a guard that throws in setup", "guard/word.mjs", THROWS, "guard alarm: no table"),
                ("no guard", "guard/outside.js", None, "no guard outside")):
            with self.subTest(what=what):
                good = git(self.kit, "rev-parse", "HEAD")
                self.change_kit(path, text)
                self.assertIn(words, self.deploy(code=1))
                self.assertEqual((self.dirt(), (self.main / ".work").exists()), ("", False))
                git(self.kit, "reset", "-q", "--hard", good)
        git(self.main, "switch", "-q", "-c", "other")
        for project, code, words in ((self.main, 1, "no worktree"), (self.main / ".kit", 2, "not the top"),
                                     (self.main.parent, 1, "in no git repository")):
            with self.subTest(project=project):
                self.assertIn(words, self.run_kit("deploy", project, code=code))

    def test_an_old_git_is_refused(self):
        sys.path[:0] = [str(CORE)]
        from unittest import mock

        import common
        from deploy import deploy
        for said, old in (("git version 2.37.9", True), ("git version 1.99", True), ("git version 2.38.0.windows.1", False)):
            with self.subTest(said=said), mock.patch.object(common, "git", return_value=said):
                with self.assertRaisesRegex(common.Refused, "compose a merge" if old else "Python 3.10"), \
                        mock.patch.object(shutil, "which", return_value=None):
                    deploy._tools(None, {})

    def test_a_later_one_is_a_batch(self):
        self.deploy()
        first = git(self.kit, "rev-parse", "HEAD")
        old = git(self.main, "rev-parse", "main")
        put(self.kit / "core/guard/alarm.js", GUARD.format("alarm") + "// new\n")
        put(self.kit / "core/roles/roles.json", '{"roles": {"builder": {"text": "é"}, "reviewer": {"text": "new"}}}\n')
        (self.kit / "core/selftest.py").unlink()
        sha = self.change_kit("guard/fresh.js", GUARD.format("fresh"))
        self.assertEqual(self.run_kit("status", self.main), f"KIT 0.1.0 behind 0.1.0-{sha[:7]}")
        name = f"kit-0.1.0-{sha[:7]}"
        put(self.main.with_name("red"), "")
        self.assertIn("stand-in refuses", self.deploy(code=1))
        self.main.with_name("red").unlink()
        for _ in range(2):  # the second run finds the open batch
            self.assertRegex(self.deploy(), rf"^DEPLOYED 0\.1\.0 to .*: \d+ files, batch {name}$")
        self.assertEqual(self.main.with_name("calls.txt").read_text().splitlines(),
                         [f"start {name} --no-spawn", f"ready {name} {name}", f"ready {name} {name}"])
        lane = self.main.with_name("pro ject-wt") / name
        self.assertEqual((git(self.main, "rev-parse", "main"), git(lane, "status", "--porcelain")), (old, ""))
        self.assertEqual(git(lane, "rev-list", "--count", "main..HEAD"), "1")
        self.assertEqual(git(lane, "diff", "--name-status", "main", "HEAD").split("\n"), [
            "A\t.fake/agents/reviewer.json", "A\t.fake/plugins/fresh.js", "M\ttools/kit/guard/alarm.js",
            "A\ttools/kit/guard/fresh.js", "M\ttools/kit/manifest.json", "M\ttools/kit/roles/roles.json",
            "D\ttools/kit/selftest.py"])
        report = (self.main / ".work" / name / "report.md").read_text(encoding="utf-8")
        self.assertIn("Change guard/fresh.js", report)
        self.assertNotIn("Taken back:", report)
        for heading in ("## What changed", "## Try", "## Removed tests"):
            self.assertIn(f"\n{heading}\n", report)
        self.assertEqual(self.run_kit("status", lane), "KIT 0.1.0 in sync")  # proven before it is merged
        put(lane / "tools/kit/guard/alarm.js", GUARD.format("alarm") + "// weaker\n")
        forged = json.loads((lane / "tools/kit/manifest.json").read_text())
        forged["files"]["guard/alarm.js"] = hashlib.sha256((lane / "tools/kit/guard/alarm.js").read_bytes()).hexdigest()
        put(lane / "tools/kit/manifest.json", json.dumps(forged))
        commit(lane)
        self.assertEqual(self.run_kit("status", lane), f"KIT 0.1.0 not proven: its files are not those of {sha[:7]}")
        git(lane, "reset", "-q", "--hard", "HEAD~1")
        # Merged and dropped; then back to the first one, and forth again under a new name.
        for back, batch, stands in ((["--from", first], f"kit-0.1.0-{first[:7]}", False), ([], f"{name}-2", True),
                                    (["--from", first], f"kit-0.1.0-{first[:7]}-2", True)):
            git(self.main, "merge", "-q", "--ff-only", git(lane, "rev-parse", "HEAD"))
            if not stands:  # merged, and its lane may still be there
                git(self.main, "worktree", "remove", "--force", str(lane))
            self.assertRegex(self.deploy(*back), f", batch {batch}$")
            lane = self.main.with_name("pro ject-wt") / batch
            self.assertEqual(git(lane, "rev-list", "--count", "main..HEAD"), "1")
            self.assertEqual((lane / ".fake/plugins/fresh.js").exists(), not back)
        report = (self.main / ".work" / f"kit-0.1.0-{first[:7]}" / "report.md").read_text(encoding="utf-8")
        self.assertRegex(report, r"- nothing new\n\nTaken back:\n- \w+ Change guard/fresh.js\n")
        self.assertIn("batch.json", os.listdir(self.main / ".work" / f"{name}-2"))

    def test_the_file_of_a_role_that_is_gone(self):
        """`kit roles gen` takes it away, and that is committed; what someone else deleted is not, and stays deleted."""
        agents = self.main / ".fake/agents"
        judge, his = agents / "judge.json", agents / "his.json"

        def old():
            put(judge, '{"text": "a role of an older kit"}\n'), put(his, '{"by": "him"}\n')
            commit(self.main)

        def took(at):
            return [x for x in git(at, "show", "--name-status", "--format=", "HEAD").splitlines() if x[0] == "D"]
        want = ["D\t.fake/agents/judge.json"]
        old(), his.unlink()
        self.deploy()
        self.assertEqual((took(self.main), self.dirt(), his.exists()), (want, "D .fake/agents/his.json", False))
        old()
        sha = self.change_kit("VERSION", "0.2.0\n")
        self.deploy()
        lane = self.main.with_name("pro ject-wt") / f"kit-0.2.0-{sha[:7]}"
        self.assertEqual((took(lane), git(lane, "status", "--porcelain")), (want, ""))
        git(lane, "reset", "-q", "--mixed", "HEAD~1")  # killed before its commit
        (lane / ".fake/agents/his.json").unlink()
        self.deploy()
        self.assertEqual((took(lane), git(lane, "status", "--porcelain")), (want, "D .fake/agents/his.json"))

    def test_main_in_a_second_worktree(self):
        """`.work/` lies in the first one, on a branch that knows nothing of the kit."""
        first = self.main
        git(first, "switch", "-q", "-c", "other")
        self.main = first.with_name("second")
        git(first, "worktree", "add", "-q", str(self.main), "main")
        for _ in range(2):
            self.deploy()
            self.assertEqual((self.dirt(), git(first, "status", "--porcelain")), ("", ""))
        self.assertTrue((first / ".work/kit/source.json").is_file())
        self.assertIn(".work/", (self.main / ".gitignore").read_text().splitlines())

    def test_status_names_what_does_not_fit(self):
        self.deploy()
        first = git(self.kit, "rev-parse", "HEAD")
        source = self.main / ".work/kit/source.json"
        kit_py = self.main / "tools/kit/kit.py"
        text, manifest = kit_py.read_text(encoding="utf-8"), (self.main / "tools/kit/manifest.json").read_text()
        copy = self.main / "tools/kit/kit.py"

        def world(**more):
            put(self.main / ".work/kit/fake.json", json.dumps(more))
        for what, act, undo, code, want in (
                ("CRLF is no edit", lambda: put(kit_py, text.replace("\n", "\r\n")), lambda: put(kit_py, text), 0, "KIT 0.1.0 in sync"),
                ("an edit", lambda: put(kit_py, text + "#\n"), lambda: put(kit_py, text), 1, "KIT edited: tools/kit/kit.py"),
                ("a new file", lambda: put(kit_py.with_name("x.py"), ""), kit_py.with_name("x.py").unlink, 1, "KIT edited: tools/kit/x.py"),
                ("no stub", (self.main / ".fake/plugins/alarm.js").unlink, lambda: git(self.main, "checkout", ".fake"), 1,
                 "KIT edited: .fake/plugins/alarm.js"),
                ("no agent file", (self.main / ".fake/agents/builder.json").unlink, lambda: git(self.main, "checkout", ".fake"), 1,
                 "KIT edited: .fake/agents/builder.json"),
                ("an agent file without its limits", lambda: put(self.main / ".fake/agents/builder.json", "{}"),
                 lambda: git(self.main, "checkout", ".fake"), 1, "KIT edited: .fake/agents/builder.json"),
                ("a guard not loaded", lambda: world(guards=["outside"]), world, 1, "KIT 0.1.0 in sync\nKIT guard not loaded: outside"),
                ("no kit folder here", lambda: put(source, '{"path": "/none"}'), lambda: put(source, json.dumps({"path": str(self.kit)})),
                 0, "KIT 0.1.0 not proven: the kit's folder is not known here, `kit deploy` notes it")):
            with self.subTest(what=what):
                act()
                said = self.run_kit("status", self.main, code=code, at=copy if what in ("no kit folder here",) else None)
                self.assertEqual(said.split("\nkit: ")[0], want)
                undo()
        world(away=True)
        self.assertEqual(self.run_kit("status", self.main), "KIT 0.1.0 in sync")  # closed is no failure
        world()
        git(self.kit, "switch", "-q", "-c", "lane")
        self.change_kit("VERSION", "0.2.0\n")
        self.assertIn("batch kit-0.2.0-", self.deploy("--from", self.kit))
        lane = next(self.main.with_name("pro ject-wt").iterdir())
        self.assertRegex(self.run_kit("status", lane), "^KIT 0.2.0 not proven: .* is not on the kit's main$")
        put(self.kit / "core/VERSION", "0.3.0\n")
        self.assertIn("not committed", self.deploy("--from", self.kit, code=1))
        self.assertEqual(json.loads(manifest)["from"], first)
        put(self.main / "tools/kit/kit.py", text + "#\n")
        self.assertIn("changed by hand: tools/kit/kit.py", self.deploy(code=1))

    def test_a_guard_that_does_not_load_is_no_success(self):
        """The trial passed, and the running tool says otherwise: at each deploy, not only the first."""
        fake = self.main / ".work/kit/fake.json"
        for what, act, first in (("the first", lambda: None, "DEPLOYED 0.1.0 "), ("again", lambda: None, "KIT 0.1.0 in sync"),
                                 ("a later version", lambda: self.change_kit("VERSION", "0.2.0\n"), "DEPLOYED 0.2.0 ")):
            with self.subTest(what=what):
                act()
                put(fake, '{"guards": ["git-guard", "outside"]}')
                said = self.deploy(code=1)
                self.assertTrue(said.startswith(first), said)
                self.assertRegex(said, "\nKIT guard not loaded: git-guard, outside\nkit: restart the coding tool, then kit status")
                self.assertIn("\nKIT guard not loaded: git-guard, outside\n", self.run_kit("status", self.main, code=1))
                put(fake, "{}")
                self.assertNotIn("guard", self.deploy())
        put(fake, '{"away": true}')
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.kit / "core/kit.py"), "deploy", str(self.main)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0)
        self.assertIn("the guards were not looked at: gate: the server is away", done.stderr)

    def test_what_is_staged_counts_too(self):
        self.deploy()
        head, stub = git(self.main, "rev-parse", "HEAD"), self.main / ".fake/plugins/outside.js"
        for path in ("tools/kit/manifest.json", ".fake/agents/builder.json"):
            with self.subTest(taken_out=path):
                git(self.main, "rm", "-q", "--cached", path)
                self.assertEqual(self.run_kit("status", self.main, code=1), f"KIT not committed: {path}")
                self.deploy()
                self.assertEqual((self.dirt(), git(self.main, "rev-parse", "HEAD")), ("", head))
        was = stub.read_bytes()
        put(stub, "// his\n")
        git(self.main, "add", "-A")
        stub.write_bytes(was)
        self.assertEqual(self.run_kit("status", self.main, code=1), "KIT edited: .fake/plugins/outside.js")
        self.assertIn("changed by hand: .fake/plugins/outside.js", self.deploy(code=1))
        self.assertEqual(git(self.main, "show", ":.fake/plugins/outside.js"), "// his")

    def test_nothing_is_put_back_before_a_refusal(self):
        self.deploy()
        gone, agent = self.main / "tools/kit/kit.py", self.main / ".fake/agents/builder.json"
        gone.unlink(), put(agent, '{"text": "his"}\n')
        self.assertEqual(self.run_kit("status", self.main, code=1), "KIT edited: .fake/agents/builder.json, tools/kit/kit.py")
        self.assertIn("changed by hand: .fake/agents/builder.json", self.deploy(code=1))
        self.assertFalse(gone.exists())

    def test_the_stub(self):
        self.deploy()
        stub = (self.main / ".fake/plugins/outside.js").read_text(encoding="utf-8")
        self.assertIn('import("../../tools/kit/guard/outside.js")', stub)  # a computed path is not reloaded when it changes
        probe = self.main / "probe.mjs"
        put(self.main / "package.json", '{"type": "module"}')
        put(probe, """const { default: g } = await import(process.argv[2])
const hooks = [], shown = []
let failed = false
try {
  await g.setup({ tool: { hook: async (_, f) => { hooks.push(f) } },
    command: { transform: async (f) => f({ add: (c) => shown.push(c.name) }) } })
} catch { failed = true }
const said = {}
for (const tool of ["shell", "bash", "write", "edit", "patch", "read"]) try {
  if (!failed) for (const hook of hooks) await hook({ tool })
} catch (e) { said[tool] = e.message }
console.log(JSON.stringify([g.id, shown, failed, Object.keys(said), said.write ?? ""]))
""")
        word, shut = self.main / "tools/kit/guard/word.mjs", ["shell", "bash", "write", "edit", "patch"]
        good = word.read_text()
        late = GUARD.format("outside").replace("setup() {", "setup(ctx) { await ctx.tool.hook('execute.before', () => {});")
        for what, name, path, text, want in (
                ("a good guard", "outside", word, good, ["outside", [], False, []]),
                ("a good one that is not hard", "alarm", word, good, ["alarm", [], False, []]),
                ("a broken module", "outside", word, "broken(\n", ["outside-refusing", [], False, shut]),
                ("the same", "git-guard", word, "broken(\n", ["git-guard-refusing", [], False, shut]),
                ("the same, not hard", "alarm", word, "broken(\n", ["alarm-refusing", [], False, []]),
                ("no file", "outside", word, None, ["outside-refusing", [], False, shut]),
                ("another id", "outside", word.with_name("outside.js"), GUARD.format("inside"), ["outside-refusing", [], False, shut]),
                ("setup throws", "outside", word, THROWS, ["outside", ["outside-refusing"], False, shut]),
                ("setup throws after its hook", "outside", word.with_name("outside.js"), late.replace("word()", "throw 1"),
                 ["outside", ["outside-refusing"], False, shut]),
                ("setup throws, not hard", "alarm", word, THROWS, ["alarm", [], True, []])):
            with self.subTest(what=what, name=name):
                was = path.read_text()
                put(path, text) if text is not None else path.unlink()
                done = subprocess.run(["node", str(probe), (self.main / f".fake/plugins/{name}.js").as_uri()],
                                      capture_output=True, text=True, check=True)
                *got, said = json.loads(done.stdout)
                self.assertEqual(got, want)
                if want[3]:
                    self.assertRegex(said, f"^gate: {name} did not load: .*; fix: .*git checkout HEAD -- tools/kit/guard$")
                put(path, was)

    def committed(self):
        return git(self.main, "ls-tree", "-r", "--name-only", "HEAD").splitlines()

    def test_a_cut_off_first_run_is_finished(self):
        hook = self.main / ".git/hooks/pre-commit"  # refuses the commit: all is written, nothing is committed
        ours = (".gitignore", ".kit/ci.json", ".fake/agents/builder.json", ".fake/plugins/outside.js", "tools/kit/manifest.json")

        def cut():
            put(hook, "#!/bin/sh\nexit 1\n")
            hook.chmod(0o755)
            self.deploy(code=1)
            hook.unlink()

        def older():  # a file of a version that the kit has left behind, and one that was half written
            put(self.main / "tools/kit/.VERSION.0123abcd.tmp", "0.")
            put(self.main / ".fake/plugins/.alarm.js.0123abcd.tmp", "//")
            self.change_kit("guard/alarm.js", None)
            self.change_kit("kit.py", (self.kit / "core/kit.py").read_bytes().decode() + "# newer\n")
        for what, more, said in (("not committed", lambda: None, "^KIT not committed: .*, .gitignore, .kit/ci.json, "),
                                 ("no agent file yet", (self.main / ".fake/agents/builder.json").unlink,
                                  "^KIT edited: .fake/agents/builder.json$"),
                                 ("no manifest yet", (self.main / "tools/kit/manifest.json").unlink,
                                  "^KIT not committed: .fake/plugins/alarm.js, .*tools/kit/VERSION"),
                                 ("a newer kit since", older, "^KIT edited: tools/kit/.VERSION.0123abcd.tmp$")):
            with self.subTest(what=what):
                cut()
                more()
                self.assertRegex(self.run_kit("status", self.main, code=1), said)
                self.assertRegex(self.deploy(), "^DEPLOYED ")
                self.assertFalse(set(ours) - set(self.committed()))
                self.assertEqual((self.dirt(), self.run_kit("status", self.main), self.deploy()), ("", *["KIT 0.1.0 in sync"] * 2))
                self.assertFalse([p for p in self.main.rglob("*") if p.name.endswith(".tmp")])
                last = self.committed()
                git(self.main, "reset", "-q", "--hard", "HEAD~1")
        self.assertFalse({"tools/kit/guard/alarm.js", ".fake/plugins/alarm.js"} & set(last))

    def test_what_is_gone_or_not_committed_is_put_right(self):
        self.deploy()
        manifest, stub, agent = (self.main / p for p in ("tools/kit/manifest.json", ".fake/plugins/outside.js",
                                                         ".fake/agents/builder.json"))
        for what, gone, said in (("the manifest", [manifest], "KIT edited: tools/kit/manifest.json"),
                                 ("an agent file", [agent], "KIT edited: .fake/agents/builder.json"),
                                 ("all three", [manifest, stub, agent],
                                  "KIT edited: .fake/agents/builder.json, .fake/plugins/outside.js, tools/kit/manifest.json")):
            with self.subTest(what=what):
                for path in gone:
                    path.unlink()
                self.assertEqual(self.run_kit("status", self.main, code=1), said)
                self.assertRegex(self.deploy(), "^DEPLOYED ")
                self.assertEqual((self.dirt(), self.run_kit("status", self.main)), ("", "KIT 0.1.0 in sync"))
        for path in (".kit/ci.json", ".fake/agents/builder.json", "tools/kit/kit.py"):  # a commit that holds only a part
            with self.subTest(path=path):
                git(self.main, "rm", "-q", "--cached", path)
                git(self.main, "commit", "-q", "-m", "x")
                self.assertEqual(self.run_kit("status", self.main, code=1), f"KIT not committed: {path}")
                self.assertRegex(self.deploy(), "^DEPLOYED ")
                self.assertEqual((self.dirt(), self.run_kit("status", self.main)), ("", "KIT 0.1.0 in sync"))
        put(agent, "{}\n")  # its limits are taken away, and that is committed
        commit(self.main)
        self.assertEqual(self.run_kit("status", self.main, code=1), "KIT edited: .fake/agents/builder.json")
        self.assertIn("changed by hand: .fake/agents/builder.json", self.deploy(code=1))

    def test_his_files_in_the_way_of_a_later_one(self):
        put(self.main / ".fake/agents/architect.json", '{"his": 1}\n')
        put(self.main / ".fake/plugins/fresh.js", "// his\n")
        commit(self.main)
        self.deploy()
        head = git(self.main, "rev-parse", "HEAD")
        first = git(self.kit, "rev-parse", "HEAD")
        for path, text, his in (
                ("roles/roles.json", '{"roles": {"builder": {"text": "�"}, "architect": {"text": "x"}}}\n', ".fake/agents/architect.json"),
                ("guard/fresh.js", GUARD.format("fresh"), ".fake/plugins/fresh.js")):
            for on_disk in (True, False):  # deleted and not committed: a lane would still hold it
                with self.subTest(his=his, on_disk=on_disk):
                    self.change_kit(path, text)
                    if not on_disk:
                        (self.main / his).unlink()
                    self.assertIn(f"in its way: {his}", self.deploy(code=1))
                    self.assertEqual((git(self.main, "rev-parse", "HEAD"), self.main.with_name("pro ject-wt").exists()), (head, False))
                    git(self.main, "checkout", "-q", "--", ".fake")
                    git(self.kit, "reset", "-q", "--hard", first)

    def test_his_gitignore_keeps_its_bytes(self):
        for old, new in ((b"\xff.log\r\n*.txt", b"\xff.log\r\n*.txt\r\n.work/\r\n__pycache__/\r\n"), (b"*.txt\n", b"*.txt\n.work/\n__pycache__/\n"),
                         (b"__pycache__/\n", b"__pycache__/\n.work/\n")):
            with self.subTest(old=old):
                (self.main / ".gitignore").write_bytes(old)
                commit(self.main)
                self.deploy()
                self.assertEqual((self.main / ".gitignore").read_bytes(), new)
                self.assertEqual(self.dirt(), "")
                git(self.main, "reset", "-q", "--hard", "HEAD~1")
                git(self.main, "clean", "-q", "-fdx")

    def test_one_at_a_time(self):
        self.deploy()
        lock = self.main / ".work/kit/locks/deploy.lock"
        code = f"import sys\nsys.path.insert(0, {str(CORE)!r})\nimport common\nwith common.lock('deploy'):\n    print(1, flush=True)\n    input()"
        with subprocess.Popen([sys.executable, "-I", "-c", code], cwd=self.main, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
            other.stdout.readline()
            self.assertIn("another process holds deploy", self.deploy(code=3))
            other.communicate(b"\n")
        self.assertTrue(lock.is_file())
        self.assertEqual(self.deploy(), "KIT 0.1.0 in sync")

    def test_a_clone_that_stands_on_a_tag(self):
        """Its own `main` is the one of the day it was cloned, from before the core."""
        git(self.kit, "tag", "v1")
        clone = self.kit.with_name("clone")
        git(self.kit.parent, "clone", "-q", str(self.kit), str(clone))
        git(clone, "switch", "-q", "--detach", "v1")
        empty = git(clone, "commit-tree", "4b825dc642cb6eb9a060e54bf8d69288fbee4904", "-m", "before the core")
        git(clone, "branch", "-f", "main", empty)
        for argv, want in ((["deploy", self.main], "DEPLOYED 0.1.0 "), (["deploy", self.main, "--from", "v1"], "KIT 0.1.0 in sync"),
                           (["status", self.main], "KIT 0.1.0 in sync")):
            with self.subTest(argv=argv[0::2]):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(clone / "core/kit.py"), *map(str, argv)],
                                      cwd=self.main.parent, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
                self.assertTrue(done.stdout.startswith(want), done.stdout)

    def test_the_kits_own_repository_is_refused(self):
        put(self.kit / ".kit/kit.json", '{"engine": "fake"}\n')
        commit(self.kit)
        lane = self.kit.with_name("lane")
        git(self.kit, "worktree", "add", "-q", "-b", "lane", str(lane))
        self.main = self.kit
        for more in ((), ("--from", "HEAD"), ("--from", lane), ("--dry-run",)):
            with self.subTest(more=more):
                self.assertRegex(self.deploy(*more, code=2), "^gate: .*the kit is the kit itself: .*; fix: name another project$")
                self.assertEqual((self.dirt(), git(self.kit, "log", "--format=%s"), (self.kit / ".work").exists()), ("", "x\nx", False))
        self.assertEqual(self.run_kit("status", self.kit), "KIT 0.1.0 in sync")
        put(self.kit / "core/guard/word.mjs", "// open\n")
        self.assertEqual(self.run_kit("status", self.kit, code=1), "KIT edited: core/guard/word.mjs")
        self.assertEqual(self.deploy("--remove"), f"no kit in {self.kit}")
        self.assertEqual((self.dirt(), (self.kit / ".work").exists()), ("M core/guard/word.mjs", False))

    def test_the_rules_that_are_off_are_named(self):
        for path in CORE.rglob("*.py"):  # all of it: the tick may import any part. The stand-ins stay
            if "tests" not in path.parts and not (self.kit / path.relative_to(CORE.parent)).exists():
                put(self.kit / path.relative_to(CORE.parent), path.read_bytes().decode("utf-8"))
        commit(self.kit)
        call = "  " + ("python" if sys.platform == "win32" else "python3") + " -I -X utf8 tools/kit/kit.py tick mode "
        for what, turn, off in (("after the first deploy", None, ["all"]), ("one is off", ("breaker", "off"), ["breaker"]), ("none", ("breaker", "live"), [])):
            with self.subTest(what=what):
                if turn:
                    subprocess.run([sys.executable, "-I", "-X", "utf8", "tools/kit/kit.py", "tick", "mode", *turn], cwd=self.main, check=True)
                first, *more = self.deploy().splitlines()
                self.assertRegex(first, "^DEPLOYED |^KIT 0.1.0 in sync$")
                self.assertRegex("".join(more[:1]), "^TICK rules off: breaker" + (", .*idle.*" if off == ["all"] else "") + r"\. To turn them on, in .*pro ject:$" if off else "^$")
                self.assertEqual(more[1:], [f"{call}{rule} live" for rule in off])
                for line in more[1:]:  # as it is printed
                    subprocess.run(line, cwd=self.main, check=True, shell=True, env={**os.environ, "KIT_TICK": "1"})

    def test_what_a_dry_run_says_is_what_happens(self):
        """Each of them stopped only the real run before, and some left half a copy behind."""
        good = {path: (self.kit / "core" / path).read_bytes().decode() for path in ("roles/cli.py", "roles/roles.json")}
        nobody = {**os.environ, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": ""}
        for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
            nobody.pop(name, None)

        def same(words, env=None):
            before = (self.dirt(), git(self.main, "rev-parse", "HEAD"), sorted(self.main.rglob("*")))
            said = self.deploy("--dry-run", code=1, env=env)
            self.assertIn(words, said)
            self.assertEqual(self.deploy(code=1, env=env), said)
            self.assertEqual((self.dirt(), git(self.main, "rev-parse", "HEAD"), sorted(self.main.rglob("*"))), before)
        for when in ("first", "later"):
            for what, path, text, words in (
                    ("no kit roles gen", "roles/cli.py", None, "kit roles gen: gate: kit roles: not built"),
                    ("it fails", "roles/cli.py", ROLES.replace("roles = ", "common.refuse('no brief for x', 'write it')\n    roles = "),
                     "kit roles gen: gate: no brief for x")):
                with self.subTest(when=when, what=what):
                    self.change_kit(path, text)
                    same(words)
                    self.change_kit(path, good[path])
            with self.subTest(when=when, what="the project's own settings"):
                self.change_kit("roles/cli.py", ROLES.replace("roles = ", "common.settings()['links'] and common.refuse('bad link', 'x')\n    roles = "))
                put(self.main / ".kit/kit.json", '{"engine": "fake", "links": ["x"]}\n')
                same("bad link")
                put(self.main / ".kit/kit.json", '{"engine": "fake"}\n')
                self.change_kit("roles/cli.py", good["roles/cli.py"])
            if when == "first":
                with self.subTest(what="git knows no name"):
                    same("empty ident name", nobody)
                self.change_kit("branch/cli.py", None)
                self.deploy()
        self.change_kit("branch/cli.py", BRANCH)
        same("has no `kit start`")

    HOOKS = """const TEXT = { "pre-push": "#!/bin/sh\\n# (tools/kit/guard/main_hook.mjs)\\nexit 0\\n" }\nexport { TEXT }\n""" + "".join(f"// {n}\n" for n in range(40))  # git sees the one as the other, renamed

    def kit_here(self):
        """Everything of the kit that lies outside what git holds, as a guard and a run leave it."""
        hooks = self.main / ".git/hooks"
        put(hooks / "pre-push", "#!/bin/sh\n# (tools/kit/guard/main_hook.mjs)\nexit 0\n")
        put(hooks / "pre-push.main-chained", "#!/bin/sh\n# his\n")
        put(self.main / "tools/kit/engine/__pycache__/x.pyc", "x")
        return hooks

    def world(self):
        return json.loads((self.main / ".work/kit/fake.json").read_text(encoding="utf-8"))

    def test_the_way_back(self):
        put(self.kit / "core/guard/main_hook.mjs", self.HOOKS)
        commit(self.kit)
        put(self.main / ".gitignore", "*.log\n.work/\n__pycache__/\n")
        put(self.main / ".fake/agents/mine.json", "{}\n")
        commit(self.main)
        before, head = self.committed(), git(self.main, "rev-parse", "HEAD")
        remove = ("deploy", self.main, "--remove")
        pre = self.main / ".git/hooks/pre-commit"

        def cut():  # refused at its commit, as a kill there would leave it
            put(pre, "#!/bin/sh\nexit 1\n")
            pre.chmod(0o755)
            self.run_kit(*remove, code=1)
            pre.unlink()
        for what, act, files in (
                ("the kit stands there", lambda: None, True),
                ("git took it out first", lambda: git(self.main, "revert", "--no-edit", "HEAD"), False),
                ("a run was cut off", cut, True),
                ("the kit's folder has moved on", lambda: self.change_kit("VERSION", "0.9.0\n"), True),
                ("the copy is broken", lambda: (self.main / "tools/kit/common.py").unlink(), True)):
            with self.subTest(what=what):
                self.deploy()
                hooks = self.kit_here()
                act()
                put(self.main / "his.txt", "open edit\n"), put(self.main / "new.txt", "staged\n")
                git(self.main, "add", "new.txt")
                mine = self.dirt()
                if what != "a run was cut off":
                    said = self.run_kit(*remove, "--dry-run")
                    self.assertRegex(said, "^WOULD REMOVE the kit from .*" + ("files, " if files else "ject: ") + "the timer, the git hook pre-push")
                    self.assertEqual((self.dirt(), self.world()["timer"], (hooks / "pre-push.main-chained").exists()), (mine, True, True))
                self.assertRegex(self.run_kit(*remove), "^REMOVED the kit from ")
                self.assertEqual((self.committed(), git(self.main, "diff", "--cached", "--name-only")), (before, "new.txt"))
                self.assertEqual(self.dirt().split("\n"), ["M his.txt", "A  new.txt"])
                self.assertFalse(self.world()["timer"])
                self.assertEqual([(p.name, p.read_text()) for p in hooks.glob("pre-push*") if p.suffix != ".sample"],
                                 [("pre-push", "#!/bin/sh\n# his\n")])
                self.assertEqual([p for p in ("tools", ".fake/plugins") if (self.main / p).exists()], [])
                self.assertRegex(self.run_kit(*remove), "^no kit in .*ject$")
                git(self.main, "reset", "-q", "--hard", head)

    def test_the_way_back_leaves_what_he_changed(self):
        put(self.kit / "core/guard/main_hook.mjs", self.HOOKS), commit(self.kit)
        self.deploy()
        hooks = self.kit_here()
        put(hooks / "pre-push", (hooks / "pre-push").read_text() + "# his own line\n")
        put(hooks / "pre-push.kit-removed", "an earlier one\n")
        put(hooks / "commit-msg", "#!/bin/sh\n# as in tools/kit/guard/main_hook.mjs\n")
        put(self.main / ".git/info/exclude", "*.log\n"), put(self.main / "tools/kit/a.log", "his\n")
        put(self.main / ".work/broken/batch.json", "{")
        tree = self.main.with_name("no record")
        git(self.main, "worktree", "add", "-q", "-b", "side", str(tree))
        his = {"tools/kit/kit.py": "# his\n", "tools/kit/notes.md": "his\n", ".kit/ci.json": '{"parts": {}}\n',
               ".fake/agents/builder.json": '{"text": "his"}\n'}
        for path, text in his.items():
            put(self.main / path, text)
        commit(self.main)
        stub = self.main / ".fake/plugins/alarm.js"
        was = stub.read_text(encoding="utf-8")
        put(stub, was + "// his\n")
        self.assertIn("changed by hand: .fake/plugins/alarm.js", self.run_kit("deploy", self.main, "--remove", code=1))
        self.assertEqual((self.dirt(), self.world()["timer"]), ("M .fake/plugins/alarm.js", True))
        put(stub, was)
        lane = self.main.with_name("lane")
        lane.mkdir()
        put(self.main / ".work/b7/batch.json", json.dumps({"tree": lane.as_posix()}))
        self.assertRegex(self.run_kit("deploy", self.main, "--remove", code=1), "batches are open: b7; fix: .* drop <id> --keep-branch")
        lane.rmdir()
        put(self.main / ".work/kit/fake.json", '{"away": true, "timer": true}')
        self.assertIn("the server is away", self.run_kit("deploy", self.main, "--remove", code=2))
        self.assertEqual(self.dirt(), "")  # not one file without the timer
        put(self.main / ".work/kit/fake.json", '{"timer": true}')
        said = self.run_kit("deploy", self.main, "--remove")
        self.assertIn(f"left, not as the kit wrote it: {', '.join(sorted([*his, '.kit/kit.json']))}\n", said)
        self.assertIn("pre-push (kept as pre-push.kit-removed-2)", said)
        self.assertIn("\nleft, git ignores them: tools/kit/a.log\n", said)
        self.assertIn("\nleft, not the kit's text though the kit's file is named in it: ", said)
        self.assertIn(f"\nleft, other worktrees, not looked into: {tree}", said)
        self.assertEqual([(hooks / name).exists() for name in ("commit-msg", "commit-msg.kit-removed")], [True, False])
        self.assertEqual((hooks / "pre-push").read_text(), "#!/bin/sh\n# his\n")
        self.assertEqual({path: (self.main / path).read_text() for path in his}, his)
        self.assertEqual(sorted(set(self.committed()) - {"his.txt"}), sorted([*his, ".gitignore", ".kit/kit.json"]))
        self.assertIn("his own line", (hooks / "pre-push.kit-removed-2").read_text())
        self.assertEqual((hooks / "pre-push.kit-removed").read_text(), "an earlier one\n")

    def test_his_own_folder_of_hooks_is_not_touched(self):
        """`.husky/` is committed; the kit's lines went into it by hand."""
        put(self.kit / "core/guard/main_hook.mjs", self.HOOKS), commit(self.kit)
        hook = self.main / ".husky/pre-push"
        put(hook, "#!/bin/sh\n# (tools/kit/guard/main_hook.mjs)\nexit 0\n"), commit(self.main)
        git(self.main, "config", "core.hooksPath", ".husky")
        self.deploy()
        said = self.run_kit("deploy", self.main, "--remove")
        self.assertEqual((os.listdir(hook.parent), self.dirt()), (["pre-push"], ""))
        self.assertIn(f"though the kit's file is named in it: {Path('.husky/pre-push')}", said)

    def test_the_old_hook_is_never_off(self):
        put(self.kit / "core/guard/main_hook.mjs", self.HOOKS), commit(self.kit)
        self.deploy()
        hooks = self.kit_here()
        put(self.main.with_name("watch.py"), f"""import os, runpy, sys
hook = {str(hooks / "pre-push")!r}
class Watched:  # no function: the pathlib of 3.10 would make a method of it
    def __init__(self, act):
        self.act = act
    def __call__(self, *args, **more):
        out = self.act(*args, **more)
        os.path.exists(hook) or print("OFF after", self.act.__name__, args)
        return out
for name in ("unlink", "remove", "rename", "replace"):
    setattr(os, name, Watched(getattr(os, name)))
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
""")
        said = self.run_kit(self.kit / "core/kit.py", "deploy", self.main, "--remove", at=self.main.with_name("watch.py"))
        self.assertNotIn("OFF", said)
        self.assertEqual((hooks / "pre-push").read_text(), "#!/bin/sh\n# his\n")
        (hooks / "pre-push").rename(hooks / "pre-push.main-chained")  # what a kill in an older version left
        for more, there in ((["--dry-run"], False), ([], True)):
            self.assertIn("the git hook pre-push from before the kit, which was switched off, is back", self.run_kit("deploy", self.main, "--remove", *more))
            self.assertEqual((hooks / "pre-push").exists(), there)

    OLDER = HOOKS.replace("tools/kit/guard", "tools/work")

    def changed(self):
        """A project whose older kit gave way to this one, as `before-core`, three commits and `kit deploy` make it."""
        put(self.kit / "core/guard/main_hook.mjs", self.HOOKS), commit(self.kit)
        git(self.main, "config", "core.autocrlf", "false")  # as `git` here has it: else its status sees other line ends
        put(self.main / "tools/work/main_hook.mjs", self.OLDER)
        put(self.main / ".fake/agents/builder.json", '{"older": 1}\n')
        put(self.main / "rules.md", "".join(f"line {n}\n" for n in range(20)))
        commit(self.main)
        git(self.main, "tag", "before-core")
        git(self.main, "rm", "-q", "-r", "tools", ".fake"), commit(self.main, "Take the older kit out")
        put(self.main / "rules.md", (self.main / "rules.md").read_text().replace("line 1\n", "line one\n"))
        put(self.main / ".kit/rules.json", "[1]\n"), put(self.main / ".kit/more.json", "[1]\n")
        put(self.main / "my conf/deep/a.json", '{"a": 1}\n'), commit(self.main, "Settings")
        self.deploy()
        return self.kit_here()

    def test_back_to_before_in_one_command(self):
        hooks = self.changed()
        back = ("--remove",)
        put(self.main / "his.txt", "work of a batch\n"), put(self.main / ".kit/more.json", "[1, 2]\n")
        put(self.main / "rules.md", (self.main / "rules.md").read_text() + "a later line\n")
        commit(self.main, "Later work")
        self.change_kit("roles/roles.json", '{"roles": {"builder": {"text": "newer"}}}\n')  # and the kit has moved on in between:
        sha = self.change_kit("guard/fresh.js", GUARD.format("fresh"))  # after a cut only the plan it wrote knows this agent file
        self.deploy()
        lane = self.main.with_name("pro ject-wt") / f"kit-0.1.0-{sha[:7]}"
        git(self.main, "merge", "-q", "--ff-only", lane.name), git(self.main, "worktree", "remove", "--force", str(lane))
        put(self.main / "open.txt", "staged\n"), git(self.main, "add", "open.txt")
        put(self.main / "his.txt", "open edit\n")
        mine, head = self.dirt(), git(self.main, "rev-parse", "HEAD")
        want = "to before-core, undone with it: [0-9a-f]+ Take the older kit out; [0-9a-f]+ Settings\nleft, not as the kit wrote it: .kit/more.json\n"
        self.assertRegex(self.deploy(*back, "--dry-run"), "^WOULD REMOVE the kit from [^\n]*files, the timer, the git hook pre-push\nback " + want)
        self.assertEqual((self.dirt(), git(self.main, "rev-parse", "HEAD"), self.world()["timer"]), (mine, head, True))
        put(hooks / "reference-transaction", "#!/bin/sh\nexit 1\n"), (hooks / "reference-transaction").chmod(0o755)
        self.deploy(*back, code=1)  # its commit is refused: as a kill there would leave it
        (hooks / "reference-transaction").unlink()
        git(self.main, "reset", "-q", "--", "tools", "rules.md")  # and as one earlier still: the files, not the index
        self.assertEqual((git(self.main, "rev-parse", "HEAD"), (self.main / "tools/kit/kit.py").exists()), (head, False))
        self.assertRegex(self.deploy(*back), "^REMOVED [^\n]*\nback " + want)
        self.assertEqual(git(self.main, "rev-parse", "HEAD^"), head)
        self.assertEqual(git(self.main, "diff", "--name-status", "before-core", "HEAD").split("\n"), [
            "A\t.kit/more.json", "M\this.txt", "M\trules.md"])
        self.assertEqual((self.main / "rules.md").read_text(), "".join(f"line {n}\n" for n in range(20)) + "a later line\n")
        self.assertEqual((self.dirt(), self.world()["timer"]), (mine, False))  # `.work/` is hidden, though its line is gone
        self.assertEqual({p.name: p.read_text() for p in hooks.glob("pre-push*") if p.suffix != ".sample"}, {
            "pre-push": "#!/bin/sh\n# (tools/work/main_hook.mjs)\nexit 0\n", "pre-push.main-chained": "#!/bin/sh\n# his\n"})
        self.assertRegex(self.deploy(*back), "^no kit in ")
        self.assertEqual(git(self.main, "rev-parse", "HEAD^"), head)

    def paste(self, said, line, **names):
        """Runs a line of a message as it is printed, in the shell its reader has."""
        self.assertIn(line, said)
        for name, value in names.items():
            line = line.replace(f"<{name}>", f'"{value}"')
        shell = [shutil.which("pwsh") or "powershell", "-NoProfile", "-Command"] if sys.platform == "win32" else ["sh", "-c"]
        done = subprocess.run([*shell, line], cwd=self.main, capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(done.returncode, 0, f"{line}\n{done.stdout}{done.stderr}")

    def test_the_printed_commands_work(self):
        """Each is pasted as it stands, and then the way back goes to its end."""
        self.changed()
        base, start = self.main, git(self.main, "rev-parse", "before-core")
        rules, conf, version = "rules.md", "my conf/deep/a.json", "tools/kit/VERSION"

        def write(path, text, *marks):
            for mark in marks:
                git(self.main, "update-index", mark, path)
            put(self.main / path, text)

        def edited(*marks):
            write(rules, (self.main / rules).read_text() + "open\n", *marks)

        def moved():
            git(self.main, "mv", ".kit/rules.json", "settings.json"), git(self.main, "mv", "my conf", "lib"), commit(self.main)

        def tag(at):
            git(self.main, "tag", "-f", "before-core", at)

        def later():
            write(rules, (self.main / rules).read_text().replace("line one", "line 1 of his")), commit(self.main)

        def half():
            later(), subprocess.run(["git", "revert", "--no-edit", "HEAD~2"], cwd=self.main, capture_output=True)

        def skipped(path, away):
            git(self.main, "update-index", "--skip-worktree", path), away and (self.main / path).unlink()

        def sparse():
            git(self.main, "status")  # a copied index holds old times, and git leaves a file that may be changed
            git(self.main, "sparse-checkout", "set", "--no-cone", "/*", "!/my conf/")
            self.assertFalse((self.main / conf).exists())

        def older_went_later():
            put(self.main / ".git/info/exclude", ".work/\n__pycache__/\n")
            git(self.main, "reset", "-q", "--hard", start), git(self.main, "rm", "-q", "-r", ".fake"), commit(self.main, "Settings")
            self.deploy()
            git(self.main, "rm", "-q", "-r", "tools/work"), commit(self.main, "Clean up")
        show, unhide = "git update-index --no-skip-worktree -- <file>", "git update-index --no-assume-unchanged -- <file>"
        aside, pop, take = "git stash push -- <file>", "git stash pop", "git checkout before-core -- <file>"
        abort = "$env:VIBECODE_MAIN=1; git revert --abort; $env:VIBECODE_MAIN=$null" if sys.platform == "win32" else "VIBECODE_MAIN=1 git revert --abort"
        save = lambda said: commit(self.main)  # noqa: E731: where the message says to commit
        # what stands there; the file; what is pasted, refusal by refusal; how it is called at the end; what then differs from the start
        for what, act, file, steps, last, differs in (
                ("an open edit", edited, rules, [[aside]], (), ""),
                ("one with both marks", lambda: edited("--skip-worktree", "--assume-unchanged"), rules, [[show, unhide, aside]], (), ""),
                ("a revert half done, then the same line", half, rules, [[abort], [take, save]], (), ""),
                ("a file and a folder moved", moved, None, [[
                    'mkdir "my conf"; mkdir "my conf/deep"; git mv "lib/deep/a.json" "my conf/deep/a.json"; git mv "settings.json" ".kit/rules.json"', save]],
                 (), ""),
                ("a sparse checkout", sparse, conf, [[show]], (), ""),
                ("skip-worktree, on disk", lambda: skipped(conf, False), conf, [[show]], (), ""),
                ("the same in the kit alone", lambda: skipped(version, True), version, [[show]], ("--back", "HEAD"), None),
                ("the tag too late", lambda: tag("HEAD~2"), None, [[]], ("--back", start[:7]), ""),
                ("the older kit gone long ago", lambda: tag("HEAD~2"), None, [[]], ("--back", "before-core"), "D\t.fake/agents/builder.json\nD\ttools/work/main_hook.mjs"),
                ("the older kit gone after the deploy", older_went_later, None, [[]], ("--back", "before-core"), "D\ttools/work/main_hook.mjs")):
            with self.subTest(what=what):
                self.main = base.with_name(what)
                shutil.copytree(base, self.main, symlinks=True)
                act()
                kept, call = (self.main / rules).read_text() if file == rules else None, last if "HEAD" in last else ()

                def stand():
                    return self.dirt(), git(self.main, "rev-parse", "HEAD"), self.world()["timer"]
                for lines in steps:
                    before = stand()
                    said = self.deploy("--remove", *call, code=1)
                    if show in lines:
                        self.assertEqual(self.deploy("--remove", *call, "--dry-run", code=1), said)
                    self.assertEqual(stand(), before)
                    for line in lines:
                        line(said) if callable(line) else self.paste(said, line, file=file)
                if last and not call:
                    self.assertIn(f"{' '.join(last)}, ", said)
                gone = self.deploy("--remove", *last)
                self.assertRegex(gone, "^REMOVED ")
                self.assertEqual((self.world()["timer"], (self.main / "tools/kit").exists()), (False, False))
                if n := re.search(re.escape(" ".join(last)) + r", the .*: that undoes (\d+) commits", said) if last else None:
                    self.assertEqual(int(n[1]), gone.split("undone with it: ")[1].split("\n")[0].count("; ") + 1)
                if what == "the older kit gone after the deploy":
                    self.assertNotIn("gone already", said)
                if aside in sum(steps, []):
                    self.assertEqual(self.dirt(), "")
                    self.paste(said, pop)
                    self.assertEqual((self.main / rules).read_text(), kept.replace("line one", "line 1"))
                    git(self.main, "checkout", "-q", "--", rules)
                self.assertEqual(self.dirt(), "")
                if differs is not None:
                    self.assertEqual(git(self.main, "diff", "--no-renames", "--name-status", start, "HEAD"), differs)

    def test_back_or_nothing_changes(self):
        """What stopped `git revert` half way, while the rest of the line ran on and said `REMOVED`."""
        hooks, rules = self.changed(), self.main / "rules.md"
        good, head = rules.read_text(), git(self.main, "rev-parse", "HEAD")
        back = ("--remove",)

        def refused(words, *argv, code=1):
            def stand():
                return (self.dirt(), git(self.main, "rev-parse", "HEAD"), self.world()["timer"], sorted(p.name for p in hooks.iterdir()),
                        rules.read_text())
            before = stand()
            for more in ("--dry-run",), ():
                self.assertRegex(self.deploy(*argv, *more, code=code), words)
                self.assertEqual(stand(), before)
        for what, act in (("open", lambda: None), ("staged", lambda: git(self.main, "add", "rules.md")),
                          ("staged, and taken back on disk", lambda: put(rules, good))):
            with self.subTest(what=what):
                put(rules, good + "his open edit\n")
                act()
                refused("open edits in files that the way back changes: rules.md; fix: commit them, or .*git stash push", *back)
        git(self.main, "reset", "-q", "--hard", head)
        for flag, no in (("--skip-worktree", "--no-skip-worktree"), ("--assume-unchanged", "--no-assume-unchanged")):
            with self.subTest(what=flag):
                git(self.main, "update-index", flag, "rules.md"), put(rules, good + "his, and git does not show it\n")
                self.assertEqual(self.dirt(), "")
                refused(f"open edits .*: rules.md; fix: git was told not to show rules.md: first git update-index {no} -- <file>; then commit", *back)
                git(self.main, "update-index", no, "rules.md"), git(self.main, "checkout", "-q", "--", "rules.md")
        with self.subTest(what="a new file of his in the way"):
            put(self.main / "tools/work/main_hook.mjs", "his\n")
            refused("open edits .*tools/work/main_hook.mjs", *back)
            shutil.rmtree(self.main / "tools/work")
        with self.subTest(what="no start is marked"):
            start = git(self.main, "rev-parse", "before-core")
            git(self.main, "tag", "-d", "before-core")
            had = f"--back {start[:7]}, the last commit that had it \\(x\\): that undoes 2 commits beside the kit"
            refused(f"an older kit was here before, and no tag before-core says where to go back to; fix: the same command with {had}", *back)
            self.assertRegex(self.deploy(*back, "--back", start[:7], "--dry-run"), "^WOULD REMOVE [^\\n]*\\nback to ")
        for at in ("HEAD", "HEAD~1", "HEAD~2"):  # after the deploy, at the end of the change, in it
            with self.subTest(what="the tag stands on", at=at):
                git(self.main, "tag", "-f", "before-core", at)
                refused(f"an older kit was here before, and the tag before-core stands on [0-9a-f]+ .*, where it was gone already; fix: "
                        f"the same command with --back before-core, if you set the tag before the change; or {had}; or --back HEAD, ", *back)
        git(self.main, "tag", "-f", "before-core", start)
        with self.subTest(what="another commit"):
            refused("nonsense is no commit behind main", "--remove", "--back", "nonsense", code=2)
            refused("--back goes with --remove", "--back", "before-core", code=2)
        with self.subTest(what="the same lines changed later"):
            put(rules, good.replace("line one\n", "line 1 of his\n")), commit(self.main)
            refused("changed since the kit came in.*: rules.md; fix: for each: git checkout before-core -- <file>", *back)
        with self.subTest(what="a revert half done"):
            self.assertNotEqual(subprocess.run(["git", "revert", "--no-edit", "before-core..HEAD~1"], cwd=self.main, capture_output=True).returncode, 0)
            refused("a git revert is half done.*--continue.*--abort", *back)
            git(self.main, "revert", "--quit"), git(self.main, "reset", "-q", "--hard", head)
        with self.subTest(what="the kit reverted, the rest skipped"):
            git(self.main, "revert", "--no-edit", "HEAD")
            self.assertRegex(self.deploy(*back), "^REMOVED ")
            self.assertEqual(git(self.main, "diff", "--name-only", "before-core", "HEAD"), "")
            self.assertIn("tools/work", (hooks / "pre-push").read_text())

    def test_back_where_his_files_moved(self):
        """In one go: what the first run would do wrong is not hidden by a second one."""
        self.changed(), git(self.main, "config", "merge.directoryRenames", "true")
        git(self.main, "mv", ".kit/rules.json", "settings.json")
        put(self.main / "tools/kit/guard/mine.mjs", "// his\n"), commit(self.main, "His")  # git: tools/kit/guard/ was tools/work/
        git(self.main, "update-index", "--skip-worktree", "rules.md")  # as committed: nothing to lose
        said = self.deploy("--remove", code=1)
        self.assertRegex(said, "changed since .*: settings.json; fix: settings.json, which before-core has not: move it back or remove it, .*: "
                               'git mv "settings.json" ".kit/rules.json"; then run this again$')
        git(self.main, "mv", "settings.json", ".kit/rules.json"), commit(self.main, "Back")
        head = git(self.main, "rev-parse", "HEAD")
        self.assertRegex(self.deploy("--remove"), "^REMOVED .*\n.*\nleft, not as the kit wrote it: tools/kit/guard/mine.mjs\n")
        self.assertEqual((git(self.main, "rev-parse", "HEAD^"), self.dirt()), (head, ""))
        self.assertEqual(git(self.main, "diff", "--name-status", "before-core", "HEAD"), "A\ttools/kit/guard/mine.mjs")
        self.assertEqual((self.main / "rules.md").read_text().split("\n")[1], "line 1")
        self.assertTrue((self.main / ".fake/agents/builder.json").exists())  # the older kit's, under a name of this one

    def test_back_when_the_kit_never_came_in(self):
        """The change before it is in, and `kit deploy` was refused."""
        for what, more, older in (("his commit in between", "", True), ("his merge in between", "-m 1 --first-parent ", True),
                                  ("never an older kit", "", False)):
            with self.subTest(what=what):
                self.setUp()
                rules = self.main / "rules.md"
                if older:
                    hooks = self.changed()
                    git(self.main, "reset", "-q", "--hard", "HEAD~1")
                else:
                    git(self.main, "config", "core.autocrlf", "false")
                    put(rules, "a\n"), commit(self.main), git(self.main, "tag", "before-core")
                    put(self.main / ".kit/ci.json", '{"parts": {}}\n'), commit(self.main, "Settings")
                put(self.main / ".git/info/exclude", ".work/\n__pycache__/\n")  # the line of the deploy is gone with it
                put(rules, rules.read_text() + "from the patch\n"), git(self.main, "commit", "-q", "-a", "--date=2001-01-01T00:00:00Z", "-m", "Tests")
                if more:
                    git(self.main, "switch", "-q", "-c", "side"), put(self.main / "a.txt", "a\n"), commit(self.main, "One")
                    git(self.main, "switch", "-q", "main"), git(self.main, "merge", "-q", "--no-ff", "-m", "Chart", "side")
                else:
                    put(self.main / "a.txt", "a\n"), commit(self.main, "Chart")
                good = rules.read_text()
                put(rules, good + "open\n")
                self.assertIn("open edits in files that the way back changes: rules.md; ", self.deploy("--remove", code=1))
                put(rules, good), put(self.main / "his.txt", "staged\n"), git(self.main, "add", "his.txt")
                self.assertIn("staged, and git revert does not start then: his.txt; fix: git restore --staged -- ", self.deploy("--remove", code=1))
                git(self.main, "restore", "--staged", "--", "his.txt")
                said = self.deploy("--remove", code=1)
                self.assertRegex(said, "no commit after before-core put the kit in; there is only the change before it: " + "[0-9a-f]+ Take the older kit out; " * older
                                 + "[0-9a-f]+ Settings; [0-9a-f]+ Tests; [0-9a-f]+ Chart \\(your own, .*\\); fix: git revert")
                call = f"git revert --no-edit {more}before-core..HEAD"
                self.assertIn(f"; fix: {call} undoes all of these, and git cherry-pick ", said)
                chart = git(self.main, "rev-parse", "HEAD")
                self.paste(said, call)
                self.assertEqual((git(self.main, "diff", "--name-only", "before-core", "HEAD"), self.dirt()), ("", "M his.txt"))
                self.paste(said, f"git cherry-pick {'-m 1 ' * bool(more)}<commit>", commit=chart)
                self.assertEqual(git(self.main, "diff", "--name-only", "before-core", "HEAD"), "a.txt")
                self.assertIn("the same command with --back HEAD: ", said)
                last = self.deploy("--remove", "--back", "HEAD")
                if older:
                    self.assertRegex(last, "^REMOVED the kit from .*: the timer, the git hook pre-push")
                    self.assertIn("tools/work", (hooks / "pre-push").read_text())
                    self.assertRegex(self.deploy("--remove"), "^no kit in ")
                else:
                    self.assertRegex(last, "^no kit in ")

    def test_the_kit_alone_goes_when_he_says_so(self):
        self.changed()
        self.assertRegex(self.deploy("--remove", "--back", "HEAD"), "^REMOVED ")
        self.assertEqual(((self.main / "tools").exists(), (self.main / "rules.md").read_text().split("\n")[1]), (False, "line one"))

    def link(self, away, path):
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(away), str(path))
        else:
            path.symlink_to(away)

    def test_the_way_back_follows_no_link(self):
        self.deploy()
        away = self.main.with_name("away")
        (self.main / "tools/kit").rename(away)
        self.link(away, self.main / "tools/kit")
        held = sorted(away.rglob("*"))
        self.assertIn("in place of a folder: tools/kit", self.run_kit("deploy", self.main, "--remove", code=1))
        self.assertEqual((sorted(away.rglob("*")), self.world()["timer"]), (held, True))
        os.rmdir(self.main / "tools/kit") if sys.platform == "win32" else (self.main / "tools/kit").unlink()

    def test_the_way_back_where_no_kit_was(self):
        self.assertEqual(self.deploy("--remove").splitlines()[0], f"no kit in {self.main}")
        self.assertEqual((self.dirt(), (self.main / ".work").exists()), ("", False))
        self.assertIn("takes no --from", self.deploy("--remove", "--from", "HEAD", code=2))


if __name__ == "__main__":
    unittest.main()
