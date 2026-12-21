"""The kit's wiring in this project, in a few seconds: the registry and its agent files agree, the docs' start reads
and budgets hold, every plugin and Node module parses, the git guard still refuses a discard, and no tool imports a
module this project lacks. The kit's own unit tests stay in the kit; this file is the one a deploy writes.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_kit_smoke.py`"""
import ast
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools"
NODE = shutil.which("node")
TIMEOUT = 60  # s per call: each runs in well under one
# (role, a command its git_argv sets refuse, one they let through): the kit's guard rows of tools/work/roles.json
GUARD = (("coordinator", "git reset --hard", "git status"), ("coordinator", "git checkout -- x", "git log -1"))
HARNESS = """const m = await import(process.argv[2]); const fs = await import("node:fs")
const sets = m.kitSets(JSON.parse(fs.readFileSync(process.argv[3], "utf8")))
console.log(JSON.stringify(JSON.parse(process.argv[4]).map(([role, cmd]) => m.refusal(cmd, sets[role]?.sets ?? []))))
"""


def run(*cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=TIMEOUT)


def local_modules() -> set[str]:
    """The names a tool may import besides the standard library: each tools/<part>/ module and package."""
    return {p.stem for p in TOOLS.glob("*/*.py")} | {p.name for p in TOOLS.glob("*/*") if (p / "__init__.py").is_file()}


def imports(tree: ast.AST) -> set[str]:
    """The top names a module imports, those under a `try` that catches ImportError left out (optional by design)."""
    optional = {id(n) for t in ast.walk(tree) if isinstance(t, ast.Try) and any(
        "ImportError" in ast.unparse(h.type or ast.Name("ImportError")) for h in t.handlers) for n in ast.walk(t)}
    names = set()
    for node in ast.walk(tree):
        if id(node) in optional:
            continue
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


class KitSmoke(unittest.TestCase):
    def test_the_registry_parses_and_its_agent_files_match_it(self):
        json.loads((TOOLS / "work" / "roles.json").read_text(encoding="utf-8"))
        done = run(sys.executable, "-I", "-X", "utf8", "tools/work/roles.py", "check")
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-800:])

    def test_the_docs_start_reads_and_budgets_hold(self):
        done = run(sys.executable, "-I", "-X", "utf8", "tools/work/check-docs.py")
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-800:])

    def test_the_gate_config_parses(self):
        config = json.loads((TOOLS / "ci" / "ci.json").read_text(encoding="utf-8"))
        self.assertIsInstance(config.get("parts"), list)
        self.assertTrue(all(isinstance(p, dict) and p.get("name") for p in config["parts"]), config["parts"])

    def test_no_tool_imports_a_module_this_project_lacks(self):
        known, missing = local_modules() | set(sys.stdlib_module_names), []
        for path in sorted(TOOLS.rglob("*.py")):
            if "tests" in path.relative_to(TOOLS).parts or "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            missing += [f"{path.relative_to(ROOT).as_posix()}: {n}" for n in sorted(imports(tree) - known)]
        self.assertEqual(missing, [])

    @unittest.skipUnless(NODE, "no node on PATH: OpenCode runs the plugins itself")
    def test_each_plugin_and_node_module_parses(self):
        files = sorted([*(ROOT / ".opencode" / "plugins").glob("*.js"), *(TOOLS / "work").glob("*.mjs")])
        self.assertTrue(files, "no plugin deployed")
        for path in files:
            with self.subTest(path.relative_to(ROOT).as_posix()):
                done = run(NODE, "--check", str(path))
                self.assertEqual(done.returncode, 0, done.stderr[-800:])

    @unittest.skipUnless(NODE, "no node on PATH: OpenCode runs the plugins itself")
    def test_the_git_guard_refuses_a_discard_and_lets_a_read_run(self):
        calls = [[role, cmd] for role, bad, good in GUARD for cmd in (bad, good)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Path(tmp, "h.mjs")
            harness.write_text(HARNESS, encoding="utf-8")
            done = run(NODE, str(harness), (TOOLS / "work" / "git_argv.mjs").as_uri(),
                       str(TOOLS / "work" / "roles.json"), json.dumps(calls))
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        got = json.loads(done.stdout)
        for (role, cmd), why in zip(calls, got):
            with self.subTest(role=role, cmd=cmd):
                self.assertEqual(bool(why), any(cmd == bad for _, bad, _ in GUARD), why)


if __name__ == "__main__":
    unittest.main()
