"""The menu without a terminal: keys in, what is stored and what is shown out. One run in a real one, where Python can make it."""
import os
import re
import sys
import tempfile
import subprocess
import unittest
from unittest import mock
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE), str(Path(__file__).resolve().parent)]
from shop import Shop  # noqa: E402
from view import menu  # noqa: E402

VALUES = {"builders": 4, "top_model": None, "vault": ".work/vault", "ship": "hand"}


def state(names=("big", "small")):
    return {"title": "garden", "rows": menu.rows(VALUES.get, list(names)), "at": 0, "typed": None, "note": None}


def play(s, keys, why=None):
    """What was stored by these keys; `quit` when they end the menu."""
    stored = []

    def put(key, value):
        stored.append((key, value))
        return why, VALUES[key] if why else value
    for key in keys:
        does = menu.press(s, key)
        if does == "quit":
            return [*stored, "quit"]
        if does == "save":
            menu.save(s, put)
    return stored


class Menu(unittest.TestCase):
    def test_keys(self):
        folder = ["down", "down", "enter"]
        cases = [
            (["right", "enter"], [("builders", 5)]), (["right"] * 30 + ["enter"], [("builders", 20)]), (["left"] * 9 + ["enter"], [("builders", 1)]),
            (["right", "left", "enter"], []), (["enter"], []), (["right", "down", "enter"], []), (["right", "esc", "enter"], []),
            (["right", "q"], ["quit"]), (["esc"], ["quit"]), (["quit"], ["quit"]), (["x", "", "back"], []),
            (["down", "right", "enter"], [("top_model", "big")]), (["down", "left", "right", "enter"], [("top_model", "small")]),
            ([*["down"] * 3, "right", "enter"], [("ship", "auto")]), ([*["down"] * 3, "right", "right", "enter"], [("ship", "request")]),
            ([*["down"] * 4, "left", "enter"], [("stop_at", 90)]), ([*["down"] * 6, "right", "right", "enter"], [("context", 450000)]), (["up", "right", "enter"], [("notice", "off")]),
            ([*folder, *["back"] * 20, *'"D:/my q é"', "enter", "q"], [("vault", "D:/my q é"), "quit"]),
            ([*folder, "x", "esc", "q"], ["quit"]), ([*folder, *["back"] * 20, "enter"], []), ([*folder, "enter"], []), ([*folder, "x", "quit"], ["quit"]),
        ]
        for keys, stored in cases:
            with self.subTest(keys):
                self.assertEqual(play(state(), keys), stored)
        self.assertEqual(play(state(names=()), ["down", "enter", *"big", "enter"]), [("top_model", "big")])      # no table of models: typed

    def test_a_refusal_keeps_the_old_value(self):
        for why, value in ((None, 5), ("gate: no; fix: ask", 4)):
            with self.subTest(why):
                s = state()
                play(s, ["right", "enter"], why)
                self.assertEqual((s["rows"][0]["value"], s["rows"][0]["draft"], s["note"][0]), (value, None, why is None))
                self.assertIn(why or "5", s["note"][1])

    def test_a_setting_nobody_knows_yet_keeps_what_counts_without_it(self):
        s = {**state(), "at": 4}
        menu.press(s, "left")
        menu.save(s, lambda key, value: ("gate: no such setting; fix: x", None))
        self.assertEqual((s["rows"][4]["value"], s["note"]), (95, (False, "gate: no such setting; fix: x")))

    def test_saved_is_said_only_of_what_can_be_read_back(self):
        for prints, code, holds, note in (("", 0, [4, 5], None), ("", 0, [4, 4], "kit owner set"), ("gate: no; fix: ask", 1, [4, 4], "gate: no; fix: ask")):
            with self.subTest(prints, holds=holds):
                run = [sys.executable, "-I", "-c", f"import sys; print({prints!r}, file=sys.stderr); sys.exit({code})"]
                with mock.patch.multiple(menu.common, kit_cmd=lambda: run, main_checkout=os.getcwd, owner=mock.Mock(side_effect=holds)):
                    why, now = menu.store("builders", 5)
                self.assertEqual(now, holds[1])
                self.assertIn(note, why) if note else self.assertIsNone(why)

    def test_the_screen(self):
        for keys, says in (([], "‹ 4 ›"), (["right"], "‹ 5 ›"), (["down"], "‹ no limit ›"), (["down"] * 3, "‹ ships when I say so ›"), (["down"] * 6, "‹ 350,000 tokens ›"), (["down"] * 7, "‹ on ›"), (["down", "down", "enter", "x"], ".work/vaultx█")):
            for width in (100, 30):
                with self.subTest(keys, width=width):
                    s = state()
                    play(s, keys)
                    bare = [re.sub(r"\x1b\[[\d;]*m", "", line) for line in menu.lines(s, width)]
                    self.assertLessEqual(max(map(len, bare)), width)
                    if width == 100:
                        self.assertEqual([says in line for line in bare if line.startswith("  ›")], [True])
                        self.assertTrue(all(any(row["label"] in line for line in bare) for row in s["rows"]))

    def test_no_terminal_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=folder, check=True)
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(CORE / "kit.py"), "menu"], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("kit owner set", done.stderr)

    @unittest.skipIf(sys.platform == "win32", "Python makes no terminal on Windows")
    def test_in_a_real_terminal(self):
        import pty
        import select
        import time
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=folder, check=True)
            ours, theirs = pty.openpty()
            run = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(CORE / "kit.py"), "menu"], cwd=folder, stdin=theirs, stdout=theirs, stderr=theirs,
                                   env={**os.environ, "TERM": "xterm"})
            os.close(theirs)

            def until(text, seen=b""):
                end = time.monotonic() + 20
                while text.encode() not in seen and time.monotonic() < end:
                    if select.select([ours], [], [], 0.2)[0]:
                        try:
                            seen += os.read(ours, 4096)
                        except OSError:                     # Linux: the other end is closed
                            break
                self.assertIn(text, seen.decode("utf-8", "replace"))
            until("‹ 4 ›")
            for keys, says in ((b"\x1b[C", "‹ 5 ›"), (b"\x1bOB", "not changed"), (b"\x1b[A", "‹ 4 ›"), (b"q", "\x1b[?1049l")):
                os.write(ours, keys)
                until(says)
            self.assertEqual(run.wait(20), 0)
            os.close(ours)


class Models(Shop):
    def test_a_model_of_another_provider_can_still_be_picked(self):
        """The project says only its id; how strong it is stands in the kit's own table."""
        names = menu.models()
        self.put(".kit/kit.json", {"engine": "fake", "models": {names[1]: {"id": "other/one"}}})
        self.assertEqual(menu.models(), names)


if __name__ == "__main__":
    unittest.main()
