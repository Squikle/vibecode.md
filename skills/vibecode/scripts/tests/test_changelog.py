"""`CHANGELOG.md`'s upgrade steps against the code: `deploy.py` never overwrites a file, so a deployed project upgrades
by the steps alone, and a module no step names reaches it as an `ImportError` on its first run."""
import ast
import re
import subprocess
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


if __name__ == "__main__":
    unittest.main()
