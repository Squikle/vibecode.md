"""watchdog.py: it sends the coordinator its WATCH lines, one per key, only when a key is new or every 2 h while they
stay; a failed send exits 2 and keeps the old state; `--dry` sends nothing and writes nothing.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path

import kit_tree

spec = importlib.util.spec_from_file_location("watchdog", kit_tree.WORK / "watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)

NOW = 1_800_000_000.0
TEXT = "OK 13:50\nWATCH[a]: lane a idle 40 min\nWATCH[b]: gate held\nWATCH[a]: lane a idle 40 min (second parent)\n"


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_it(self, state, argv=("ses_coord",), ok=True, gates=lambda dry: ""):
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
                                 work=self.tmp, gates=gates)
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

    def test_a_live_pi_seat_gets_the_message_as_an_inbox_file_and_a_stale_one_does_not(self):
        import os
        for age, to_inbox in ((10, True), (1000, False)):
            with self.subTest(age=age):
                inbox = self.tmp / "pi-inbox"
                shutil.rmtree(inbox, True)
                inbox.mkdir()
                (inbox / ".seat").write_text("ses", encoding="utf-8")
                os.utime(inbox / ".seat", (NOW - age, NOW - age))
                code, sent, _, _ = self.run_it(None)
                dropped = [p for p in inbox.iterdir() if p.suffix == ".md"]
                self.assertEqual((code, bool(sent), len(dropped)), (0, not to_inbox, int(to_inbox)))
                if to_inbox:
                    self.assertIn("WATCH[b]: gate held", dropped[0].read_text(encoding="utf-8"))

    def test_a_failed_send_exits_2_and_keeps_the_old_state(self):
        old = {"keys": ["a"], "last": NOW - 60}
        code, sent, after, _ = self.run_it(old, ok=False)
        self.assertEqual((code, len(sent), after), (2, 1, old))

    def test_dry_sends_nothing_and_writes_nothing(self):
        code, sent, after, out = self.run_it(None, argv=("ses_coord", "--dry"))
        self.assertEqual((code, sent, after), (0, [], None))
        self.assertIn("WATCH[b]: gate held", out)

    def test_stale_queued_gates_are_cancelled_first_and_said(self):
        """gate-stale-head: `gates` cancels each stale queued gate (`gate_slots.stale_queued`, `stop_stale`) before the watch;
        one line a cancel, `--dry` cancels none, a failed look is one `gate-stale-error` line."""
        done = []
        slots = types.SimpleNamespace(
            stale_queued=lambda config: [("aaaaaaaa", "a" * 40, "lane", "b" * 40), ("cccccccc", "c" * 40, "gone", ""),
                                  ("dddddddd", "d" * 40, "seat", "e" * 40)],
            stop_stale=lambda config, folder, head, on: done.append(folder) or folder != "dddddddd")
        moved, gone = "aaaaaaaa]: {}: lane moved to bbbbbbbb; gate the new head", "cccccccc]: {}: gone: branch gone"
        self.assertEqual(watchdog.gates(True, slots, {}), "".join(
            f"WATCH[gate-stale-{x.format('would cancel')}\n" for x in (moved, gone, "dddddddd]: {}: seat moved to "
                                                                       "eeeeeeee; gate the new head")))
        self.assertEqual(done, [])
        said = watchdog.gates(False, slots, {})
        self.assertEqual((said, done), ("".join(f"WATCH[gate-stale-{x.format('cancelled')}\n" for x in (moved, gone)),
                                        ["aaaaaaaa", "cccccccc", "dddddddd"]))
        seen = []
        code, sent, after, _ = self.run_it(None, gates=lambda dry: seen.append(dry) or said)
        self.assertEqual((code, seen, after["keys"]), (0, [False], ["a", "b", "gate-stale-aaaaaaaa", "gate-stale-cccccccc"]))
        self.assertIn("WATCH[gate-stale-aaaaaaaa]: cancelled", sent[0][1])

        def broken(dry):
            raise RuntimeError("git for-each-ref: boom")
        self.assertIn("WATCH[gate-stale-error]: RuntimeError: git for-each-ref: boom", self.run_it(None, gates=broken)[1][0][1])
        self.run_it(None, argv=("ses_coord", "--dry"), gates=lambda dry: seen.append(dry) or "")
        self.assertEqual(seen, [False, True])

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
