"""update_check.py's verdict over made-up checks. What a real OpenCode does: run it."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
import update_check

GOOD = "print('ok  a turn ends'); print('ok  a guard refuses'); "


@mock.patch.object(update_check.engine, "_exe", lambda: [sys.executable])
class Verdict(unittest.TestCase):
    def test_what_it_says(self):
        for part, code, says in ((GOOD, 0, ["SAFE TO UPDATE, as far as 2 checks see"]),
                                 (GOOD + "print('RED the models: None'); raise SystemExit(1)", 1, ["2 checks hold", "\n- the kit: the models: None\n"]),
                                 (GOOD + "print('RED x'); raise KeyError('id')", 1, ["\n- the kit: x\n", "stopped there", "KeyError: 'id' part.py line 1"]),
                                 ("", 1, ["DO NOT UPDATE", "said nothing"])):
            with self.subTest(part), tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                (at := Path(folder) / "part.py").write_text(part, encoding="utf-8")
                parts = {"the kit": [sys.executable, "-I", at], "the window": ["node", at.with_name("none.mjs")]}
                with mock.patch.object(update_check, "PARTS", parts):
                    self.assertEqual(update_check.main(), code)
                for words in says:
                    self.assertIn(words, out.getvalue())

    def test_trouble_on_this_pc_is_no_verdict(self):
        for args, says in (([sys.executable, "-I", "-c", "import sys; print('port 4299 is taken', file=sys.stderr); sys.exit(2)"], "4299"),
                           (["no-such-program", "x"], "no-such-program")):
            with self.subTest(says), self.assertRaises(common.Refused) as no, contextlib.redirect_stdout(io.StringIO()):
                update_check.judge("the kit", args)
            self.assertEqual((no.exception.code, says in str(no.exception)), (2, True))

    def test_nothing_that_was_fetched_sees_a_variable_of_the_owner(self):
        at, seen = [], []

        def run(args, *_):
            at.extend(a.parent for a in args if isinstance(a, Path) and a.name == "cache")
            seen.append([k for k in os.environ if k.startswith("PROBE")])
            return mock.Mock(returncode=0, stdout="ok  2.6.7", stderr="")
        with mock.patch.object(common, "run", run), mock.patch.dict(os.environ, {"PROBE_API_KEY": "x", "PROBE": "x"}), \
                mock.patch.object(update_check.shutil, "which", lambda name: name), \
                mock.patch.object(update_check.engine, "_exe", lambda: [str(at[0] / "opencode")]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(update_check.main("newest"), 0)
        self.assertGreater(len(seen), 2)  # npm, `--version`, a part
        self.assertFalse(sum(seen, []))

    def test_never_the_installed_one_in_its_place(self):
        run = mock.patch.object(common, "run", return_value=mock.Mock(returncode=0, stderr=""))
        with run, mock.patch.dict(os.environ), mock.patch.object(update_check.shutil, "which", lambda name: name):
            for version in ("9.9.9", "newest & calc"):
                with self.subTest(version), self.assertRaises(common.Refused):
                    update_check.fetch(version, Path(tempfile.gettempdir()) / "none")
