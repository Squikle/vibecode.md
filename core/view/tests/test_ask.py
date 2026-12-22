"""`kit ask`: a question in, the owner's answer back to who asked. A scratch project with the fake engine."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE)]
import common  # noqa: E402
from view import ask  # noqa: E402

RUN = "import sys; sys.path.insert(0, sys.argv[1]); from view import ask; sys.exit(ask.main(sys.argv[2:]))"
AT = "2026-12-21T12:00:00"


class Ask(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        os.chdir(self.top)
        subprocess.run(["git", "init", "-q", "-b", "main"], check=True)
        self.put(".kit/kit.json", {"engine": "fake"})
        sessions = [{"id": sid, "role": "builder", "batch": batch, "title": title, "parent": None, "ours": True, "busy": False,
                     "waits": False, "idle_since": AT, "last": AT, "failed": None, "updated": AT, "closed": False}
                    for sid, batch, title in (("ses_kit1", "sign-in", "builder sign-in"), ("ses_9", None, "Coordinator"))]
        self.put(".work/kit/fake.json", {"sessions": sessions, "messages": {}})
        self.put(".work/sign-in/batch.json", {"id": "sign-in", "kind": "build", "plan": None, "title": "Keep me signed in", "branch": "sign-in",
                                              "base": None, "tree": None, "touch": [], "at": AT})

    def put(self, path, what):
        path = self.top / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(what), encoding="utf-8")

    def kit(self, *args, by="ses_kit1"):
        """What the command prints, or its refusal."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}), mock.patch.object(common, "detach") as self.started, contextlib.redirect_stdout(out):
            try:
                ask.main(["ask", *args])
            except common.Refused as e:
                return str(e)
        return out.getvalue().strip()

    def asks(self):
        return json.loads((self.top / ".work/kit/asks.json").read_text(encoding="utf-8"))

    def sent(self, sid="ses_kit1"):
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        return [m["text"] for m in world["messages"].get(sid, [])]

    def test_the_choice_stands_and_nobody_is_woken(self):
        self.assertEqual(self.kit("sign-in", "7 or\n 30 days?", "--pick", "30"), "ASKED 1")
        one = self.asks()[0]
        self.assertEqual({k: one[k] for k in ("n", "batch", "by", "ask", "pick", "answer", "done")},
                         {"n": 1, "batch": "sign-in", "by": "ses_kit1", "ask": "7 or 30 days?", "pick": "30", "answer": None, "done": False})
        self.assertEqual(self.started.call_args[0][0][-2:], ["tick", "once"])       # the page shows it at once
        self.assertEqual(self.kit("done", "1"), "ANSWERED 1: choice stands")
        self.assertEqual((self.started.call_count, self.asks()[0]["done"], self.sent()), (1, True, []))
        with mock.patch.dict(os.environ, {"KIT_TICK": "1"}):
            self.kit("-", "Which?", "--pick", "this")
        self.assertFalse(self.started.called)
        self.assertIn("closed already", self.kit("done", "1"))
        self.assertFalse(self.started.called)

    def test_other_words_reach_who_asked_once(self):
        self.kit("sign-in", "7 or 30 days?", "--pick", "30")
        self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "guards": ["outside"]})
        for error in (OSError("no line"), RuntimeError("no line"), common.Refused("no line", "start it"), common.Held("no line", "wait", 3)):
            with self.subTest(type(error).__name__), mock.patch.object(common, "engine", side_effect=error):
                said = self.kit("done", "1", "--words", "seven days", by="ses_9")
                for fact in ("no line", "again", "nothing is stored", getattr(error, "fix", "")):
                    self.assertIn(fact, said)
        self.assertIn("was not sent", self.kit("done", "1", "--words", "seven days", by="ses_9"))
        self.assertFalse(self.asks()[0]["done"])                # so the same command works once the engine is back
        self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "guards": []})
        before = self.asks()
        for _ in range(2):                                      # the second: sent, but it broke off before it was stored
            self.put(".work/kit/asks.json", before)
            self.assertEqual(self.kit("done", "1", "--words", "seven days", by="ses_9"), "ANSWERED 1: sent to Keep me signed in")
        self.assertEqual(self.asks()[0]["answer"], "seven days")
        self.assertEqual(len(self.sent()), 1)
        with mock.patch("engine.fake.sessions", side_effect=common.Refused("no line", "start it")):
            self.kit("-", "Which?", "--pick", "this")
            self.assertIn("ANSWERED 2: sent to", self.kit("done", "2", "--words", "that", by="ses_9"))      # sent is sent, with or without a name
        for part in ("7 or 30 days?", "seven days", '"30"'):
            self.assertIn(part, self.sent()[0])

    def test_where_his_words_go(self):
        over = {"id": "sign-in", "head": "a" * 40, "merge": "b" * 40, "at": AT, "why": None}
        cases = [  # (batch, who asked, record, says, messages)
            ("sign-in", "ses_kit1", {"merged": over}, "Keep me signed in is already merged; fix: start a follow-up with his words", 0),
            ("sign-in", "ses_kit1", {"merged": over, "closed": {**over, "as": "merged"}}, "is already merged; fix:", 0),
            ("sign-in", "ses_kit1", {"closed": {**over, "as": "dropped"}}, "is already dropped; fix:", 0),
            ("-", "ses_kit1", {}, "sent to builder sign-in", 1),
            ("sign-in", "ses_gone", {}, "is gone; fix: kit spawn builder sign-in --note", 0),
            ("-", "", {}, "is gone; fix:", 0),
            ("-", "ses_9", {}, "you asked it", 0),
        ]
        for n, (batch, by, records, says, messages) in enumerate(cases, 1):
            with self.subTest(says):
                for kind in ("merged", "closed"):
                    (self.top / f".work/sign-in/{kind}.json").unlink(missing_ok=True)
                    if kind in records:
                        self.put(f".work/sign-in/{kind}.json", records[kind])
                before = len(self.sent()) + len(self.sent("ses_9"))
                self.assertEqual(self.kit(batch, "Which?", "--pick", "this", by=by), f"ASKED {n}")
                self.assertIn(says, self.kit("done", str(n), "--words", "that", by="ses_9"))
                self.assertEqual(len(self.sent()) + len(self.sent("ses_9")) - before, messages)
                self.assertEqual((self.asks()[-1]["done"], self.asks()[-1]["answer"]), (True, "that"))

    def test_numbers(self):
        first = [self.kit("-", q, "--pick", "x") for q in ("a?", "b?", "a?")]
        self.assertEqual(first, ["ASKED 1", "ASKED 2", "ASKED 1"])          # asked again by the same session: the same question
        self.kit("done", "1")
        self.assertEqual(self.kit("-", "c?", "--pick", "x"), "ASKED 3")
        self.kit("done", "2"), self.kit("done", "3")
        self.assertEqual(self.kit("-", "d?", "--pick", "x"), "ASKED 4")     # no number comes back, also when nothing is open

    def test_a_late_answer_changes_nothing(self):
        self.kit("sign-in", "7 or 30 days?", "--pick", "30")
        self.kit("done", "1", "--words", "14 days", by="ses_9")
        self.kit("-", "Delete 12 GB for good?", "--pick", "not done")
        before = self.asks(), self.sent()
        for late in (["--words", "7 days"], []):
            with self.subTest(late):
                said = self.kit("done", "1", *late, by="ses_9")
                for fact in ("question 1", "closed", "14 days", "open are 2"):
                    self.assertIn(fact, said)
                self.assertEqual((self.asks(), self.sent()), before)

    def test_two_answers_at_once_send_one(self):
        self.kit("sign-in", "7 or 30 days?", "--pick", "30")
        env = {**os.environ, "OPENCODE_SESSION_ID": "ses_9", "KIT_TICK": "1"}
        code = RUN.replace("sys.exit(ask.main(sys.argv[2:]))", "ask.main(sys.argv[2:])")
        runs = [subprocess.Popen([sys.executable, "-I", "-c", code, str(CORE), "ask", "done", "1", "--words", f"{i} days"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env) for i in range(4)]
        self.assertEqual(sum("ANSWERED" in r.communicate()[0] for r in runs), 1)
        self.assertEqual(len(self.sent()), 1)
        self.assertIn(self.asks()[0]["answer"], self.sent()[0])

    def test_the_owners_words_keep_their_lines(self):
        self.kit("sign-in", "7 or 30 days?", "--pick", "30")
        self.kit("done", "1", "--words", " one\ntwo\n- three ", by="ses_9")
        self.assertEqual(self.asks()[0]["answer"], "one\ntwo\n- three")
        self.assertIn("one\ntwo\n- three", self.sent()[0])

    def test_ten_at_once_get_ten_numbers(self):
        env = {**os.environ, "OPENCODE_SESSION_ID": "ses_kit1", "KIT_TICK": "1"}
        runs = [subprocess.Popen([sys.executable, "-I", "-c", RUN, str(CORE), "ask", "-", f"question {i}?", "--pick", "x"],
                                 stdout=subprocess.PIPE, text=True, env=env) for i in range(10)]
        self.assertEqual(sorted(r.communicate()[0].strip() for r in runs), sorted(f"ASKED {n}" for n in range(1, 11)))
        self.assertEqual(len(self.asks()), 10)

    def test_what_is_refused(self):
        cases = [(["sign-in", "7 or 30?"], 'where no choice is safe: --pick "not done"'), (["sign-in", "7 or 30?", "--pick", " "], "--pick"),
                 (["nope", "7 or 30?", "--pick", "30"], "no batch nope"), (["-", " ", "--pick", "30"], "no question"),
                 (["-", "x" * 200, "--pick", "30"], "200 characters"), (["-", "Which?", "--pick", "x" * 61], "61 characters"),
                 (["done", "one"], "kit ask done <n>"), (["done", "4"], "no question 4"), ([], "kit ask <batch|->"),
                 (["-", "Which?", "--pick", "x", "--wait"], "--wait")]
        for args, says in cases:
            with self.subTest(args):
                self.assertIn(says, self.kit(*args))
        self.assertFalse((self.top / ".work/kit/asks.json").exists())


if __name__ == "__main__":
    unittest.main()
