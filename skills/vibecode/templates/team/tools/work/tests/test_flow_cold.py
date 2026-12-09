"""`cold.py`: `flow.py prompt <ses_id>` refuses a session idle over an hour and prints the fresh prompt instead.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_flow  # noqa: E402  (its setUp: a main tree, the lane `ui-fix` in a worktree, `.work`)

sys.path.insert(0, str(test_flow.WORK))
import cold  # noqa: E402

NOW = float(int(time.time()))


class Verdict(unittest.TestCase):
    def test_a_session_idle_over_an_hour_is_cold(self):
        """A follow-up to a session idle 60+ min re-reads its whole context."""
        for busy, idle, want in ((-95, -30, ("WARM", 30)),     # `time.busy` before `time.idle`, idle 30 min
                                 (-95, -90, ("COLD", 90)),     # idle over COLD_MIN: the prompt cache is gone
                                 (-5, -90, ("RUNNING", 0)),    # busy after its last idle: never cold
                                 (-5, None, ("RUNNING", 0))):  # no `time.idle`: running
            with self.subTest(busy=busy, idle=idle):
                t = {"updated": (NOW - 60) * 1000, "busy": (NOW + busy * 60) * 1000}
                if idle is not None:
                    t["idle"] = (NOW + idle * 60) * 1000
                self.assertEqual(cold.verdict({"id": "ses_x", "title": "build ui-fix", "time": t}, NOW), want)


class Check(test_flow.Repo):
    def db(self, title, idle):
        db = self.tmp / "opencode.db"
        con = sqlite3.connect(db)
        con.execute("create table if not exists session_v2 (id, title, directory, parent_id, time_updated, time_busy, "
                    "time_idle, idle_outcome)")
        con.execute("delete from session_v2")
        con.execute("insert into session_v2 values ('ses_cold0000001', ?, '/x', 'ses_coord000001', ?, ?, ?, "
                    "'succeeded')", (title, (NOW - idle * 60) * 1000, (NOW - 100 * 60) * 1000,
                                     (NOW - idle * 60) * 1000))
        con.commit()
        con.close()
        return db

    def test_prompt_on_a_cold_session_prints_the_fresh_one(self):
        """COLD and the fresh prompt, its first read `progress.md` (else the newest report); `--warm` passes and its
        reason is logged in `<work>/flow/warm.log`."""
        (self.work / "ui-fix" / "progress.md").write_text("p\n", encoding="utf-8")
        log = self.work / "flow" / "warm.log"
        for title, idle, warm, code, first in (
                ("build ui-fix", 90, "", 1, "COLD 90 min"),
                ("build ui-fix", 30, "", 0, "WARM 30 min"),
                ("build ui-fix", 90, "it holds the half-built migration", 0, "WARM 90 min (--warm"),
                ("Review ui-fix", 90, "", 1, "COLD 90 min"),
                ("Re-review ui-fix", 90, "", 1, "COLD 90 min")):  # the coordinator's other reviewer title
            with self.subTest(title=title, idle=idle, warm=warm):
                db = self.db(title, idle)
                log.unlink(missing_ok=True)
                got, text = cold.check(self.tree, self.work, "ses_cold0000001", warm, db=db, now=NOW)
                self.assertEqual((got, text.splitlines()[0][:len(first)]), (code, first), text)
                if code:
                    resume = title.startswith("build")
                    self.assertEqual("FRESH executor" in text, resume)
                    self.assertTrue("`ui-fix`" in text and "<fill:" not in text, text)
                    if resume:
                        self.assertIn(f"First read `{self.work / 'ui-fix' / 'progress.md'}`", text)
                self.assertEqual(warm in log.read_text(encoding="utf-8") if warm else log.exists(), bool(warm))
                self.assertEqual(cold.check(self.tree, self.work, "ses_nosuch00001", "", db=db, now=NOW)[0], 1)

    def test_no_database_refuses_with_the_fix(self):
        got, text = cold.check(self.tree, self.work, "ses_cold0000001", "", db=self.work / "none.db", now=NOW)
        self.assertEqual(got, 1)
        self.assertIn("no opencode database at ", text)
        self.assertIn("set XDG_DATA_HOME to the folder that holds opencode/opencode.db", text)

    def test_usage_needs_one_session_id(self):
        for argv in ([], ["ui-fix"], ["ses_a", "ses_b"], ["ses_a", "--warm"], ["ses_a", "--warm", " "]):
            with self.subTest(argv=argv):
                self.assertEqual(cold.main(argv, self.tree), 2)


if __name__ == "__main__":
    unittest.main()
