"""What is due without a batch: a question whose time ran out, the notes and the app behind `main`, the look at the habits. Each
part that this kit lacks is not called."""
import time
from unittest import mock

import common
from tick import cli, facts, run
from world import World, ago

ASK = {"n": 3, "batch": "-", "by": "ses_coordinator", "ask": "May the pass start?", "pick": "no", "done": False}


class Due(World):
    def asked(self, **more):
        self.put("kit/asks.json", [{**ASK, **more}, {"n": 4, "done": True}])

    def told(self):
        """What is heard of questions in three ticks."""
        return [x for _ in range(3) for x in self.tick()[0] if "question" in x]

    def taken(self):
        return self.read("kit/asks.json")[0].get("taken_at")

    def test_what_becomes_of_a_question_in_each_state(self):
        """The table of `rules/ask.py`. A row: the question, the chats, and what three ticks make of it: who hears it, once and as taken, or
        "nothing". `wait`: the same after 15 minutes. `d` is a designer; job `m` is over, `a` is not. No closed chat is opened."""
        his, both = ["owner", 3, "Yes, start it"], {"coordinator": {}, "designer d": {}}
        gone, shut = {"coordinator": {}}, {"coordinator": {}, "designer d": {"closed": True}}
        old, older = ({"coordinator": {}, "designer d": {"closed": True, "idle": 60 * h}} for h in (25, 100))
        over, d = {"until": 1}, {"by": self.session("designer d")["id"]}
        ended, undone = {**over, **d, "batch": "m"}, {"done": False, "answer": None}
        self.batch("a", state="building")
        self.batch("m", state="closed", head="<a0>")
        for name, ask, chats, want in (
                ("its time is not over", {"until": -5}, gone, "nothing"), ("it has no limit", {}, gone, "nothing"),
                ("answered", {**over, "done": True, "closed_at": 2}, gone, "nothing"),
                ("answered, by a kit that wrote no time", {**over, "done": True}, gone, "nothing"),
                ("his words reached nobody", {**over, "closed_at": 2, "reached": False}, gone, "nothing"),
                ("and that after the clock had it", {**over, "taken_at": 0.9, "closed_at": 0.5, "reached": False}, gone, "nothing"),
                # its time is over: who is there
                ("the coordinator asked", over, gone, "coordinator"), ("the designer asked", {**over, **d}, both, "designer d"),
                ("no coordinator, the asker is there", {**over, **d}, {"designer d": {}}, "designer d"),
                ("its asker's chat is closed", {**over, **d}, shut, "coordinator"), ("its asker's chat is gone", {**over, **d}, gone, "coordinator"),
                ("closed a day ago", {**over, **d}, old, "coordinator"), ("closed days ago", {**over, **d}, older, "coordinator"),
                ("open, and still for days", {**over, **d}, {"coordinator": {}, "designer d": {"idle": 6000}}, "designer d"),
                ("closed a day ago, no coordinator", {**over, **d}, {"designer d": {"closed": True, "idle": 1500}}, "nothing"),
                ("closed a day ago, a tick was killed before it told it", {**ended, "until": 5, "taken_at": 4}, old, "coordinator"),
                ("nobody is there", over, {}, "nothing"), ("nobody is there, for days", {"until": 9000}, {}, "nothing"),
                # its job
                ("its job goes on", {**over, **d, "batch": "a"}, both, "designer d"), ("asked before its job was over", {**ended, "at": 9000}, both, "designer d"),
                ("asked after that", ended, both, "designer d"), ("job over, asker closed", ended, shut, "coordinator"), ("job over, asker gone", ended, gone, "coordinator"),
                ("job over, asker closed a day ago", ended, old, "coordinator"), ("job goes on, asker closed a day ago", {**ended, "batch": "a"}, old, "coordinator"),
                ("job over, nobody there", ended, {}, "nothing"),
                # an answer taken back
                ("taken back, its time is over", {**over, **undone}, gone, "coordinator"), ("taken back, its time is not", {"until": -5, **undone}, gone, "nothing"),
                ("taken back, `closed_at` is left", {**over, **undone, "closed_at": 0.5}, gone, "coordinator"),
                ("taken back, `closed_at` is left, not over", {"until": -5, **undone, "closed_at": 0.5}, gone, "nothing"),
                ("taken back after the clock had it", {**over, **undone, "taken_at": 0.9, "heard": True}, gone, "nothing"),
                ("the same, `closed_at` is left", {**over, **undone, "taken_at": 0.9, "closed_at": 0.5, "heard": True}, gone, "nothing"),
                # it was taken
                ("the asker went on before", {"until": 5, "taken_at": 6}, gone, "nothing"), ("it went on, and the time is not over", {"until": -5, "taken_at": 6}, gone, "nothing"),
                ("a tick was killed before it told it", {"until": 5, "taken_at": 4}, gone, "coordinator"),
                ("and `closed_at` is left", {"until": 5, "taken_at": 4, "closed_at": 3}, gone, "coordinator"),
                ("and the machine was off for days", {"until": 4000, "taken_at": 3999}, gone, "coordinator"), ("taken long ago", {"until": 12000, "taken_at": 11999}, gone, "nothing"),
                # the owner talks
                ("he wrote to it, and it is at work on that", over, {"coordinator": {"busy": True, "messages": [his, ["agent", 2, "I look"]]}}, "wait"),
                ("he wrote to the coordinator, who has not begun", {**over, **d}, {"coordinator": {"messages": [his]}, "designer d": {}}, "wait"),
                ("a pop-up is open", over, {"coordinator": {"busy": True, "messages": [["code", 9, "x"], ["agent", 8, "", {"tools": ["question"]}]]}}, "wait"),
                ("he wrote before it was asked", over, {"coordinator": {"busy": True, "messages": [["owner", 30, "Hello"]]}}, "coordinator"),
                ("that turn is over, and no answer came", over, {"coordinator": {"messages": [his, ["agent", 2, "Done"]]}}, "coordinator")):
            for want, more in (("nothing", {}), ("designer d" if "by" in ask else "coordinator", {"until": 16})) if want == "wait" else ((want, {}),):
                with self.subTest(name, **more):
                    one = {key: ago(x) if key in ("at", "until", "taken_at", "closed_at") else x for key, x in {"at": 20, **ask, **more}.items()}
                    heard = f"ask:-:3-{''.join(x for x in one.get('until', '') if x.isdigit())}"
                    acts = {heard: {"at": ago(1), "done": True, "tries": 1, "not_now": None, "what": "x"}} if one.pop("heard", None) else {}
                    self.put("kit/state.json", {"last_ok": ago(1), "mode": {"ask": "live"}, "acts": acts})
                    self.sessions(chats)
                    self.asked(**one)
                    locked, engine = [], common.engine()
                    spoken = engine.send
                    with mock.patch.object(engine, "send", lambda *a, **more: (locked.append(common.locked("answers")), spoken(*a, **more))[1]):
                        said = self.told()
                    told = want != "nothing"
                    asker = "coordinator" if "by" not in ask and chats else "designer d" if "designer d" in chats else "a chat that is gone"
                    shut_now = lambda: [s["id"] for s in self.read("kit/fake.json")["sessions"] if s["closed"]]
                    self.assertEqual(shut_now(), [self.session(t)["id"] for t, how in chats.items() if how.get("closed")])
                    self.assertEqual(said, [f'to {want}: No answer to question 3 of "{asker}" by {facts.clock(one["until"], time.time())}, "May the pass start?": its pick holds, "no", and what follows is yours. '
                                            'Did the owner answer it in this chat, their words hold: the coordinator runs kit ask done 3 --words "<their words>"; another role sends it those words by `kit say coordinator`'] if told else [])
                    self.assertEqual((locked, bool(self.taken())), ([True] * told, told or "taken_at" in one))

    def test_the_owner_takes_the_limit_off_and_puts_it_back(self):
        start = int(time.time())
        for name, at, until, told in (("a second before it passes", 599, 600, 0), ("it is off then", 599, None, 0), ("a second after", 601, None, 0),
                                      ("nine days later", 9 * 86400, None, 0), ("back, with a new time", 9 * 86400, 9 * 86400 + 300, 0),
                                      ("that one passes", 9 * 86400 + 301, 9 * 86400 + 300, 1)):
            with self.subTest(name), mock.patch.object(time, "time", lambda: start + at):
                self.asked(**({"until": facts.iso(start + until)} if until else {}))
                self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": facts.iso()})
                self.assertEqual((len(self.told()), bool(self.taken())), (told, bool(told)))

    def test_an_answer_and_the_clock_in_one_moment(self):
        """Between the look of the tick and its lock the record changes: the first one wins, and the other one does nothing."""
        lock, over = common.lock, ago(5)
        for name, change, wins in (("an answer", {"until": over, "done": True, "answer": "yes", "closed_at": ago(0)}, False), ("the limit is off", {}, False),
                                   ("another limit", {"until": ago(-5)}, False), ("the clock", None, True)):
            with self.subTest(name):
                self.asked(until=over)

                def late(which, *more, **how):
                    if which == "asks" and change is not None:
                        self.asked(**change)
                    return lock(which, *more, **how)
                with mock.patch.object(common, "lock", late):
                    self.assertEqual((len(self.told()), bool(self.taken())), (int(wins), wins))
        self.sessions({"coordinator": {}, "designer d": {}})
        self.asked(until=ago(6), by=self.session("designer d")["id"])
        act = run.Tick.act

        def closes(tick, b, item):  # its chat is closed between the look and the word
            self.sessions({"coordinator": {}, "designer d": {"closed": True}})
            return act(tick, b, item)
        with mock.patch.object(run.Tick, "act", closes):
            self.assertEqual([x[:15] for x in self.told()], ["to coordinator:"])
        self.sessions({"coordinator": {}})
        self.asked(until=ago(7), by="ses_gone")

        def shuts(tick, b, item):  # the coordinator, who was to hear it for a chat that is gone
            self.sessions({"coordinator": {"closed": True}})
            return act(tick, b, item)
        with mock.patch.object(run.Tick, "act", shuts):
            self.assertEqual((self.told(), self.taken()), ([], None))
        self.assertTrue(self.read("kit/fake.json")["sessions"][0]["closed"])
        self.sessions({"coordinator": {}})
        self.asked(until=over)
        with common.lock("answers"):  # it is being sent, and is written down after that
            self.assertEqual((self.told(), self.taken()), ([], None))
            self.asked(until=over, done=True, answer="yes")
        self.assertEqual((self.told(), self.taken()), ([], None))

    def test_the_asker_hears_of_its_question_before_it_is_reminded(self):
        """Both are due in one tick: the first message wakes the builder, so it gets no second one."""
        self.batch("a", state="building", since=60)
        self.sessions({"coordinator": {}, "builder a": {"idle": 30}})
        self.asked(until=ago(20), at=ago(50), batch="a", by=self.session("builder a")["id"])
        said = [x for x in self.tick()[0] if "builder" in x]
        self.assertEqual([x[:36] for x in said], ["to builder a: No answer to question 3"[:36]])

    def test_nobody_is_reminded_while_the_pick_waits_for_the_owners_words(self):
        """The coordinator is at work on them, and the builder that asked stands still: no `Go on` before the pick is taken."""
        self.batch("a", state="building", since=60)
        self.sessions({"coordinator": {"busy": True, "messages": [["owner", 3, "Yes, start it"], ["agent", 2, "I look"]]}, "builder a": {"idle": 30}})
        me = self.session("builder a")["id"]
        for until, want in ((2, []), (16, ["to builder a: No answer to question"])):
            with self.subTest(until=until):
                self.asked(until=ago(until), at=ago(50), batch="a", by=me)
                said = [x for _ in range(2) for x in self.tick()[0] if "builder" in x]
                self.assertEqual([x[:35] for x in said], want)

    def test_the_notes_and_the_app_follow_main_once_for_each_state(self):
        head, app = self.sha["m2"], self.checkout / ".kit/app.json"
        self.addCleanup(app.unlink, True)
        notes, kick = "kit vault build --later", "kit app kick"
        for name, parts, put, has_app, want in (
                ("neither part is here", (), {"kit/vault.json": {"rev": "0" * 8}}, True, []),
                ("not set up", ("vault", "app"), {}, False, []),
                ("both are behind", ("vault", "app"), {"kit/vault.json": {"rev": "0" * 8}, "app/state.json": {"head": "0" * 40}}, True, [notes, kick]),
                ("both are at main", ("vault", "app"), {"kit/vault.json": {"rev": head[:8]}, "app/state.json": {"head": head}}, True, []),
                ("the app did not come up with this one", ("vault", "app"), {"app/state.json": {"head": "0" * 40, "failed": head}}, True, []),
                ("it has never run", ("app",), {}, True, [kick])):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.parts = set(parts)
                for path, what in put.items():
                    self.put(path, what)
                common.write(app, {"up": "x"}) if has_app else app.unlink(True)
                self.assertEqual([self.tick()[0], self.tick()[0]], [want, []])
                with mock.patch.object(time, "time", lambda now=time.time() + 4 * 3600: now):  # it was killed on its way
                    self.assertEqual([self.tick()[0], self.tick()[0]], [want, []])
        app.unlink(True)

    def test_a_build_of_the_notes_that_broke_off_is_said_once(self):
        self.parts = {"vault"}
        for error, told in (("ValueError: x", 1), ("ValueError: x", 0), ("OSError: y", 1)):
            self.put("kit/vault.json", {"rev": self.sha["m2"][:8], "at": ago(0), "error": error})
            self.assertEqual(self.tick()[0], [f"to coordinator: The notes of the project are not up to date, their build broke off: {error}. "
                                              "Once that is mended: kit vault build"] * told)

    def test_notes_that_wait_for_somebody_are_said_once(self):
        self.parts = {"vault"}
        for notes, told in ((["a.md"], 1), (["a.md"], 0), (["a.md", "b.md"], 1), ([], 0)):
            self.put("kit/vault.json", {"rev": self.sha["m2"][:8], "conflicts": notes, "misses": []})
            self.assertEqual(self.tick()[0], [f"to coordinator: The last build of the project's notes left {len(notes)} for somebody: {', '.join(notes)}. "
                                              "Which, why and what to do: kit vault status"] * told)

    def test_habits_are_looked_at_every_four_hours_and_the_coordinator_once_a_day(self):
        self.parts = {"habits"}
        clock = time.mktime((2026, 12, 23, 9, 0, 0, 0, 0, -1))
        clock += -clock % (4 * 3600)  # the rule counts its four hours from UTC: at 9:00 in Kyiv or Chicago one hour is left of them
        self.answers["habits chat"] = (0, "9 requests\n- 9k tokens, a read")
        for hours, answer, want in (
                (0, (0, "- builder: 5 x a thing\n1 told before"), ["kit habits", "kit habits chat ses_coordinator --finds", "say builder", "say 9k"]),
                (1, (0, "- never"), []), (4, (0, "none"), ["kit habits"]), (8, (2, "gate: no database"), ["kit habits", "kit habits"]),
                (24, (0, "none"), ["kit habits", "kit habits chat ses_coordinator --finds", "say 9k"])):
            with self.subTest(hours=hours), mock.patch.object(common, "detach", lambda args, **_: run.apart(*args[args.index("apart") + 1:])):
                if "habits" in self.answers:
                    del self.answers["habits"]
                self.answers["habits"] = answer  # the longer word is looked for first
                self.sessions({"coordinator": {"began": "2026-12-23T05:00:00"}})
                with mock.patch.object(time, "time", lambda: clock + hours * 3600):
                    self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": facts.iso()})
                    got = [x for _ in range(6) for x in self.tick()[0]]
                short = [x if x.startswith("kit") else "say builder" if "\n- builder: 5 x a thing\n1 told before" in x else "say 9k" if "\n- 9k tokens, a read" in x else x for x in got]
                self.assertEqual(short, want)
        self.assertIn("kit habits failed twice: gate: no database", self.lasting)

    def test_a_new_chat_hears_nothing_of_its_tokens(self):
        """The table came 8 seconds after its first answer, and the owner got a page about it (smoke 2026-12-24)."""
        self.parts, clock = {"habits"}, time.mktime((2026, 12, 23, 9, 0, 0, 0, 0, -1))
        self.answers = {"habits chat": (0, "- a thing"), "habits": (0, "none")}
        self.sessions({"coordinator": {"began": "2026-12-23T08:59:52"}})
        for hours, want in ((0, ["kit habits"]), (4, ["kit habits", "kit habits chat ses_coordinator --finds"])):
            with self.subTest(hours=hours), mock.patch.object(common, "detach", lambda args, **_: run.apart(*args[args.index("apart") + 1:])), \
                    mock.patch.object(time, "time", lambda: clock + hours * 3600):
                self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": facts.iso()})
                self.assertEqual([x for _ in range(6) for x in self.tick()[0] if x.startswith("kit")], want)

    def test_a_long_look_holds_up_no_tick(self):
        """It runs beside them. One that broke off begins again, and what it found is said once, also after its four hours are over."""
        self.parts, began, clock = {"habits"}, [], time.mktime((2026, 12, 23, 9, 0, 0, 0, 0, -1))
        self.answers = {"habits chat": (0, "none"), "habits": (0, "- a thing")}
        self.sessions({"coordinator": {"began": "2026-12-23T05:00:00"}})

        def at(seconds):
            with mock.patch.object(time, "time", lambda: clock + seconds), mock.patch.object(common, "detach", lambda args, **_: began.append(args[args.index("apart") + 1:])):
                self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": facts.iso()})
                return self.tick()[0], len(began)
        self.assertEqual([at(0), at(300), at(run.APART_S), at(run.APART_S + 300)], [([], 2), ([], 2), ([], 2), ([], 4)])
        with mock.patch.object(time, "time", lambda: clock + run.APART_S + 330):
            [run.apart(*x) for x in began[2:]]
        kept = lambda: [x for x in sorted((self.work / "kit").glob("apart-*")) if "- a thing" in x.read_text(encoding="utf-8")]
        self.assertEqual(len(found := kept()), 1)
        self.calls.clear()
        with mock.patch.object(common.engine(), "send", lambda *_, **__: False):  # the command says a finding once, so it is kept till it is out
            self.assertEqual((at(5 * 3600 - 300)[0], [x.name for x in kept()]), ([], [x.name for x in found]))
        said, n = at(5 * 3600)
        self.assertEqual((len(said), "- a thing" in said[0], n), (1, True, 4))
        self.assertEqual((at(5 * 3600 + 300), list((self.work / "kit").glob("apart-*"))), (([], 4), []))

    def test_apart_runs_the_look_at_the_habits_and_nothing_else(self):
        """The guard reads `kit tick`: behind `apart` any command would go past it."""
        for words in ("drop x", "merge x --unreviewed", "gate ship", "tick mode all off", "spawn builder x", "ask done 3", "deploy", "x habits", ""):
            with self.subTest(words), self.assertRaises(common.Refused):
                cli.main(["tick", "apart", *words.split()])
        self.assertEqual(self.calls, [])
        cli.main(["tick", "apart", "habits", "chat", "ses_x"])
        self.assertEqual(self.calls, ["kit habits chat ses_x"])

    def tick(self):
        out = super().tick()
        self.lasting = getattr(self, "lasting", "") + str(self.read("kit/state.json")["last_error"])
        return out
