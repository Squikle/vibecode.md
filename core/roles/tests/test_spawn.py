"""spawn.py: a role gets a batch, in one session, by one message for each key."""
import contextlib
import io
import json
import os
import re
from datetime import datetime, timedelta
from unittest import mock

import common
from branch import asks
from engine import fake
from roles import goal as goals, spawn
from world import CORE, Project

MODELS = common.read(CORE / "roles/models.json")["models"]
NEW = {"model": "sonnet-5.6", "effort": "high", "edit": []}
VALUES = goals.VALUES.read_text(encoding="utf-8").strip() + "\n\n---\nYour order:\n\n"  # on top of each order


class Spawn(Project):
    def setUp(self):
        super().setUp()
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["high"]} for m in MODELS.values()})
        self.kit("roles", "gen")

    def said(self, role, batch="b1"):
        return [m["text"] for m in fake.messages(fake.session_id(role, batch))]

    def test_the_message_points_at_what_the_role_needs(self):
        base, tip = self.batch()
        sid, work = fake.session_id("builder", "b1"), self.main / ".work/b1"
        self.assertEqual(self.kit("spawn", "builder", "b1"), (0, f"SPAWNED builder b1 {sid}", ""))
        self.assertEqual(self.said("builder"), [
            f"{VALUES}You are the builder of batch b1.\nLane: {self.lane}\nBase: {base}\nHead: {tip}\n"
            f"Read first: {work / 'brief.md'}\nThe job ends with: {common.by_hand(common.kit_cmd()[-1])} ready b1"])  # whole: `kit` is no program there
        base, tip = self.batch(ready=[])
        os.chdir(self.lane)  # called in a lane, it is the same session
        self.assertEqual(self.kit("spawn", "reviewer", "b1", "--key", "start:b1")[0], 0)
        text = self.said("reviewer")[0]
        self.assertIn(f"Read first: {work / 'brief.md'}, {work / 'report.md'}, {work / 'level.json'}\n", text)
        self.assertIn(f"Head: {tip}\n", text)
        self.assertIn(common.typed(f"kit review b1 --head {tip} --verdict"), text)
        self.assertNotIn("Tests gone", text)
        base, tip = self.batch(ready=["a::one", "two"])
        for role, there in (("reviewer", True), ("builder", False)):
            self.kit("spawn", role, "b1", "--key", "tests are gone")
            self.assertEqual("\n- a::one -> none: a::one said nothing\n- two -> none: two said nothing\n" in self.said(role)[1], there)
        (work / "level.json").unlink()
        self.kit("spawn", "reviewer", "b1", "--key", "no level")
        self.assertIn(f"Read first: {work / 'brief.md'}, {work / 'report.md'}\n", self.said("reviewer")[2])
        self.kit("spawn", "builder", "b1", "--key", "after the report")
        self.assertIn(f"Read first: {work / 'brief.md'}\n", self.said("builder")[2])
        self.commit(self.lane)  # on from the commit that was handed over
        self.assertIn("b1 is not ready", self.kit("spawn", "reviewer", "b1", "--note", "Look")[2])
        held = {s["role"]: (s["model"], s["effort"]) for s in fake.sessions()}
        self.assertEqual(held, dict.fromkeys(("builder", "reviewer"), (MODELS["opus-5.6"]["id"], "high")))

    def test_who_writes_the_stand_ins_holds_their_lock(self):
        """A start on its own model read the whole list and wrote it back without the lock: the note of another start was lost. Now it writes nothing."""
        self.batch()
        write, seen = common.write, []

        def looked(path, what):
            if path.name == "standin.json":
                seen.append(common.locked("standin"))
            write(path, what)
        with mock.patch.object(common, "write", looked):
            self.assertEqual((self.kit("spawn", "builder", "b1")[0], seen), (0, []))
            self.lists("opus-5-6")
            self.assertIn("STAND-IN", self.kit("spawn", "builder", "b1", "--note", "Go on")[1])
        self.assertEqual(seen, [True])

    def test_the_first_message_names_what_fits_this_one_job(self):
        """The spec and the decision that fit, not the others, and no lesson: a lesson is no rule; a word to a session at work repeats none of it."""
        row = "| {} | {} | {} |\n".format
        self.put("docs/BACKLOG.md", "# Backlog\n\n| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n| 1 | `b1` Kettle | ready | nothing | `docs/specs/b1.md` |\n")
        self.put("docs/specs/b1.md", "# The kettle whistles\n")
        table = "# Decisions\n\n| # | Decision | Binds |\n|---|---|---|\n" + row(1, "The kettle is red.", "`a/kettle.js`") + row(2, "The door is blue.", "`door/`")
        self.put("docs/DECISIONS.md", table)
        self.put(".work/LESSONS.md", "# Lessons\n\n## L1. [build:builder] Fill the kettle before it is plugged in.\n\n## L2. [build:builder] Oil a door each spring.\n\n"
                                    "## L3. [review:reviewer] Look whether the kettle was really on.\n"
                                    + "".join(f"\n## L{n}. Shelf {n} holds {n + 40} jars.\n" for n in range(4, 30)))  # what is rare is told apart
        self.batch(ready=[], touch=["a/kettle.js"])
        self.put(".work/b1/brief.md", "Fill the kettle, plug it in and let it whistle. Look whether it is on.\n")
        self.put(".work/b1/pack.md", "the change in one page\n")
        self.kit("spawn", "builder", "b1", "--note", "Begin with the lid")
        text = self.said("builder")[0]
        for word, there in (("- docs/specs/b1.md:1: the spec: The kettle whistles\n", True), ("- docs/DECISIONS.md:5: 1: The kettle is red.\n", True), ("blue", False),
                            ("Fill the kettle before", False), ("Oil a door", False), ("kit lesson", False),
                            ("L3", False), ("pack.md", False), ("Begin with the lid\nThe job ends with", True)):
            with self.subTest(word):
                self.assertEqual(word in text, there, text)
        self.kit("spawn", "builder", "b1", "--note", "And now the spout")
        self.assertNotIn("Know this", self.said("builder")[1])
        self.kit("spawn", "reviewer", "b1")
        text = self.said("reviewer")[0]
        self.assertIn(f"{os.sep}pack.md\n", text)
        self.assertEqual([x in text for x in ("the spec: The kettle", "Look whether the kettle", "- L1")], [True, False, False])
        self.put("docs/DECISIONS.md", table + "".join(row(n, f"Rule {n}.", "`a/`") for n in range(3, 30)))
        self.batch("b2", touch=["a/kettle.js", "a/cup.js"])
        self.kit("spawn", "builder", "b2")
        known = self.said("builder", "b2")[0].split("Know this before you begin")[1].split("\nThe job ends")[0].splitlines()
        self.assertEqual(len(known), 12)
        self.assertRegex("\n".join(known), r"\n- and \d+ more: kit plan for b2 --touch a/kettle\.js,a/cup\.js$")
        self.put("docs/DECISIONS.md", "x"), (self.main / "docs/BACKLOG.md").write_bytes(b"\xff\xfe\x00")
        self.batch("b3")
        self.assertEqual(self.kit("spawn", "builder", "b3")[0], 0)  # a list that nobody can read stops no job

    def test_each_gone_test_reaches_the_reviewer(self):
        """Whatever the report says of it; and so many that the message would fit into no command line."""
        self.batch(ready=["a", "b", "c", "d"])
        lines = ["a -> None: it says nothing", "b -> removed", "c -> test_nowhere_at_all"]
        self.put(".work/b1/report.md", "## Removed tests\n" + "".join(f"- {x}\n" for x in lines))
        self.kit("spawn", "reviewer", "b1")
        self.assertIn("\n" + "".join(f"- {x}\n" for x in [*lines, "d -> the report says nothing of it"]), self.said("reviewer")[0])
        long = "\u0436" * 200
        self.batch(ready=[f"{n} {long}" for n in range(300)])
        self.kit("spawn", "reviewer", "b1")
        text = self.said("reviewer")[1]
        self.assertLess(len(json.dumps(text)) - len(json.dumps(VALUES)), 22100, "without the values, which every order has on top")
        self.assertLessEqual(goals._size(text), goals.LINE)
        self.assertIn(f"\n- {spawn.GONE - 1} \u0436", text)
        self.assertIn(f"\n- and {300 - spawn.GONE} more: tests_gone in level.json", text)

    def test_a_later_word_is_kept_before_it_is_sent(self):
        self.batch()
        self.kit("spawn", "builder", "b1")
        file, secret = self.main / ".work/b1/asks.md", "sk-ant-" + "api03-Zk3Qv9xT7bLm2Rw8Yp5Nc4Hd6Jf1Gs0"
        world, now = fake._load(), datetime.now().isoformat(timespec="seconds")
        world["sessions"].append({**world["sessions"][0], "id": "ses_c", "role": "coordinator", "batch": None, "ours": False})
        world["messages"]["ses_c"] = [
            {"id": "m", "at": now, "who": "owner", "text": text, "tools": [], "aborted": False, "failed": None, **({"seen": seen} if seen else {})}
            for text, seen in (("make it blue", None), ("and pls a lid on top", "Please add a lid on top of it."), (f"The key is {secret}, so open the lid", None))]
        common.write(common.work() / "kit/fake.json", world)
        blue, passed = f"The owner typed, {now[:10]} {now[11:16]}:\nmake it blue", "In the coordinator's words:\n"
        typed = blue.split("\n")[0] + "\n"
        for note, more, code, words in (
                ("The handle is red.\n## 9. 2026-01-02 10:00", [], 0, ["number 1 in asks.md", passed + "The handle is red."]),
                ("The handle is red.\n## 9. 2026-01-02 10:00", [], 0, []),  # sent twice: one number, one message
                ("Make it blue.", ["--replaces", "7"], 2, ["no number 7"]),
                ("Make it blue.", ["--replaces", "1"], 0, ["number 2 in asks.md", typed + "make it blue\n"]),
                ("Please add a lid on top of it.", [], 0, ["number 3 in asks.md", typed + "and pls a lid on top\n", "Not done beside it: 2. Where one"]),
                ("And pls a lid on top", [], 0, []),  # the same message, as they typed it
                ("Make it blue, but not the lid", [], 0, ["number 4 in asks.md", passed + "Make it blue, but not the lid\n" + typed + "make it blue\n", "beside it: 2, 3."]),
                (f"The key is {secret}, so open the lid", [], 0, ["number 5 in asks.md", "The key is <masked>, so open the lid\n"]),
                ("Make it blue.", ["--replaces", "4"], 0, ["number 6 in asks.md", typed + "make it blue\n", "beside it: 2, 3, 5."])):
            with self.subTest(note, more=more):
                before = len(self.said("builder"))
                got = self.kit("spawn", "builder", "b1", "--note", note, *more)
                self.assertEqual((got[0], len(self.said("builder")) - before), (code, int(not code and bool(words))), got)
                for some in words:
                    self.assertIn(some, got[2] if code else self.said("builder")[-1])
        self.assertIn(f"Read first: {file.with_name('brief.md')}, {file}\n", self.said("builder")[-1])
        text = file.read_text(encoding="utf-8")
        self.assertEqual([(x["n"], x["by"], x["typed"] and x["typed"]["text"]) for x in asks.read("b1")],
                         [(1, 2, None), (2, None, "make it blue"), (3, None, "and pls a lid on top"), (4, 6, "make it blue"), (5, None, "The key is <masked>, so open the lid"), (6, None, "make it blue")])
        self.assertEqual((secret in text, "> ## 9. 2026" in text, ", replaces 1\n" in text, "the higher number wins" in " ".join(text.split())),
                         (False, True, True, True))
        self.assertIn("is for what is asked of a builder", self.kit("spawn", "builder", "b1", "--key", "k", "--replaces", "1", "--note", "x")[2])
        self.kit("spawn", "builder", "b1", "--key", "a word of code", "--note", "The gate is red")
        self.assertEqual(text, file.read_text(encoding="utf-8"), "only what is asked gets a number")

    def test_a_builder_reads_who_wrote_what_the_owner_quotes(self):
        self.batch()
        self.kit("spawn", "builder", "b1")
        world, at = fake._load(), lambda minutes: (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        world["sessions"].append({**world["sessions"][0], "id": "ses_c", "role": "coordinator", "agent": "coordinator", "batch": None, "ours": False})
        text, when = "'The lid is made of glass' no, take wood", at(2)
        world["messages"]["ses_c"] = [{"id": who, "at": when_, "who": who, "text": said, "tools": [], "aborted": False, "failed": None}
                                      for who, when_, said in (("agent", when, "**The lid** is made of glass."), ("owner", at(1), text))]
        common.write(common.work() / "kit/fake.json", world)
        shown = f"[the agent coordinator wrote, {when[:16].replace('T', ' ')}: 'The lid is made of glass'] no, take wood"
        for note, n in ((text, 1), (shown, 1), (f"{shown}, oak", 2)):  # as they typed it, as it was shown, and in the coordinator's words
            with self.subTest(note):
                self.assertEqual(self.kit("spawn", "builder", "b1", "--note", note)[0], 0)
                self.assertEqual((len(asks.read("b1")), asks.read("b1")[-1]["typed"]["text"]), (n, text))
                self.assertIn(shown, self.said("builder")[-1])
        self.assertEqual(asks.path("b1").read_text(encoding="utf-8").count(f"> {shown}"), 3)
        world = fake._load()
        world["messages"]["ses_c"].append({**world["messages"]["ses_c"][-1], "id": "again", "at": at(0), "text": f"I said: {shown}"})  # they pasted it as it was shown
        common.write(common.work() / "kit/fake.json", world)
        for _ in range(2):  # sent twice, it is one wish
            self.assertEqual(self.kit("spawn", "builder", "b1", "--note", f"I said: {shown}")[0], 0)
            self.assertEqual(len(asks.read("b1")), 3)

    def test_what_is_said_again_is_a_new_wish_and_the_coordinator_sees_what_is_left(self):
        self.batch()
        self.kit("spawn", "builder", "b1")
        blue, red = "Make it blue", "Make it red"
        for note, report, n, left in (
                (blue, "", 1, ""), (red, "", 2, f'1 "{blue}" (open)'), (blue, "", 3, f'1 "{blue}" (open); 2 "{red}" (open)'),
                (blue, "- 1: not done because it is dear\n- 2: went on\n- 3: done, a.txt\n", 4, f'1 "{blue}" (not done because it is dear)')):
            with self.subTest(note, n=n):
                self.put(".work/b1/report.md", f"## Asked\n{report}")
                before = len(self.said("builder"))
                code, out, err = self.kit("spawn", "builder", "b1", "--note", note)
                got = asks.read("b1")
                self.assertEqual((code, len(got), got[-1]["text"], len(self.said("builder")) - before), (0, n, note, 1), err)
                self.assertEqual([x["n"] for x in asks.open_("b1")], [4] if n == 4 else [*range(1, n + 1)])
                self.assertEqual(out.split("\n")[1:], [f"Number {n} of b1. Not done beside it: {left}. Does it take the place of one: "
                                                       "the same words again with --replaces <number>"] if left else [])
        self.kit("spawn", "builder", "b1", "--note", blue, "--replaces", "1")
        self.assertEqual([(x["n"], x["by"]) for x in asks.read("b1")], [(1, 4), (2, None), (3, None), (4, None)])

    def test_a_later_word_stands_though_it_cannot_be_sent(self):
        self.batch()
        self.kit("spawn", "builder", "b1")
        with mock.patch.object(fake, "start", side_effect=common.Refused("the server is away", "start it")):
            self.assertIn("is away", self.kit("spawn", "builder", "b1", "--note", "Make it blue")[2])
        self.assertEqual([x["text"] for x in asks.read("b1")], ["Make it blue"])
        self.batch("later", tree=None, base=None)  # it waits for its lane, and comes to `kit ready` one day
        self.assertEqual(self.kit("spawn", "builder", "later", "--note", "With a spout")[0], 0)
        self.assertEqual([x["text"] for x in asks.open_("later")], ["With a spout"])
        with mock.patch.object(fake, "owner_texts", side_effect=OSError("no line")):  # a wish goes on its way all the same
            self.assertEqual(self.kit("spawn", "builder", "later", "--note", "make it blue")[0], 0)
        self.assertIn("no message of the owner holds them", asks.path("later").read_text(encoding="utf-8"))

    def test_one_session_and_one_message_for_each_key(self):
        self.batch()
        for args, count in (((), 1), ((), 1), (("--note", "Go on"), 2), (("--note", "Go on"), 2), (("--key", "k"), 3),
                            (("--key", "k"), 3), (("--key", "k2", "--note", "Go on"), 4)):
            with self.subTest(args=args):
                code, out, _ = self.kit("spawn", "builder", "b1", *args)
                self.assertEqual((code, out), (0, f"SPAWNED builder b1 {fake.session_id('builder', 'b1')}"))
                self.assertEqual(len(self.said("builder")), count)
        self.assertIn("this very message already", self.kit("spawn", "builder", "b1")[2])
        self.assertEqual(self.kit("spawn", "builder", "b1", "--key", "k", "--note", "other")[0], 2)
        self.assertEqual(len(fake.sessions()), 1)

    def test_who_is_set_to_work_waits_for_no_answer(self):
        self.batch()
        late = (datetime.now() + timedelta(minutes=900)).isoformat(timespec="seconds")
        for note, ends in (("the tests failed", True), ("the tests failed", False), ("once more", True)):       # the very same words wake nobody
            with self.subTest(note, ends=ends):
                self.put(".work/kit/asks.json", json.dumps([{"n": 1, "batch": "b1", "by": fake.session_id("builder", "b1"), "ask": "Which?", "pick": "red", "done": False, "until": late}]))
                self.assertEqual(self.kit("spawn", "builder", "b1", "--note", note)[0], 0)
                self.assertEqual("taken_at" in common.read(self.main / ".work/kit/asks.json")[0], ends)

    def test_the_builder_gets_what_the_owner_said_since_the_hand_in(self):
        self.batch()
        one = {"n": 1, "batch": "b1", "by": "ses_gone", "ask": "How far?", "pick": "25%", "answer": "10%", "done": False, "reached": False, "why": "gone", "closed_at": "2026-01-10T11:00:00", "unheard": True}
        self.put(".work/kit/asks.json", json.dumps([one, {**one, "n": 2, "batch": "b2"}, {**one, "n": 3, "unheard": False}]))
        self.assertEqual(self.kit("spawn", "builder", "b1", "--note", "go on")[0], 0)
        said = common.read(self.main / ".work/kit/fake.json")["messages"][fake.session_id("builder", "b1")][0]["text"]
        self.assertEqual(said.count('The owner answered "How far?" with "10%"'), 1)
        self.assertEqual([(a["done"], a.get("job"), a["unheard"]) for a in common.read(self.main / ".work/kit/asks.json")], [(True, "b1", True), (False, None, True), (False, None, False)])
        self.assertEqual([a.get("shown") for a in common.read(self.main / ".work/kit/asks.json")], [True, None, None])     # its next hand-in counts

    def test_who_and_what_may_start(self):
        self.batch()
        self.batch("open", tree=None, base=None)
        self.batch("shut")
        self.put(".work/shut/closed.json", {"as": "dropped", "at": "2026-01-10T11:00:00"})
        self.batch("done", ready=[])
        self.put(".work/done/merged.json", {"head": "1" * 40, "merge": "2" * 40, "at": "2026-01-10T11:00:00"})
        self.batch("bare")
        (self.main / ".work/bare/brief.md").unlink()
        self.batch("torn")
        self.put(".work/torn/ready.json", "{")
        both = {"reader": NEW, "judge": NEW, "builder": {"may_spawn": ["reader"]}}
        for name in ("reader", "judge"):
            self.put(f".kit/briefs/{name}.md", "x\n")
        for args, kit, owner, want in (
                (("ghost", "b1"), {}, None, "no role ghost"),
                (("coordinator", "b1"), {}, None, "the owner's own session"),
                (("build", "b1"), {}, None, "the owner's own session"),
                (("reader", "b1"), {"roles": both}, None, "only as the child"),
                (("judge", "b1"), {"roles": both}, None, "nothing says what judge is to do"),
                (("builder", "nope"), {}, None, "no batch nope"),
                (("builder", "B1"), {}, None, "no batch B1"),
                (("builder", "done"), {}, None, "done is merged"),
                (("reviewer", "done", "--note", "Again"), {}, None, "done is merged"),
                (("reviewer", "b1"), {}, None, "b1 is not ready"),
                (("reviewer", "open", "--note", "Look"), {}, None, "open is not ready"),
                (("builder", "bare"), {}, None, "no brief.md"),
                (("builder", "open"), {}, None, "has no lane yet"),
                (("builder", "shut"), {}, None, "shut is closed"),
                (("builder", "torn"), {}, None, "ready.json"),
                (("builder", "b1"), {}, "sonnet-5.6", "opus-5.6 is stronger than sonnet-5.6"),
                (("builder", "b1"), {}, "gone", "top_model is gone"),
                (("builder", "b1"), {"models": {"opus-5.6": {"id": "claude-agent/typo"}}}, None, "has no claude-agent/typo"),
                (("builder", "b1"), {"roles": {"builder": {"effort": "hihg"}}}, None, "builder: opus-5.6 has no effort 'hihg', only high"),
                (("builder", "b1"), {"roles": {"builder": {"reviews": True}}}, None, "cannot set reviews")):
            with self.subTest(args=args, want=want):
                self.kit_json(**kit)
                self.put(".work/kit/owner.json", {"set": {"top_model": {"value": owner, "words": "x", "at": "x"}} if owner else {}})
                code, out, err = self.kit("spawn", *args)
                self.assertEqual((code, out), (1, ""), err)
                self.assertIn(want, err)
        self.assertEqual(fake.sessions(), [])
        self.put(".work/kit/owner.json", {"set": {"top_model": {"value": "sonnet-5.6", "words": "x", "at": "x"}}})
        self.kit_json(roles={**both, "builder": {"model": "sonnet-5.6"}})
        self.assertIn("is not what `kit roles gen` makes", self.kit("spawn", "builder", "b1")[2])
        self.assertEqual(fake.sessions(), [])
        self.kit("roles", "gen")
        for args in (("builder", "b1"), ("judge", "b1", "--note", "Judge it"), ("judge", "open", "--note", "Judge it"),
                     ("builder", "open", "--note", "Think of a name")):
            self.assertEqual(self.kit("spawn", *args)[0], 0)
        self.assertEqual(self.said("builder", "open"), [
            f"{VALUES}You are the builder of batch open.\nRead first: {self.main / '.work/open/brief.md'}, {self.main / '.work/open/asks.md'}\n"
            "Asked now, number 1 in asks.md, for a line under `## Asked` in report.md:\nIn the coordinator's words:\nThink of a name"])
        self.assertNotIn("Lane", self.said("judge", "open")[0])
        self.assertTrue(self.said("judge")[0].endswith("\nJudge it"))
        self.assertEqual({s["model"] for s in fake.sessions()}, {MODELS["sonnet-5.6"]["id"]})

    def test_a_kind_and_the_session_that_began_as_one(self):
        self.batch()
        self.batch("b2")
        kinds = {"kinds": {"small": {"model": "sonnet-5.6"}}}
        for roles, top, args, want, agent, model in (
                ({"builder": kinds}, None, ("builder", "b1"), "`builder-small` (sonnet-5.6)", None, None),
                ({"builder": kinds}, None, ("builder-small", "b1"), "", "builder-small", "sonnet-5.6"),
                ({"builder": kinds}, None, ("builder", "b1", "--note", "Go on"), "", "builder-small", "sonnet-5.6"),
                ({"builder": kinds}, None, ("builder", "b2", "--note", "Kind: other"), "", "builder", "opus-5.6"),
                ({"builder": kinds}, None, ("builder-small", "b2", "--note", "Go on"), "runs as builder and stays so", "builder", "opus-5.6"),
                ({"builder": {"model": "haiku-5.5"}}, None, ("builder", "b2", "--note", "Once more"), "", "builder", "opus-5.6"),  # from the next start on
                ({"builder": {"model": "haiku-5.5"}}, "sonnet-5.6", ("builder", "b2", "--note", "And more"), "", "builder", "haiku-5.5"),  # but for the owner's limit
                ({}, None, ("builder", "b1", "--note", "The kind is gone"), "", "builder", "sonnet-5.6")):
            with self.subTest(args=args, roles=roles):
                self.kit_json(roles=roles)
                self.kit("roles", "gen")
                self.put(".work/kit/owner.json", {"set": {"top_model": {"value": top, "words": "x", "at": "x"}} if top else {}})
                code, out, err = self.kit("spawn", *args)
                sid = fake.session_id("builder", args[1])
                self.assertEqual((code, out.split("\n")[0]), (0, f"SPAWNED {agent} {args[1]} {sid}") if agent else (1, ""), err)
                self.assertIn(want, err) if want else self.assertEqual(err, "")
                now = next((s for s in fake.sessions() if s["id"] == sid), {})
                self.assertEqual((now.get("role"), now.get("agent"), now.get("model")), ("builder", agent, MODELS[model]["id"]) if agent else (None,) * 3)
        self.assertTrue(self.said("builder")[0].startswith(VALUES + "You are the builder of batch b1.\n"))
        world = json.loads((self.main / ".work/kit/fake.json").read_text(encoding="utf-8"))
        self.world(sessions=[{**s, "agent": "reviewer"} for s in world["sessions"]])
        code, _, err = self.kit("spawn", "builder", "b1", "--note", "Another role now")
        self.assertEqual(code, 1)
        self.assertIn("this session runs as `reviewer`", err)

    def lists(self, *gone):
        """The models of the kit and four older ones, but not those of these words."""
        rows = {m["id"]: {"input": m["input"], "real": m["id"].split("/")[1]} for m in MODELS.values()}
        rows |= {f"claude-agent/{x}": {"input": None, "real": x} for x in ("claude-opus-5", "claude-opus-4-8", "claude-sonnet-5", "claude-haiku-4-5")}
        self.world(models={k: {**x, "efforts": ["high", "default"], "on": True, "price": None} for k, x in rows.items() if not any(y in k for y in gone)})

    def test_a_model_that_is_gone_has_a_stand_in_and_it_is_said(self):
        """In the output, in the chat and on the page; the role's own model is back when the list has it again."""
        self.batch()
        self.lists("opus-5-6")
        says = "`claude-agent/claude-opus-5-6` is not there, using `claude-agent/claude-opus-5` (counts up to 25 % more)"
        sid, file = fake.session_id("builder", "b1"), self.main / ".work/kit/standin.json"
        self.assertEqual(self.kit("spawn", "builder", "b1"), (0, f"SPAWNED builder b1 {sid}\nSTAND-IN {says}", ""))
        self.assertIn(says, self.said("builder")[0])
        self.assertEqual([(x["asked"], x["using"], x["says"]) for x in common.read(file).values()], [(MODELS["opus-5.6"]["id"], "claude-agent/claude-opus-5", says)])
        self.kit("spawn", "builder", "b1", "--note", "Go on")
        self.assertEqual((fake.who(sid)["model"][0], says in self.said("builder")[1]), ("claude-agent/claude-opus-5", True))
        with mock.patch.dict(MODELS):
            self.kit_json(models={"older": {"id": "claude-agent/claude-opus-5", "rank": 2}})  # a name in the table makes it no choice of the owner's
            self.lists()
            self.assertEqual(self.kit("spawn", "builder", "b1", "--note", "And on")[1].split("\n")[0], f"SPAWNED builder b1 {sid}")
        self.assertEqual((fake.who(sid)["model"][0], says in self.said("builder")[2], common.read(file)), (MODELS["opus-5.6"]["id"], False, {}))

    def test_where_nothing_stands_in_the_owner_is_asked_once_and_no_chat_begins(self):
        self.batch()
        asks = lambda: common.read(self.main / ".work/kit/asks.json")
        self.lists("opus")
        for _ in range(2):
            code, out, err = self.kit("spawn", "builder", "b1")
            self.assertEqual((code, out, fake.sessions()), (1, "", []))
            self.assertIn("has no claude-agent/claude-opus-5-6, and nothing stands in for it", err)
            self.assertIn("Of this provider there is: claude-fable-5-2, claude-haiku-4-5, claude-sonnet-5, claude-sonnet-5-6, haiku", err)
        self.assertEqual([(x["ask"], x["pick"], x["done"]) for x in asks()], [
            ("claude-agent/claude-opus-5-6 is not in your OpenCode. Which model shall the builder use: claude-fable-5-2, claude-haiku-4-5, claude-sonnet-5, claude-sonnet-5-6?", "not done", False)])
        self.assertEqual((asks()[0]["choices"], asks()[0]["effects"]["claude-sonnet-5"]), (["claude-fable-5-2", "claude-haiku-4-5", "claude-sonnet-5", "claude-sonnet-5-6"], "the builder starts on this model"))
        self.lists()
        self.assertEqual(self.kit("spawn", "builder", "b1")[0], 0)
        world = json.loads((self.main / ".work/kit/fake.json").read_text(encoding="utf-8"))
        self.world(sessions=[{**s, "model": MODELS["sonnet-5.6"]["id"]} for s in world["sessions"]])  # the owner's hand
        self.lists("sonnet-5-6")
        code, _, err = self.kit("spawn", "builder", "b1", "--note", "Go on")
        self.assertIn("nothing stands in for what the owner chose for this chat", err)
        self.assertEqual((code, len(self.said("builder")), fake.sessions()[0]["model"], len(asks())), (1, 1, MODELS["sonnet-5.6"]["id"], 2))
        sid, other = fake.session_id("builder", "b1"), "claude-agent/claude-opus-4-8"  # one that the kit's table does not name, picked in the window
        self.put(".work/kit/window.json", {"form": 1, "picked": [sid]})
        self.world(sessions=[{**s, "model": other} for s in fake.sessions()])
        for gone, want in (("opus-5-6", (0, f"SPAWNED builder b1 {sid}", "")), ("opus-4-8", (1, "", f"has no {other}, and nothing stands in for what the owner chose for this chat"))):
            with self.subTest(gone=gone):
                self.lists(gone)
                code, out, err = self.kit("spawn", "builder", "b1", "--note", f"Without {gone}")
                self.assertEqual((code, out, fake.who(sid)["model"][0]), (*want[:2], other))
                self.assertIn(want[2], err)

    def test_what_the_list_of_models_cannot_tell_stops_no_start(self):
        self.batch()
        for models, want in (({MODELS["opus-5.6"]["id"]: {"input": 5}}, "input limit 5, models.json says"), (None, "models not checked")):
            with self.subTest(want=want):
                self.world(models=models)
                code, _, err = self.kit("spawn", "builder", "b1")
                self.assertEqual(code, 0)
                self.assertIn(want, err)

    def test_the_goal_stands_on_top_of_every_order(self):
        self.batch()
        self.put(".work/goal.md", "The lane's own.", self.lane)
        os.chdir(self.lane)  # called there, it is the project's goal all the same
        goal, above = "The kettle is light.\nAnyone can mend it.", "The goal that all work here serves:\n\n{}\n\n"
        self.assertEqual(re.findall(r"(?m)^(\d+)\. \*\*.+?\*\* .+$", VALUES), [str(n) for n in range(1, 12)], "each of the values")
        for text, note in ((goal + "\n", "Begin"), (goal.replace("light", "red"), "Go on"), ("  \n", "No goal"), (goal, f"It says it: {goal}")):
            self.put(".work/goal.md", text)
            self.assertEqual(self.kit("spawn", "builder", "b1", "--note", note)[0], 0)
            said, there = self.said("builder")[-1], text.strip() and goal not in note
            self.assertTrue(said.startswith((above.format(text.strip()) if there else "") + VALUES + "You are the builder of batch b1.\n"), said)
        with mock.patch.object(goals.common, "read", side_effect=OSError("held")):  # it holds no order back
            self.assertRegex(goals.on("Go."), r"(?s)^\(The core values that hold for every task cannot be read: .*values\.md.*\nGo\.$")

    def test_the_owners_own_values_come_after_the_kits_and_no_cut_takes_any(self):
        kits, theirs = goals.VALUES.read_text(encoding="utf-8").strip(), "- Quiet  above *fast*.\n- Größe zählt."
        for goal, below in (("The kettle is light.", ""), ("x " * 9000, "\n## Where\nIn the shed.\n"), ("", "")):
            path = self.put(".work/goal.md", f"{goal}\n\n## Core values\n{theirs}\n{below}")
            for line in True, False:
                with self.subTest(goal=goal[:20], line=line):
                    self.assertTrue(goals.head("Go.", line).endswith(
                        f"{kits}\n\nThe owner's own values. They add to those above; where they clash, those above hold until they are changed there on the owner's word:\n\n{theirs}\n\n---\nYour order:\n\n"))
            self.assertEqual(bool(goals.text()), bool(goal), "values alone are no goal")
        for top in ("# Core values", "### Core values", "## Core values:", "## **Core values**", "##  core VALUES ##", "  ## Our core values"):
            with self.subTest(top):  # else they would stand above the kit's, as a part of the goal
                self.put(".work/goal.md", f"Light.\n\n{top}\n- Quiet.\n#### On sound\nNo bell.\n" + ("" if top.startswith("# ") else "\n## Where\nIn the shed.\n"))
                text = goals.head("Go.")
                self.assertTrue(text.endswith("on the owner's word:\n\n- Quiet.\n#### On sound\nNo bell.\n\n---\nYour order:\n\n"), text[-300:])
                self.assertEqual(goals.text(), "Light." if top.startswith("# ") else "Light.\n\n## Where\nIn the shed.")
        self.put(".work/goal.md", "Light.\n\n## Why the core values are ten\nSo.\n")
        self.assertIn("## Why the core values are ten\nSo.", goals.text(), "another heading that names them is the goal's")

    def test_a_long_goal_and_long_values_come_whole_with_a_warning(self):
        goal, theirs = "x" * 5000, "\n".join(f"- value {n:04}" for n in range(400))  # each over MOST, both under LINE
        for aim, own, warned in ((goal, "- Quiet.", ["the goal: 5000"]), ("Light.", theirs, [f"your own values: {len(theirs)}"]),
                                 (goal, theirs, ["the goal: 5000", f"your own values: {len(theirs)}"]), ("Light.", "- Quiet.", [])):
            path = self.put(".work/goal.md", f"{aim}\n\n## Core values\n{own}\n")
            for line in True, False:
                with self.subTest(goal=len(aim), values=len(own), line=line), contextlib.redirect_stderr(io.StringIO()) as err:
                    text = goals.head("Go.", line)
                    self.assertIn(f"serves:\n\n{aim}\n\n", text)
                    self.assertIn(f"on the owner's word:\n\n{own}\n\n---\n", text)
                    self.assertEqual([x.split(" characters")[0] for x in err.getvalue().splitlines()], [f"kit: {path}: {x}" for x in warned])

    def test_no_length_of_the_owners_values_holds_an_order_back(self):
        path = self.put(".work/goal.md", "Light.\n\n## Core values\n" + "- Тепло.\n" * 900)  # a letter that is not ASCII takes six signs of a command
        text = goals.on("Go.")
        self.assertLessEqual(len(json.dumps(json.dumps(text))), goals.LINE)
        self.assertIn("serves:\n\nLight.\n\n", text, "the goal does not go with them")
        self.assertIn(f"Read them first, whole: `## Core values` in {path}. They add to those above; where they clash, those above hold until they are changed there on the owner's word.)\n\n---\nYour order:\n\nGo.", text)
        self.assertIn("- Тепло.\n" * 899, goals.head("Go."), "where no command carries it, all of it comes")

    def test_a_long_goal_is_cut_and_says_so(self):
        path = self.put(".work/goal.md", "\"\u0436\" " * 9000)
        long = "Go. " * ((goals.LINE - len(VALUES) - 500) // 4)  # beside the values and the names of the files, what still fits
        for order, line in (("Go.", True), (long, True), ("Go.", False), (long, False)):
            text = goals.head(order, line) + order
            self.assertIn(f"(Cut here. All of it: {path})", text)
            self.assertTrue(text.endswith(f"\n\n{order}"))
            self.assertEqual(len(json.dumps(json.dumps(text))) <= goals.LINE, line)  # what Windows takes as one argument
            self.assertLessEqual(len(text), goals.LINE + len(order) + 400 + len(goals.VALUES.read_text(encoding="utf-8")))

    def test_a_tool_that_is_away_is_no_start(self):
        self.batch()
        self.world(away=True)
        code, out, _ = self.kit("spawn", "builder", "b1")
        self.assertEqual((code, out), (2, ""))
        self.world(away=False, guards=["outside"])
        self.assertIn("guard not loaded: outside", self.kit("spawn", "builder", "b1")[2])
