"""The kit is public: no tracked file, by path or by text, names the project it was cut from or its owner (the owner,
2026-12-10: "it's leaking"). Say "the source project" and "the owner". Case-insensitive; the words are built from
parts so this file never holds them (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_portable import REPO, tracked  # noqa: E402

SOURCE, OWNER, HANDLE, SURNAME = "en" + "ide", "mi" + "sha", "squ" + "ik", "dov" + "halov"
# the source project (not inside a word: `selenide`), the owner's first name (not `mishap`), the handle of the owner's
# accounts and folders, the surname
WORDS = re.compile(rf"(?<![a-z]){SOURCE}|{OWNER}(?!p)|{HANDLE}|{SURNAME}", re.I)
# kept, each with why: the repository's own GitHub owner in its URLs (the clone line); a bundled plugin's licence
# holder and package author, which its MIT licence keeps
ALLOWED = re.compile(rf"github\.com[/:]{HANDLE}le/|^Copyright \(c\) \d{{4}} Michael {SURNAME}$|"
                     rf"^\s*\"author\": \"Michael {SURNAME}\",?$", re.I)
PLUGIN = "skills/vibecode/templates/opencode-global/tui-plugins/ctxpick/"


def hits(rel: str, text: str) -> list[str]:
    found = [f"{rel}: its path"] if WORDS.search(rel) else []
    return found + [f"{rel}:{i}: {line.strip()[:100]}" for i, line in enumerate(text.splitlines(), 1)
                    if WORDS.search(ALLOWED.sub("", line))]


def scan(root: Path) -> list[str]:
    found = []
    for rel in tracked(root):
        try:
            found += hits(rel, (root / rel).read_bytes().decode("utf-8", "replace"))
        except OSError:
            continue
    return found


class NoSourceNames(unittest.TestCase):
    maxDiff = None

    def test_no_tracked_file_names_the_source_project_or_the_owner(self):
        self.assertEqual(scan(REPO), [], 'say "the source project" or "the owner"; a URL of the repository itself is kept')

    def test_the_scan_catches_each_word_and_keeps_only_the_allowed(self):
        for text, want in ((SOURCE.title() + "'s board", 1), (f"~/code/{SOURCE.upper()}-wt", 1),
                           (f"({OWNER.title()}, 2026-12-09)", 1), (f"/Users/{HANDLE.title()}/x", 1),
                           (f"https://github.com/{HANDLE.title()}le/vibecode.md", 0),
                           (f"https://github.com/{HANDLE.title()}le/{SOURCE}", 1),
                           (f"see {HANDLE.title()}le", 1), ("a mishap, two mishaps; selenide, gallium arsenide", 0),
                           (f"from{SOURCE.title()} = 1", 1), (rf're.compile(r"\b{SOURCE.title()}\b")', 1),
                           (f"x_{SOURCE}_y", 1), (f"{OWNER}Plans", 1), (f"{OWNER.upper()}PROFILE", 1),
                           (f"by {SURNAME.title()}", 1), (f"Copyright (c) 2026 Michael {SURNAME.title()}", 1)):
            with self.subTest(text=text):
                self.assertEqual(len(hits("a.md", text)), want)
        self.assertEqual(hits(f"t/{SOURCE}-denies.json", ""), [f"t/{SOURCE}-denies.json: its path"])
        for name, line in (("LICENSE", f"Copyright (c) 2026 Michael {SURNAME.title()}"),
                           ("package.json", f'  "author": "Michael {SURNAME.title()}",')):
            with self.subTest(kept=name):
                self.assertEqual(hits(PLUGIN + name, line), [])
                self.assertEqual(len(hits(PLUGIN + name, f"{SOURCE}\n{line} {OWNER}")), 2)

    def test_the_scan_reads_every_tracked_file_whatever_its_name_or_encoding(self):
        line = f"{SOURCE.title()} board"
        plant = {"café.md": line.encode(), "u16le.md": line.encode("utf-16"),
                 "u16be.md": b"\xfe\xff" + line.encode("utf-16-be"), "u8bom.md": line.encode("utf-8-sig"),
                 "copy.md": f"Copyright (c) 2026 Michael {SURNAME.title()}".encode(), "gone.md": b"clean",
                 "clean.md": "naïve café".encode(),
                 PLUGIN + "LICENSE": f"Copyright (c) 2026 Michael {SURNAME.title()}".encode()}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            for rel, data in plant.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(data)
            subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
            (root / "gone.md").unlink()
            got = sorted({h.split(":")[0] for h in scan(root)})
        self.assertEqual(got, ["café.md", "copy.md", "gone.md", "u16be.md", "u16le.md", "u8bom.md"])


if __name__ == "__main__":
    unittest.main()
