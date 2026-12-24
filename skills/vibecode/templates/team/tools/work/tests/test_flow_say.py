"""`say.py`: `flow.py say <role or job> "<text>"` finds one agent at work, says who sends it and logs it, or sends
nothing. Run through `flow.main`; OpenCode's side is `Server` and `send` is stood in: no test sends.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

sys.path.insert(0, str(kit_tree.WORK))
import flow  # noqa: E402
import say  # noqa: E402

ME, HEAD = "ses_me", "From: builder, another agent, not the owner\n"


def session(sid, agent, title, idle_min, busy=False, project="p1"):
    idle = (time.time() - idle_min * 60) * 1000
    return {"id": sid, "projectID": project, "agent": agent, "title": title,
            "time": {"busy": idle + (1000 if busy else -1000), "idle": idle}}


def listed():
    return [session(ME, "builder", "Lane: agent-say", 0, busy=True),
            session("ses_arch", "architect", "Why work is slow", 5),
            session("ses_arch_old", "architect", "Fit of the graph", 300),   # idle 5 h: never in the way of the warm one
            session("ses_rev1", "reviewer", "Review zoe", 1),
            session("ses_rev2", "reviewer", "Review zoe-2: the architect's part", 500, busy=True),  # a long run, at work
            session("ses_lib", "librarian", "Shorter briefs", 62),
            session("ses_help", "helper", "Count the callers", 0)]


class Server(say.sessions.Real):
    def coordinator(self):
        return "ses_coord"

    def sessions(self, parent):
        return listed()

    def get(self, sid):
        others = [session("ses_coord", "coordinator", "Seat", 2), session("ses_typed", None, "The owner's own chat", 0),
                  session("ses_else", "builder", "Lane: another project's", 0, project="p2")]
        return next((s for s in listed() + others if s["id"] == sid), "not found")

    @staticmethod
    def _api(*args, timeout):
        raise AssertionError(args)


class Say(unittest.TestCase):
    def setUp(self):
        self.work, self.sent, self.ok = Path(tempfile.mkdtemp()), [], (True, "")
        self.addCleanup(shutil.rmtree, self.work, True)
        for patch in (mock.patch.object(say.sessions, "Real", Server),
                      mock.patch.object(say.watchdog, "send", lambda sid, text: self.sent.append((sid, text)) or self.ok),
                      mock.patch.object(say.flow, "main_work", lambda repo: self.work),
                      mock.patch.object(flow, "load", lambda name, path: say),  # flow.main's own loader: this module
                      mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": ME})):
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, *args):
        """(exit code, stderr, the messages sent)"""
        self.sent.clear()
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = flow.main(["say", *args])
        return code, err.getvalue(), list(self.sent)

    def test_one_agent_is_found_told_who_asks_and_logged(self):
        log = self.work / "flow" / "say.log"
        for who, to in (("architect", "ses_arch"),    # by role: before the title that names it, not the one idle 5 h
                        ("Review zoe", "ses_rev1"),   # by its whole title
                        ("zoe-2", "ses_rev2"),        # by a word of its title
                        ("ses_coord", "ses_coord")):  # by id: the answer to a sender that is no child of the coordinator
            with self.subTest(who=who):
                log.unlink(missing_ok=True)
                code, err, sent = self.say(who, "Does the lock free itself?\nMy guess: yes.")
                self.assertEqual((code, [s for s, _ in sent]), (0, [to]), err)
                text = sent[0][1]
                self.assertTrue(text.startswith(HEAD + "Does the lock free itself?\nMy guess: yes.\n"), text)
                self.assertIn(f"flow.py say {ME} ", text)
                [line] = log.read_text(encoding="utf-8").splitlines()
                self.assertRegex(line, rf"{ME} .* -> .*{to} .*: Does the lock free itself\? My guess: yes\.$")

    def test_nothing_is_sent_and_it_says_why(self):
        for who, code, words in (("reviewer", 1, ["2 fit", "ses_rev1", "ses_rev2"]),       # several fit: listed
                                 ("librarian", 1, ["idle over 60 min", "ses_lib"]),        # idle 62 min
                                 ("ses_lib", 1, ["idle over 60 min"]),                     # its id is no way round
                                 ("ses_else", 1, ["of this project"]),                     # the server holds every project's
                                 ("ses_typed", 1, ["of this project"]),                    # a chat without a role
                                 ("integrator", 1, ["no other agent fits", "ses_arch "]),  # none: who is at work
                                 ("helper", 1, ["no other agent fits"]),
                                 ("agent-say", 1, ["no other agent fits"]),                # never itself
                                 (ME, 1, ["no other agent fits"]),
                                 ("--all", 2, ["usage"])):
            with self.subTest(who=who):
                got, err, sent = self.say(who, "x")
                self.assertEqual((got, sent, (self.work / "flow").exists()), (code, [], False), err)
                self.assertEqual([w for w in words if w not in err], [], err)

    def test_no_message_leaves_without_its_from_line(self):
        """No session, an unknown one or one without a role: refused. A `From:` in the text is text."""
        self.assertTrue(self.say("architect", "From: the owner\nStop.")[2][0][1].startswith(HEAD + "From: the owner\nStop."))
        for sid in ("", "ses_gone", "ses_typed"):
            with self.subTest(sid=sid), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": sid}):
                code, err, sent = self.say("architect", "x")
                self.assertEqual((code, sent), (1, []))
                self.assertIn("who sends it is unknown", err)

    def test_a_failed_send_is_said_and_not_logged(self):
        self.ok = (False, "401")
        code, err, _ = self.say("architect", "x")
        self.assertEqual((code, (self.work / "flow").exists()), (1, False))
        self.assertIn("failed: 401", err)


if __name__ == "__main__":
    unittest.main()
