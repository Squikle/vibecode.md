"""owner.py: the owner's settings and their yes, each with their own words or their own keyboard."""
import datetime
import json
import os
import subprocess
import sys
from unittest import mock

import common
from roles import owner
from world import CORE, Project

START = datetime.datetime.now()
ago = lambda hours: (START - datetime.timedelta(hours=hours)).isoformat(timespec="seconds")
NOW = ago(0)
TEXT = "Up to 6 at once, please;\nand yes, those tests can go."
TOLD = f"The owner, {NOW}:\n> Up to 6 at once, please;\n> and yes, those tests can go."
AUTO, HAND = "Ship by itself from now on", "No, ship by hand again please"


class Owner(Project):
    def setUp(self):
        super().setUp()
        chat = {"role": "coordinator", "batch": None, "title": "", "parent": None, "busy": False, "updated": NOW}
        said = lambda who, text, at=NOW: [{"id": "m", "at": at, "who": who, "text": text, "tools": []}]
        self.world(sessions=[{**chat, "id": "chat", "ours": False}, {**chat, "id": "ses_kit1", "ours": True}],
                   messages={"chat": said("owner", AUTO, ago(100)) + said("owner", HAND, ago(50)) + said("owner", TEXT)
                             + said("agent", "up to 9 at once"),
                             "ses_kit1": said("owner", "up to 8 at once")})

    def file(self):
        path = self.main / ".work/kit/owner.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_a_setting_needs_the_owners_words(self):
        os.chdir(self.lane)
        for key, value, holds in (("builders", "6", 6), ("top_model", "sonnet-5.6", "sonnet-5.6"), ("ship", "auto", "auto"),
                                  ("vault", "../Мои записи", "../Мои записи"), ("builders", "20", 20)):
            with self.subTest(key=key):
                self.assertEqual(self.kit("owner", "set", key, value, "--words", "up to 6 at once"), (0, f"OWNER {key} {value}\n{TOLD}", ""))
                self.assertEqual(self.file()["set"][key], {"value": holds, "words": "up to 6 at once", "sid": "chat", "at": NOW, "text": TEXT})
                self.assertEqual(common.owner(key), holds)
        before = self.file()
        for words in ("up to 9 at once", "up to 8 at once", "up to 7", "please", "", "..."):
            with self.subTest(words=words):
                code, out, err = self.kit("owner", "set", "builders", "9", "--words", words)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("did not write", err)
        for key, value in (("builders", "0"), ("builders", "21"), ("builders", "four"), ("builders", "²"), ("ship", "now"),
                           ("top_model", "gpt"), ("vault", " "), ("colour", "red")):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.kit("owner", "set", key, value, "--words", "up to 6 at once")[0], 2)
        self.assertEqual(self.file(), before)

    def test_words_older_than_what_they_replace_count_no_more(self):
        said = lambda value, words: self.kit("owner", "set", "ship", value, "--words", words)
        self.assertEqual([said("auto", AUTO)[0], said("hand", HAND)[0], said("hand", HAND)[0]], [0, 0, 0])
        for typed in (False, True):
            with self.subTest(typed=typed):
                if typed:
                    with mock.patch.object(owner, "_keyboard", lambda: True):
                        self.assertEqual(self.kit("owner", "set", "ship", "hand"), (0, "OWNER ship hand", ""))
                code, out, err = said("auto", AUTO)
                self.assertEqual((code, out, common.owner("ship")), (1, "", "hand"))
                self.assertTrue(err.endswith("; fix: ask the owner again"), err)
        self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", AUTO)[0], 0)  # another key

    def test_a_quote_is_out_of_one_message(self):
        typos, no = "yeah those old tsts can go", "no, do not remove the search tests"
        old, new = ago(100), ago(1)
        said = lambda text, at: {"id": "m", "at": at, "who": "owner", "text": text, "tools": []}
        self.world(messages={"chat": [said(typos, new), said(no, new), said("Please keep the old search tests", old), said("yes", new)]})
        for words, code in (("old ... search ... tests ... may ... go", 1), ("yes ... keep the old search tests", 1),
                            ("yeah those old tests can go", 1), ("can go ... those old tsts", 1),
                            ("Yeah, those old tsts can go!", 0), ("yeah those old ... tsts can go", 0)):
            with self.subTest(words=words):
                got, out, err = self.kit("owner", "yes", "k", "--words", words)
                self.assertEqual((got, out), (code, "" if code else f"OWNER yes k\nThe owner, {new}:\n> {typos}"), err)
        self.assertEqual(self.kit("owner", "yes", "k", "--words", "remove the search tests")[1].splitlines()[-1], f"> {no}")

    def test_without_words_only_a_keyboard_that_is_no_agents(self):
        for tty, session, code in ((True, "", 0), (False, "", 1), (True, "ses_1", 1)):
            with self.subTest(tty=tty, session=session), mock.patch.object(owner, "_keyboard", lambda: tty), \
                    mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": session}):
                self.assertEqual(self.kit("owner", "set", "builders", "3")[0], code)
                self.assertEqual(self.kit("owner", "yes", "roles")[0], 2)
        self.assertEqual(self.file()["set"]["builders"]["words"], None)

    def test_what_a_keyboard_is(self):
        call = [sys.executable, "-I", "-X", "utf8", str(CORE / "kit.py"), "owner", "set", "builders"]
        for stdin in (subprocess.DEVNULL, subprocess.PIPE):  # Windows calls `nul` a terminal
            done = subprocess.run([*call, "5"], stdin=stdin, capture_output=True, encoding="utf-8", cwd=self.main)
            self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        if common.WIN:  # a console of its own, without a window
            code = subprocess.run([*call, "7"], cwd=self.main, creationflags=subprocess.CREATE_NO_WINDOW).returncode
        else:
            import pty
            ours, theirs = pty.openpty()
            code = subprocess.run([*call, "7"], cwd=self.main, stdin=theirs, capture_output=True).returncode
            os.close(ours), os.close(theirs)
        self.assertEqual((code, common.owner("builders")), (0, 7))

    def test_a_yes_names_the_tests_it_covers(self):
        words = ("--words", "yes, those tests can go")
        self.assertEqual(self.kit("owner", "yes", "tests-b1", *words)[0], 1)
        self.batch(ready=[])
        self.assertEqual(self.kit("owner", "yes", "tests-b1", *words)[0], 1)
        self.batch(ready=["a::one", "a::two"])
        self.assertEqual(self.kit("owner", "yes", "tests-b1", "--words", "yes, all of them")[0], 1)
        self.assertEqual(self.file(), {})
        self.assertEqual(self.kit("owner", "yes", "tests-b1", *words), (0, f"OWNER yes tests-b1: a::one, a::two\n{TOLD}", ""))
        self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 0)
        self.assertEqual(self.kit("owner", "yes", "roles", *words), (0, f"OWNER yes roles\n{TOLD}", ""))
        told = {"words": words[1], "sid": "chat", "at": NOW, "text": TEXT}
        self.assertEqual(self.file()["yes"], {"tests-b1": {**told, "covers": ["a::one", "a::two"]}, "roles": {**told, "covers": []}})
        self.assertEqual(self.kit("owner", "yes", "No Key", *words)[0], 2)

    def test_a_yes_counts_from_when_the_list_was_asked(self):
        self.batch(ready=["a::one"])
        yes = lambda: self.kit("owner", "yes", "tests-b1", "--words", "yes, those tests can go")
        first, later = common.read(self.main / ".work/b1/ready.json"), "2999-01-01T00:00:00"
        self.assertEqual(yes()[0], 0)
        before = self.file()
        for name, change, fix in (
                ("a test more at the same commit", {"needs_yes": ["a::one", "a::three"], "asked_at": later}, "ask the owner again"),
                ("a record of an older kit", {"asked_at": None}, "kit ready b1"),
                ("the same names at a new commit", {"at": later}, None)):
            with self.subTest(name=name):
                self.put(".work/b1/ready.json", {k: v for k, v in {**first, **change}.items() if v is not None})
                code, out, err = yes()
                self.assertEqual((code, self.file()), (1 if fix else 0, before), err)
                self.assertTrue(err.endswith(f"; fix: {fix}") if fix else out.startswith("OWNER yes tests-b1: a::one\n"), err)

    def test_a_tool_that_cannot_be_asked_proves_nothing(self):
        with mock.patch("engine.fake.owner_said", side_effect=common.Refused("no database", "start it", 2)):
            self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 2)
        self.assertEqual(self.file(), {})
