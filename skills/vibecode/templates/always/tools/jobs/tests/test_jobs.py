"""`tools/jobs/jobs.py`: each job's automation runs one Python command on either OS (no pwsh), and `sync` plans the
smallest change: keep a matching job, replace a changed one, delete one the manifest dropped, never touch another's.
`python3 -I -X utf8 -m unittest discover -s tools/jobs/tests`."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import jobs  # noqa: E402

MAN = jobs.load()
PRE = MAN["prefix"]
TEL = PRE + "role-telemetry"
HERE_JOBS = [j for j in MAN["jobs"] if (ROOT / j["run"][0]).is_file()]  # coord-audit is the team group's


class Jobs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_commands_are_python_on_both_systems(self):
        for platform in ("win32", "darwin"):
            with self.subTest(platform=platform):
                want = jobs.desired(MAN, self.tmp, python="/usr/bin/python3", platform=platform)
                self.assertEqual(set(want), {PRE + j["name"] for j in HERE_JOBS})
                self.assertIn(TEL, want)
                for name, body in want.items():
                    cmd = body["action"]["command"]
                    self.assertTrue(cmd.startswith("/usr/bin/python3 -I -X utf8 "), cmd)
                    self.assertTrue(cmd.endswith("tools/jobs/jobs.py run " + name[len(PRE):]), cmd)
                    self.assertTrue("pwsh" not in cmd and "\\" not in cmd, cmd)
        for j in MAN["jobs"]:
            self.assertTrue(j["run"][0].startswith("tools/") and j["run"][0].endswith(".py"), j["run"][0])

    def test_a_path_with_a_space_is_quoted_per_system(self):
        self.assertEqual(jobs.quoted("C:/Program Files/py.exe", "win32"), '& "C:/Program Files/py.exe"')
        self.assertEqual(jobs.quoted("/opt/my py/python3", "darwin"), '"/opt/my py/python3"')

    def test_sync_plans_the_smallest_change(self):
        want = jobs.desired(MAN, self.tmp, python="py")
        body = want[TEL]
        live = [{"id": f"aut_1{i}", "name": b["name"], "status": "active", "trigger": b["trigger"],
                 "action": b["action"]} for i, b in enumerate(want.values())]
        same = next(a for a in live if a["name"] == TEL)
        rest = [a for a in live if a is not same]
        self.assertEqual(jobs.plan(want, live, PRE), ([], []))
        changed = {**same, "trigger": {"type": "every", "every": "1 hour"}}
        self.assertEqual(jobs.plan(want, [changed] + rest, PRE), ([body], [same["id"]]))
        gone = {"id": "aut_2", "name": PRE + "old", "status": "active", "trigger": {}, "action": {}}
        other = {"id": "aut_3", "name": "stale-check", "status": "active", "trigger": {}, "action": {}}
        self.assertEqual(jobs.plan(want, live + [gone, other], PRE), ([], ["aut_2"]))

    def test_sync_creates_nothing_live_without_apply(self):
        real = jobs.api
        try:
            for apply in (False, True):
                calls = []
                jobs.api = lambda *args: calls.append(args[0]) or '{"data": []}'
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    jobs.sync(MAN, apply, self.tmp)
                self.assertEqual(calls, ["experimental.automation.list"]
                                 + (["experimental.automation.create"] * len(HERE_JOBS) if apply else []))
                self.assertNotEqual("dry run" in out.getvalue(), apply)
        finally:
            jobs.api = real

    def test_alerts_come_from_the_manifest(self):
        for name, flag in (("role-telemetry", "--value"), ("coord-audit", "--alert")):
            job = next(j for j in MAN["jobs"] if j["name"] == name)  # the digest runs daily, not when remembered
            self.assertTrue(job["alert_exit"] == [1] and flag in job["run"] and not hasattr(jobs, "ALERT_EXIT"), name)
        self.assertEqual(jobs.quoted_arg("C:/My Repo/tools/jobs/jobs.py"), '"C:/My Repo/tools/jobs/jobs.py"')

    def test_run_rejects_an_unknown_job(self):
        with self.assertRaises(SystemExit):
            jobs.run(MAN, "nope")


if __name__ == "__main__":
    unittest.main()
