"""`CHANGELOG.md`'s upgrade steps against the code: `deploy.py` never overwrites a file, so a deployed project upgrades
by the steps alone, and a module no step names reaches it as an `ImportError` on its first run."""
import ast
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CI = REPO / "skills/vibecode/templates/always/tools/ci"


def sections() -> list[str]:
    """Each `### Upgrade` part's text, newest version first."""
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"(?m)^### Upgrade.*\n", text):
        body = text[m.end():]
        end = re.search(r"(?m)^#{2,3} ", body)
        out.append(body[:end.start()] if end else body)
    return out


def names(text: str, name: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text))


def imported(entry: str) -> set[str]:
    """The `tools/ci` modules `<entry>.py` loads, directly or through one another."""
    seen, todo = set(), [entry]
    while todo:
        mod = todo.pop()
        if mod in seen or not (CI / f"{mod}.py").is_file():
            continue
        seen.add(mod)
        for node in ast.walk(ast.parse((CI / f"{mod}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                todo += [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                todo.append(node.module.split(".")[0])
    return seen - {entry}


class UpgradeSteps(unittest.TestCase):
    def test_the_newest_part_that_takes_gate_py_names_each_module_it_imports(self):
        part = next((s for s in sections() if names(s, "gate.py")), "")
        self.assertTrue(part, "no upgrade part names gate.py")
        mods = imported("gate")
        self.assertIn("lock", mods)
        for mod in sorted(mods):
            with self.subTest(module=mod):
                self.assertTrue(names(part, f"{mod}.py"), f"gate.py imports {mod}.py; its upgrade part never names it")

    def test_each_ci_tool_and_its_data_since_the_first_release_is_named_by_some_upgrade_step(self):
        """A file the first release shipped is in every deployed project; a later one reaches it only by a step."""
        first = re.findall(r"(?m)^## (v\S+)", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"))[-1]
        done = subprocess.run(["git", "ls-tree", "-r", "--name-only", first, "--", CI.relative_to(REPO).as_posix()],
                              cwd=REPO, capture_output=True, text=True)
        if done.returncode:
            self.skipTest(f"no tag {first} in this clone")
        shipped, every = {Path(p).name for p in done.stdout.splitlines()}, "\n".join(sections())
        self.assertIn("gate.py", shipped)
        for path in sorted(p for p in CI.iterdir() if p.suffix in (".py", ".json") and p.name not in shipped):
            with self.subTest(file=path.name):
                self.assertTrue(names(every, path.name), f"tools/ci/{path.name} is in no upgrade step")


class Merges(unittest.TestCase):
    def test_two_branches_each_adding_an_entry_at_the_top_merge_with_no_conflict_and_keep_both(self):
        """`.gitattributes` `CHANGELOG.md merge=union`: every stacked kit merge stopped on this file's top lines."""
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                   "-c", "commit.gpgsign=false", *args], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", env=env)

        def entry(branch: str, text: str) -> None:
            log = work / "CHANGELOG.md"
            self.assertEqual(git("checkout", "-q", "-B", branch, "main").returncode, 0)
            log.write_text(log.read_text(encoding="utf-8").replace("### New\n\n", f"### New\n\n{text}", 1),
                           encoding="utf-8")
            self.assertEqual(git("commit", "-q", "-am", f"Add {branch}").returncode, 0)

        a = "- **The first branch's change**: its two\n  lines.\n"
        b = "- **The second branch's change**: its line.\n"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.assertEqual(git("init", "-q", "-b", "main").returncode, 0)
            shutil.copyfile(REPO / ".gitattributes", work / ".gitattributes")
            (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n### New\n\n- **An old entry**.\n",
                                               encoding="utf-8")
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-q", "-m", "Seed").returncode, 0)
            entry("one", a)
            entry("two", b)
            tree = git("merge-tree", "--write-tree", "one", "two")   # the kit's merge script checks by this first
            self.assertEqual(tree.returncode, 0, tree.stdout)
            done = git("merge", "-q", "--no-edit", "one")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            text = (work / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertEqual([text.count(a), text.count(b), text.count("An old entry"), text.count("<<<<<<<")],
                             [1, 1, 1, 0], text)


if __name__ == "__main__":
    unittest.main()
