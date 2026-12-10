"""watchdog.py: it sends the coordinator its WATCH lines, one per key, only when a key is new or every 2 h while they
stay; a failed send exits 2 and keeps the old state; `--dry` sends nothing and writes nothing.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("watchdog", Path(__file__).resolve().parents[1] / "watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)

NOW = 1_800_000_000.0
TEXT = "OK 13:50\nWATCH[a]: lane a idle 40 min\nWATCH[b]: gate held\nWATCH[a]: lane a idle 40 min (second parent)\n"


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_it(self, state, argv=("ses_coord",), ok=True):
        path = self.tmp / "watchdog-state.json"
        path.unlink(missing_ok=True)
        if state is not None:
            path.write_text(json.dumps(state), encoding="utf-8")
        sent, out = [], io.StringIO()

        def send(sid, text):
            sent.append((sid, text))
            return ok, "" if ok else "401 Unauthorized"

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = watchdog.main(list(argv), collect=lambda parents, work: TEXT, send=send, now=NOW, state=path,
                                 work=self.tmp)
        after = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        return code, sent, after, out.getvalue()

    def test_it_sends_a_fresh_key_and_repeats_an_unchanged_one_after_2_h(self):
        for state, sends in [
            (None, True),                                          # no state: both keys are fresh
            ({"keys": ["a"], "last": NOW - 60}, True),             # b is fresh
            ({"keys": ["a", "b"], "last": NOW - 60}, False),       # unchanged, said a minute ago
            ({"keys": ["a", "b"], "last": NOW - 7100}, False),     # unchanged, under 2 h
            ({"keys": ["a", "b"], "last": NOW - 7200}, True),      # unchanged for 2 h: said again
            ({"keys": ["a", "b", "c"], "last": NOW - 60}, False),  # c went away: nothing new to say
        ]:
            with self.subTest(state=state):
                code, sent, after, _ = self.run_it(state)
                self.assertEqual((code, bool(sent)), (0, sends))
                self.assertEqual(after, {"keys": ["a", "b"], "last": NOW if sends else state["last"]})
                if sends:
                    sid, text = sent[0]
                    self.assertEqual(sid, "ses_coord")
                    self.assertEqual([l for l in text.splitlines() if l.startswith("WATCH[")],
                                     ["WATCH[a]: lane a idle 40 min", "WATCH[b]: gate held"])

    def test_a_failed_send_exits_2_and_keeps_the_old_state(self):
        old = {"keys": ["a"], "last": NOW - 60}
        code, sent, after, _ = self.run_it(old, ok=False)
        self.assertEqual((code, len(sent), after), (2, 1, old))

    def test_dry_sends_nothing_and_writes_nothing(self):
        code, sent, after, out = self.run_it(None, argv=("ses_coord", "--dry"))
        self.assertEqual((code, sent, after), (0, [], None))
        self.assertIn("WATCH[b]: gate held", out)

    def test_no_parent_given_is_the_named_coordinator(self):
        was = watchdog.coordinator_id
        self.addCleanup(setattr, watchdog, "coordinator_id", was)
        watchdog.coordinator_id = lambda work: "ses_named"
        self.assertEqual([sid for sid, _ in self.run_it(None, argv=())[1]], ["ses_named"])
        watchdog.coordinator_id = lambda work: None
        self.assertEqual(self.run_it(None, argv=())[0], 2)
        self.assertEqual(self.run_it(None, argv=("--bogus",))[0], 2)


if __name__ == "__main__":
    unittest.main()
