"""`tools/jobs/jobs.py`: each job's automation runs one Python command on either OS (no pwsh), and `sync` plans the
smallest change: keep a matching job, replace a changed one, delete one the manifest dropped, never touch another's.
`python3 -I -X utf8 -m unittest discover -s tools/jobs/tests`."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import jobs  # noqa: E402

UNFILLED = "{{" + "PROJECT}}:"  # built at run time: deploy.py fills a literal marker in this file too
TEMPLATE = ROOT.name == "always" and (ROOT.parent / "team").is_dir()  # the kit's own copy: jobs.json unfilled
MAN = {**jobs.load(), "prefix": "demo:"}  # the template's prefix (`UNFILLED`), filled as deploy.py fills it
PRE = MAN["prefix"]
TEL = PRE + "watchdog"
HERE_JOBS = [j for j in MAN["jobs"] if (ROOT / j["run"][0]).is_file()]  # watchdog: the team group's
KIT = ROOT / "skills" / "vibecode" / "templates"  # the kit's own tree: every group a deploy copies from


def fake_server(live, refuse=(), after=0):
    """`jobs.api` over a fake server (a patch to start): `live` automations, one jobs session; an op in `refuse`
    raises once it has run `after` times. Returns (the patch, its calls)."""
    calls = []

    def api(*args):
        calls.append(args)
        if args[0] in refuse and sum(c[0] == args[0] for c in calls) > after:
            raise SystemExit(f"jobs: opencode api {args[0]}: refused")
        if args[0] == "session.create":
            return '{"data": {"id": "ses_new"}}'
        return json.dumps({"data": live if args[0] == "experimental.automation.list" else []})

    return mock.patch.object(jobs, "api", api), calls


def quiet(fn, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        return fn(*args, **kw), out.getvalue()


class Jobs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def live(self, session="ses_coordinator", want=None):
        want = want or jobs.desired(MAN, self.tmp)
        return [{"id": f"aut_{i}", "name": b["name"], "status": "active", "sessionID": session, "trigger": b["trigger"],
                 "action": b["action"]} for i, b in enumerate(want.values())]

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

    def test_sync_creates_nothing_live_without_apply_and_runs_each_new_job_once(self):
        """`--apply` runs each job it made with no beat yet once, so none waits a whole interval; one with a beat (a
        replaced job) keeps its schedule; the dry run prints each `first run:` line instead."""
        names = [j["name"] for j in jobs.jobs_here(MAN)]
        for apply in (False, True):
            with self.subTest(apply=apply):
                work = self.tmp / f"w{apply}"
                (work / jobs.BEATS).mkdir(parents=True)
                beaten, new = names[0], names[1:] + ["extra"]
                (work / jobs.BEATS / beaten).write_text("", encoding="utf-8")
                man = {**MAN, "jobs": MAN["jobs"] + [{"name": "extra", "every": "1 hour", "run": MAN["jobs"][0]["run"]}]}
                ran = []
                patch, calls = fake_server([])
                with patch, mock.patch.object(jobs, "run", lambda m, n, r, w: ran.append(n) or (3 if n == new[0] else 0)):
                    rc, out = quiet(jobs.sync, man, apply, self.tmp, work=work)
                self.assertEqual(rc, 3 if apply else 0)  # the first failed run's code
                creates = ["experimental.automation.create"] * len(jobs.jobs_here(man))
                self.assertEqual([c[0] for c in calls], ["experimental.automation.list", "session.list"]
                                 + (["session.create"] + creates if apply else []))
                self.assertNotEqual("dry run" in out, apply)
                self.assertEqual(ran, new if apply else [])
                self.assertEqual([ln.rsplit(" ", 1)[1] for ln in out.splitlines() if ln.startswith("first run: ")], new)

    def test_sync_refuses_the_unfilled_prefix_with_the_fix(self):
        """The template's `UNFILLED` prefix would name every automation `UNFILLED<job>`: sync says what to set."""
        patch, calls = fake_server([])
        with patch, self.assertRaises(SystemExit) as e:
            jobs.sync({**jobs.load(), "prefix": UNFILLED}, False, self.tmp)
        self.assertIn("set it to your project's name", str(e.exception))
        self.assertEqual(calls, [])

    @unittest.skipUnless(TEMPLATE, "a project's jobs.json holds its own prefix, filled or renamed")
    def test_the_template_ships_the_auto_prefix(self):
        """A fixed prefix would be every project's: sync deletes by prefix, so two projects would delete each
        other's jobs; a project's name alone too (the owner's pi try 2026-12-18: `demo:*`, a common name)."""
        self.assertEqual(json.loads(jobs.MANIFEST.read_text(encoding="utf-8"))["prefix"], "auto")
        self.assertEqual(jobs.load()["prefix"], jobs.prefix_of("auto", ROOT))

    def test_the_auto_prefix_is_the_folder_and_its_path_s_hash(self):
        a, b = self.tmp / "x" / "My App", self.tmp / "y" / "My App"
        for d in (a, b):
            d.mkdir(parents=True)
        pa = jobs.prefix_of("auto", a)
        self.assertRegex(pa, r"^my-app-[0-9a-f]{6}:$")
        self.assertNotEqual(pa, jobs.prefix_of("auto", b))  # one name, two folders: two prefixes
        self.assertEqual(pa, jobs.prefix_of("auto", a))
        self.assertEqual(jobs.prefix_of("demo:", a), "demo:")  # a project's own prefix stands

    def test_sync_deletes_a_gone_folder_s_kit_jobs_and_nothing_else(self):
        gone = (self.tmp / "gone").as_posix()
        kit = lambda i, folder, cmd: {"id": i, "name": "other:" + i, "status": "active", "directory": folder,
                                      "trigger": {"type": "every", "every": "1 hour"}, "action": {"type": "shell", "command": cmd}}
        live = [kit("a1", gone, f"py -I -X utf8 {gone}/tools/jobs/jobs.py run watchdog"),
                kit("a2", gone + " x", f'py -I -X utf8 "{gone} x/tools/jobs/jobs.py" run flow-mine'),
                kit("a3", self.tmp.as_posix(), f"py -I -X utf8 {self.tmp.as_posix()}/tools/jobs/jobs.py run watchdog"),
                kit("a4", gone, "py backup.py"),  # another tool's, in a gone folder: never touched
                kit("a5", gone, f"py -I -X utf8 {self.tmp.as_posix()}/tools/jobs/jobs.py run watchdog")]
        self.assertEqual(jobs.stale(live), ["a1", "a2"])
        self.assertEqual(jobs.plan({}, live, PRE), ([], ["a1", "a2"]))

    def test_a_pi_seat_deletes_its_automations_makes_none_and_pushes_into_the_pi_inbox(self):
        """The owner's pi try 2026-12-18: `sync --apply` made 4 machine-wide `demo:*` automations that outlived the
        project; on a pi seat the jobs run in the coordinator's pi chat (.pi/extensions/jobs.ts)."""
        (self.tmp / ".pi/extensions").mkdir(parents=True)
        (self.tmp / ".pi/extensions/jobs.ts").write_text("//\n", encoding="utf-8")
        live = self.live() + [{"id": "aut_x", "name": "other:watchdog", "status": "active"}]
        patch, calls = fake_server(live)
        with patch:
            rc, out = quiet(jobs.sync, MAN, True, self.tmp, work=self.tmp / "w")
        self.assertEqual(rc, 0)
        self.assertIn("a pi seat", out)
        self.assertEqual([c[0] for c in calls if c[0] != "experimental.automation.delete"], ["experimental.automation.list"])
        self.assertEqual(sorted(c[2] for c in calls if c[0] == "experimental.automation.delete"),
                         sorted(f"automationID={a['id']}" for a in live if a["name"].startswith(PRE)))
        with mock.patch.object(jobs, "api", lambda *a: (_ for _ in ()).throw(SystemExit("jobs: no `opencode` on PATH"))):
            rc, out = quiet(jobs.sync, MAN, True, self.tmp, work=self.tmp / "w")
        self.assertEqual(rc, 0, out)  # no OpenCode: nothing of its own to clean
        (self.tmp / "t.py").write_text("print('NEW TRIP: x')\nraise SystemExit(1)\n", encoding="utf-8")
        job = {"name": "t", "every": "1 hour", "alert_exit": [1], "run": ["t.py"]}
        with mock.patch.object(jobs, "alive", None):
            self.assertEqual(quiet(jobs.run, {"prefix": PRE, "jobs": [job]}, "t", self.tmp, work=self.tmp / "w")[0], 0)
        sent = list((self.tmp / "w/pi-inbox").glob("*-t.md"))
        self.assertEqual(len(sent), 1)
        self.assertIn("ALERT t: NEW TRIP: x", sent[0].read_text(encoding="utf-8"))

    def test_a_refused_create_deletes_nothing(self):
        """The old jobs go only after every new one exists, so a refused create (a permission miss) keeps them."""
        patch, calls = fake_server(self.live(), refuse={"experimental.automation.create"})
        with patch, self.assertRaises(SystemExit):
            quiet(jobs.sync, MAN, True, self.tmp, work=self.tmp)
        self.assertFalse([c for c in calls if c[0] == "experimental.automation.delete"])

    def test_a_refused_second_create_retires_only_the_replaced_job(self):
        """The job whose new copy exists loses its old one, so it doesn't run twice; the other keeps its old."""
        man = {**MAN, "jobs": MAN["jobs"] + [{"name": "extra", "every": "1 hour", "run": MAN["jobs"][0]["run"]}]}
        live = self.live(want=jobs.desired(man, self.tmp))
        patch, calls = fake_server(live, refuse={"experimental.automation.create"}, after=1)
        with patch, self.assertRaises(SystemExit):
            quiet(jobs.sync, man, True, self.tmp, work=self.tmp)
        self.assertEqual([c[2] for c in calls if c[0] == "experimental.automation.delete"], ["automationID=aut_0"])

    def test_apply_refuses_when_it_cannot_see_the_live_state(self):
        """A failed list would duplicate every job, or start one more jobs session per apply."""
        for refuse in ("experimental.automation.list", "session.list"):
            with self.subTest(refuse=refuse):
                patch, calls = fake_server([], refuse={refuse})
                with patch:
                    with self.assertRaises(SystemExit):
                        quiet(jobs.sync, MAN, True, self.tmp, work=self.tmp)
                    self.assertFalse([c for c in calls if c[0].endswith(".create")])
                    rc, out = quiet(jobs.sync, MAN, False, self.tmp, work=self.tmp)
                self.assertTrue(rc == 0 and "dry run" in out, out)

    def test_sync_sweeps_fired_alerts_and_duplicates(self):
        """A fired one-shot push is deleted; a job left twice by a half-done apply keeps one copy."""
        want = jobs.desired(MAN, self.tmp, python="py", session="ses_jobs")
        live = self.live("ses_jobs", want)
        twin = {**live[0], "id": "aut_twin"}
        fired = {"id": "aut_fired", "name": jobs.alert_prefix(PRE) + "nightly", "status": "done"}
        pending = {"id": "aut_pending", "name": jobs.alert_prefix(PRE) + "nightly", "status": "active"}
        self.assertFalse(fired["name"].startswith(PRE))
        self.assertEqual(jobs.plan(want, live + [twin, fired, pending], PRE), ([], ["aut_twin", "aut_fired"]))

    def test_jobs_live_in_their_own_session(self):
        """A removed session pauses every job it created, so the jobs belong to a model-free session that may run only
        their commands."""
        want = jobs.desired(MAN, self.tmp, python="py", session="ses_jobs")
        self.assertEqual({b["sessionID"] for b in want.values()}, {"ses_jobs"})
        body = jobs.session_body([b["action"]["command"] for b in want.values()], PRE)
        self.assertEqual(body["title"], "demo:jobs")
        self.assertEqual(body["permissions"][0], {"action": "*", "resource": "*", "effect": "deny"})
        self.assertEqual(sorted(r["resource"] for r in body["permissions"][1:] if r["action"] == "shell" and r["effect"] == "allow"),
                         sorted(b["action"]["command"] for b in want.values()))
        self.assertEqual(len(body["permissions"]), 1 + len(want))
        live = self.live("ses_coordinator", want)
        self.assertEqual(jobs.plan(want, live, PRE), (list(want.values()), [a["id"] for a in live]))
        self.assertEqual(jobs.plan(want, [{**a, "sessionID": "ses_jobs"} for a in live], PRE), ([], []))
        old = {"id": "ses_old", "title": body["title"], "permissions": []}
        good = {"id": "ses_good", "title": body["title"], "permissions": body["permissions"]}
        other = {"id": "ses_x", "title": "other", "permissions": body["permissions"]}
        self.assertEqual(jobs.find_session([old, good, other], body), "ses_good")
        self.assertIsNone(jobs.find_session([old], body))

    def test_alerts_come_from_the_manifest(self):
        """A job's alert exits are its manifest entry's, never a table in jobs.py."""
        self.assertFalse(hasattr(jobs, "ALERT_EXIT"))
        for job in MAN["jobs"]:
            self.assertTrue(all(isinstance(c, int) for c in job.get("alert_exit", [])), job["name"])
        self.assertEqual(jobs.quoted_arg("C:/My Repo/tools/jobs/jobs.py"), '"C:/My Repo/tools/jobs/jobs.py"')

    @unittest.skipUnless(KIT.is_dir(), "the kit's templates: its own tree only")
    def test_each_job_runs_a_script_the_kit_ships(self):
        """A job whose script no group ships is left out of every deploy without a word: each job of the kit's
        manifest runs a script one template group holds."""
        man = json.loads((KIT / "always" / "tools" / "jobs" / "jobs.json").read_text(encoding="utf-8"))
        for job in man["jobs"]:
            with self.subTest(job=job["name"]):
                self.assertTrue(any((g / job["run"][0]).is_file() for g in KIT.iterdir()), job["run"][0])

    def test_a_crashed_job_s_alert_names_its_error(self):
        """A crash also exits 1 (an alert exit): its pin names the exception, and a pin line is never blank. The line goes
        to a model: a secret env value masked, each part capped."""
        for body, want in (("print('# head')\n1 / 0\n", "# head | ZeroDivisionError: division by zero"),
                           ("1 / 0\n", "ZeroDivisionError: division by zero"),
                           ("raise SystemExit(1)\n", "exit 1, no output: see its log"),
                           ("import os\nraise SystemExit(os.environ['T_TOKEN'] + 'x' * 300)\n", "***" + "x" * 194 + "...")):
            with self.subTest(want=want):
                tmp = Path(tempfile.mkdtemp())
                (tmp / "t.py").write_text(body)
                job = {"name": "t", "every": "1 hour", "alert_exit": [1], "run": ["t.py"], "push": False}
                with mock.patch.object(jobs, "alive", None), mock.patch.dict(os.environ, {"T_TOKEN": "s3cret-value"}):
                    rc, _ = quiet(jobs.run, {"prefix": PRE, "jobs": [job]}, "t", tmp, work=tmp / "w")
                self.assertEqual(rc, 0)
                pin = (tmp / "w" / jobs.ALERTS).read_text(encoding="utf-8").rstrip()
                self.assertTrue(pin.endswith(f"ALERT t: {want}"), pin)

    def test_an_alert_is_pinned_and_pushed_a_quiet_run_is_not(self):
        """A NEW flag reaches the coordinator (a one-shot prompt) and a pin file it reads at start; a quiet run sends
        nothing, so it costs no model tokens; a `"push": false` job only pins; a push ends with the pins not marked
        done; every run beats when the team tools' alive.py is there."""
        for code, push, pinned in ((0, True, False), (1, True, True), (1, False, True)):
            with self.subTest(code=code, push=push):
                tmp = Path(tempfile.mkdtemp())
                (tmp / "t.py").write_text(f"print('# head')\nprint('NEW TRIP: lessons-size')\nraise SystemExit({code})\n")
                job = {"name": "t", "every": "1 hour", "alert_exit": [1], "run": ["t.py"], **({} if push else {"push": False})}
                pin = tmp / "w" / jobs.ALERTS
                pin.parent.mkdir(parents=True)
                pin.write_text("done 2026-11-29 06:45 ALERT a: x\n2026-11-30 22:45 ALERT b: y\n", encoding="utf-8")
                sent, beats = [], []
                beat = mock.Mock(beat=lambda work, name: beats.append(name))
                with mock.patch.object(jobs, "alive", beat):
                    rc, out = quiet(jobs.run, {"prefix": PRE, "jobs": [job]}, "t", tmp, work=tmp / "w",
                                    push=lambda name, text: sent.append((name, text)) or "ses_c")
                self.assertEqual(rc, 0)
                self.assertEqual("ALERT t: NEW TRIP: lessons-size" in pin.read_text(encoding="utf-8"), pinned)
                self.assertEqual(len(sent), int(pinned and push))
                self.assertEqual(beats, ["t"])
                if sent:
                    self.assertEqual(sent[0][0], "t")
                    self.assertIn(str(pin).replace("\\", "/"), sent[0][1])
                    self.assertTrue(sent[0][1].endswith("2 pins not marked done."), sent[0][1])
                if pinned and not push:
                    self.assertIn("pinned, not pushed", out)
                with mock.patch.object(jobs, "alive", None):  # a solo deploy: no alive.py, the run still works
                    self.assertEqual(quiet(jobs.run, {"prefix": PRE, "jobs": [job]}, "t", tmp, work=tmp / "w",
                                           push=lambda name, text: None)[0], 0)

    def test_the_push_is_a_one_shot_prompt_to_the_coordinator(self):
        calls = []
        with mock.patch.object(jobs, "api", lambda *a: calls.append(a) or '{"data": {}}'), \
                mock.patch.object(jobs, "coordinator", lambda: "ses_coord"):
            self.assertEqual(jobs.push_prompt("nightly", "ALERT nightly: NEW TRIP: x", PRE), "ses_coord")
        op, flag, body = calls[0]
        body = json.loads(body)
        self.assertEqual((op, flag), ("experimental.automation.create", "-d"))
        self.assertNotIn("sessionID", body)
        self.assertTrue(not body["name"].startswith(PRE) and body["trigger"]["type"] == "at")
        self.assertEqual(body["action"], {"type": "prompt", "prompt": "ALERT nightly: NEW TRIP: x",
                                          "to": {"session": "ses_coord"}})
        with mock.patch.object(jobs, "api", lambda *a: calls.append(a) or '{"data": {}}'), \
                mock.patch.object(jobs, "coordinator", lambda: None):
            self.assertIsNone(jobs.push_prompt("nightly", "x", PRE))
        self.assertEqual(len(calls), 1)

    def test_without_the_team_coord_beat_there_is_no_coordinator_to_push_to(self):
        """A solo deploy has no tools/work/coord-beat.py: an alert pins only, it never raises."""
        with mock.patch.object(jobs, "ROOT", self.tmp):
            self.assertIsNone(jobs.coordinator())

    def test_run_rejects_an_unknown_job(self):
        with self.assertRaises(SystemExit):
            jobs.run(MAN, "nope")


if __name__ == "__main__":
    unittest.main()
