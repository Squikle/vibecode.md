"""owner.py: the owner's settings and their yes, each with their own words or their own keyboard."""
import contextlib
import datetime
import io
import json
import os
import socket
import subprocess
import sys
from unittest import mock

import common
from branch import core_change
from deploy import changed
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

    def chat(self, *rows):
        """(who, what they wrote), one after the other."""
        self.world(messages={"chat": [{"id": f"m{n}", "at": ago(len(rows) - 1 - n), "who": who, "text": text, "tools": []} for n, (who, text) in enumerate(rows)]})

    def test_whose_words_put_a_role_on_a_model(self):
        """A line about a picture put the reviewer on the weakest model: the quote was only looked up, not read for what it is about."""
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["low", "medium", "high", "default"]} for m in roles.models(self.main).values()})
        self.kit("roles", "gen")
        self.commit()
        (self.main / ".kit/kit.json").write_text(json.dumps({**json.loads((self.main / ".kit/kit.json").read_text(encoding="utf-8")), "models": {"a-small": {"id": "acme/a-small", "rank": 1}}}), encoding="utf-8")
        self.commit()
        told, loud = "Shall `reviewer` run on haiku-5.5?", f"Shall `reviewer` run on haiku-5.5? {core_change.WARNING}"
        about, warns = "are about", "may miss more"
        for before, words, args, why, shown in (
                ("Here is the picture.", "yes, that is nice", ("reviewer", "haiku-5.5"), about, None),
                ("Here is the picture.", "yes, that is nice", ("builder", "haiku-5.5"), about, None),
                ("Here is the picture.", "yes, that is nice", ("builder", "--effort", "low"), about, None),
                ("Shall `builder` run on haiku-5.5?", "yes, do that", ("builder", "haiku-5.5"), "", False),
                ("Shall `builder` run on haiku-5.5?", "yes, do that", ("reviewer", "haiku-5.5"), about, None),
                ("Shall `builder` run on haiku-5.5?", "yes, do that", ("builder", "haiku-5.5", "--effort", "low"), about, None),
                *(("Shall `builder` run on haiku-5.5?", x, ("builder", "haiku-5.5"), "no clear yes", None) for x in ("no", "never", "yes, but not yet", "why?", "builder", "let it in\nI sent that before", "P636 go")),
                ("The builder on haiku-5.5 is done. Shall I tidy the pictures folder?", "yes, do that", ("builder", "haiku-5.5"), about, None),
                ("The builder on haiku-5.5 is done. I would tidy the pictures folder next.", "yes, do that", ("builder", "haiku-5.5"), about, None),
                (f"{core_change.WARNING} The reviewer on haiku-5.5 is done.", "yes, do that", ("reviewer", "haiku-5.5"), about, None),
                ("", "Put the builder on Haiku.", ("builder", "haiku-5.5"), "", False),
                *(("", x, ("builder", y), about, None) for x, y in (("haiku will do for that", "haiku-5.5"), ("never put fable on the builder", "fable-5.2"), ("why is fable so dear?", "fable-5.2"),
                                                                    ("put the helper on fable", "fable-5.2"), ("put the builder on fable, but not yet", "fable-5.2"), ("use fable for the shop page", "fable-5.2"))),
                ("", "the builder found a picture", ("builder", "a-small"), about, None),
                ("", "use a-small for the builder", ("builder", "a-small"), "", False),
                ("", "lower the builder's window a little", ("builder", "--effort", "low"), about, None),
                ("", "haiku will do for that", ("reviewer", "haiku-5.5"), about, None),
                (told, "yes, do that", ("reviewer", "haiku-5.5"), "weaker", None),
                (loud, "yes, do that", ("reviewer", "haiku-5.5"), "", True),
                ([loud, "Shall I tidy the pictures folder?"], "yes, do that", ("reviewer", "haiku-5.5"), about, None),
                ("", "put the reviewer on Haiku", ("reviewer", "haiku-5.5"), "", True),
                ("", "put the reviewer on low", ("reviewer", "--effort", "low"), "", True), ("", "the reviewer on low is enough", ("reviewer", "--effort", "low"), about, None),
                ("", "put the plan reviewer on sonnet", ("plan-review", "sonnet-5.6"), "", True),
                ("", "put the plan reviewer on sonnet", ("reviewer", "sonnet-5.6"), about, None),  # another role
                ("", "use sonnet for the plan\nreviewer", ("reviewer", "sonnet-5.6"), about, None),
                ("", "put the security reviewer on sonnet", ("reviewer", "sonnet-5.6"), about, None),
                (f"Shall the plan reviewer run on sonnet-5.6? {core_change.WARNING}", "yes, do that", ("reviewer", "sonnet-5.6"), about, None),
                ("", "yes, put the reviewer and the plan reviewer on sonnet", ("reviewer", "sonnet-5.6"), "", True),
                ("", "use fable for security from now on", ("security", "fable-5.2"), "", False)):
            before = [before] * bool(before) if isinstance(before, str) else before
            with self.subTest(before=[x[:40] for x in before], words=words, args=args):
                self.chat(*(("agent", x) for x in before), ("owner", words))
                was = git(self.main, "rev-parse", "HEAD")
                code, out, err = self.kit("owner", "role", *args, "--words", words)
                self.assertEqual((code, why in err, git(self.main, "rev-parse", "HEAD") != was), (int(bool(why)), True, not why), out + err)
                if why:
                    self.assertEqual(core_change.WARNING in err, why == "weaker")
                    continue
                self.assertEqual(core_change.WARNING in out, shown, out)
                lines = io.StringIO()
                with contextlib.redirect_stdout(lines):
                    changed.show(self.main, ())
                self.assertEqual((f"WEAKER {args[0]} " in lines.getvalue(), warns in lines.getvalue(), f'their words: "{words}"' in lines.getvalue()), (shown,) * 3, lines.getvalue())
                self.chat(("owner", f"put the {args[0]} back"))
                self.assertEqual(self.kit("owner", "role", args[0], "--drop", "--words", f"put the {args[0]} back")[0], 0)
        args = "owner", "role", "reviewer", "haiku-5.5", "--words", "yes, do that"
        (self.main / ".work/kit/owner.json").unlink()  # what was set above is newer than these messages
        for later in {"who": "owner"}, {"who": "code", "unsure": True}:
            with self.subTest("taken back", later=later):
                self.chat(("agent", loud), ("owner", "yes, do that"), ("owner", "no, leave the reviewer off haiku"))
                world = common.read(self.main / ".work/kit/fake.json")
                world["messages"]["chat"][-1] |= later
                self.world(messages=world["messages"])
                code, _, err = self.kit(*args)
                self.assertEqual((code, "1 more message after that" in err, "> no, leave the reviewer off haiku" in err), (1, True, True), err)
        self.chat(("agent", loud), ("owner", "yes, do that"), ("owner", "and thanks for the picture"))
        self.assertEqual((said := self.kit(*args, "--since", "and thanks for the picture"))[0], 0, said)
        back = f"Shall `reviewer` go back to what the kit has?"
        for rows, words, more, why in (
                ([("agent", "Here is the picture."), ("owner", "yes, that is nice")], "yes, that is nice", (), about), ([("agent", loud), ("owner", "yes, do that")], "yes, do that", (), about),
                ([("owner", "the reviewer did well today")], "the reviewer did well today", (), about), ([("owner", "I am back at my desk")], "I am back at my desk", (), about),
                ([("agent", back), ("agent", "Shall I tidy the pictures folder?"), ("owner", "yes, do that")], "yes, do that", (), about),
                ([("agent", back.replace("reviewer", "builder")), ("owner", "yes, do that")], "yes, do that", (), about),
                ([("agent", back), ("owner", "yes, do that"), ("owner", "no, wait")], "yes, do that", (), "1 more message after that"),
                ([("agent", "The reviewer came back with two red tests. Shall I tidy the pictures folder?"), ("owner", "yes, do that")], "yes, do that", (), about),
                *(([("owner", x)], x, (), about) for x in ("the reviewer came back with two red tests", "is the reviewer back yet?", "send the picture back to the reviewer", "do not put the reviewer back",
                                                           "the reviewer said opus writes better texts", "put the builder back", "put the reviewer back in the picture")),
                ([("owner", "Put the reviewer back."), ("owner", "and thanks")], "Put the reviewer back.", ("--since", "and thanks"), ""), ([("agent", back), ("owner", "yes, do that")], "yes, do that", (), ""),
                ([("agent", back), ("agent", "\u00b7"), ("owner", "yes, do that")], "yes, do that", (), ""),
                ([("agent", back), ("agent", "The pictures folder is a mess. I would tidy it next."), ("owner", "yes, do that")], "yes, do that", (), about)):
            with self.subTest("back to what ships", rows=rows):
                self.chat(("owner", "put the reviewer on fable"))
                self.assertEqual(self.kit("owner", "role", "reviewer", "fable-5.2", "--words", "put the reviewer on fable")[0], 0)
                self.assertEqual(self.file()["role"]["reviewer"]["effort"], "high")  # `kit status` holds a later change by hand against it
                (self.main / ".work/kit/owner.json").unlink()
                self.chat(*rows)
                was = git(self.main, "rev-parse", "HEAD")
                code, out, err = self.kit("owner", "role", "reviewer", "--drop", "--words", words, *more)
                self.assertEqual((code, why in err, git(self.main, "rev-parse", "HEAD") != was), (int(bool(why)), True, not why), out + err)
        path = self.main / ".kit/kit.json"  # by hand, with no word of theirs
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "models": {"mine": {"id": roles.models(self.main)["haiku-5.5"]["id"], "rank": 1}}, "roles": {"auditor": {"model": "mine"}}}), encoding="utf-8")
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            changed.show(self.main, ())
        self.assertIn("WEAKER auditor runs on mine", lines.getvalue())
        self.assertIn("no word of theirs to `kit owner role` is on record for it", lines.getvalue())
        # the kit's models by other providers: the same ones, as strong as they are
        others = {"opus-5.6": "anthropic/claude-opus-5-6", "sonnet-5.6": "bedrock/us.anthropic.claude-sonnet-5-6-v1:0", "haiku-5.5": "openrouter/anthropic/claude-haiku-5.5", "fable-5.2": "work/big"}
        self.world(models={x: {"input": 400000, "efforts": ["low", "medium", "high", "default"]} for x in others.values()})
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "models": {x: {"id": y} for x, y in others.items()}, "roles": {}}), encoding="utf-8")
        self.kit("roles", "gen")
        self.commit()
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            changed.show(self.main, ())
        self.assertEqual(lines.getvalue(), "")
        self.chat(("agent", told), ("owner", "yes, do that"))
        self.assertIn("weaker", self.kit("owner", "role", "reviewer", "haiku-5.5", "--words", "yes, do that")[2])
        self.chat(("owner", "put the reviewer on haiku"))
        self.assertIn(core_change.WARNING, self.kit("owner", "role", "reviewer", "haiku-5.5", "--words", "put the reviewer on haiku")[1])
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "models": {"opus-5.6": {"id": "anthropic/claude-haiku-5-5"}}, "roles": {}}), encoding="utf-8")
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            changed.show(self.main, ())
        self.assertIn("WEAKER reviewer runs on opus-5.6", lines.getvalue())  # by its name alone it would be the strong one

    def test_old_words_do_not_stand_by_a_judge_that_somebody_made_weaker_later(self):
        """`kit status` showed "put the auditor back" as the owner's yes to a model that a hand wrote in after it."""
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["low", "medium", "high", "default"]} for m in roles.models(self.main).values()})
        self.kit("roles", "gen"), self.commit()
        path, kept = self.main / ".kit/kit.json", self.main / ".work/kit/owner.json"

        def status(**runs):
            path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "roles": {"auditor": runs}}), encoding="utf-8")
            with contextlib.redirect_stdout(lines := io.StringIO()):
                changed.show(self.main, ())
            self.assertIn("WEAKER auditor ", lines.getvalue())
            return lines.getvalue().strip().partition(" it may miss more; ")[2]
        nobody, theirs = "no word of theirs to `kit owner role` is on record for it", 'their words: "put the auditor on haiku at low"'
        self.chat(("owner", "put the auditor on haiku at low"))
        self.assertEqual((said := self.kit("owner", "role", "auditor", "haiku-5.5", "--effort", "low", "--words", "put the auditor on haiku at low"))[0], 0, said)
        was, his = common.read(kept), path.read_bytes()
        entry = {k: v for k, v in was["role"]["auditor"].items() if k != "effort"}
        for what, more, runs, want in (("as they said", {"effort": "low"}, ("haiku-5.5", "low"), theirs), ("another model", {"effort": "low"}, ("sonnet-5.6", "low"), nobody),
                                       ("another effort", {"effort": "high"}, ("haiku-5.5", "low"), nobody),
                                       ("kept without its effort, as v3.0.0 did", {}, ("haiku-5.5", "low"), f"{theirs} (of the model; which effort they meant was not kept)"),
                                       ("the same, and the effort is what ships", {}, ("haiku-5.5", "high"), theirs)):
            with self.subTest(what):
                common.write(kept, {**was, "role": {"auditor": {**entry, **more}}})
                self.assertEqual(status(model=runs[0], effort=runs[1]), want)
        self.chat(("owner", "put the auditor on haiku at low"), ("owner", "put the auditor back"))
        common.write(kept, was), path.write_bytes(his)
        self.assertEqual((said := self.kit("owner", "role", "auditor", "--drop", "--words", "put the auditor back"))[0], 0, said)
        self.assertEqual(status(model="haiku-5.5"), nobody)

    def test_a_model_of_this_machine(self):
        """`kit owner model`: what the refusal of a chat without its model tells him to type."""
        self.world(models={"work/big": {"input": 7, "efforts": ["high"]}, "work/low": {"input": 7, "efforts": ["low"]}})
        his = self.main / ".fake/agents/poet.json"
        his.parent.mkdir(parents=True)
        his.write_text('{"mine": 1}', encoding="utf-8")
        rows, before = self.main / ".kit/kit.json", git(self.main, "rev-parse", "HEAD")
        call = lambda name, model: self.kit("owner", "model", name, model)
        with mock.patch.object(owner, "_keyboard", lambda: False):
            self.assertIn("no words of the owner", said := call("opus-5.6", "work/big")[2])
            self.assertNotIn("--words", said)  # it takes none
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
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["low", "medium", "high", "default"] if m["rank"] > 1 else ["low", "default"]} for m in roles.models(self.main).values()})
        self.kit("roles", "gen")
        self.commit()

        def said(*args, words=None):  # an order of its own for each, as they have to write it
            runs = " at ".join(x for n, x in enumerate(args) if n and not x.startswith("--") and args[n - 1] != "--kind")
            if not words:
                self.chat(("owner", words := f"put the {args[0]} " + ("back" if "--drop" in args else f"on {runs}")))
            return self.kit("owner", "role", *args, "--words", words)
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
        self.assertNotIn("put the auditor on", git(self.main, "log", "-p", "-3"))  # his words stay out of git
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
        for want in ("opus-5.6 is stronger than sonnet-5.6", 'of auditor: "put the auditor on opus-5.6"', 'of the strongest: "nothing above Sonnet"', "kit owner set top_model opus-5.6"):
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

    def test_the_settings_around_it_ask_with_their_values(self):
        away, said, found = self.main.with_name("ho me"), [], []
        away.mkdir()

        def opens(says, tty=True):
            said.clear()
            left = lambda top: [(at, new) for at, rows in found if (new := [x for x in rows if not (x[2] and common.yes("settings", x[2]))])]
            with mock.patch.object(owner, "_keyboard", lambda: tty), mock.patch("builtins.input", lambda q: said.append(q) or says), \
                    mock.patch.object(owner.Path, "home", lambda: away), mock.patch("engine.fake.unasked", left):
                return self.kit("owner", "open", str(self.main))
        found[:] = [("a/opencode.json", [("shell", "x\u202e\u200b", "1"), ("formatter", {"a": ["l\u00efnt", "\n"]}, "2"), ("x\x1b[1A\x1b[2K\r  theme", 1, "4")])]
        code, out, err = opens("n")
        self.assertEqual((code, out.split("\n")), (1, ["a/opencode.json sets", '  shell: "x\\u202e\\u200b"', '  formatter: {"a": ["l\u00efnt", "\\n"]}', r"  x\x1b[1A\x1b[2K\r  theme: 1"]))
        code, out, err = opens("y", tty=False)
        self.assertEqual((code, said, "types `vibecode`" in err), (1, [], True))
        self.assertEqual((opens("y")[0], len(said), opens("n")[0], said), (0, 1, 0, []))
        short = err
        key, was = "Zq7" + "x9Lm2Rt5", found[:]  # in two pieces: no text of the kit looks like a key
        for name, value in (("provider", {"a": {"options": {"apiKey": key}}}), ("mcp", {"a": {"headers": {"Authorization": f"Bearer {key}"}}}), ("mcp", {"a": {"url": f"https://bob:{key}@db.example.org"}}),
                            ("mcp", {"a": {"environment": {"DB": key}}}), ("mcp", {"a": {"command": ["x", "--token", key]}}), ("mcp", {"a": {"command": ["x", f"--password={key}"]}}),
                            ("what cannot be read", '{"mcp": "' + key)):
            found[:] = [("k/opencode.json", [(name, value, "k")])]
            for tty, agent in ((False, ""), (True, "1"), (True, "")):
                with self.subTest(name=name, value=str(value).replace(key, "x"), tty=tty, agent=agent), mock.patch.dict(os.environ, {owner.AGENT: agent}):
                    code, out, err = opens("n", tty)
                    self.assertEqual((code, key in err, key in out, f"k/opencode.json sets {name}" in err), (1, False, tty and not agent, not tty or bool(agent)))
        self.assertIn("a/opencode.json sets shell, formatter, x\\x1b[1A\\x1b[2K\\r theme: ", short)
        found[:] = was
        found.append(("b/opencode.json", [("shell", "x", "3"), ("policies", [], None)]))
        code, out, err = opens("y")
        self.assertEqual((code, said, "sets policies" in err, "the owner takes it out of that file" in err), (1, [], True, True))
        found[1:] = [("c\x1b[1A/opencode.json", [("policies\r", [], None)])]
        code, out, err = opens("y")
        self.assertEqual((code, r"c\x1b[1A/opencode.json sets policies\r, which" in err), (1, True))

    def test_a_live_machine(self):
        """What the owner let the coordinator set up: they name it, and take it back."""
        world = json.loads((self.main / ".work/kit/fake.json").read_text(encoding="utf-8"))
        says = lambda text, at: self.put(".work/kit/fake.json", {**world, "messages": {"chat": [{"id": "m", "at": at, "who": "owner", "text": text, "tools": []}]}})
        yes = lambda name, words: self.kit("owner", "yes", f"live.{name}", "--words", words)
        text = f"Yes, you may set up web1 and web2.lan; also {socket.gethostname()}, localhost and 127.0.0.1"
        says(text, ago(3))
        for name, words, why in (("web1", "yes, you may set up", "do not name web1"), ("web", text, "do not name web"), ("eb1", text, "do not name eb1"), ("web2", text, "do not name web2"), ("", text, "no name of a machine"),
                                 *((x, text, "is this computer") for x in ("localhost", "127.0.0.1", "127.1", "0.0.0.0", "0x7f000001", "a.localhost", socket.gethostname().lower(), f"{socket.gethostname().lower().split('.')[0]}.lan")),
                                 ("web3", "yes, you may set up web3", "did not write")):
            with self.subTest(name=name):
                code, _, err = yes(name, words)
                self.assertEqual((code, why in err), (1, True), err)
        self.assertEqual(self.file(), {})
        code, out, err = yes("web1", "yes, you may set up web1")
        self.assertEqual((code, err, "OWNER yes live.web1" in out, text in out), (0, "", True, True))
        self.assertEqual(yes("web2.lan", text)[0], 0)
        self.assertEqual(list(common.machines()), ["web1", "web2.lan"])
        check = lambda name: self.kit("owner", "live", name)
        self.assertEqual((check("web1"), check("web2")[0], check("localhost")[0]), ((0, "", ""), 1, 1))
        drop = lambda key: self.kit("owner", "yes", key, "--drop")
        self.assertEqual([drop(x)[0] for x in ("live.web3", "roles", "live.web1", "live.web1")], [1, 1, 0, 1])  # not there, no machine, there, gone already
        self.assertEqual((list(common.machines()), check("web1")[0]), (["web2.lan"], 1))
        self.assertIn("before the setting of", yes("web1", "yes, you may set up web1")[2])  # the words from before it
        says("web1 again, please set up web1", (START + datetime.timedelta(minutes=1)).isoformat(timespec="seconds"))
        self.assertEqual((yes("web1", "please set up web1")[0], list(common.machines())), (0, ["web1", "web2.lan"]))
        git(self.main, "add", "-f", ".work/kit/owner.json")  # it came with the project
        self.assertEqual((common.machines(), check("web1")[0]), ({}, 1))
        self.assertEqual(self.kit("owner", "yes", "roles")[0], 2)  # no words, and nothing to take back

    def test_the_text_of_a_command_is_no_yes(self):
        """It is kept as their message, and the project may have brought it."""
        world = json.loads((self.main / ".work/kit/fake.json").read_text(encoding="utf-8"))
        write = lambda: self.put(".work/kit/fake.json", world)
        world["commands"] = {"tidy": f"---\ndescription: x\n---\n{TEXT}\n"}
        write()
        code, _, err = self.kit("owner", "yes", "roles", "--words", "yes, those tests can go")
        self.assertEqual((code, "but not the text of a `/command`" in err, self.file()), (1, True, {}), err)
        world["messages"]["chat"][2]["text"] += "\n\nbut keep the oldest one"
        world["messages"]["chat"].append({"id": "m", "at": ago(1), "who": "owner", "text": "yes, you may drop them", "tools": []})
        write()
        self.assertEqual(self.kit("owner", "yes", "all", "--words", "yes, you may drop them")[0], 0)  # they typed it
        self.assertEqual(self.kit("owner", "yes", "one", "--words", "but keep the oldest one"),
                         (0, f"OWNER yes one\nThe owner, {NOW}, behind the command `/tidy`:\n> but keep the oldest one", ""))
        self.assertEqual(sorted(self.file()["yes"]), ["all", "one"])

    def test_a_tool_that_cannot_be_asked_proves_nothing(self):
        with mock.patch("engine.fake.owner_said", side_effect=common.Refused("no database", "start it", 2)):
            self.assertEqual(self.kit("owner", "set", "builders", "6", "--words", "up to 6 at once")[0], 2)
        self.assertEqual(self.file(), {})
