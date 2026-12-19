"""`sessions.py`: `flow.py sessions` sorts the coordinator's children RUNNING / WAITING / KEEP / WARM / DONE;
`--clean` archives the DONE only. OpenCode's side is `Server`: `sessions.Real` with only its `opencode api` call
played from the replies below (the shape `session.get` gives on OpenCode 2.4), so the real parsing runs. No test
lists, archives or restores a real session. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kit_tree

sys.path.insert(0, str(kit_tree.WORK))
import sessions  # noqa: E402

NOW = 1_796_682_000_000          # ms, as `time.*` in OpenCode's replies
MIN = 60_000
MERGED, GATES = {"tour-jitter", "hop11-fix", "zoe"}, {"ses_zoc"}   # GATES: sessions of a live `gate.pid`

# `opencode api session.get --param sessionID=<id>`: an archived integrator (archiving set `time.updated` to
# `time.archived`).
GOT_ARCHIVED = ('{"data":{"id":"ses_dcb317429ffe59TaKAsfgoudxJ","parentID":"ses_dcc677014ffeNmIU6XCM1Ixy2K",'
                '"projectID":"p1","agent":"integrator","model":{"id":"lane","providerID":"p","variant":"high"},'
                '"cost":0,"tokens":{"input":1338,"output":234787,"reasoning":50238,"cache":{"read":42023261,'
                '"write":1793898}},"outcome":"succeeded","time":{"created":1796182281176,"updated":1796681954260,'
                '"busy":1796396903325,"idle":1796397458166,"archived":1796681954260},'
                '"title":"integrate reviewer-brief-2","location":{"directory":"/home/u/proj"}}}')


def session(sid, title, quiet_min, busy=False, archived=False, born_min=900, touched_min=None):
    """A session with only its id, title and times set for the case; `touched_min`: `updated` set apart from its
    last turn, as a restore does."""
    t = {"created": NOW - born_min * MIN, "updated": NOW - (quiet_min if touched_min is None else touched_min) * MIN,
         "idle": NOW - quiet_min * MIN,
         "busy": NOW - (quiet_min - 1 if busy else quiet_min + 5) * MIN}
    if archived:
        t["archived"] = NOW - MIN
    return {**json.loads(GOT_ARCHIVED)["data"], "id": sid, "parentID": "ses_coord", "time": t, "title": title}


def listed():
    return [
        session("ses_run", "Lane: session-clean", 0, busy=True),
        session("ses_kept", "Lane: tour-jitter", 600),                  # merged, quiet 10 h, but in keep.json
        session("ses_odd", "Fix: explorer ignores text files", 2000),   # no batch in the title, quiet 33 h
        session("ses_free", "Gate simplification plan", 180),           # no batch in the title, quiet 3 h
        session("ses_warm", "Gate plan, part 2", 20),                   # no batch in the title, quiet 20 min
        session("ses_int", "integrate reviewer-brief-2", 3000, touched_min=1),  # quiet 50 h, restored 1 min ago
        session("ses_shell", "Review tour-jitter", 45),                 # merged, quiet 45 min, but its shell runs
        session("ses_kid", "Lane: pill glide sync", 14 * 60, born_min=800),  # quiet 14 h, but its child runs
        session("ses_new", "Review zoe", 10),                           # merged, quiet only 10 min
        session("ses_ready", "Lane: workbench-4c", 200),                # not merged, quiet 3 h 20
        session("ses_zoc", "Resume zoc", 1200),                         # its own gate runs, quiet 20 h
        session("ses_hop", "Delta review hop11-fix", 40),               # merged; a gate of the branch, not its own
        session("ses_done", "review tour-jitter", 40, born_min=50),     # merged, quiet 40 min, its newest
        session("ses_twin", "Lane: twin", 300), session("ses_twin2", "Review twin", 50),  # born alike: neither
        # superseded; quiet over 60 min or not
        session("ses_old", "Lane: pill glide sync", 13 * 60),           # ses_kid is newer, of the same batch
        session("ses_lane", "Lane: forge-walk", 35),                    # not merged, quiet 35 min, reviewed since
        session("ses_rev", "Review 2 forge-walk", 5, born_min=100),     # the newer session of forge-walk
        session("ses_arch", "Lane: tour-jitter", 900, archived=True),   # archived already: left out
    ]


JOBS = {"ses_shell": "a background shell runs: gate.py wait 27a4e693", "ses_kid": "a child runs: Review pill",
        "ses_coord": "a child runs: Review session-clean"}
WANT = {"ses_run": ("RUNNING", "busy"), "ses_kept": ("KEEP", "keep.json: coordinator, the run's integrator"),
        "ses_odd": ("DONE", "quiet 33h20, over 60 min"), "ses_free": ("DONE", "quiet 3h00, over 60 min"),
        "ses_warm": ("WARM", "quiet 20m"), "ses_int": ("DONE", "quiet 50h00, over 60 min"),
        "ses_shell": ("WAITING", JOBS["ses_shell"]), "ses_kid": ("WAITING", JOBS["ses_kid"]),
        "ses_new": ("WARM", "quiet 10m"), "ses_ready": ("DONE", "quiet 3h20, over 60 min"),
        "ses_zoc": ("WAITING", "its own gate runs"), "ses_hop": ("DONE", "merged, quiet 40m"),
        "ses_done": ("DONE", "merged, quiet 40m"),
        "ses_old": ("DONE", "superseded by ses_kid Lane: pill glide sync, quiet 13h00"),
        "ses_lane": ("DONE", "superseded by ses_rev Review 2 forge-walk, quiet 35m"),
        "ses_rev": ("WARM", "quiet 5m"), "ses_twin": ("DONE", "quiet 5h00, over 60 min"),
        "ses_twin2": ("WARM", "quiet 50m")}
KEEP = {"ses_kept": "coordinator, the run's integrator"}
DONE = ("ses_lane", "ses_hop", "ses_done", "ses_free", "ses_ready", "ses_twin", "ses_old", "ses_odd", "ses_int")
BUT_OLD = tuple(s for s in DONE if s != "ses_old")  # newest first


class Server(sessions.Real):
    """`sessions.Real` with OpenCode played: `session.list` (archived left out, as `archived=false` asks),
    `session.get` (wrapped in `data`, or bare as an older server: `bare`), `PATCH` (archiving bumps `updated`).
    `meanwhile`: {id: "busy" | "archived"}, what befalls a session between the list and its re-read; `fail`: PATCH
    refused; `garbled`: its `session.get` after a PATCH answers no JSON."""

    def __init__(self, fail=(), listed_ok=True, jobs=JOBS, meanwhile=None, garbled=(), bare=False, coord="ses_coord"):
        super().__init__(Path("."))
        self.by_id = {s["id"]: s for s in listed()}
        self.calls, self.fail, self.listed_ok, self._jobs = [], set(fail), listed_ok, jobs
        self.meanwhile, self.garbled, self.bare, self.coord = dict(meanwhile or {}), set(garbled), bare, coord

    def coordinator(self):
        return self.coord

    def jobs(self):
        return self._jobs

    def merged(self, batch):
        return batch in MERGED

    def gates(self):
        return GATES

    def _api(self, *args, timeout):
        param = dict(a.split("=", 1) for a in args[1:] if "=" in a)
        if args[0] == "session.list":
            self.calls.append(("list", param["parentID"]))
            live = [s for s in self.by_id.values() if not s["time"].get("archived")]
            return (0, json.dumps({"cursor": None, "data": live})) if self.listed_ok else (1, "Error: no server")
        if args[0] == "PATCH":
            sid, on = args[1].rsplit("/", 1)[1], json.loads(args[3])["archived"]
            self.calls.append(("archive", sid, on))
            if sid in self.fail:
                return 1, "HTTP 404"
            self.set(sid, "archived" if on else "restored")
            return 0, ""
        sid = param["sessionID"]
        self.calls.append(("get", sid))
        if sid in self.meanwhile:
            self.set(sid, self.meanwhile.pop(sid))
        if sid in self.garbled and self.by_id[sid]["time"].get("archived"):
            return 0, "Error: timed out"
        s = self.by_id[sid]
        return 0, json.dumps(s if self.bare else {"data": s})

    def set(self, sid, what):
        t = self.by_id[sid]["time"]
        if what == "busy":
            t["busy"] = NOW
        elif what == "archived":
            t["archived"] = t["updated"] = NOW
        else:
            t.pop("archived", None)


def archives(server):
    return [c for c in server.calls if c[0] == "archive"]


class Sessions(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)

    def run_main(self, argv, server, keep=True):
        """(exit code, stdout, stderr) of `sessions.main` on a fresh `.work`, with `KEEP` in its keep.json."""
        work = Path(tempfile.mkdtemp(dir=self.work))
        if keep:
            (work / "watch").mkdir()
            (work / "watch" / "keep.json").write_text(json.dumps(KEEP), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sessions.main(argv, server, work, NOW)
        self.log = work / "flow" / "sessions-archived.log"
        return code, out.getvalue(), err.getvalue()

    def test_a_title_names_its_batch_or_none(self):
        for title, batch in (
                ("Lane: workbench-4c", "workbench-4c"), ("lane 278", "278"), ("Review esc-editor", "esc-editor"),
                ("review coord-audit-2", "coord-audit-2"), ("Delta review solo-gate", "solo-gate"),
                ("Resume hop11-fix", "hop11-fix"), ("Merge gate-policy", "gate-policy"),
                ("Lane: hz-120 probe", "hz-120"), ("Resume: forge-delete", "forge-delete"),
                ("Review 2 forge-again-msg", "forge-again-msg"), ("lane 278 (x)", "278"),
                ("integrate reviewer-brief-2", None), ("Row 53 overlay-fixes", None),
                ("Fix: explorer ignores text files", None), ("Gate simplification plan", None), ("", None), (None, None)):
            with self.subTest(title=title):
                self.assertEqual(sessions.batch_of(title), batch)

    def test_each_child_gets_its_state_and_why_from_a_recorded_list(self):
        rows = sessions.table(listed(), NOW, KEEP, Server().merged, GATES, JOBS)
        self.assertEqual({s["id"]: (state, why) for state, why, s in rows}, WANT)
        self.assertEqual([st for st, _, _ in rows], sorted((s for s, _ in WANT.values()), key=sessions.STATES.index))

    def test_keep_json_is_a_map_or_a_list_and_a_broken_one_keeps_nothing(self):
        for text, want in (('{"ses_a": "the integrator"}', {"ses_a": "the integrator"}), ('["ses_a"]', {"ses_a": ""}),
                           ("not json", {}), (None, {})):
            with self.subTest(text=text):
                work = Path(tempfile.mkdtemp(dir=self.work))
                if text is not None:
                    (work / "watch").mkdir()
                    (work / "watch" / "keep.json").write_text(text, encoding="utf-8")
                self.assertEqual(sessions.keep_ids(work), want)

    def test_the_dry_run_lists_every_state_and_archives_nothing(self):
        server = Server()
        code, out, _ = self.run_main([], server)
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[0].startswith("sessions of ses_coord: RUNNING 1, WAITING 3, KEEP 1, WARM 4, "
                                                       "DONE 9"), out)
        self.assertTrue("dry run" in out and "ses_done" in out and "ses_arch" not in out)
        self.assertIn("KEEP    ses_kept Lane: tour-jitter (keep.json: coordinator, the run's integrator)", out)
        self.assertEqual(archives(server), [])

    def test_unreadable_jobs_warn_the_dry_run_and_refuse_the_clean(self):
        for argv, want in (([], 0), (["--clean"], 1)):
            with self.subTest(argv=argv):
                server = Server(jobs=None)
                code, out, _ = self.run_main(argv, server, keep=False)
                self.assertEqual((code, "--clean refuses" in out, archives(server)), (want, True, []))

    def test_clean_rereads_patches_logs_then_checks_each_done(self):
        for case, server, done, said, want in (
                # the reply wraps the session in `data`; an older server's bare one is read at the top
                ("wrapped", Server(), DONE, [], 0),
                ("bare", Server(bare=True), DONE, [], 0),
                ("refused", Server(fail=("ses_old",)), BUT_OLD, ["FAILED ses_old: HTTP 404"], 1),
                # a check that misreads still logs the archive it did
                ("garbled", Server(garbled=("ses_old",)), DONE,
                 ["FAILED ses_old: archived and logged, not checked: Error: timed out"], 1),
                # re-read right before the PATCH: one prompted since the list is skipped; one a second clean
                # archived meanwhile is a no-op
                ("busy", Server(meanwhile={"ses_old": "busy"}), BUT_OLD, ["SKIPPED busy ses_old"], 0),
                ("raced", Server(meanwhile={"ses_old": "archived"}), BUT_OLD, ["SKIPPED archived ses_old"], 0)):
            with self.subTest(case=case):
                code, out, _ = self.run_main(["--clean"], server)
                self.assertEqual(code, want)
                patched = [sid for sid in DONE if case not in ("busy", "raced") or sid != "ses_old"]
                self.assertEqual(archives(server), [("archive", sid, True) for sid in patched])
                log = self.log.read_text(encoding="utf-8")
                self.assertEqual([line.split()[2] for line in log.splitlines()], list(done))
                out = out.splitlines()
                self.assertEqual([x for x in out if x.startswith(("FAILED", "SKIPPED"))], said)
                self.assertEqual([x.split()[1] for x in out if x.startswith("archived ")],
                                 [s for s in done if s != "ses_old" or case != "garbled"])
                self.assertIn(f"archived {len(done) - (case == 'garbled')} of {len(DONE)}", "\n".join(out))

    def test_a_live_gate_names_its_session_a_dead_one_none(self):
        """`Real.gates` on `<work>/ci/<run>/gate.pid` (`pid N`, `session S`): this test's own process is live; a
        process that ended is `coord-beat.gone`."""
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
        for run, pid, sid in (("live", os.getpid(), "ses_live"), ("dead", int(dead.stdout), "ses_dead")):
            (self.work / ".work" / "ci" / run).mkdir(parents=True)
            (self.work / ".work" / "ci" / run / "gate.pid").write_text(f"pid {pid}\nsession {sid}\n", encoding="utf-8")
        self.assertEqual(sessions.Real(self.work).gates(), {"ses_live"})

    def test_restore_parent_usage_and_no_list(self):
        for argv, server, want, calls, said in (
                (["--restore", "ses_arch"], Server(), 0, [("archive", "ses_arch", False), ("get", "ses_arch")], ""),
                (["--parent", "ses_other"], Server(), 0, [("list", "ses_other")], ""),
                (["--restore"], Server(), 2, [], ""), (["--bogus"], Server(), 2, [], ""),
                (["--clean", "--restore", "ses_a"], Server(), 2, [], ""),
                ([], Server(listed_ok=False), 1, [("list", "ses_coord")],
                 "`opencode api session.list` gave no list for parent ses_coord"),
                ([], Server(coord=None), 1, [], "no coordinator id")):  # no guess at the parent
            with self.subTest(argv=argv, said=said):
                code, _, err = self.run_main(argv, server)
                self.assertEqual((code, server.calls), (want, calls))
                self.assertIn(said, err)

    def test_pi_seat_lists_pi_children_and_marks_archive_not_tracked(self):
        work = Path(tempfile.mkdtemp(dir=self.work))
        (work / "pi-inbox").mkdir()
        (work / "pi-inbox" / ".seat").write_text("pi_coord", encoding="utf-8")
        kids = work / "pi-children"
        kids.mkdir()
        (kids / "pi_run.json").write_text(json.dumps({
            "id": "pi_run", "parent": "pi_coord", "role": "builder", "title": "Lane: feat-a",
            "started": NOW - 10 * MIN, "updated": NOW - MIN, "busy": True, "outcome": None}), encoding="utf-8")
        (kids / "pi_done.json").write_text(json.dumps({
            "id": "pi_done", "parent": "pi_coord", "role": "reviewer", "title": "Review feat-b",
            "started": NOW - 150 * MIN, "updated": NOW - 120 * MIN, "busy": False, "outcome": "succeeded"}), encoding="utf-8")
        real = sessions.Real(work.parent)
        real.merged = lambda b: False
        real.gates = lambda: set()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sessions.main([], real, work, NOW)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("sessions of pi_coord: RUNNING 1, WAITING 0, KEEP 0, WARM 0, DONE 1", out.getvalue())
        self.assertIn("pi_run", out.getvalue())
        self.assertIn("pi_done", out.getvalue())
        self.assertIn("pi: not tracked", out.getvalue())
        for argv in (["--clean"], ["--restore", "pi_done"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = sessions.main(argv, real, work, NOW)
            self.assertEqual(code, 1, argv)
            self.assertIn("pi: not tracked", err.getvalue() + out.getvalue())


if __name__ == "__main__":
    unittest.main()
