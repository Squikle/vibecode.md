"""owner.py: the owner's settings and their yes, each with their own words or their own keyboard."""
import datetime
import json
import os
import subprocess
import sys
from unittest import mock

import common
from roles import owner, roles
from world import CORE, Project, git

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

    def test_a_model_of_this_machine(self):
        """`kit owner model`: what the refusal of a chat without its model tells him to type."""
        self.world(models={"work/big": {"input": 7, "efforts": ["high"]}, "work/low": {"input": 7, "efforts": ["low"]}})
        his = self.main / ".fake/agents/poet.json"
        his.parent.mkdir(parents=True)
        his.write_text('{"mine": 1}', encoding="utf-8")
        rows, before = self.main / ".kit/kit.json", git(self.main, "rev-parse", "HEAD")
        call = lambda name, model: self.kit("owner", "model", name, model)
        with mock.patch.object(owner, "_keyboard", lambda: False):
            self.assertIn("no words of the owner", call("opus-5.6", "work/big")[2])
        with mock.patch.object(owner, "_keyboard", lambda: True):
            with mock.patch.dict(os.environ, {owner.AGENT: "ses_x"}):
                self.assertIn("no words of the owner", call("opus-5.6", "work/big")[2])
            os.environ.pop(owner.AGENT, None)
            for name, model, why in (("opus", "work/big", "no model 'opus'"), ("opus-5.6", "big", "work/big, work/low")):
                with self.subTest(name=name, model=model):
                    self.assertIn(why, call(name, model)[2])
            self.assertEqual(git(self.main, "rev-parse", "HEAD"), before)
            self.assertEqual(call("opus-5.6", "work/big")[0], 0)
            self.assertEqual(json.loads(rows.read_text(encoding="utf-8"))["models"], {"opus-5.6": {"id": "work/big", "input": 7}})
            self.assertEqual(git(self.main, "status", "--porcelain", "--", ".kit", ".fake"), "?? .fake/agents/poet.json")
            self.assertIn("work/big", (self.main / ".fake/agents/builder.json").read_text(encoding="utf-8"))
            head = git(self.main, "rev-parse", "HEAD")
            self.assertEqual((call("opus-5.6", "work/big")[0], git(self.main, "rev-parse", "HEAD")), (0, head))
            for model, live, size in (("anthropic/claude-opus-5-6", None, 500000), ("openai/gpt-6.2-sol", 922000, 350000), ("work/small", 100000, 100000)):
                with self.subTest(model):  # what the coding tool says counts only where it is less than the kit's own size
                    self.world(models={model: {"input": live, "efforts": ["high", "low"]}})
                    self.assertEqual(call("opus-5.6", model)[0], 0)
                    self.assertEqual(roles.models(self.main)["opus-5.6"]["input"], size)

    def test_a_model_for_a_role(self):
        """Whatever the owner says of it, up or down, is what the next session of that role runs on; `--drop` ends it."""
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["low", "high", "default"] if m["rank"] > 1 else ["low", "default"]} for m in roles.models(self.main).values()})
        self.kit("roles", "gen")
        self.commit()
        said = lambda *args, words=TEXT.split("\n")[0]: self.kit("owner", "role", *args, "--words", words)
        for args, why in ((("auditor",), "a model, an effort"), (("auditor", "opus-5.6", "--drop"), "a model, an effort"), (("build", "opus-5.6"), "no role that the kit starts"),
                          (("ghost", "opus-5.6"), "no role that the kit starts"), (("auditor", "opus"), "no model 'opus'"), (("auditor", "--effort", "huge"), "has no effort 'huge'"),
                          (("designer", "--effort", "low", "--kind", "visuals"), "no kind 'visuals'"), (("designer", "sonnet-5.6", "--kind", "other"), 'not "other"'),
                          (("coordinator", "sonnet-5.6", "--kind", "small"), "does nothing"), (("auditor", "--drop"), "no word of the owner")):
            with self.subTest(args=args):
                self.assertIn(why, said(*args)[2])
        self.assertIn("did not write", said("auditor", "opus-5.6", words="never said that at all")[2])
        self.assertEqual((git(self.main, "status", "--porcelain"), self.file()), ("", {}))
        runs = lambda name: (lambda x: (x["model"], x["effort"]))(roles.table(self.main)[name])
        kits, day = {name: runs(name) for name in ("auditor", "reviewer", "designer")}, NOW[:10]
        for args, name, want in ((("auditor", "opus-5.6"), "auditor", ("opus-5.6", kits["auditor"][1])), (("reviewer", "haiku-5.5"), "reviewer", ("haiku-5.5", "default")),
                                 (("reviewer", "sonnet-5.6", "--effort", "low"), "reviewer", ("sonnet-5.6", "low")), (("designer", "sonnet-5.6", "--kind", "visuals"), "designer-visuals", ("sonnet-5.6", "high")),
                                 (("designer", "--effort", "low", "--kind", "visuals"), "designer-visuals", ("sonnet-5.6", "low")), (("designer-visuals", "opus-5.6"), None, "a kind of designer"),
                                 (("designer", "--effort", "low"), "designer", (kits["designer"][0], "low"))):
            with self.subTest(args=args):
                code, out, err = said(*args)
                if not name:
                    self.assertIn(want, err)
                    continue
                self.assertEqual((code, err, runs(name)), (0, "", want))
                self.assertIn(f"OWNER role {name}: {want[0]}, effort {want[1]}. It holds from the next start: a session at work keeps what it has\nThe owner, ", out)
                self.assertEqual((git(self.main, "status", "--porcelain"), self.kit("roles", "check")[::2]), ("", (0, "")))
                self.assertEqual(self.file()["role"][name]["model"], want[0])
        rows = json.loads((self.main / ".kit/kit.json").read_text(encoding="utf-8"))["roles"]
        self.assertEqual(rows["auditor"], {"model": "opus-5.6", "his": day})
        self.assertEqual(rows["designer"], {"kinds": {"visuals": {"model": "sonnet-5.6", "effort": "low", "his": day}}, "effort": "low", "his": day})
        self.assertNotIn(TEXT[:20], git(self.main, "log", "-p", "-3"))  # his words stay out of git
        other = self.main.with_name("cloned")
        git(self.main, "clone", "-q", str(self.main), str(other))
        self.assertEqual({x: roles.entries(other)[x]["starts_on"] for x in ("auditor", "designer-visuals")}, {x: roles.entries(self.main)[x]["starts_on"] for x in ("auditor", "designer-visuals")})
        for args in (("auditor",), ("reviewer",), ("designer",), ("designer", "--kind", "visuals")):
            with self.subTest(drop=args):
                self.assertEqual(said(*args, "--drop")[0], 0)
                self.assertEqual((git(self.main, "status", "--porcelain"), self.kit("roles", "check")[::2]), ("", (0, "")))
        self.assertEqual(({name: runs(name) for name in kits}, (self.main / ".fake/agents/designer-visuals.json").exists()), (kits, False))
        self.assertNotIn("roles", json.loads((self.main / ".kit/kit.json").read_text(encoding="utf-8")))
        self.put(".work/kit/owner.json", {"set": {"top_model": {"value": "sonnet-5.6", "words": "nothing above Sonnet", "at": NOW}}})
        before = git(self.main, "rev-parse", "HEAD")
        for want in ("opus-5.6 is stronger than sonnet-5.6", 'of auditor: "Up to 6 at once, please;"', 'of the strongest: "nothing above Sonnet"', "kit owner set top_model opus-5.6"):
            self.assertIn(want, said("auditor", "opus-5.6")[2])
        self.assertEqual((git(self.main, "status", "--porcelain"), git(self.main, "rev-parse", "HEAD")), ("", before))
        os.chdir(self.lane)
        self.assertIn("this folder is a lane", said("auditor", "sonnet-5.6")[2])

    def test_a_setting_needs_the_owners_words(self):
        os.chdir(self.lane)
        for key, value, holds in (("builders", "6", 6), ("top_model", "sonnet-5.6", "sonnet-5.6"), ("ship", "auto", "auto"), ("ship", "request", "request"), ("notice", "off", "off"),
                                  ("vault", "../Мои записи", "../Мои записи"), ("builders", "20", 20), ("stop_at", "90", 90), ("pace", "on", "on"),
                                  ("context", "300000", 300_000), ("warm", "off", "off")):
            with self.subTest(key=key):
                self.assertEqual(self.kit("owner", "set", key, value, "--words", "up to 6 at once"), (0, f"OWNER {key} {value}\n{TOLD}", ""))
                self.assertEqual(self.file()["set"][key], {"value": holds, "words": "up to 6 at once", "sid": "chat", "at": NOW, "text": TEXT, "question": ""})
                self.assertEqual(common.owner(key), holds)
        before = self.file()
        for words in ("up to 9 at once", "up to 8 at once", "up to 7", "please", "", "..."):
            with self.subTest(words=words):
                code, out, err = self.kit("owner", "set", "builders", "9", "--words", words)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("did not write", err)
        for key, value in (("builders", "0"), ("builders", "21"), ("builders", "four"), ("builders", "²"), ("ship", "now"), ("notice", "no"),
                           ("top_model", "gpt"), ("vault", " "), ("colour", "red"), ("stop_at", "0"), ("stop_at", "95 %"), ("pace", "slow"), ("night", "3"), ("night", "off"),
                           ("context", "1000"), ("warm", "1")):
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

    def test_a_file_that_git_tracks_takes_no_word(self):
        common.write(self.main / ".work/kit/owner.json", {"set": {"ship": {"value": "auto"}}})
        common.git("add", "-f", ".work/kit/owner.json", cwd=self.main)
        code, out, err = self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")
        self.assertEqual((code, out, "rm -rqf" in err, common.owner("ship")), (1, "", True, "hand"), err)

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

    def test_a_yes_is_kept_beside_the_settings(self):
        words = ("--words", "yes, those tests can go")
        self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 0)
        self.assertEqual(self.kit("owner", "yes", "roles", *words), (0, f"OWNER yes roles\n{TOLD}", ""))
        self.assertEqual(self.file()["yes"], {"roles": {"words": words[1], "sid": "chat", "at": NOW, "text": TEXT, "question": ""}})
        self.assertEqual(self.file()["set"]["builders"]["value"], 6)
        self.assertEqual(self.kit("owner", "yes", "No Key", *words)[0], 2)

    def test_a_hidden_folder_that_came_with_the_project_opens_only_on_a_yes_at_the_keyboard(self):
        away, asked = self.main.with_name("ho me"), []
        away.mkdir()

        def opens(says="", tty=True, session=""):
            asked.clear()
            with mock.patch.object(owner, "_keyboard", lambda: tty), mock.patch.dict(os.environ, OPENCODE_SESSION_ID=session), \
                    mock.patch("builtins.input", lambda q: asked.append(q) or says), mock.patch.object(common, "HOME", None), \
                    mock.patch.object(owner.Path, "home", lambda: away):
                code, _, err = self.kit("owner", "open", str(self.main))
            return code, len(asked), err
        self.assertEqual(opens()[:2], (0, 0))  # none there yet
        git(self.main, "init", "-q", "-b", "main", ".vibecode")
        self.assertEqual([opens(x)[:2] for x in ("", "n", "yess")], [(1, 1)] * 3)
        for more in {"tty": False}, {"session": "ses_1"}:  # no agent answers
            code, asks, err = opens("y", **more)
            self.assertEqual((code, asks, "does not know this folder" in err, "types `vibecode`" in err), (1, 0, True, True))
        self.assertEqual((opens("Y")[:2], opens()[:2]), ((0, 1), (0, 0)))  # once
        word = self.main / ".vibecode/.git/vibecode-mine"
        for text in "", "made", (away / ".vibecode-yes").read_text():  # what a stranger could put there
            word.write_text(text)
            self.assertEqual(opens("n")[:2], (1, 1), text)
        self.assertEqual(opens("y")[:2], (0, 1))
        early = self.main / "tools/kit/manifest.json"  # one in the project itself opens when the hidden folder has none
        early.parent.mkdir(parents=True, exist_ok=True)
        early.write_text("{}")
        self.assertEqual(opens("n")[:2], (1, 1))
        (self.main / ".vibecode/tools/kit").mkdir(parents=True)
        early.replace(self.main / ".vibecode/tools/kit/manifest.json")
        self.assertEqual(opens("n")[:2], (0, 0))
        (self.main / ".vibecode/.git").rename(self.main / "whole")
        (self.main / ".vibecode/.git").mkdir()  # no git to git, and `vibecode` would open it
        self.assertEqual(opens("n")[:2], (1, 1))
        (self.main / ".vibecode/.git").rmdir()
        (self.main / "whole").rename(self.main / ".vibecode/.git")
        word.write_text("")
        blob = git(self.main, "hash-object", "-w", ".gitignore")
        self.assertEqual(opens("y")[:2], (0, 1))
        other = f".{chr(0xFF36)}ibecode/y"  # the same letters to `common._found`, as `VIBECO~1` is the same folder on a disk with short names
        git(self.main, "update-index", "--add", "--cacheinfo", f"100644,{blob},{other}")
        self.assertEqual(opens("y")[:2], (1, 0))
        git(self.main, "rm", "-q", "--cached", "--", other)
        git(self.main, "update-index", "--add", "--cacheinfo", f"100644,{blob},.VibeCode/y")  # a pull may bring it at any time
        code, asks, err = opens("y")
        self.assertEqual((code, asks, "where the kit's own folder belongs" in err), (1, 0, True), err)

    def test_a_tool_that_cannot_be_asked_proves_nothing(self):
        with mock.patch("engine.fake.owner_said", side_effect=common.Refused("no database", "start it", 2)):
            self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 2)
        self.assertEqual(self.file(), {})
