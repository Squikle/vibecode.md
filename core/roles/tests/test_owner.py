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

NOW = datetime.datetime.now().isoformat(timespec="seconds")


class Owner(Project):
    def setUp(self):
        super().setUp()
        chat = {"role": "coordinator", "batch": None, "title": "", "parent": None, "busy": False, "updated": NOW}
        said = lambda who, text: [{"id": "m", "at": NOW, "who": who, "text": text, "tools": []}]
        self.world(sessions=[{**chat, "id": "chat", "ours": False}, {**chat, "id": "ses_kit1", "ours": True}],
                   messages={"chat": said("owner", "Up to 6 at once, please; and yes, those tests can go.") + said("agent", "up to 9 at once"),
                             "ses_kit1": said("owner", "up to 8 at once")})

    def file(self):
        path = self.main / ".work/kit/owner.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_a_setting_needs_the_owners_words(self):
        os.chdir(self.lane)
        for key, value, holds in (("builders", "6", 6), ("top_model", "sonnet-5.6", "sonnet-5.6"), ("ship", "auto", "auto"),
                                  ("vault", "../Мои записи", "../Мои записи"), ("builders", "20", 20)):
            with self.subTest(key=key):
                self.assertEqual(self.kit("owner", "set", key, value, "--words", "up to 6 at once"), (0, f"OWNER {key} {value}", ""))
                self.assertEqual(self.file()["set"][key], {"value": holds, "words": "up to 6 at once", "at": NOW})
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
        self.assertEqual(self.kit("owner", "yes", "tests-b1", *words), (0, "OWNER yes tests-b1: a::one, a::two", ""))
        self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 0)
        self.assertEqual(self.kit("owner", "yes", "roles", *words), (0, "OWNER yes roles", ""))
        told = {"words": words[1], "sid": "chat", "at": NOW}
        self.assertEqual(self.file()["yes"], {"tests-b1": {**told, "covers": ["a::one", "a::two"]}, "roles": {**told, "covers": []}})
        self.assertEqual(self.kit("owner", "yes", "No Key", *words)[0], 2)
        path = self.main / ".work/b1/ready.json"
        self.put(".work/b1/ready.json", {**json.loads(path.read_text(encoding="utf-8")), "at": "2999-01-01T00:00:00"})
        self.assertIn("older than that list", self.kit("owner", "yes", "tests-b1", *words)[2])

    def test_a_tool_that_cannot_be_asked_proves_nothing(self):
        with mock.patch("engine.fake.owner_said", side_effect=common.Refused("no database", "start it", 2)):
            self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 2)
        self.assertEqual(self.file(), {})
