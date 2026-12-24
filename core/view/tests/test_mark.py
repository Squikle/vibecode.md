"""Which folders get the sign. How it looks needs a real OpenCode: no test here draws it."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

VIEW, NODE = Path(__file__).resolve().parents[1], shutil.which("node")
ASK = "const { onCore } = await import(process.argv[1]); console.log(JSON.stringify(JSON.parse(process.argv[2]).map(onCore)))"


@unittest.skipIf(NODE is None, "no node")
class Mark(unittest.TestCase):
    def test_which_folders_are_on_the_kit(self):
        with tempfile.TemporaryDirectory() as temp:
            top = Path(temp).resolve()
            for path in ("on/.git/HEAD", "on/tools/kit/manifest.json", "on/web/src/a.js", "on/vendor/other/.git/HEAD",
                         "on/lanes/new/.git", "on/lanes/new/tools/kit/manifest.json", "on/lanes/before/.git",
                         "older/.git/HEAD", "older/tools/work/kit.json", "plain/a.txt"):
                (top / path).parent.mkdir(parents=True, exist_ok=True)
                (top / path).write_text("{}", encoding="utf-8")
            want = {"on": True, "on/web/src": True, "on/vendor/other": False, "on/lanes/new": True, "on/lanes/before": False,
                    "older": False, "plain": False, "gone": False}
            folders = json.dumps([str(top / name) for name in want] + [None, ""])
            done = subprocess.run([NODE, "--input-type=module", "-e", ASK, (VIEW / "mark/on_core.js").as_uri(), folders],
                                  capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout), [*want.values(), False, False])


if __name__ == "__main__":
    unittest.main()
