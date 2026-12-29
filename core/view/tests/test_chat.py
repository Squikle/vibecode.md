"""The note under a command of the owner's chat: what is merged, what is not, which question waits."""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from shop import ago, common, session, Shop  # noqa: E402
from view import chat  # noqa: E402


class Note(Shop):
    def after(self, *argv, by="ses_chat", **env):
        """What is printed under that command of session `by`."""
        out, clear = io.StringIO(), {k: v for k, v in os.environ.items() if k not in ("KIT_TICK", "OPENCODE_SESSION_ID")}
        with mock.patch.dict(os.environ, {**clear, **({"OPENCODE_SESSION_ID": by} if by else {}), **env}, clear=True), \
                mock.patch.object(common, "detach") as self.started, contextlib.redirect_stdout(out):
            chat.after(list(argv))
        return out.getvalue()

    def setUp(self):
        super().setUp()
        self.put(".work/goal.md", "The shop is quick.")
        self.world(session("ses_chat", "coordinator"), session("ses_kit1", batch="both"), session("ses_child", parent="ses_chat", role="helper"))
        self.first, tip = self.commit(), self.commit()
        for bid, title in (("sort", "Cities by name"), ("both", "Both units"), ("old", "A button for units")):
            self.batch(bid, title)
        self.git("branch", "both")
        self.put(".work/sort/merged.json", {"id": "sort", "head": tip, "merge": tip, "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=9)})
        self.put(".work/old/closed.json", {"id": "old", "as": "dropped", "why": "x", "left": None, "at": ago(minutes=5)})
        self.put(".work/kit/asks.json", [{"n": n, "batch": batch, "by": "ses_kit1", "ask": f"Question about {batch}?", "pick": "yes", "at": ago(minutes=30),
                                          "answer": None, "done": done} for n, batch, done in ((1, "old", False), (2, "sort", False), (3, "both", True), (4, "both", False))])

    def test_what_is_done_what_is_not_and_what_waits(self):
        for argv in (("start", "both"), ("drop", "old"), ("batch",), ("ask", "done", "3"), ("gate", "ship", "x")):
            with self.subTest(argv):
                here, coming, waits = self.after(*argv).splitlines()[1:]
                self.assertEqual(here, '- in the project: "Cities by name"')
                self.assertTrue(coming.startswith('- NOT done, NOT in the project: "Both units" ('), coming)
                self.assertIn('question 4, "Question about both?" Went with "yes"', waits)
                self.assertEqual(self.started.called, argv[0] == "gate")            # after a ship the page is made anew

    def test_who_gets_none(self):
        for name, argv, more in (("the kit's session", ["batch"], {"by": "ses_kit1"}), ("its helper", ["batch"], {"by": "ses_child"}),
                                 ("a console", ["batch"], {"by": None}), ("the tick", ["drop", "old"], {"KIT_TICK": "1"}), ("a gate", ["gate", "run"], {})):
            with self.subTest(name):
                self.assertEqual(self.after(*argv, **more), "")
        self.put(".work/kit/asks.json", "no json")
        self.assertEqual(self.after("batch"), "")                                   # never a fault of the command itself

    def test_a_missing_goal_is_told_once_to_each_coordinator(self):
        self.world(session("ses_chat", "coordinator"), session("ses_next", "coordinator"), session("ses_plain", "build"))
        for by, goal, told in (("ses_plain", None, 0), ("ses_chat", "It is light.", 0), ("ses_chat", " \n", 1), ("ses_chat", None, 0), ("ses_next", None, 1), ("ses_next", None, 0)):
            with self.subTest(by=by, goal=goal, told=told):
                (self.top / ".work/goal.md").unlink(missing_ok=True)
                if goal:
                    self.put(".work/goal.md", goal)
                lines = [x for x in self.after("batch", by=by).splitlines() if "goal.md" in x]
                self.assertEqual(len(lines), told)

    def test_when_a_merged_job_reaches_the_server(self):
        self.git("update-ref", "refs/remotes/origin/main", self.first)
        said, real = [], chat.state.main()
        for ship, main in (("hand", {}), ("auto", {}), ("auto", {"red": "x"}), ("hand", {"red": "x"}), ("auto", {"ship_error": "refused"}),
                           ("hand", {"stop": {"why": "no key done", "at": ago(minutes=1)}}), ("request", {}), ("request", {"behind": True})):
            self.put(".kit/kit.json", {"engine": "fake", "ship": ship})
            self.put(".work/kit/owner.json", {"set": {"ship": {"value": "auto"}} if ship == "auto" else {}})  # "auto" counts only from the owner
            with mock.patch.object(chat.state, "main", return_value={**real, **main}):
                said.append(next(r for r in self.after("batch").splitlines() if "Cities by name" in r))
        hand, auto, red, red_too, failed, unread, request, behind = said
        self.assertEqual(["their word" in r for r in said], [True] + [False] * 7, said)
        self.assertEqual((len({hand, auto, red, failed, unread, request, behind}), red), (7, red_too))
        self.assertRegex(request, "once all is tested together.*merge request")                                      # no word of theirs sends it, and no `kit gate ship`
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertNotIn("Cities by name", self.after("gate", "ship", "x"))          # it is there now

    def test_a_question_asked_after_its_job_ended(self):
        self.put(".work/kit/asks.json", [{"n": n, "batch": batch, "by": "ses_kit1", "ask": f"Which {n}?", "pick": "yes", "at": ago(minutes=1), "answer": None, "done": False}
                                         for n, batch in ((1, "old"), (2, "sort"))])
        said = self.after("batch")
        self.assertRegex(said, r'question 1, "Which 1\?".*"A button for units" is already dropped')
        self.assertRegex(said, r'question 2, "Which 2\?".*"Cities by name" is already merged')

    def test_what_an_ok_means_and_an_answer_that_reached_nobody(self):
        one = {"n": 1, "batch": "both", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "at": ago(minutes=3), "answer": None, "done": False}
        for more, there, gone in (({}, "if they say fine so, or it is out of date: kit ask done 1", "fine so: kit"), ({"until": ago(minutes=-30)}, "; if they say fine so: kit ask done 1", "out of date"),
                                  ({"answer": "10%", "reached": False, "why": "its job was already merged"}, 'NOT DELIVERED, their answer "10%" to question 1, "How far?": its job was already merged', "waits on them")):
            self.put(".work/kit/asks.json", [{**one, **more}])
            self.assertIn(there, self.after("batch"))
            self.assertNotIn(gone, self.after("batch"))
            # the owner was handed "Answer with `kit ask done 1 ...`", which they do not have (smoke 2026-12-24)
            self.assertEqual("If the owner answers it, the coordinator runs (another role sends it those words by `kit say coordinator`): kit ask done 1" in self.after("batch"), "answer" not in more)

    def test_a_question_with_no_safe_choice_stands_still(self):
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "both", "by": "ses_kit1", "ask": "Delete it?", "pick": "not done", "at": ago(minutes=3), "answer": None, "done": False}])
        self.assertRegex(self.after("batch"), '"Delete it\\?" It is not done until they answer')


if __name__ == "__main__":
    unittest.main()
