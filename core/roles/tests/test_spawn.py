"""spawn.py: a role gets a batch, in one session, by one message for each key."""
import os

import common
from engine import fake
from world import CORE, Project

MODELS = common.read(CORE / "roles/models.json")["models"]
NEW = {"model": "sonnet-5.6", "effort": "high", "edit": []}


class Spawn(Project):
    def setUp(self):
        super().setUp()
        self.world(models={m["id"]: {"input": m["input"], "efforts": ["high"]} for m in MODELS.values()})

    def said(self, role, batch="b1"):
        return [m["text"] for m in fake.messages(fake.session_id(role, batch))]

    def test_the_message_points_at_what_the_role_needs(self):
        base, tip = self.batch()
        sid, work = fake.session_id("builder", "b1"), self.main / ".work/b1"
        self.assertEqual(self.kit("spawn", "builder", "b1"), (0, f"SPAWNED builder b1 {sid}", ""))
        self.assertEqual(self.said("builder"), [
            f"You are the builder of batch b1.\nLane: {self.lane}\nBase: {base}\nHead: {tip}\n"
            f"Read first: {work / 'brief.md'}\nThe job ends with: kit ready b1"])
        base, tip = self.batch(ready=[])
        os.chdir(self.lane)  # called in a lane, it is the same session
        self.assertEqual(self.kit("spawn", "reviewer", "b1", "--key", "start:b1")[0], 0)
        text = self.said("reviewer")[0]
        self.assertIn(f"Read first: {work / 'brief.md'}, {work / 'report.md'}, {work / 'level.json'}\n", text)
        self.assertIn(f"Head: {tip}\n", text)
        self.assertIn(f"kit review b1 --head {tip} --verdict", text)
        (work / "level.json").unlink()
        self.kit("spawn", "reviewer", "b1", "--key", "no level")
        self.assertIn(f"Read first: {work / 'brief.md'}, {work / 'report.md'}\n", self.said("reviewer")[1])
        self.kit("spawn", "builder", "b1", "--key", "after the report")
        self.assertIn(f"Read first: {work / 'brief.md'}\n", self.said("builder")[1])
        self.commit(self.lane)  # on from the commit that was handed over
        self.assertIn("b1 is not ready", self.kit("spawn", "reviewer", "b1", "--note", "Look")[2])
        held = {s["role"]: (s["model"], s["effort"]) for s in fake.sessions()}
        self.assertEqual(held, dict.fromkeys(("builder", "reviewer"), (MODELS["opus-5.6"]["id"], "high")))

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
        both = {"helper": NEW, "judge": NEW, "builder": {"may_spawn": ["helper"]}}
        for name in ("helper", "judge"):
            self.put(f".kit/briefs/{name}.md", "x\n")
        for args, kit, owner, want in (
                (("ghost", "b1"), {}, None, "no role ghost"),
                (("coordinator", "b1"), {}, None, "the owner's own session"),
                (("build", "b1"), {}, None, "the owner's own session"),
                (("helper", "b1"), {"roles": both}, None, "only as the child"),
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
        for args in (("builder", "b1"), ("judge", "b1", "--note", "Judge it"), ("judge", "open", "--note", "Judge it"),
                     ("builder", "open", "--note", "Think of a name")):
            self.assertEqual(self.kit("spawn", *args)[0], 0)
        self.assertEqual(self.said("builder", "open"), [
            f"You are the builder of batch open.\nRead first: {self.main / '.work/open/brief.md'}\nThink of a name"])
        self.assertNotIn("Lane", self.said("judge", "open")[0])
        self.assertTrue(self.said("judge")[0].endswith("\nJudge it"))
        self.assertEqual({s["model"] for s in fake.sessions()}, {MODELS["sonnet-5.6"]["id"]})

    def test_what_the_list_of_models_cannot_tell_stops_no_start(self):
        self.batch()
        for models, want in (({MODELS["opus-5.6"]["id"]: {"input": 5}}, "input limit 5, models.json says"), (None, "models not checked")):
            with self.subTest(want=want):
                self.world(models=models)
                code, _, err = self.kit("spawn", "builder", "b1")
                self.assertEqual(code, 0)
                self.assertIn(want, err)

    def test_a_tool_that_is_away_is_no_start(self):
        self.batch()
        self.world(away=True)
        code, out, _ = self.kit("spawn", "builder", "b1")
        self.assertEqual((code, out), (2, ""))
        self.world(away=False, guards=["outside"])
        self.assertIn("guard not loaded: outside", self.kit("spawn", "builder", "b1")[2])
