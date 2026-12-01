"""Every tool script runs under `python3 -I` (the briefs' way): `-I` implies `-P`, so the script's own folder is not on
`sys.path` and a sibling import fails unless the script puts it there first.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # the checkout (or, in the kit, its `always` group)


def scripts() -> list[Path]:
    return [p for p in sorted((ROOT / "tools").rglob("*.py")) if "tests" not in p.parts and "__pycache__" not in p.parts
            and "__main__" in p.read_text(encoding="utf-8", errors="replace")]


def late_sibling_import(path: Path) -> str | None:
    """The first top-level import of a sibling module that comes before any `sys.path` line, else None."""
    src = path.read_text(encoding="utf-8", errors="replace")
    siblings = {p.stem for p in path.parent.glob("*.py")} - {path.stem}
    for node in ast.parse(src).body:
        if "sys.path" in (ast.get_source_segment(src, node) or ""):
            return None
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [(node.module or "").split(".")[0]]
        else:
            continue
        if siblings & set(names):
            return f"{path.relative_to(ROOT).as_posix()}:{node.lineno} imports {sorted(siblings & set(names))}"
    return None


class Isolated(unittest.TestCase):
    def test_each_tool_script_puts_its_folder_on_the_path_before_a_sibling_import(self):
        found = scripts()
        self.assertTrue(found)
        late = [hit for p in found if (hit := late_sibling_import(p))]
        self.assertEqual(late, [])


if __name__ == "__main__":
    unittest.main()
