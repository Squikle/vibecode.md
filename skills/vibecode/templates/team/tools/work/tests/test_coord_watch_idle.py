"""`idle_watch.py` through `coord-watch.py`: empty capacity while work waits (`idle-builder`, `idle-integrator-<batch>`;
in the source project, 2026-12-10: a builder sat idle 77 min with work in the inbox and no alarm), on a scratch
`.work`, a fake opencode db and a fake coordinator core. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

WORK = kit_tree.WORK
spec = importlib.util.spec_from_file_location("coord_watch", WORK / "coord-watch.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)
idle_watch = watch.tool("idle_watch")

NOW = time.mktime((2026, 1, 2, 12, 0, 0, 0, 0, -1))
CORE = "- **At most 4 executors at once;** reviewers and the integrator come on top.\n"
BUSY = ("builder", 60, 60, None)       # spawned 60 min ago, busy since
DONE = ("builder", 60, 60, 10)         # its turn ended 10 min ago
OLD_DONE = ("builder", 90, 90, 40)     # its turn ended 40 min ago
SHELL = OLD_DONE + (60,)               # ... idle on its own background shell, started 60 min ago: busy
LOST = OLD_DONE + (300,)               # ... a `running` job row 300 min old, over ready.JOB_MIN: a lost one
INTEGRATOR = ("integrator", 60, 60, 30)  # its turn ended 30 min ago
READY = "# Review feat-a\n\nCHANGES NEEDED feat-a\n\n## Round 2\n\nREADY TO MERGE feat-a head=abc1234\n"


def ms(minutes, now=NOW):
    return (now - minutes * 60) * 1000


def at(hm):
    """2026-12-10 `hm`, local, in seconds: the incident's day."""
    return time.mktime(time.strptime(f"2026-12-10 {hm}", "%Y-%m-%d %H:%M"))


def row(minutes, job="next-job", now=NOW):
    """An inbox row as the coordinator writes it, stamped `minutes` ago."""
    return f"- {time.strftime('%Y-%m-%d %H:%M', time.localtime(now - minutes * 60))} (coordinator) {job}: do it\n"


def write(path: Path, text: str, minutes: float = 0, now=NOW):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    os.utime(path, (now - minutes * 60, now - minutes * 60))


def keys(lines):
    return [p[6:p.index("]")] for p in lines]


