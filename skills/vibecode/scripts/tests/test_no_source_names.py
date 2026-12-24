"""The kit is public: no tracked file, by path or by text, names the project it was cut from, its owner (the owner,
2026-12-10: "it's leaking") or the owner's machines (2026-12-11: the kit stays generic). Say "the source project",
"the owner" and "the second machine". Case-insensitive, the machines' words not; the words are built from
parts so this file never holds them (run: python3 -X utf8 -m unittest discover -s scripts/tests).
Read: every tracked file (a tracked file it cannot read fails), as UTF-8 or, by its BOM, UTF-16; binary files as bytes.
Out of reach, so nobody counts on it: compressed or encoded content (gzip, base64), a word split across lines or by
a mark (`En-` / `Ide`), UTF-16 without a BOM, UTF-32, pushed commit messages (they stay as they are;
`test_unpushed_messages.py` reads the ones not pushed yet)."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_portable import REPO, tracked  # noqa: E402

SOURCE, OWNER, HANDLE, SURNAME = "en" + "ide", "mi" + "sha", "squ" + "ik", "dov" + "halov"
FIRST = "Mich" + "ael"  # the first name: with the surname it is a hit in the kept lines (KEPT, below) too
# the source project, the owner's first name, the handle of the owner's accounts and folders, the surname. Each
# exception names its English words exactly, never "after a letter" or "before a letter": under re.I that would hide
# `fromSource`, `\bSource` and `OwnerPlans`. Kept: the chemistry words `selenide` and `arsenide`, and `mishap(s)`.
MAC_WORD, PC_WORD = "ma" + "c", "p" + "c"
# the owner's machines (kit-generic-remote): the whole words MAC_WORD and its .title(), PC_WORD and its .upper(), case-sensitive,
# each with any digits after it (a host alias such as a second one of them: no alias is written here), and a chip
# (`M<n> Pro`, `Max`, `Ultra`). Say "the second machine", "this machine" or the system, `macOS`. Kept: `macOS` (no
# whole word), the pacer counters' tag `[PC]`, git's flag string `pC`, the upper-case word of a network address.
MACHINE = (rf"(?-i:\b(?:{MAC_WORD}|{MAC_WORD.title()}|{PC_WORD}|(?<!\[){PC_WORD.upper()}|{PC_WORD.upper()}(?!\]))\d*\b"
           rf"|\bM\d+ (?:Pro|Max|Ultra)\b)")
PRIVATE_FILE, PRIVATE_ENV = "info/private-words", "VIBECODE_PRIVATE_WORDS"
# words too private to write here even in parts (a private folder, a host alias): one a line in the clone's
# `.git/info/private-words` (never tracked, shared by its worktrees; `#` starts a comment) or comma-separated in
# VIBECODE_PRIVATE_WORDS. Each is a hit as a whole word (`_` and `-` part words), any case.


def private_words(root: Path = REPO, env=os.environ) -> list[str]:
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"], capture_output=True, text=True)
    path = (root / done.stdout.strip() / PRIVATE_FILE) if done.returncode == 0 else None
    lines = path.read_text(encoding="utf-8").splitlines() if path and path.is_file() else []
    return sorted({w.strip() for w in [*lines, *env.get(PRIVATE_ENV, "").split(",")]
                   if w.strip() and not w.strip().startswith("#")})


def words(private: list[str]) -> re.Pattern:
    return re.compile(rf"(?<!sel|ars){SOURCE}|{OWNER}(?!ps?\b)|{HANDLE}|{SURNAME}|{MACHINE}"
                      + "".join(f"|(?<![^\\W_]){re.escape(w)}(?![^\\W_])" for w in private), re.I)


WORDS = words(private_words())
# kept everywhere: the repository's own GitHub owner in its URLs (the clone line); only the `github.com/<owner>/`
# part is removed, the rest of the line is still scanned
URL = re.compile(rf"github\.com[/:]{HANDLE}le/", re.I)
# kept in these files only: a verbatim copy of the owner's ctxpick plugin (upstream on GitHub, updated by recopying,
# templates/opencode-global/README.md). The handle stands in them, by the owner's word; a recopy may bring the full name back: a hit
PLUGIN = "skills/vibecode/templates/opencode-global/tui-plugins/ctxpick/"
MOVED = "machine/tui-plugins/ctxpick/"  # its home; PLUGIN goes with the older kit
HOLDER = re.compile(rf"^Copyright \(c\) \d{{4}} {HANDLE}$", re.I)  # the license's own line, the kit's too (the owner's word)
KEPT = {"LICENSE": HOLDER} | {place + name: line for place in (PLUGIN, MOVED) for name, line in (
    ("LICENSE", HOLDER), ("package.json", re.compile(rf'^\s*"author": "{HANDLE}",?$', re.I)))}


def hits(rel: str, text: str, found_by: re.Pattern = WORDS) -> list[str]:
    kept = KEPT.get(rel)
    found = [f"{rel}: its path"] if found_by.search(rel) else []
    return found + [f"{rel}:{i}: {line.strip()[:100]}" for i, line in enumerate(text.splitlines(), 1)
                    if not (kept and kept.match(line)) and found_by.search(URL.sub("", line))]


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # UTF-16 by its BOM: an older shell's redirect writes it
        return data.decode("utf-16", "replace")
    return data.decode("utf-8-sig", "replace")


def scan(root: Path) -> list[str]:
    found = []
    for rel in tracked(root):
        try:
            data = (root / rel).read_bytes()
        except OSError as e:
            found.append(f"{rel}: tracked but unreadable ({type(e).__name__}): restore it or `git rm` it")
            continue
        found += hits(rel, decode(data))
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
                           (f"by {SURNAME.title()}", 1), (f"Copyright (c) 2026 {FIRST} {SURNAME.title()}", 1)):
            with self.subTest(text=text):
                self.assertEqual(len(hits("a.md", text)), want)
        self.assertEqual(hits(f"t/{SOURCE}-denies.json", ""), [f"t/{SOURCE}-denies.json: its path"])
        for text, want in ((f'{{"name": "{MAC_WORD}"}}', 1), (f"the {MAC_WORD.title()}'s git", 1), (f"unit-{PC_WORD}", 1),
                           (f"on the owner's {PC_WORD.upper()}", 1), (f"ssh {MAC_WORD}7 true", 1), (f"{PC_WORD.upper()}3 runs", 1),
                           ("an M1" + " Pro, 16 GB", 1), ("an M3" + " Pro", 1), ("an M3" + " Max", 1), (f"{PC_WORD.upper()}] or [{PC_WORD.upper()}", 1),
                           ("macOS 26 on arm64", 0), (f"[{PC_WORD.upper()}] 3 calls", 0), ("git log -pC", 0),
                           (f"{MAC_WORD.upper()} address, H{MAC_WORD.upper()}", 0), (f"{MAC_WORD}hine, {PC_WORD}s, ci_{MAC_WORD}_only", 0),
                           ("M1 milestone", 0)):
            with self.subTest(machine=text):
                self.assertEqual(len(hits("a.md", text)), want)
        self.assertEqual(hits(f"t/{MAC_WORD}-only.json", ""), [f"t/{MAC_WORD}-only.json: its path"])
        for name, line in (("LICENSE", f"Copyright (c) 2026 {HANDLE.title()}"),
                           (PLUGIN + "LICENSE", f"Copyright (c) 2026 {HANDLE.title()}"),
                           (PLUGIN + "package.json", f'  "author": "{HANDLE.title()}",')):
            with self.subTest(kept=name):
                self.assertEqual(hits(name, line), [])
                self.assertEqual(len(hits(name, line.replace(HANDLE.title(), f"{FIRST} {SURNAME.title()}"))), 1)
                self.assertEqual(len(hits(name, f"{SOURCE}\n{line} {OWNER}")), 2)

    def test_private_words_come_from_the_clone_s_git_folder_and_the_env_and_are_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            Path(tmp, ".git", PRIVATE_FILE).parent.mkdir(exist_ok=True)
            Path(tmp, ".git", PRIVATE_FILE).write_text("# the owner's\nzq-v9\n\n", encoding="utf-8")
            got = private_words(Path(tmp), {PRIVATE_ENV: " qx7 ,,"})
        self.assertEqual(got, ["qx7", "zq-v9"])
        self.assertEqual(private_words(Path(tmp), {}), [])  # no clone, no env: none
        for text, want in (("in ZQ-V9/notes", 1), ("ssh qx7 true", 1), ("x_qx7_y", 1), ("a zq-v plan", 0),
                           ("qx70 and aqx7", 0)):
            with self.subTest(private=text):
                self.assertEqual(len(hits("a.md", text, words(got))), want)

    def test_this_clone_names_its_private_words(self):
        if not private_words():
            self.skipTest(f"no private words: list them in .git/{PRIVATE_FILE} or {PRIVATE_ENV}")

    def test_the_scan_reads_every_tracked_file_whatever_its_name_or_encoding(self):
        line = f"{SOURCE.title()} board"
        plant = {"café.md": line.encode(), "u16le.md": line.encode("utf-16"),
                 "u16be.md": b"\xfe\xff" + line.encode("utf-16-be"), "u8bom.md": line.encode("utf-8-sig"),
                 "copy.md": f"Copyright (c) 2026 {FIRST} {SURNAME.title()}".encode(), "gone.md": b"clean",
                 "clean.md": "naïve café".encode(),
                 PLUGIN + "LICENSE": f"Copyright (c) 2026 {HANDLE.title()}".encode()}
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
