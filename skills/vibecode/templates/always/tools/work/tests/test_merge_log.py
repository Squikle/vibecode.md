"""tools/work/merge-log.py: each refusal adds nothing, and a left-out --from or --try comes from the batch's spec or
its reports. `python3 -I -X utf8 -m unittest discover -s tools/work/tests` (needs git)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "merge-log.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
MERGES = "# Merges\n\n<!-- merge-log.py adds each new entry below this line, newest first -->\n"
SPEC = "# x\n\n**Try:** open the board\n"
T = "DNEW-"  # split in two: no line of this file is a token a merge would number (merge_text.DNEW)


def put(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


class Entry(unittest.TestCase):
    CASES = [  # (name, files besides MERGES, args besides --batch x --sha --what --up, exit code, text it prints or adds)
        ("given", {}, ["--try", "t", "--from", "`docs/specs/x.md`"], 0, "- **Try:** t\n- **From:** `docs/specs/x.md`\n"),
        ("spec try and cause", {"docs/specs/x.md": SPEC}, [], 0,
         "- **Try:** open the board\n- **From:** `docs/specs/x.md`\n"),
        ("done spec", {"docs/specs/done/x.md": SPEC}, [], 0, "- **From:** `docs/specs/done/x.md`\n"),
        ("report try and from", {".work/x/report.md": "From: `parent`\n\n**Try it:** click Save\n"}, [], 0,
         "- **Try:** click Save\n- **From:** `x` (From: `parent`)\n"),  # no .work/parent/: the batch is the cause
        ("no cause", {}, ["--try", "t", "--from", "it was needed"], 2, "NO CAUSE"),
        ("no cause found", {}, ["--try", "t"], 2, "not given, and no spec"),
        ("no try", {".work/x/report.md": "From: `parent`\n"}, [], 2, "NO TRY: no --try"),
        ("token", {}, ["--try", f"see {T}x", "--from", "`docs/specs/x.md`"], 2, f"TOKEN IN ENTRY: {T}x in --try"),
        ("merges changed", {"docs/MERGES.md": MERGES + "an edit\n"}, ["--try", "t", "--from", "`x`"], 2,
         "MERGES CHANGED: docs/MERGES.md"),
    ]

    def test_each_refusal_and_each_default(self):
        for name, files, args, rc, said in self.CASES:
            with self.subTest(name), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                root = Path(tmp)
                put(root, "docs/MERGES.md", MERGES)
                put(root, ".gitignore", ".work/\n")
                for git in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "start"]):
                    subprocess.run(["git", "-C", tmp, *git], check=True, env=ENV, capture_output=True)
                for rel, text in files.items():
                    put(root, rel, text)
                got = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "--file", str(root / "docs/MERGES.md"),
                                      "--batch", "x", "--sha", "abc12345", "--what", "w", "--up", "no, docs only",
                                      "--when", "2026-12-09 10:00", "--no-recall", *args],
                                     capture_output=True, text=True, encoding="utf-8", env=ENV)
                self.assertEqual(got.returncode, rc, got.stdout + got.stderr)
                text = (root / "docs/MERGES.md").read_text(encoding="utf-8")
                if rc:
                    self.assertIn(said, got.stderr)
                    self.assertNotIn("### ", text)
                else:
                    self.assertIn(said, text)


if __name__ == "__main__":
    unittest.main()
