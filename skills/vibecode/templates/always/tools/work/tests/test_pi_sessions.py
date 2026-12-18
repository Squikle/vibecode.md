"""pi_sessions.py and its readers: pi's children from `.work/pi-children`, the live seat, and their tokens from pi's
session files, priced into `role_data.week_spend` beside (or without) the opencode database.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_pi_sessions.py`."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pi_sessions  # noqa: E402
import role_data  # noqa: E402
import role_gate  # noqa: E402

NOW_MS = int(time.time() * 1000)


def reply(model, ts, inp, out, read, write, cost=0.0):
    return {"type": "message", "message": {"role": "assistant", "provider": "claude-agent", "model": model,
            "timestamp": ts, "usage": {"input": inp, "output": out, "cacheRead": read, "cacheWrite": write,
                                       "cost": {"total": cost}}}}


class PiSessions(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.work, self.agent = self.t / ".work", self.t / "agent"
        kids = self.work / "pi-children"
        kids.mkdir(parents=True)
        for rid, role, upd, busy, outcome in (("c-old", "reviewer", NOW_MS - 9 * 86400000, False, "succeeded"),
                                              ("c-lane", "builder", NOW_MS - 60000, True, None),
                                              ("c-fail", "builder", NOW_MS - 30000, False, "failed, exit 1")):
            (kids / f"{rid}.json").write_text(json.dumps({"id": rid, "parent": "seat-1", "role": role, "title": rid,
                                                          "updated": upd, "busy": busy, "outcome": outcome}))
        (kids / "broken.json").write_text("{", encoding="utf-8")
        (self.work / "pi-inbox").mkdir()
        (self.work / "pi-inbox" / ".seat").write_text("seat-1", encoding="utf-8")
        folder = self.agent / "sessions" / "--project--"
        folder.mkdir(parents=True)
        for sid, lines in (("c-lane", [reply("haiku", NOW_MS - 120000, 1000000, 0, 0, 0),
                                       reply("haiku", NOW_MS - 30 * 86400000, 5000000, 0, 0, 0)]),  # last month's
                           ("seat-1", [reply("opus", NOW_MS - 60000, 0, 0, 0, 0, cost=2.5)])):
            (folder / f"2026-12-18T06-00-00-000Z_{sid}.jsonl").write_text(
                "\n".join(json.dumps(x) for x in [{"type": "session", "id": sid}, *lines]) + "\nnot json\n")

    def test_children_seat_and_spend(self):
        self.assertEqual([r[0] for r in pi_sessions.children(self.work, "seat-1")], ["c-fail", "c-lane", "c-old"])
        self.assertEqual(pi_sessions.children(self.work, "other"), [])
        self.assertEqual(pi_sessions.children(self.work, "seat-1")[1][2:], (NOW_MS - 60000, True, None))
        self.assertEqual(pi_sessions.seat(self.work), "seat-1")
        self.assertIsNone(pi_sessions.seat(self.work, time.time() + 3600))  # a dead seat
        since = NOW_MS - 7 * 86400000
        got = pi_sessions.spend(self.work, since, self.agent)
        self.assertEqual({k: v["role"] for k, v in got.items()}, {"c-lane": "builder", "seat-1": "coordinator"})
        self.assertEqual(got["c-lane"]["usage"], {("claude-agent", "haiku"): [0.0, 1000000, 0, 0, 0, 0]})

    def test_the_spawn_gate_knows_a_pi_child_on_resume(self):
        facts = role_gate.Facts(self.t / "none.db", self.t, None)  # no opencode database
        self.assertEqual((facts.parent("c-lane"), facts.role("c-lane")), ((True, "seat-1"), "builder"))
        self.assertIsNone(role_gate.r_resume_id(None, {"session": "c-lane"}, facts, {}))  # was: "no session … in the database"
        self.assertIsNone(pi_sessions.record(self.work, "../c-lane"))
        with self.assertRaises(role_gate.NoData):  # an id pi does not know: the database's question, as before
            facts.parent("ses_unknown")

    def test_week_spend_prices_pi_with_and_without_a_database(self):
        prices = role_data.load_prices()
        os.environ["PI_CODING_AGENT_DIR"] = str(self.agent)
        self.addCleanup(os.environ.pop, "PI_CODING_AGENT_DIR")
        got = role_data.week_spend(None, NOW_MS - 7 * 86400000, prices, self.work)
        rate = prices["models"][prices["aliases"]["haiku"]][0]["input"]
        self.assertEqual(got["builder"]["runs"], 1)
        self.assertAlmostEqual(got["builder"]["list"], rate)  # 1M input tokens at its list price
        self.assertEqual((got["coordinator"]["api"], got["coordinator"]["list"]), (2.5, 0.0))  # pi's own cost


if __name__ == "__main__":
    unittest.main()
