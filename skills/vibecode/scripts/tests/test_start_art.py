"""start_art.py: the start's picture and the preview's menu (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "start_art.py"
spec = importlib.util.spec_from_file_location("start_art", SOURCE)
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)

DIRTY = "a\x1b]0;owned\x07b"
SHOW = [  # columns, lines, more env, at a terminal, rows drawn (0: silent)
    (120, 30, {}, True, 25),
    (80, 24, {}, True, 19),
    (52, 24, {}, True, 6),
    (51, 24, {}, True, 5),
    (40, 12, {}, True, 5),
    (19, 12, {}, True, 1),
    (8, 5, {}, True, 1),
    (120, 30, {"NO_COLOR": "1"}, True, 0),
    (120, 30, {"VIBECODE_ART": "0"}, True, 0),
    (120, 30, {"CI": "true"}, True, 0),
    (120, 30, {"TERM": "dumb"}, True, 0),
    (120, 30, {}, False, 0),
]
KEYS = [(["²", "enter"], 0), (["①", "down", "enter"], 1), (["2", "enter"], 1), (["2", "esc"], None), (["0", "9", "enter"], 0), (["²", "esc"], None)]


class Terminal(io.StringIO):
    encoding = "utf-8"

    def __init__(self, tty: bool = True):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


class Screen(unittest.TestCase):
    def test_show_fits_the_window_or_stays_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "a-project-with-a-long-name-of-its-own")
            Path(folder, ".work").mkdir(parents=True)
            Path(folder, ".work/seat.json").write_text(json.dumps({"env": DIRTY, "since": "2026-12-22"}), encoding="utf-8")
            for cols, lines, env, tty, rows in SHOW:
                with self.subTest(cols=cols, lines=lines, env=env, tty=tty):
                    out = Terminal(tty)
                    with mock.patch.object(art.shutil, "get_terminal_size", return_value=(cols, lines)), \
                            mock.patch.object(art, "branch_of", return_value="feature/a-long-branch-" + DIRTY), \
                            mock.patch.object(art, "enable_ansi", return_value=lambda: None), \
                            mock.patch.object(sys, "stdin", Terminal()):
                        top = art.show(folder, stream=out, env=env)
                    self.assertEqual(len(top), rows)
                    shown = re.sub(r"\x1b\[[0-9;]*m", "", out.getvalue()).split("\n")[:-1]
                    self.assertEqual(len(shown), rows)
                    self.assertLessEqual(max(map(len, shown), default=0), cols)
                    self.assertTrue(all(map(str.isprintable, shown)), shown)

    def test_what_the_screen_menu_lets_you_pick(self):
        row = lambda name, base=True, reachable=True: {
            "name": name, "path": f"/dev/{name}", "kit": "old vibecode", "branch": "main", "env": "pi", "used": None,
            "here": False, "base": base, "reachable": reachable}
        ok, slow, gone, new = row("app"), row("app2", None), row("nas", True, False), row("new", False)
        many = [row(f"p{n}") for n in range(12)]
        for rows, keys, picked in (
                ([ok, new], ["enter"], 0), ([ok, new], ["2", "enter"], 1), ([ok, new], ["2", "up", "enter"], 0),
                ([slow, ok], ["enter", "esc"], None), ([slow, ok], ["1", "enter"], 0), ([slow, ok], ["down", "enter"], 0),
                ([ok, gone], ["2", "enter", "esc"], None), ([ok, gone], ["down", "enter", "up", "enter"], 0),
                ([gone, new], ["enter", "esc"], None), ([gone, new], ["up", "enter"], 1),
                (many, ["1", "2", "enter"], 11), (many, ["1", "enter"], 0), (many, ["2", "enter"], 1), (many, ["1", "down", "enter"], 1)):
            with self.subTest(first=rows[0]["name"], rows=len(rows), keys=keys):
                menus = art.Menus(Terminal(), {}, 120, 30, "a", "full", [])
                with mock.patch.object(art, "enable_ansi", return_value=lambda: None), \
                        mock.patch.object(art, "pressed", iter(keys).__next__), \
                        mock.patch.object(art, "drop_typed"):
                    self.assertEqual(menus.project(rows), picked)
        long = dict(row("a-project-with-a-rather-long-name"), used=1e9)  # its last use stays in the box
        light = dict(ok, kit="new vibecode")
        for cols in (120, 80, 60):  # in the narrow one the branch goes first
            with self.subTest(cols=cols):
                box = art.Menus(Terminal(), {}, cols, 30, "a", "full", []).project_box([long, light, new], 0)
                first, second, third = ("".join(ch for ch, _, _ in line) for line in box[1:4])
                self.assertRegex(first, r" old vibecode +" + "main +" * (cols > 60) + r"pi +2001-09-\d\d")
                self.assertRegex(second, r"app +◆ new vibecode  +")
                self.assertIn("no vibecode yet: set it up here ", third)
                self.assertLessEqual(max(map(len, box)), cols)
        with self.assertRaises(ValueError):  # a two-column character would break the redraw: the plain question
            art.Menus(Terminal(), {}, 120, 30, "a", "full", []).project([row("\u4e2d\u6587"), ok])

    def test_a_key_typed_before_a_menu_shows_never_answers_it(self):
        row = {"name": "app", "path": "/dev/app", "kit": "old vibecode", "branch": "main", "env": "pi", "used": None,
               "here": True, "base": True, "reachable": True}
        asks = {"project": lambda menus: menus.project([row, dict(row, name="web")]),
                "cli": lambda menus: menus.cli({"claude": "1", "pi": "1"}, {}, "pi", "app")}
        for which, ask in asks.items():
            with self.subTest(menu=which):
                waiting = ["enter"]  # typed while the start was busy

                class Typist(Terminal):
                    def write(self, text):
                        if not self.getvalue():
                            waiting.append("esc")  # typed at the menu on screen
                        return super().write(text)

                with mock.patch.object(art, "enable_ansi", return_value=lambda: None), \
                        mock.patch.object(art, "pressed", lambda: waiting.pop(0)), \
                        mock.patch.object(art, "drop_typed", waiting.clear):
                    self.assertIsNone(ask(art.Menus(Typist(), {}, 120, 30, "a", "full", [])))

    def test_dropping_typed_keys_empties_the_keyboard(self):
        typed = ["\r", "2"]
        windows = types.SimpleNamespace(kbhit=lambda: bool(typed), getwch=lambda: typed.pop(0))
        posix = types.SimpleNamespace(TCIFLUSH=0, tcflush=lambda fd, which: typed.clear())
        with mock.patch.dict(sys.modules, msvcrt=windows, termios=posix), \
                mock.patch.object(sys, "stdin", mock.Mock(fileno=lambda: 0)):
            art.drop_typed()
        self.assertEqual(typed, [])

    def test_no_seat_of_the_old_kit_on_the_new_core(self):
        for name, files, at, seat in (
                ("the old kit", ("tools/work/kit.json",), "", True), ("no kit", (), "", True),
                ("both kits", ("tools/work/kit.json", "tools/kit/manifest.json"), "", False),
                ("the new core", ("tools/kit/manifest.json",), "", False),
                ("a folder in it", ("tools/kit/manifest.json",), "src", False)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                for rel in (".git/HEAD", *files, str(Path(at, ".work/seat.json"))):
                    Path(tmp, rel).parent.mkdir(parents=True, exist_ok=True)
                    Path(tmp, rel).write_text(json.dumps({"env": "claude", "since": "2026-12-01"}), encoding="utf-8")
                self.assertEqual([label for label, _ in art.facts(Path(tmp, at))],
                                 ["version", "project", "branch"] + ["seat"] * seat)

    def test_the_branch_needs_no_git_and_an_off_switch_reads_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".git").mkdir()
            Path(tmp, ".git/HEAD").write_text("ref: refs/heads/feat/x\n", encoding="utf-8")
            with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a process was started")):
                self.assertIn(("branch", "feat/x"), art.facts(tmp))
            for env in ({"VIBECODE_ART": "0"}, {"NO_COLOR": "1"}, {"CI": "true"}):
                with self.subTest(env=env), mock.patch.object(art, "branch_of") as read, \
                        mock.patch.object(art, "real_console", return_value=True), \
                        mock.patch.object(art.shutil, "get_terminal_size", return_value=(120, 30)), \
                        mock.patch.object(sys, "stdin", Terminal()):
                    self.assertIsNone(art.opening(tmp, Terminal(), env))
                    read.assert_not_called()

    def test_a_write_cut_halfway_leaves_no_colour_on(self):
        class Cut(Terminal):
            def write(self, text):
                if not self.getvalue():
                    super().write(text[:len(text) // 2])
                    raise OSError("cut")
                return super().write(text)

        out = Cut()
        with mock.patch.object(art, "enable_ansi", return_value=lambda: None), self.assertRaises(OSError):
            art.write(out, [[("x", (1, 2, 3), None)] * 20], {})
        self.assertTrue(out.getvalue().endswith("\x1b[0m"), ascii(out.getvalue()))

    def test_no_control_character_reaches_the_menu(self):
        for key in ("name", "branch", "env"):
            with self.subTest(entered=key):
                row = {"name": "n", "path": "/p/n", "kit": "old vibecode", "branch": "b", "env": "pi", "used": None,
                       "base": True, "reachable": True, key: DIRTY}
                drawn = art.project_menu([row], 0, 70, 1, 1)
                self.assertTrue(all(ch.isprintable() for line in drawn for ch, _, _ in line))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(art, "branch_of", return_value=DIRTY):
            Path(tmp, ".work").mkdir()
            Path(tmp, ".work/seat.json").write_text(json.dumps({"env": DIRTY}), encoding="utf-8")
            for folder in (Path(tmp), Path(tmp, DIRTY)):
                with self.subTest(made=folder.name):
                    row = art.sample_rows(folder, True)[0]
                    values = [row["name"], row["branch"], row["env"]]
                    self.assertTrue(all(map(str.isprintable, values)), values)

    def test_a_key_that_only_looks_like_a_digit_picks_nothing(self):
        for keys, picked in KEYS:
            with self.subTest(keys=keys):
                self.assertEqual(art.choose(3, 0, iter(keys).__next__, lambda at: None), picked)

    def test_a_cyrillic_branch_is_read_without_utf8_mode(self):
        branch = "ветка-ист"
        code = ("import importlib.util as u, sys; s = u.spec_from_file_location('a', sys.argv[1]); "
                "a = u.module_from_spec(s); s.loader.exec_module(a); print(ascii(a.branch_of(sys.argv[2])))")
        with tempfile.TemporaryDirectory() as tmp:
            for args in (["init", "-q", "-b", branch], ["commit", "-q", "--allow-empty", "-m", "x"]):
                subprocess.run(["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                "commit.gpgsign=false", *args], check=True, capture_output=True)
            r = subprocess.run([sys.executable, "-I", "-X", "utf8=0", "-c", code, str(SOURCE), tmp],
                               capture_output=True, text=True, errors="replace")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ascii(branch)), r.stderr)


if __name__ == "__main__":
    unittest.main()
