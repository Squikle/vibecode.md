"""The owner runs nothing by hand: "i don't want to run any scripts. I want to tell my coordinator in that project to do it"
(2026-12-23). A message of a guard goes through the coordinator to them, so it hands them no command either. A line that does gets
a place in KEPT, with the reason why no chat can do it."""
import re
import unittest
from pathlib import Path

import common

KEPT = {  # {a file: [a piece of the line that may stay]}
    # a wall: nothing but a keyboard proves that it is the owner who names where the code goes, or who opens a strange folder
    "guard/model-there.js": ["in a terminal in ${root}"],
    "../UPDATE.md": ["**A model that is not on that list** only the owner can name", "may ask once, in the terminal", "Then they type `opencode .vibecode`",
                     "**They push themselves:** give them this line"],  # the last one: what they chose
    "guard/outside.mjs": ["so it takes no words and no chat runs it"],
    "roles/owner.py": ["the owner types `vibecode`", "the owner types this same line", "look like a terminal", "is a terminal too"],
    "engine/opencode.py": ["the owner types `vibecode`"],
    "restart/restart.py": ["1. In a terminal: opencode service start"],  # OpenCode is down, so no chat is there
    "branch/send.py": ["give them the line of Now.md"],  # a sentence to say in the chat
    # the guard refuses these to every chat, also after a yes of theirs
    "branch/half.py": ["Or the owner types in a terminal, only what is missing"], "branch/land.py": ["the owner does that in a terminal; then"],
    "deploy/back.py": ["the owner does this in a terminal, for what was changed"], "deploy/older.py": ["first the owner takes out, in a terminal, each link"],
    "branch/shared.py": ["In a terminal they run {there} worktree prune"],
    # `vibecode` itself, and what they may do when they like to
    "guide/daily-use.md": ["## In your own terminal"], "guide/older-kit.md": ["**`vibecode`** in a terminal"], "guide/start-here.md": ["type `vibecode`"],
    # the last one: with settings that could not be read, the guards refuse `build` this command too, so when the coordinator does not answer only a keyboard is left
    "guide/parts/guard.md": ["You want to do it yourself", "kit.py settings back` in your own terminal"], "guide/parts/lookup.md": ["You can use it too"], "guide/parts/relate.md": ["You can use it too"],
    "roles/briefs/shared.md": ["What was decided holds until the owner changes it"],
}
WHO = r"\b(?:the owner|he)\b(?: themselves| himself)?(?: should| must| may| can| has to)?"  # `they` may be tests or hooks: only with a command behind it
HANDS = re.compile(rf"\bterminal\b|{WHO} (?:runs?|types?|changes?|sets?) (?:it|them|git|kit|`)|\bthey (?:run|type) (?:git |kit |`)|\bthe owner answers\b(?!.*, (?:you run|the coordinator runs)\b.*: kit ).*: kit |print the exact command|\b(?:hand|give) (?:them|the owner) (?:this|the) (?:line|command)", re.I)
NOTE = re.compile(r"\s*(?://|#|\"\"\")")  # a comment of the code: nobody is told it


def places():
    for folder, *ends in (("guard", ".mjs", ".js"), ("deploy", ".py", ".js"), *((x, ".py") for x in ("branch", "engine", "restart", "roles", "tick", "tick/rules", "view")),
                          ("roles", ".md"), ("roles/briefs", ".md"), ("guide", ".md"), ("guide/parts", ".md")):
        yield from (x for x in sorted((common.HERE / folder).iterdir()) if x.suffix in ends and x.name not in ("README.md", "menu.py"))  # the menu lives in a terminal
    yield from (x for x in [common.HERE.parent / "UPDATE.md"] if x.is_file())  # not in a project


def hands(name, text):
    return [f"{name}:{n}: {line.strip()[:200]}" for n, line in enumerate(text.splitlines(), 1)
            if HANDS.search(line) and not (NOTE.match(line) and not name.endswith(".md")) and not any(x in line for x in KEPT.get(name, []))]


class ByHand(unittest.TestCase):
    def test_nobody_hands_the_owner_a_command(self):
        texts = {Path(x).relative_to(common.HERE).as_posix() if common.HERE in x.parents else f"../{x.name}": x.read_text(encoding="utf-8") for x in places()}
        self.assertGreater(len(texts), 100)
        self.assertEqual([row for name, text in texts.items() for row in hands(name, text)], [])
        self.assertEqual([(name, x) for name, some in KEPT.items() if name in texts for x in some if x not in texts[name]], [], "gone: take it out of KEPT")

    def test_a_planted_line_is_seen(self):
        for line in ('"push without it, or the owner runs it in a terminal"', "the owner runs it; on their ask print the exact command", "Then they run git stash push",
                     "Give the owner this line, and wait.", "The owner types `kit ask done 1`",
                     "the owner has to run kit tick once", "If the owner answers here in this chat: kit ask done 1"):
            with self.subTest(line):
                self.assertEqual(len(hands("guard/x.mjs", f"a\n{line}\n")), 1)
        for line in ("the owner asks for it in his own `build` chat", "// the owner runs it in a terminal", "the coordinator runs a plain `git push`", "the tests are slow: they run it twice",
                     "If the owner answers here in this chat, you run: kit ask done 1", "If the owner answers here in this chat, the coordinator runs: kit ask done 1"):
            with self.subTest(line):
                self.assertEqual(hands("guard/x.mjs", line), [])


if __name__ == "__main__":
    unittest.main()
