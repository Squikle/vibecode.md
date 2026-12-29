"""While the older kit still holds its copies of what moved into machine/, the two are the same, byte for byte, but for the
files named here. Gone with the older kit: then there is nothing to compare."""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("copies", HERE / "copies.py")
copies = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copies)
TOP = HERE.parents[1]

NEW_ONLY = {"machine/command/addons.py", "machine/command/copies.py", "machine/command/home.py"}
CHANGED = {  # its text or its paths follow the new place
    "machine/README.md", "machine/command/kit_install.py", "machine/command/kit_update.py",
    "machine/command/projects.py", "machine/command/setup_new.py", "machine/command/start_art.py", "machine/command/vibecode_cli.py",
    # newer than the older kit: only machine/ is installed, the copy there stays as it was
    "machine/agents/coordinator.md", "machine/command/oc_cli.py", "machine/plugins/pacer/oc_cli.py", "machine/plugins/pacer/pacer.py",
    "machine/tui-plugins/ctxpick/src/core.ts", "machine/tui-plugins/ctxpick/src/select.ts",
    "machine/pacer.md", "machine/reply-style.md", "machine/plugins/news/news-core.js", "machine/plugins/news/panel.jsx", "machine/plugins/pacer/footer.jsx",
    "machine/plugins/pacer/index.js", "machine/plugins/pacer/tui-core.js", "machine/plugins/pacer/tui.js", "machine/tests/news/core.test.js",
    "machine/tests/news/tui.test.js", "machine/tests/pacer/core.test.mjs", "machine/tests/pacer/tui.test.mjs"}
TOOLS = {"oc_cli.py", "row_ledger.py"}  # a project's copy of them lies here in the older kit


class Same(unittest.TestCase):
    def test_what_moved_is_the_same_in_both_places(self):
        differ, seen = [], 0
        for path in sorted((TOP / "machine").rglob("*")):
            rel = path.relative_to(TOP).as_posix()
            if not path.is_file() or "__pycache__" in rel or rel.startswith("machine/command/tests/") or rel in NEW_ONLY | CHANGED:
                continue
            old = TOP / copies.before_of(rel)
            if path.parent == HERE and path.name in TOOLS:
                old = TOP / "skills/vibecode/templates/always/tools/work" / path.name
            if old.is_file():
                seen += 1
                if copies.start.blobs(old.read_bytes()).isdisjoint(copies.start.blobs(path.read_bytes())):
                    differ.append(rel)
        if not seen:
            self.skipTest("the older kit's copies are gone")
        self.assertEqual(differ, [], "change both places, or name the file in CHANGED")


if __name__ == "__main__":
    unittest.main()
