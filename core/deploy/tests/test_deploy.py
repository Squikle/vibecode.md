"""`kit deploy` and `kit status`, from a made-up kit into a scratch project with the fake engine. `kit start` and `kit ready`
are stubs that do the least the real ones do."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
GUARD = 'import {{ word }} from "./word.mjs"\nexport default {{ id: "{0}", async setup() {{ word() }} }}\n'
ROLES = """import json, common
def main(argv):
    roles = json.loads((common.HERE / "roles/roles.json").read_text())["roles"]
    print("ROLES", len(common.engine().write_agents(roles)), "written")
    return 0
"""
BRANCH = """import json, sys, common
def main(argv):
    top, folder = common.main_tree(), common.work() / argv[1]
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
        for name in ("kit.py", "common.py", "selftest.py", "VERSION", "engine/fake.py", "engine/said.py", "deploy/cli.py",
                     "deploy/deploy.py", "deploy/stub.js"):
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
                ("open edits in .gitignore", None, ".gitignore", "his\n", "in its way: .gitignore")):
            with self.subTest(what=what):
                if path:
                    put(self.main / path, text)
                before = self.dirt()
                self.assertIn(words, self.deploy(code=2 if env else 1, env=env))
                self.assertEqual((self.dirt(), (self.main / ".work").exists()), (before, False))
                if path:
                    self.assertEqual((self.main / path).read_text(), text)
                    (self.main / path).unlink()
        for what, path, text, words in (
                ("a guard with a broken import", "guard/word.mjs", "export const other = 1\n", "guard alarm"),
                ("a guard of another name", "guard/outside.js", GUARD.format("inside"), "guard outside"),
                ("no guard", "guard/outside.js", None, "no guard outside")):
            with self.subTest(what=what):
                self.change_kit(path, text)
                self.assertIn(words, self.deploy(code=1))
                self.assertEqual((self.dirt(), (self.main / ".work").exists()), ("", False))
        git(self.main, "switch", "-q", "-c", "other")
        for project, code, words in ((self.main, 1, "no worktree"), (self.main / ".kit", 2, "not the top"),
                                     (self.main.parent, 1, "in no git repository"), (self.kit, 2, "the kit itself")):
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
                    deploy._tools({})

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
        # Merged and dropped; then back to the first one, and forth again under a new name.
        for back, batch in ((["--from", first], f"kit-0.1.0-{first[:7]}"), ([], f"{name}-2")):
            git(self.main, "merge", "-q", "--ff-only", git(lane, "rev-parse", "HEAD"))
            git(self.main, "worktree", "remove", "--force", str(lane))
            self.assertRegex(self.deploy(*back), f", batch {batch}$")
            lane = self.main.with_name("pro ject-wt") / batch
        report = (self.main / ".work" / f"kit-0.1.0-{first[:7]}" / "report.md").read_text(encoding="utf-8")
        self.assertRegex(report, r"- nothing new\n\nTaken back:\n- \w+ Change guard/fresh.js\n")
        self.assertIn("batch.json", os.listdir(self.main / ".work" / f"{name}-2"))

    def test_status_names_what_does_not_fit(self):
        self.deploy()
        first = git(self.kit, "rev-parse", "HEAD")
        source = self.main / ".work/kit/source.json"
        kit_py = self.main / "tools/kit/kit.py"
        text, manifest = kit_py.read_text(encoding="utf-8"), (self.main / "tools/kit/manifest.json").read_text()
        forged = json.loads(manifest)
        forged["files"]["VERSION"] = "0" * 64
        copy = self.main / "tools/kit/kit.py"

        def world(**more):
            put(self.main / ".work/kit/fake.json", json.dumps(more))
        for what, act, undo, code, want in (
                ("CRLF is no edit", lambda: put(kit_py, text.replace("\n", "\r\n")), lambda: put(kit_py, text), 0, "KIT 0.1.0 in sync"),
                ("an edit", lambda: put(kit_py, text + "#\n"), lambda: put(kit_py, text), 1, "KIT edited: tools/kit/kit.py"),
                ("a new file", lambda: put(kit_py.with_name("x.py"), ""), kit_py.with_name("x.py").unlink, 1, "KIT edited: tools/kit/x.py"),
                ("no stub", (self.main / ".fake/plugins/alarm.js").unlink, lambda: git(self.main, "checkout", ".fake"), 1,
                 "KIT edited: .fake/plugins/alarm.js"),
                ("a guard not loaded", lambda: world(guards=["outside"]), world, 1, "KIT 0.1.0 in sync\nKIT guard not loaded: outside"),
                ("no kit folder here", lambda: put(source, '{"path": "/none"}'), lambda: put(source, json.dumps({"path": str(self.kit)})),
                 0, "KIT 0.1.0 not proven: the kit's folder is not known here, `kit deploy` notes it")):
            with self.subTest(what=what):
                act()
                said = self.run_kit("status", self.main, code=code, at=copy if what in ("no kit folder here",) else None)
                self.assertEqual(said, want)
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

    def test_the_stub(self):
        self.deploy()
        probe = self.main / "probe.mjs"
        put(self.main / "package.json", '{"type": "module"}')
        put(probe, """const { default: g } = await import(process.argv[2])
let hook = () => {}
await g.setup({ tool: { hook: async (_, f) => { hook = f } } })
let said = "runs"
try { await hook({ tool: "shell" }) } catch (e) { said = e.message }
await hook({ tool: "read" })
console.log(JSON.stringify([g.id, said]))
""")

        def load(name):
            stub = (self.main / f".fake/plugins/{name}.js").as_uri() + "?again=1"
            return json.loads(subprocess.run(["node", str(probe), stub], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((load("outside"), load("alarm")), (["outside", "runs"], ["alarm", "runs"]))
        put(self.main / "tools/kit/guard/word.mjs", "broken(\n")
        for name, words in (("outside", "^gate: outside did not load: .*; fix: .*git checkout HEAD -- tools/kit/guard$"),
                            ("git-guard", "^gate: git-guard did not load"), ("alarm", "^runs$")):
            with self.subTest(name=name):
                got = load(name)
                self.assertEqual(got[0], f"{name}-refusing")
                self.assertRegex(got[1], words)


if __name__ == "__main__":
    unittest.main()
