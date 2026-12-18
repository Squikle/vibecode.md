"""alive.py: the beat, the ALERT lines for a stale or missing beat, no registry no lines, and the same lines as its
plugin twin `alive.mjs`. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import kit_tree

WORK = kit_tree.WORK
spec = importlib.util.spec_from_file_location("alive", WORK / "alive.py")
alive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(alive)

NOW = time.mktime((2026, 1, 2, 12, 0, 0, 0, 0, -1))
SYSTEMS = [{"name": "backup", "max_min": 10, "restart": "jobs.py run backup"},
           {"name": "mirror", "max_min": 60, "restart": "x", "os": ["nope"]},  # another platform's
           {"name": "sync", "max_min": 5, "restart": "jobs.py run sync"},
           {"name": "fresh", "max_min": 300, "restart": "y"}]
NODE = """import { pathToFileURL } from "node:url"
const [mod, work, now, root] = process.argv.slice(1)
const { alerts } = await import(pathToFileURL(mod).href)
console.log(JSON.stringify(alerts(work, Number(now), root, "linux")))"""
JOBS = {"prefix": "demo:", "jobs": [{"name": "audit", "every": "4 hours", "run": ["tools/work/audit.py"]},  # 4 h + 60 min
                                    {"name": "watch", "every": "5 minutes", "run": ["tools/work/watch.py"]},  # 5 + 60 min
                                    {"name": "tick", "every": "5 minutes", "run": ["tools/work/watch.py"]},  # the floor
                                    {"name": "elsewhere", "every": "5 minutes", "os": ["nope"],
                                     "run": ["tools/work/audit.py"]},
                                    {"name": "unshipped", "every": "5 minutes", "run": ["tools/work/none.py"]}]}
RESTART = "python3 -I -X utf8 tools/jobs/jobs.py sync --apply"


class Alive(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.work = self.root / ".work"
        (self.root / "tools" / "work").mkdir(parents=True)
        (self.root / "tools" / "work" / "critical.json").write_text(json.dumps({"systems": SYSTEMS}), encoding="utf-8")
        for name, minutes in (("backup", 150), ("fresh", 20)):
            alive.beat(self.work, name)
            os.utime(self.work / alive.ALIVE / name, (NOW - minutes * 60,) * 2)
        (self.work / "watch/alive-since").write_text("1\n", encoding="utf-8")  # looked long ago: no first grace (N8)

    def test_a_stale_or_missing_beat_is_an_alert(self):
        got = alive.alerts(self.work, NOW, self.root, "linux")
        self.assertEqual(got, ["ALERT critical off: backup, last beat 2 h 30 min ago; restart: jobs.py run backup",
                               "ALERT critical off: sync, no beat yet; restart: jobs.py run sync"])
        self.assertEqual(alive.alerts(self.work, NOW, self.root, "linux", skip=("sync",)), got[:1])

    def test_a_stale_job_beat_is_an_alert(self):
        """`jobs.py run` beats every job of `tools/jobs/jobs.json`: one older than every + max(60 min, every / 4) is
        the job off; a job of another platform or whose script this checkout lacks is not watched. `tick`, 30 min old
        on a 5-min interval, is inside the 60-min floor (every / 4 alone would give it 1 min)."""
        (self.root / "tools" / "jobs").mkdir(parents=True)
        (self.root / "tools" / "jobs" / "jobs.json").write_text(json.dumps(JOBS), encoding="utf-8")
        for script in ("audit.py", "watch.py"):
            (self.root / "tools" / "work" / script).write_text("", encoding="utf-8")
        for name, minutes in (("audit", 299), ("watch", 66), ("tick", 30)):
            alive.beat(self.work, name)
            os.utime(self.work / alive.ALIVE / name, (NOW - minutes * 60,) * 2)
        (self.work / "watch/alive-since").write_text("1\n", encoding="utf-8")  # looked long ago: no first grace (N8)
        got = alive.alerts(self.work, NOW, self.root, "linux", skip=("sync",))
        self.assertEqual(got, ["ALERT critical off: backup, last beat 2 h 30 min ago; restart: jobs.py run backup",
                               f"ALERT critical off: watch, last beat 66 min ago; restart: {RESTART}"])
        (self.root / "tools" / "work" / "critical.json").unlink()  # the jobs need no registry
        self.assertEqual(alive.alerts(self.work, NOW, self.root, "linux"), got[1:])
        self.twin()
        (self.root / ".pi" / "extensions").mkdir(parents=True)
        (self.root / ".pi" / "extensions" / "jobs.ts").write_text("", encoding="utf-8")  # a pi seat: no automation
        self.assertEqual(alive.alerts(self.work, NOW, self.root, "linux"), [got[1].replace(RESTART, alive.PI_RESTART)])
        self.twin()

    def test_no_registry_is_no_line_and_a_torn_one_says_so(self):
        reg = self.root / "tools" / "work" / "critical.json"
        reg.unlink()
        self.assertEqual(alive.alerts(self.work, NOW, self.root, "linux"), [])
        reg.write_text("{", encoding="utf-8")
        got = alive.alerts(self.work, NOW, self.root, "linux")
        self.assertEqual(len(got), 1)
        self.assertIn("critical.json can't be read", got[0])

    def test_the_command_prints_ok_or_the_lines(self):
        out = io.StringIO()
        for s in alive.systems():  # the deployed tree's jobs, each beat now
            alive.beat(self.work, s["name"])
        with contextlib.redirect_stdout(out):
            self.assertEqual(alive.main(["--work", str(self.work)]), 0)
        self.assertRegex(out.getvalue(), r"^OK \d\d:\d\d\n$")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(alive.main(["--days"]), 2)

    @unittest.skipIf(shutil.which("node") is None, "node is not installed")
    def test_the_plugin_twin_says_the_same_lines(self):
        self.twin()

    def twin(self):
        """The same lines from `alive.mjs`; with no node the test says it skipped this half (its Python asserts ran)."""
        if shutil.which("node") is None:
            self.skipTest("node is not installed: the alive.mjs twin check did not run")
        got = subprocess.run(["node", "--input-type=module", "-e", NODE, str(WORK / "alive.mjs"), str(self.work),
                              str(NOW * 1000), str(self.root)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(json.loads(got.stdout), alive.alerts(self.work, NOW, self.root, "linux"))


if __name__ == "__main__":
    unittest.main()