def team(db: Path, kids, boss_min=120, now=NOW, old=(), adopted=(), parts=()):
    """A fake `session_v2`: the coordinator `ses_boss`, `boss_min` old, and its children `(agent, created, busy, idle
    [, shell start[, title]])` in minutes ago (`idle` None: never idle; shell None: none), plus a builder of another
    parent, busy, never counted. `old`: the kids' indexes whose parent is `ses_old` (a handover); `adopted`: the ones
    `ses_boss` sent a `subagent` call by id; `parts`: [(kid index, a tool call's input)]."""
    m = lambda minutes: ms(minutes, now)  # noqa: E731
    db.unlink(missing_ok=True)  # a test asks twice
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute("create table session_v2 (id, parent_id, agent, title, time_created, time_updated, time_busy, "
                "time_idle, idle_outcome, time_archived)")
    rows = [("ses_boss", None, "coordinator", "Coordinator", m(boss_min), m(0), m(0), None, None, None),
            ("ses_other", "ses_else", "builder", "other lane", m(5), m(0), m(5), None, None, None)]
    rows += [(f"ses_kid{n}", "ses_old" if n in old else "ses_boss", agent, (more[1:] or [f"lane {n}"])[0], m(c),
              m(0), m(b), None if i is None else m(i), None, None)
             for n, (agent, c, b, i, *more) in enumerate(kids)]
    con.executemany("insert into session_v2 values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.execute("create table session_part (id, session_id, type, data)")
    tool = lambda sid, name, said: (sid, "tool", json.dumps({"name": name, "state": {"input": said}}))  # noqa: E731
    con.executemany("insert into session_part values (null, ?, ?, ?)",
                    [tool("ses_boss", "subagent", {"sessionID": f"ses_kid{n}", "prompt": "Report to me"})
                     for n in adopted] + [tool(f"ses_kid{n}", "read", {"filePath": said}) for n, said in parts])
    con.execute("create table job (id text, session_id text, kind text, status text, time_created integer)")
    con.executemany("insert into job values (?, ?, 'shell', 'running', ?)",  # a 5th field: its shell's start
                    [(f"sh_{n}", f"ses_kid{n}", m(k[4])) for n, k in enumerate(kids) if len(k) > 4 and k[4] is not None])
    con.commit()
    con.close()
    return db


TODAY = "".join(f"- 2026-12-10 {s} (coordinator) {i}: {said}\n" for s, i, said in [  # the source project's inbox at 13:49, cut
    ("06:27", "kit-port-audit-3", "r3 review's 3 minor (/p/.work/kit-port-audit/review.md ## Round 3). After v3."),
    ("06:37", "kit-deploy-split", "deploy.py at 400 lines; cut the lite part. After v3."),
    ("06:52", "wt-remove-deny", "deny raw `git worktree remove` on worktree paths."),
    ("07:20", "split-paths-tests", "ship-split-paths review minors: 8 of 12 -z sites lack a spaced-path test."),
    ("07:46", "watch-ready-changes", "coord-watch still fires ready-<id> 'no review since'."),
    ("12:31", "kit-gate-2-minor", "R2-1 from /p/.work/kit-port-gate-2/review.md: no test. Next free builder."),
    ("13:07", "kit-trial-split-r2", "CHANGES 1 from /p/.work/kit-trial-split/review.md (major). Next free builder.")])
FOLDERS = [  # (file, its mtime, its text): the live `.work` at 13:49
    ("kit-port-audit/report.md", "02:59", "# r\n"), ("kit-port-audit/review.md", "06:25", "CHANGES NEEDED\n"),
    ("kit-port-gate-2/report.md", "08:18", "# r\n"), ("kit-port-gate-2/review.md", "12:29", "CHANGES NEEDED\n"),
    ("kit-trial-split/report.md", "12:03", "# r\n"), ("kit-trial-split/review.md", "13:05", "CHANGES NEEDED\n"),
    ("watch-keys/report.md", "13:30", "# watch-keys report\n\nRows `watch-count-keys` (A) and `watch-ready-changes` "
                                      "(B).\n\n## What changed\n"),
    ("watch-idle-builder/report.md", "13:26", "# watch-idle-builder report\n\n## Round 2\n\nrows: wt-remove-deny, "
                                              "split-paths-tests, kit-port-audit-3\n")]  # named after its head only
OWNERS = [(0, "/p/.work/kit-port-audit/report.md"), (1, ".work/kit-port-gate-2/report.md"),
          (3, r"\p\.work\kit-trial-split\report.md")]  # the 4 lanes' ready.reports, 13:49


class Idle(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fresh()

    def fresh(self):
        shutil.rmtree(self.tmp / ".work", True)
        self.work = self.tmp / ".work"
        (self.work / "watch").mkdir(parents=True)

    def idle(self, kids, inbox=None, core=CORE, boss_min=120, merged=lambda rev: False, parked=(), now=NOW, **db):
        """`parked`: the kids' indexes parked on a live gate (`coord-watch.parked_sessions`); `db`: `team`'s old,
        adopted, parts."""
        write(self.tmp / "core.md", core)
        if inbox is not None:
            write(self.work / "inbox" / "product.md", "# Product lead inbox\n\n" + inbox)
        return idle_watch.watch(self.work, now, "ses_boss", team(self.tmp / "oc.db", kids, boss_min, now, **db),
                                merged, core=self.tmp / "core.md", parked={f"ses_kid{n}" for n in parked})

    def test_builders_under_the_cap_while_the_inbox_has_work(self):
        """Busy builder children under the cap for IDLE_MIN (no builder spawned, started or ended a turn since), with
        an inbox row under a day old whose id has no report and no busy builder titled with it. No count in the key."""
        for kids, inbox, boss_min, want in [
            ([BUSY] * 3, row(30), 120, ["idle-builder"]),                       # 3 of 4 an hour, a row since the last start
            ([BUSY] * 3 + [("reviewer", 50, 50, None)], row(30), 120, ["idle-builder"]),  # a reviewer takes no slot
            ([BUSY] * 3 + [OLD_DONE], row(30), 120, ["idle-builder"]),          # a builder idle 40 min: the 77-min case
            ([], row(30), 120, ["idle-builder"]),                               # no builder at all
            ([BUSY] * 4, row(30), 120, []),                                     # at the cap
            ([BUSY] * 3 + [SHELL], row(30), 120, []),                           # ... one idle on its suites' shell
            ([BUSY] * 3 + [LOST], row(30), 120, ["idle-builder"]),              # a lost job row keeps none busy
            ([BUSY] * 3 + [DONE], row(30), 120, []),                            # under the cap 10 min only
            ([BUSY] * 3, row(90), 120, ["idle-builder"]),                       # a row older than the last start waits
            ([BUSY] * 3, row(25 * 60), 120, []),                                # a row over a day old: no live job's
            ([BUSY] * 3, row(30, "done-job"), 120, []),                         # its id has a report: given
            ([BUSY] * 2 + [BUSY + (None, "next-job")], row(30), 120, []),       # a busy builder titled with its id
            ([BUSY] * 3, None, 120, []),                                        # no inbox
            ([], row(5), 10, []),                                               # a coordinator 10 min old
            ([BUSY] * 3, row(30)[:17] + "x" + row(30)[18:], 120, ["idle-builder"]),  # stamped `HH:Mx`
            ([BUSY] * 3, row(30, "`next-job`"), 120, ["idle-builder"]),         # ... a backticked id
            ([BUSY] * 3, row(30, "`done-job`"), 120, []),                       # ... whose report is the id's
            ([BUSY] * 3, row(30).replace("do it", "cut it. After v3."), 120, []),   # held
            ([BUSY] * 3, row(30).replace("do it", "x parked (the owner)"), 120, []),
            ([BUSY] * 3, row(30).replace("do it", "x. Folded into `gate-x`"), 120, []),
        ]:
            with self.subTest(kids=kids, inbox=inbox, boss_min=boss_min):
                self.fresh()
                write(self.work / "done-job" / "report.md", "## done-job\n")
                got = self.idle(kids, inbox, boss_min=boss_min)
                self.assertEqual(keys(got), want, got)
                if want:
                    busy = sum(1 for k in kids if k == BUSY)
                    self.assertIn(f"{busy} of 4 builders busy", got[0])
                    self.assertIn("give the next job", got[0])

    def test_the_incident_fires(self):
        """3 builders busy (turns from 07:50, 08:10, 08:20), one idle since 09:05 (its last turn from 09:02), the
        inbox rows 06:52-07:46: every row older than every turn start, still waiting."""
        incident = "".join(f"- 2026-12-10 {s} (coordinator) {i}: x\n" for s, i in [
            ("06:52", "wt-remove-deny"), ("07:20", "split-paths-tests"), ("07:38", "kit-port-1210"),
            ("07:46", "watch-ready-changes")])
        for hm, want in [("09:15", []), ("09:30", ["idle-builder"]), ("10:20", ["idle-builder"])]:
            with self.subTest(hm=hm):
                now = at(hm)
                m = lambda t: (now - at(t)) / 60  # noqa: E731
                kids = [("builder", m("00:04"), m("08:10"), None), ("builder", m("06:00"), m("08:20"), None),
                        ("builder", m("06:00"), m("07:50"), None), ("builder", m("06:00"), m("09:02"), m("09:05"))]
                got = self.idle(kids, incident, boss_min=m("00:00"), now=now)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertTrue("3 of 4 builders busy" in got[0] and "since 09:05" in got[0]
                                    and "watch-ready-changes" in got[0], got)

    def test_todays_rows_only_two_are_startable(self):
        """Of 7 rows, 2 held (`After v3`), 1 folded (`watch-keys`'s report opens with it), 3 fix rounds of a batch a
        builder still owns (`ready.reports`) or that answered (its report newer than the row)."""
        now = at("13:49")
        for owners, answered, want in [
            (OWNERS, None, ["wt-remove-deny", "split-paths-tests"]),
            (OWNERS[:2], None, ["wt-remove-deny", "split-paths-tests", "kit-trial-split-r2"]),  # its batch: no owner
            (OWNERS[:2], "13:40", ["wt-remove-deny", "split-paths-tests"]),     # ... its round answered after the row
        ]:
            with self.subTest(owners=len(owners), answered=answered):
                self.fresh()
                for name, hm, text in FOLDERS + ([("kit-trial-split/report-2.md", answered, "# r2\n")]
                                                 if answered else []):
                    write(self.work / name, text)
                    os.utime(self.work / name, (at(hm),) * 2)
                m = lambda t: (now - at(t)) / 60  # noqa: E731
                kids = [("builder", m("06:00"), m("12:00"), None), ("builder", m("06:00"), m("12:40"), None),
                        ("builder", m("06:00"), m("13:20"), None), ("builder", m("00:00"), m("09:00"), m("10:00"))]
                got = self.idle(kids, TODAY, boss_min=m("06:00"), now=now, parts=owners)
                self.assertTrue(keys(got) == ["idle-builder"] and f"has {len(want)} row(s)" in got[0], got)
                db = self.tmp / "oc.db"
                rows = idle_watch.startable(self.work, now, db, idle_watch.children(db, "ses_boss", now, set())[0])
                self.assertEqual([i for _, i in rows], want)

    def test_a_coordinator_counts_the_children_it_adopted(self):
        """An adopted child keeps the old coordinator as its parent in the db; the new one's `subagent` call by its
        `sessionID` (a warm session reused) makes it a child."""
        for kids, old, adopted, want in [
            ([BUSY] * 4, (3,), (3,), []),                                       # the 4th adopted: at the cap
            ([BUSY] * 4, (3,), (), ["idle-builder"]),                           # ... another coordinator's
            ([BUSY] * 4 + [("integrator", 30, 30, None)], (4,), (4,), []),      # an adopted integrator merging
            ([BUSY] * 4 + [("integrator", 30, 30, None)], (4,), (), ["idle-integrator-feat-a"]),
        ]:
            with self.subTest(kids=len(kids), old=old, adopted=adopted):
                self.fresh()
                if len(kids) > 4:
                    write(self.work / "feat-a" / "review.md", READY, 20)
                self.assertEqual(keys(self.idle(kids, row(30), old=old, adopted=adopted)), want)

    def test_a_builder_parked_on_its_gate_is_busy(self):
        """A builder idle in the db while its gate runs (`gate.pid`, no `job` row) is not idle."""
        for parked, want in [((3,), []), ((), ["idle-builder"])]:
            with self.subTest(parked=parked):
                self.assertEqual(keys(self.idle([BUSY] * 3 + [OLD_DONE], row(30), parked=parked)), want)

    def test_the_cap_is_read_from_the_coordinator_core(self):
        """One place: `docs/workflow/coordinator-core.md`'s line; 3 is the cap there, 3 busy is no idle; no such
        line: a key of its own."""
        self.assertEqual(keys(self.idle([BUSY] * 3, row(30), core=CORE.replace("4 executors", "3 executors"))), [])
        self.assertEqual(keys(self.idle([BUSY] * 3, row(30), core="# core\n")), ["idle-builder-cap"])
        write(self.tmp / "core-7.md", CORE.replace("4 executors", "7 executors"))
        self.assertEqual(idle_watch.cap(self.tmp / "core-7.md"), 7)
        own = idle_watch.CORE.read_text(encoding="utf-8").replace("{{EXECUTORS}}", "5")  # the template's, filled in
        write(self.tmp / "core-own.md", own)
        self.assertEqual(idle_watch.cap(self.tmp / "core-own.md"), 5)

    def test_a_ready_to_merge_review_with_no_merge(self):
        """The newest review's judged verdict READY TO MERGE, 15 min to 24 h old, and no merge: git, by `ready.done`
        (its `head=` or branch in main), or a `CLOSED <batch>` line in its newest report."""
        for text, age, merged, report, want in [
            (READY, 20, set(), "", ["idle-integrator-feat-a"]),                   # 20 min, not merged
            (READY, 20, {"abc1234"}, "", []),                                       # its head is in main
            (READY, 20, {"refs/heads/feat-a"}, "", []),                            # its branch is in main
            (READY, 10, set(), "", []),                                             # under 15 min
            (READY, 25 * 60, set(), "", []),                                        # over a day
            (READY.replace("READY TO MERGE", "CHANGES NEEDED"), 20, set(), "", []),  # not a merge verdict
            (READY + "\n## Round 3\n\nCHANGES NEEDED feat-a\n", 20, set(), "", []),  # the last verdict wins
            (READY + "\nCHANGES feat-a 3\n", 20, set(), "", []),                   # the brief's bare line too
            (READY + "\nVerdict: GREEN WITH NOTES (2 minors)\n", 20, set(), "", ["idle-integrator-feat-a"]),
            (READY, 20, set(), "## feat-a\n\nCLOSED feat-a\n", []),                # closed unmerged
            ("READY TO MERGE feat-a head=abc1234\n\n## Round 1\n\nCHANGES NEEDED feat-a\n", 20, set(), "",
             ["idle-integrator-feat-a"]),  # line 1 is the verdict (`ready.first`): round 2 on top of round 1
        ]:
            with self.subTest(text=text[-30:], age=age, merged=merged, report=report):
                self.fresh()
                write(self.work / "feat-a" / "review.md", text, age)
                if report:
                    write(self.work / "feat-a" / "report.md", report, age + 30)
                got = self.idle([BUSY] * 4, None, merged=lambda rev: rev in merged)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertTrue("READY TO MERGE" in got[0] and f"{age} min" in got[0], got)
        self.fresh()
        write(self.work / "feat-a" / "review.md", READY, 20)
        self.assertEqual(keys(self.idle([BUSY] * 4, None, merged=lambda rev: rev == "abc1234")), [])
        self.assertEqual(keys(self.idle([BUSY] * 4, None)), [])  # seen merged once: never asked again

    def test_a_live_integrator_quiets_the_merge_line(self):
        """A READY TO MERGE under INTEGRATOR_MIN waits in the integrator's queue while an `integrator` child runs: no
        line then; from INTEGRATOR_MIN on, or with none running, the line, ending in the verdict's `(head=<sha>)`."""
        for kid, parked, age, want in [
            (("integrator", 30, 30, None), (), 30, []),             # busy merging the queue's head
            (("integrator", 70, 70, None), (), 61, ["idle-integrator-feat-a"]),  # busy, but an hour on: stuck
            (INTEGRATOR + (20,), (), 20, []),                       # idle on its own shell
            (INTEGRATOR, (4,), 20, []),                             # parked on its gate
            (INTEGRATOR, (), 20, ["idle-integrator-feat-a"]),       # ended: nobody merges
            (INTEGRATOR + (300,), (), 20, ["idle-integrator-feat-a"]),  # a lost job row
        ]:
            with self.subTest(kid=kid, parked=parked, age=age):
                self.fresh()
                write(self.work / "feat-a" / "review.md", READY, age)
                got = self.idle([BUSY] * 4 + [kid], None, parked=parked)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertTrue(got[0].endswith(" (head=abc1234)"), got)

    def test_fix_round_ids(self):
        """`FIX` matches `-r<N>`, `-minor`, and one digit after a word batch id: an answered fix round is given;
        multi-digit and non-fix ids whose prefix folder has a newer report are not."""
        for job, parent in [("kit-trial-split-r2", "kit-trial-split"), ("kit-trial-fixes-r4", "kit-trial-fixes"),
                            ("kit-gate-2-minor", "kit-gate-2"), ("watch-keys-r3", "watch-keys"),
                            ("kit-port-audit-3", "kit-port-audit"), ("kit-vault-2", "kit-vault"),
                            ("kit-pacer-310", None), ("kit-port-1210", None), ("kit-gate-2-3", None),
                            ("idle-fix-ids", None)]:
            with self.subTest(job=job):
                self.fresh()
                fix = idle_watch.FIX
                self.assertEqual(fix.sub("", job) if fix.search(job) else None, parent)
                stem = parent or job.rsplit("-", 1)[0]
                write(self.work / stem / "report.md", f"## {stem}\n", 5)
                self.assertEqual(keys(self.idle([BUSY] * 3, row(30, job))), [] if parent else ["idle-builder"])

    def test_no_merge_for_2_hours_while_builders_wait(self):
        """merge-drought: READY batches stacked up with no merge for hours while more builders were spawned. No merge
        on main for DROUGHT_H with 2 or more builders owing a READY in `.work/watch/expect.json`: one line naming the
        nearest READY (a review's READY TO MERGE first, else the oldest READY). `watch` carries it."""
        b2 = {"ses_a": "READY feat-a (round 2)@2026-01-02T10:10", "ses_b": "READY feat-b@2026-01-02T11:00"}
        rv = {"ses_r": "READY TO MERGE feat-c r2@2026-01-02T11:00"}  # a reviewer owes this, not a builder
        rd = "READY FOR REVIEW {b} base=1111111 head=2222222\n"
        for merge_min, expect, files, want in [
            (150, b2, {"feat-a/report.md": (rd, 60)}, "feat-a (READY 60 min, no review verdict)"),
            (150, b2, {"feat-a/report.md": (rd, 60), "feat-b/report.md": (rd, 30),
                       "feat-b/review.md": ("READY TO MERGE feat-b head=2222222\n", 20)},
             "feat-b (its review says READY TO MERGE)"),
            (150, b2, {"feat-a/report.md": (rd, 30), "feat-b/report.md": (rd, 60),
                       "feat-b/review.md": ("CHANGES NEEDED feat-b\n", 20)}, "feat-a (READY 30 min, no review verdict)"),
            (150, b2, {}, "none open"),
            (150, b2, {"feat-a/report2.md": (rd, 60)}, "none open"),  # an off-pattern name: `newest` takes none
            (90, b2, {"feat-a/report.md": (rd, 60)}, None),            # a merge under 2 h ago
            (150, {"ses_a": b2["ses_a"], **rv}, {"feat-a/report.md": (rd, 60)}, None),  # 1 builder, 1 reviewer
            (150, {"feat-x": "READY feat-x", "ses_a": b2["ses_a"]}, {}, None),  # a legacy key is no builder
            (None, b2, {"feat-a/report.md": (rd, 60)}, None),          # no merge read (no repo): quiet
        ]:
            with self.subTest(merge_min=merge_min, expect=list(expect), files=list(files)):
                self.fresh()
                write(self.work / "watch" / "expect.json", json.dumps(expect))
                for name, (text, minutes) in files.items():
                    write(self.work / name, text.format(b=name.split("/")[0]), minutes)
                last = None if merge_min is None else NOW - merge_min * 60
                got = idle_watch.drought(self.work, NOW, lambda rev: False, last=lambda: last)
                self.assertEqual([ln.split(": ")[0] for ln in got], [] if want is None else ["WATCH[merge-drought]"])
                if want:
                    self.assertTrue("no merge for 2 h 30 min, 2 builders in flight" in got[0]
                                    and f"nearest READY: {want}" in got[0], got)
                with mock.patch.object(idle_watch, "last_merge", lambda repo: last):  # `watch` carries it
                    said = idle_watch.watch(self.work, NOW, None, self.tmp / "no.db", lambda rev: False)
                self.assertEqual([ln for ln in said if "merge-drought" in ln], got)

    def test_the_watchdog_run_says_it(self):
        """`coord-watch.py`'s run adds the idle lines, through `ack.json`: an ack of `idle-builder` quiets it."""
        db = team(self.tmp / "data" / "opencode" / "opencode.db", [])
        write(self.work / "inbox" / "product.md", "# Product lead inbox\n\n" + row(30, now=time.time()),
              now=time.time())
        run = lambda: watch.main(["--work", str(self.work), "--parent", "ses_boss"])  # noqa: E731
        write(self.tmp / "core.md", CORE)  # the template's own line is `{{EXECUTORS}}` till deploy fills it
        real = watch.tool

        def tool(name, file=None):
            mod = real(name, file)
            if name == "idle_watch":
                mod.CORE = self.tmp / "core.md"
            return mod
        for acked, want in [(False, True), (True, False)]:
            with self.subTest(acked=acked):
                if acked:
                    watch.put_ack(self.work, "idle-builder", "9999-01-01T00:00")
                out = io.StringIO()
                with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(db.parents[1])}), \
                        mock.patch.object(watch, "tool", tool), contextlib.redirect_stdout(out):
                    self.assertEqual(run(), 0)
                self.assertEqual("WATCH[idle-builder]: 0 of " in out.getvalue(), want, out.getvalue())


if __name__ == "__main__":
    unittest.main()
