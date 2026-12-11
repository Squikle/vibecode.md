"""The kit is public: no tracked file, by path or by text, names the project it was cut from or its owner (the owner,
2026-12-10: "it's leaking"). Say "the source project" and "the owner". Case-insensitive; the words are built from
parts so this file never holds them (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import re
import sys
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


def hits(rel: str, text: str) -> list[str]:
    found = [f"{rel}: its path"] if WORDS.search(rel) else []
    return found + [f"{rel}:{i}: {line.strip()[:100]}" for i, line in enumerate(text.splitlines(), 1)
                    if WORDS.search(ALLOWED.sub("", line))]


class NoSourceNames(unittest.TestCase):
    maxDiff = None

    def test_no_tracked_file_names_the_source_project_or_the_owner(self):
        found = []
        for rel in tracked():
            try:
                found += hits(rel, (REPO / rel).read_bytes().decode("utf-8", "replace"))
            except OSError:
                continue
        self.assertEqual(found, [], 'say "the source project" or "the owner"; a URL of the repository itself is kept')

    def test_the_scan_catches_each_word_and_keeps_only_the_allowed(self):
        for text, want in ((SOURCE.title() + "'s board", 1), (f"C:/Projects/{SOURCE.upper()}-wt", 1),
                           (f"({OWNER.title()}, 2026-12-09)", 1), (f"C:/Users/{HANDLE.title()}/x", 1),
                           (f"https://github.com/{HANDLE.title()}le/vibecode.md", 0),
                           (f"see {HANDLE.title()}le", 1), ("a mishap; selenide", 0),
                           (f"Copyright (c) 2026 Michael {SURNAME.title()}", 0), (f"by {SURNAME.title()}", 1)):
            with self.subTest(text=text):
                self.assertEqual(len(hits("a.md", text)), want)
        self.assertEqual(hits(f"t/{SOURCE}-denies.json", ""), [f"t/{SOURCE}-denies.json: its path"])


if __name__ == "__main__":
    unittest.main()
