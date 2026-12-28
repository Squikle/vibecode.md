"""update_check.py's verdict over made-up checks. What a real OpenCode does: run it."""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import by_hand
import common
import selftest
import update_check

GOOD = "print('ok  a turn ends'); print('ok  a guard refuses'); "


class ByHand(unittest.TestCase):
    """by_hand.py itself, without an OpenCode: does it say what it did not come to?"""

    def run_it(self, main, **engine):
        fake = mock.MagicMock(**engine)
        with mock.patch.multiple(by_hand, main=main, engine=fake, until=lambda true, seconds=0: true(), red=[], came=set()), \
                mock.patch.object(by_hand.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                fell = by_hand.whole(Path("x"))
            except KeyError:
                fell = "KeyError"
        ran, _, left = out.getvalue().partition("RED it did not come to its end")
        return fell, ran, left

    def test_a_check_that_was_not_reached_is_named(self):
        def falls(folder):
            by_hand.timed(folder)
            raise KeyError("id")
        for main, want in ((falls, "KeyError"), (by_hand.timed, 1)):  # it ends as if all were well, and is red all the same
            with self.subTest(want):
                fell, ran, left = self.run_it(main)
                self.assertEqual((fell, "the timer runs a command" in ran, "the timer runs a command" in left), (want, True, False))
                for name in "the guards stand", "the kit's own guards stand", "refused('then one that throws in setup')", "shortened()", "a server that is away raises":
                    self.assertIn(name, left)

    def test_a_timer_without_its_session_is_red_and_the_rest_runs(self):
        for timers, who, holds in (([], None, False), ([{"sessionID": "ses_1"}], None, False), ([{"sessionID": "ses_1"}], {"closed": False}, False),
                                   ([{"sessionID": "ses_1"}], {"closed": True}, True)):
            with self.subTest(timers=timers, who=who):
                _, ran, _ = self.run_it(by_hand.timed, **{"_timers.return_value": ("kit-tick", timers), "who.return_value": who})
                self.assertIn(f"{'ok ' if holds else 'RED'} the timer's session is closed", ran)
                self.assertIn("the timer is seen, taken away", ran)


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

    def test_a_projects_own_copy_is_not_where_it_runs(self):
        """There its made-up roles would be written over the project's real ones."""
        with tempfile.TemporaryDirectory() as at:
            kit = Path(at).resolve() / "p" / common.HIDDEN / "tools/kit"
            shutil.copytree(common.HERE, kit, ignore=shutil.ignore_patterns("__pycache__"))
            for name in "by_hand.py", "by_hand_one.py":
                common.write(kit / "engine/tests" / name, "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).parents[2]))\n"
                             "import common\nprint('ok  in', common.HERE, common._hidden())\n")
            opencode = selftest.stand_in(Path(at) / "bin", "opencode", "print('2.6.7')")
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(kit / "engine/tests/update_check.py")], cwd=kit, capture_output=True, encoding="utf-8",
                                  env={**os.environ, "PATH": os.pathsep.join([opencode, os.environ["PATH"]])})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(re.findall(r"(?m)^ok  in .* None$", done.stdout)), 2, done.stdout)
        self.assertNotIn(str(kit), done.stdout)

    def test_never_the_installed_one_in_its_place(self):
        run = mock.patch.object(common, "run", return_value=mock.Mock(returncode=0, stderr=""))
        with run, mock.patch.dict(os.environ), mock.patch.object(update_check.shutil, "which", lambda name: name):
            for version in ("9.9.9", "newest & calc"):
                with self.subTest(version), self.assertRaises(common.Refused):
                    update_check.fetch(version, Path(tempfile.gettempdir()) / "none")
