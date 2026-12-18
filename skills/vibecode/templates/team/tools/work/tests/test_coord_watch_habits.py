"""habit_watch.py: `WATCH[habits]` from the coordinator's own live session (one-call steps, polling, mean context),
audited at most every AUDIT_MIN with the last line repeated between audits, and its wiring into `coord-watch.py`.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

WORK = kit_tree.WORK
spec = importlib.util.spec_from_file_location("coord_watch", WORK / "coord-watch.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)
hw = watch.tool("habit_watch")
NOW = 1_800_000_000.0


def turn(calls, ctx=50_000, cmd="git status"):
    return {"type": "assistant", "tokens": {"input": ctx, "cache": {"read": 0, "write": 0}},
            "content": [{"type": "tool", "name": "shell", "state": {"input": {"command": cmd}}}] * calls}


def session(*runs):
    """`(count, calls, ctx, cmd)` runs of turns, oldest first."""
    return {"messages": [turn(c, x, m) for n, c, x, m in runs for _ in range(n)]}


FINE = (40, 3, 50_000, "git status")


class Habits(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()) / ".work"
        (self.work / "watch").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.work.parent, True)

    def lines(self, o, parent="ses_boss", now=NOW):
        return hw.watch(self.work, now, parent, load=lambda sid: o)

    def test_each_habit_past_its_constant_shows(self):
        many = hw.sa().ONE_CALL_MIN + 5
        for name, o, want in [
            ("none", session(FINE), []),
            ("one call", session(FINE, (many * 9, 1, 50_000, "git status")), ["tool steps with one call"]),
            ("too few steps to judge", session((hw.sa().ONE_CALL_MIN - 1, 1, 50_000, "x")), []),
            ("polling", session(FINE, (hw.sa().POLLS, 1, 50_000, "sleep 30; cat x")), ["sleep-between-checks"]),
            ("one poll short", session(FINE, (hw.sa().POLLS - 1, 1, 50_000, "sleep 30; cat x")), []),
            ("context", session((40, 3, hw.sa().AVG_CTX + 1000, "x")), ["mean context 121k"]),
            ("old polling outside the window", session((5, 3, 50_000, "sleep 9"), (hw.WINDOW, 3, 50_000, "x")), []),
            ("all three", session((hw.WINDOW, 1, 174_000, "sleep 30")),
             ["tool steps with one call", "sleep-between-checks", "mean context 174k"]),
        ]:
            with self.subTest(name):
                shutil.rmtree(self.work / "watch")
                got = self.lines(o)
                self.assertEqual(len(got), 1 if want else 0, got)
                for w in want:
                    self.assertIn(w, got[0])
                if want:
                    self.assertTrue(got[0].startswith("WATCH[habits]: "), got[0])

    def test_audited_at_most_every_interval_and_per_session(self):
        loads = []
        bad = session((hw.WINDOW, 1, 50_000, "x"))
        run = lambda now, o=bad, parent="ses_boss": hw.watch(  # noqa: E731
            self.work, now, parent, load=lambda sid: loads.append(sid) or o)
        first = run(NOW)
        self.assertEqual((len(first), loads), (1, ["ses_boss"]))
        self.assertEqual(run(NOW + (hw.AUDIT_MIN - 1) * 60, session(FINE)), first)  # repeated, not re-read
        self.assertEqual(loads, ["ses_boss"])
        self.assertEqual(run(NOW + 60, parent="ses_other"), first)  # another coordinator is its own audit
        self.assertEqual(loads, ["ses_boss", "ses_other"])
        self.assertEqual(run(NOW + hw.AUDIT_MIN * 60, session(FINE)), [])  # due again: the habit is gone
        self.assertEqual(loads, ["ses_boss", "ses_other", "ses_boss"])
        keys = lambda: set(json.loads((self.work / hw.STATE).read_text(encoding="utf-8")))  # noqa: E731
        self.assertEqual(keys(), {"ses_boss", "ses_other"})
        run(NOW + hw.AUDIT_MIN * 60 + 60, parent="ses_new")  # ses_other is due again: dropped, so the file never grows
        self.assertEqual(keys(), {"ses_boss", "ses_new"})

    def test_nothing_to_read_is_no_line_and_no_crash(self):
        def boom(sid):
            raise OSError("locked")
        for parent, load in [(None, lambda sid: session((hw.WINDOW, 1, 200_000, "sleep 9"))),
                             ("ses_boss", lambda sid: None), ("ses_boss", boom)]:
            with self.subTest(parent=parent, load=load):
                shutil.rmtree(self.work / "watch", True)
                self.assertEqual(hw.watch(self.work, NOW, parent, load=load), [])
        (self.work / "watch").mkdir(exist_ok=True)
        (self.work / hw.STATE).write_text("not json", encoding="utf-8")
        self.assertEqual(len(self.lines(session((hw.WINDOW, 1, 50_000, "x")))), 1)
        for seen in [5, None, ["WATCH[habits]: x"]]:  # a hand-edited state repeats only a string line
            with self.subTest(seen=seen):
                (self.work / hw.STATE).write_text(json.dumps({"ses_boss": {"at": NOW, "line": seen}}), encoding="utf-8")
                self.assertEqual(self.lines(session(FINE), now=NOW + 60), [])

    def test_the_watchdog_run_says_it_and_an_ack_quiets_it(self):
        bad = session((hw.WINDOW, 1, 50_000, "x"))
        real = watch.tool

        def tool(name, file=None):
            mod = real(name, file)
            if name == "habit_watch":
                mod.load_session = lambda sid: bad
            return mod
        for acked, want in [(False, True), (True, False)]:
            with self.subTest(acked=acked):
                if acked:
                    watch.put_ack(self.work, "habits", "9999-01-01T00:00", "known")
                out = io.StringIO()
                with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.work.parent / "data")}), \
                        mock.patch.object(watch, "tool", tool), contextlib.redirect_stdout(out):
                    self.assertEqual(watch.main(["--work", str(self.work), "--parent", "ses_boss"]), 0)
                self.assertEqual("WATCH[habits]: " in out.getvalue(), want, out.getvalue())


if __name__ == "__main__":
    unittest.main()
