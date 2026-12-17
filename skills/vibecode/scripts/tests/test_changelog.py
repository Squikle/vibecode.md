"""`CHANGELOG.md`'s upgrade steps against the code: `deploy.py` never overwrites a file, so a deployed project upgrades
by the steps alone, and a module no step names reaches it as an `ImportError` on its first run. And its shape, which
a `union` merge (`.gitattributes`) never stops on."""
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


def shape(text: str) -> list[str]:
    """What a `union` merge of this file can leave unseen: an entry cut short (two new entries ending in the same
    line share it, so the first loses its end) and a `**lead**` twice in one release (both sides of an edited line)."""
    out, leads, release, entry = [], set(), "", []
    for n, line in enumerate([*text.splitlines(), ""], 1):
        if entry and not (line.startswith("  ") and line.strip()):
            if not entry[-1][1].rstrip().endswith("."):
                out.append(f"line {entry[-1][0]}: the entry from line {entry[0][0]} ends without a full stop")
            entry = []
        if line.startswith("## "):
            release, leads = line, set()
        if line.startswith("- "):
            entry = [(n, line)]
            lead = re.match(r"- \*\*(.+?)\*\*", line)
            if lead and lead[1] in leads:
                out.append(f"line {n}: **{lead[1]}** twice under {release}")
            leads |= {lead[1]} if lead else set()
        elif entry:
            entry.append((n, line))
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
    SEED = "# Changelog\n\n## Unreleased\n\n### New\n\n- **An old entry**: its text.\n"

    def merged(self, one, two) -> str:
        """`CHANGELOG.md` after branch `two` (`SEED` through `two(text)`) merges `one` under the kit's `.gitattributes`."""
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}   # a hook's GIT_DIR: the clone
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

        def git(*args) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                   "-c", "commit.gpgsign=false", *args], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", env=env)

        with tempfile.TemporaryDirectory() as tmp:
            work, log = Path(tmp), Path(tmp, "CHANGELOG.md")
            self.assertEqual(git("init", "-q", "-b", "main").returncode, 0)
            shutil.copyfile(REPO / ".gitattributes", work / ".gitattributes")
            log.write_text(self.SEED, encoding="utf-8")
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-q", "-m", "Seed").returncode, 0)
            for branch, edit in (("one", one), ("two", two)):
                self.assertEqual(git("checkout", "-q", "-B", branch, "main").returncode, 0)
                log.write_text(edit(self.SEED), encoding="utf-8")
                self.assertEqual(git("commit", "-q", "-am", f"Add {branch}").returncode, 0)
            tree = git("merge-tree", "--write-tree", "one", "two")   # the kit's merge script checks by this first
            self.assertEqual(tree.returncode, 0, tree.stdout)
            done = git("merge", "-q", "--no-edit", "one")   # into `two`, checked out last
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return log.read_text(encoding="utf-8")

    @staticmethod
    def top(entry: str):
        return lambda text: text.replace("### New\n\n", f"### New\n\n{entry}", 1)

    def test_two_branches_each_adding_an_entry_at_the_top_merge_with_no_conflict_and_keep_both(self):
        """`.gitattributes` `CHANGELOG.md merge=union`: every stacked kit merge stopped on this file's top lines."""
        a = "- **The first branch's change**: its two\n  lines.\n"
        b = "- **The second branch's change**: its line.\n"
        text = self.merged(self.top(a), self.top(b))
        self.assertEqual([text.count(a), text.count(b), text.count("An old entry"), text.count("<<<<<<<"), shape(text)],
                         [1, 1, 1, 0, []], text)

    def test_what_union_loses_without_a_conflict_the_shape_check_finds(self):
        """`union` stops on nothing: two new entries ending in one same line share it; an edit of the newest entry's
        first line beside a new entry keeps the old line and the new."""
        cases = {"one same last line": (self.top("- **A**: its text,\n  tests: `t.py`.\n"),
                                        self.top("- **B**: its text,\n  tests: `t.py`.\n"), "ends without a full stop"),
                 "an edited lead": (lambda s: s.replace("its text.", "its text, fixed."),
                                    self.top("- **B**: its line.\n"), "**An old entry** twice")}
        for case, (one, two, found) in cases.items():
            with self.subTest(case=case):
                text = self.merged(one, two)
                self.assertIn(found, " ".join(shape(text)), text)

    def test_this_changelog_has_no_entry_cut_short_or_twice(self):
        self.assertEqual(shape((REPO / "CHANGELOG.md").read_text(encoding="utf-8")), [])


if __name__ == "__main__":
    unittest.main()
