"""`ready.py` through `coord-watch.py`'s `problems`: a READY batch with no reviewer (`ready-<batch>`), a report with no
READY line (`ready-shape-<batch>`), a review's verdict no log line routed (`unrouted-<batch>`) and a READY report whose
merge would say NO CAUSE (`cause-<batch>`) or another refusal (`ready-try-<batch>`,\n`ready-base-<batch>`), on a scratch `.work`. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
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
ready = watch.tool("ready")

NOW = time.mktime((2026, 1, 2, 12, 0, 0, 0, 0, -1))
READY = "From: `feat-a`\n\n## feat-a\n\nWhat changed ...\n\nREADY FOR REVIEW feat-a base=1111111 head=2222222\n"
OLD = "## feat-a\n\nWhat changed ... the lane answered READY FOR REVIEW in its reply.\n"
CN, RTM = "CHANGES NEEDED feat-a\n\n1. major ...\n", "READY TO MERGE feat-a head=2222222\n"
U = ["unrouted-feat-a"]
LANE = "Lane: two batches (a)"  # a lane carries several batches: its title need not name this one
ABS = "From: `/home/x/proj/.work/feat-z/review.md` (probe 4)\n\n## feat-a\n\nREADY FOR REVIEW feat-a base=1 head={}\n"
TRY = "From: `feat-a`\n{row}\n## feat-a\n\nTry: {try_}\n\nREADY FOR REVIEW feat-a base={base} head={head}\n"
OK_TRY = "from `/home/x/proj-wt/feat-a` run `python3 tools/x.py`."


def write(path: Path, text: str, minutes: float = 0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    os.utime(path, (NOW - minutes * 60, NOW - minutes * 60))


def keys(lines):
    return [p[6:p.index("]")] for p in lines]


class Ready(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()) / ".work"
        (self.work / "watch").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.work.parent, True)
        self.beat_jobs()

    def beat_jobs(self):
        for s in watch.tool("alive").systems():  # the deployed jobs, each beat now: no `off-<job>`
            watch.tool("alive").beat(self.work, s["name"])

    def fresh(self):
        shutil.rmtree(self.work.parent, True)
        (self.work / "watch").mkdir(parents=True)
        self.beat_jobs()

    def problems(self, parent="ses_boss", now=NOW, **kw):
        kw.setdefault("kids", [])
        return watch.problems(self.work, parent, now, **kw)

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.work.parent), *a], check=True, capture_output=True,
                              text=True).stdout

    def repo(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t"), self.git("config", "user.name", "t")
        self.git("config", "commit.gpgsign", "false")
        exclude = self.work.parent / ".git" / "info" / "exclude"  # `.work/` is ignored in a real main tree
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text(".work/\n", encoding="utf-8")

    def test_an_idle_closed_or_reviewed_batch_raises_no_false_ready(self):
        """watch-false-ready: a READY batch is not stuck when its reviewer waits idle on a background shell of its own
        (a `running` shell row of the opencode db's `job` table, younger than `ready.JOB_MIN`), its report has a line
        `CLOSED <batch>`, its review names the head on a `Reviewed:` line under `Verdict: **...`, or its only READY
        line is a draft its lane still writes; a new round's final READY line after a reviewed one still alarms."""
        r1 = "From: `feat-a`\n\n## feat-a\n\nREADY FOR REVIEW feat-a base=1111111 head={a}\n"
        seen = "Verdict: **CHANGES NEEDED: 1 major.**\nReviewed: base `1111111`, head `{a}`.\n"
        draft = "From: `feat-a`\n\n## feat-a\n\nREADY FOR REVIEW feat-a head=<sha after the gate>\n"
        sid = "ses_0000review01"
        for name, report, review, kid, job, want in [
            ("bg-shell", r1, None, ("Review feat-a", False), 30, []),
            ("stale-job", r1, None, ("Review feat-a", False), 300, ["ready-feat-a"]),  # older than JOB_MIN: lost
            ("closed", r1 + "\nCLOSED feat-a: dropped\n", None, None, None, []),
            ("draft", draft, None, (LANE, True), None, []),
            ("reviewed", r1, seen, None, None, []),
            ("new-round", r1 + "\n## Round 2\n\nREADY FOR REVIEW feat-a base=1111111 head={b}\n", seen, None, None,
             ["ready-feat-a"]),
        ]:
            with self.subTest(name):
                self.fresh()
                self.repo()
                self.git("commit", "-q", "--allow-empty", "-m", "base")
                self.git("checkout", "-q", "-b", "feat-a")
                heads = {}
                for h in ("a", "b"):
                    self.git("commit", "-q", "--allow-empty", "-m", h)
                    heads[h] = self.git("rev-parse", "HEAD").strip()[:9]
                self.git("checkout", "-q", "main")
                write(self.work / "feat-a" / "report.md", report.format(**heads), 20)
                if review:
                    write(self.work / "feat-a" / "review.md", review.format(**heads), 30)
                db = self.work.parent / "oc.db"
                con = sqlite3.connect(db)
                con.execute("create table job (id text, session_id text, kind text, status text, time_created integer)")
                if job:
                    con.execute("insert into job values ('sh_1', ?, 'shell', 'running', ?)", (sid, (NOW - job * 60) * 1000))
                con.commit(), con.close()
                kids = [(sid, kid[0], (NOW - 60) * 1000, kid[1], "succeeded")] if kid else []
                got = self.problems(kids=kids, merged=lambda rev: ready.in_main(self.work.parent, rev),
                                    asks=lambda sids: {s: "feat-a" for s in sids},
                                    shells=lambda sids: ready.shelled(db, sids, NOW * 1000))
                self.assertEqual([k for k in keys(got) if not k.startswith("unrouted-")], want, got)

    def test_a_ready_batch_with_no_reviewer(self):
        """A newest report says `READY FOR REVIEW` on a line of its own, no review is as new, no reviewer of the
        batch runs: `ready-<batch>` from 15 min on; an older shape (no READY line) is listed once, as `ready-shape`."""
        for files, kid, merged, want in [
            ({"report.md": (READY, 20)}, None, False, ["ready-feat-a"]),                      # no review, no reviewer
            ({"report.md": (READY, 20), "review.md": ("x", 18)}, None, False, []),            # a review newer than it
            ({"report.md": (READY, 20), "review.md": ("x", 30)}, None, False, ["ready-feat-a"]),  # an older round's
            ({"report.md": (READY, 20)}, ("Review feat-a", True), False, []),                   # a reviewer runs
            ({"report.md": (READY, 20)}, ("Re-review feat-a", True), False, []),                # ... titled Re-review
            ({"report.md": (READY, 20)}, ("Delta review feat-a", False), False, ["ready-feat-a"]),  # it ended
            ({"report.md": (READY, 20)}, ("Review feat-ab", True), False, ["ready-feat-a"]),  # another batch's
            ({"report.md": (READY, 10)}, None, False, []),                                      # under 15 min
            ({"report.md": (READY, 25 * 60)}, None, False, []),                                 # over a day
            ({"report.md": (READY, 20)}, None, True, []),                                       # its head is in main
            ({"report.md": (OLD, 20)}, None, False, ["ready-shape-feat-a"]),                  # an older shape
            ({"report.md": (OLD, 20)}, None, True, []),                                         # ... its branch merged
            ({"report.md": (OLD, 40)}, None, False, []),                                        # ... and not again
            ({"report.md": (READY, 40), "report-2.md": (OLD, 20)}, None, False, ["ready-shape-feat-a"]),  # newest wins
            ({"report.md": (OLD, 40), "report-2.md": (READY, 20)}, None, False, ["ready-feat-a"]),
        ]:
            with self.subTest(files=files, kid=kid, merged=merged):
                self.fresh()
                for name, (text, minutes) in files.items():
                    write(self.work / "feat-a" / name, text, minutes)
                kids = [("ses_0000review01", kid[0], (NOW - 60) * 1000, kid[1], "succeeded")] if kid else []
                heads = []
                got = self.problems(kids=kids, merged=lambda rev: heads.append(rev) or merged)
                self.assertEqual(keys(got), want, got)
                if want == ["ready-feat-a"]:
                    newest = "report-2.md" if "report-2.md" in files else "report.md"
                    self.assertIn(str(self.work / "feat-a" / newest), got[0])
                    self.assertEqual(heads[0], "2222222")  # its head first, then the branch
                if want == ["ready-shape-feat-a"]:
                    self.assertEqual(heads, ["refs/heads/feat-a"])  # an old report names no head

    def test_a_review_of_the_ready_head_quiets_it_whatever_the_file_times(self):
        """A review whose verdict's `head=` is the READY line's head or holds it (a merge of main on it) is its review,
        whatever the files' times; with no head, the file times."""
        self.repo()
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.git("checkout", "-q", "-b", "feat-a")
        heads = {}
        for k in "ab":
            self.git("commit", "-q", "--allow-empty", "-m", k)
            heads[k] = self.git("rev-parse", "HEAD").strip()[:9]
        self.git("checkout", "-q", "-b", "other", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        heads["c"] = self.git("rev-parse", "HEAD").strip()[:9]
        for said, review, minutes, want in [
            ("a", "GATE PENDING feat-a head={b}\n", 30, []),               # a review of a later head, the file older
            ("a", "READY TO MERGE feat-a head={a}\n", 30, []),             # its head itself
            ("a", "GATE PENDING feat-a head={c}\n", 30, ["ready-feat-a"]),  # another line's head
            ("a", "GATE PENDING feat-a head={c}\n", 18, ["ready-feat-a"]),  # ... newer as a file too
            ("b", "GATE PENDING feat-a head={a}\n", 18, ["ready-feat-a"]),  # an older head's review
            ("a", "CHANGES NEEDED feat-a\n", 18, []),                      # no head: the file times
            ("a", "CHANGES NEEDED feat-a\n", 30, ["ready-feat-a"]),
            ("b", "READY TO MERGE feat-a head={a}\n\nCHANGES feat-a 3\n", 18, []),  # a review appends rounds: the
            ("b", "READY TO MERGE feat-a head={a}\n\nVerdict: CHANGES (1 major)\n", 18, []),  # last verdict answers
            ("b", "READY TO MERGE feat-a head={a}\n\nCHANGES feat-a 3\n", 30, ["ready-feat-a"]),  # a newer READY
            ("b", "READY TO MERGE feat-a head={a}\n\nCHANGES feat-a 3\n\nREADY TO MERGE feat-a head={b}\n", 18, []),
            ("b", "READY TO MERGE feat-a head={a}\n\nCHANGES feat-a 3\n\nREADY TO MERGE feat-a head={b}\n", 30, []),
            ("b", "Reviewed: head={a}\n\nCHANGES feat-a 3\n\nReviewed: head={b}\n\nCHANGES feat-a 1\n", 30, []),
            ("a", "Reviewed: head={a}\n\nCHANGES feat-a 3\n\nReviewed: head={c}\n\nCHANGES feat-a 1\n", 30, []),
            ("a", "READY TO MERGE feat-a head={a}\n\nVerdict: GREEN WITH NOTES (2 minors)\n", 30, []),  # line 1's sha
            ("a", "READY TO MERGE feat-a head={a}\n\nCHANGES feat-a 3\n", 30, []),  # any round's line of this head
        ]:
            with self.subTest(said=said, review=review, minutes=minutes):
                shutil.rmtree(self.work / "feat-a", True)
                write(self.work / "feat-a" / "report.md", READY.replace("head=2222222", f"head={heads[said]}"), 20)
                write(self.work / "feat-a" / "review-2.md", review.format(**heads), minutes)
                got = self.problems(merged=lambda rev: False)
                self.assertEqual([k for k in keys(got) if k.startswith("ready-")], want, got)

    def test_a_report_with_no_ready_line_while_its_batch_runs(self):
        """A live reviewer of the batch, or a live child that wrote or read its report (`ready.reports` on a tool
        call's input), quiets `ready-shape`; one that ended, or only names the batch, does not."""
        for title, busy, tool, want in [
            ("Review feat-a", True, "", []),                                         # in review
            (LANE, True, '{"filePath":"/p/.work/feat-a/report.md"}', []),            # its lane still writes it
            (LANE, True, '{"command":"cat .work/feat-ab/report-2.md"}', ["ready-shape-feat-a"]),  # another batch's
            (LANE, True, '{"text":"feat-a is in review"}', ["ready-shape-feat-a"]),  # named in passing
            (LANE, False, '{"filePath":"/p/.work/feat-a/report.md"}', ["ready-shape-feat-a"]),  # its lane ended
        ]:
            with self.subTest(title=title, busy=busy, tool=tool):
                self.fresh()
                write(self.work / "feat-a" / "report.md", OLD, 20)
                kids = [("ses_0000lane0001", title, (NOW - 60) * 1000, busy, "succeeded")]
                asked = []
                touched = lambda sids: asked.append(sids) or {
                    sid: "\n".join(m[1] for m in ready.REPORT.finditer(tool)) for sid in sids}
                got = self.problems(kids=kids, merged=lambda rev: False, asks=touched)
                self.assertEqual(keys(got), want, got)
                self.assertTrue(len(asked) <= 1 and all(s == (["ses_0000lane0001"] if busy else []) for s in asked))

    def test_a_ready_line_with_a_placeholder_fires_no_ready_watch(self):
        """A READY line over `SUITES_PENDING` is no reviewable report (`cause.placeholder`): quiet while its lane
        writes it, then `ready-shape-` naming the token, never `ready-` (a reviewer spawned on an unfinished report)."""
        for suites, live, want in [("- 4 passed", False, ["ready-feat-a"]), ("SUITES_PENDING", True, []),
                                   ("SUITES_PENDING", False, ["ready-shape-feat-a"])]:
            with self.subTest(suites=suites, live=live):
                self.fresh()
                write(self.work / "feat-a" / "report.md",
                      READY.replace("\nREADY FOR REVIEW", f"\n## Suites\n{suites}\n\nREADY FOR REVIEW"), 20)
                got = ready.lines(self.work, NOW, [], lambda rev: False, lambda: ["feat-a"] if live else [])
                self.assertEqual(keys(got), want)
                if want == ["ready-shape-feat-a"]:
                    self.assertIn("holds `SUITES_PENDING`", got[0])

    def test_a_review_naming_the_head_s_sha_is_its_review(self):
        """A review that names the READY head only in prose (`Head reviewed `2222222``, no verdict sha) is a review of
        it: no `ready-`; one naming another sha is not."""
        for text, want in [("GREEN WITH NOTES\n\nHead reviewed `2222222`.\n", []),
                           ("GREEN WITH NOTES\n\nHead reviewed `3333333`.\n", ["ready-feat-a"])]:
            with self.subTest(text=text):
                self.fresh()
                write(self.work / "feat-a" / "report.md", READY, 30)
                write(self.work / "feat-a" / "review.md", text, 40)  # older than the report: its mtime says nothing
                self.assertEqual(keys(ready.lines(self.work, NOW, [], lambda rev: False)), want)

    def test_the_shape_alarm_follows_the_batch_s_live_sessions(self):
        """Liveness is read on every run: the 15 min alarm starts when the quiet is first seen gone."""
        for title in ["Review feat-a", LANE]:
            with self.subTest(title=title):
                self.fresh()
                write(self.work / "feat-a" / "report.md", OLD)

                def at(minutes, live):
                    return keys(ready.lines(self.work, NOW + minutes * 60, [title] if live else [], lambda rev: False,
                                            lambda: ["feat-a"] if live and title.startswith("Lane") else []))
                seen = [at(m, live) for m, live in ((20, True), (30, True), (45, False), (55, False), (61, False),
                                                    (70, True), (80, False))]
                self.assertEqual(seen, [[], [], ["ready-shape-feat-a"], ["ready-shape-feat-a"], [], [],
                                        ["ready-shape-feat-a"]])

    def test_a_run_that_read_no_children_keeps_a_seen_quiet(self):
        """No `--parent`, or a db error (`kids` None), sees no reviewer: a seen quiet holds; a file no dict crashes none."""
        live = [("ses_r", "Review feat-a", 0, True, None)]
        for parent, kids in [("ses_c", live), (None, []), ("ses_c", None)]:
            with self.subTest(parent=parent, kids=kids):
                self.fresh()
                write(self.work / "feat-a" / "report.md", OLD)
                run = lambda m, p, k: [x for x in keys(watch.problems(self.work, p, NOW + m * 60, kids=k))
                                       if x.startswith("ready")]
                self.assertEqual(run(20, "ses_c", live), [])
                self.assertEqual(run(25, parent, kids), [])
                self.assertEqual(run(30, "ses_c", []), ["ready-shape-feat-a"])  # gone: 15 min from now
                (self.work / "watch" / "ready-quiet.json").write_text("[]", encoding="utf-8")
                self.assertEqual(ready.lines(self.work, NOW + 35 * 60, [], lambda rev: False), [])

    def test_a_missing_cause_py_fails_loudly(self):
        """Every READY alarm reads its report through `cause.py`: without it the run fails, never reads as quiet."""
        write(self.work / "feat-a" / "report.md", READY, 60)  # inside both age limits: the read is reached
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, True)
        for name, call in (("lines", lambda: ready.lines(self.work, NOW, [], lambda rev: False)),
                           ("causeless", lambda: ready.causeless(self.work, NOW, lambda rev: False))):
            with self.subTest(name), mock.patch.object(ready, "HERE", empty), self.assertRaises(FileNotFoundError):
                call()

    def test_a_folder_whose_only_report_file_has_another_name_is_skipped(self):
        """`report-draft.md` matches the folders' `report*.md` glob, not `newest`'s `report[-<n>].md`: no READY check
        reads that folder's report, never a crash of the watch run; its review's verdict is still unrouted, and
        another folder's READY report still alarms."""
        write(self.work / "feat-b" / "report-draft.md", READY.replace("feat-a", "feat-b"), 20)
        write(self.work / "feat-a" / "report.md", READY, 60)
        write(self.work / "feat-b" / "review.md", CN.replace("feat-a", "feat-b"), 30)  # older: the report is read
        for name, call in (("lines", lambda: ready.lines(self.work, NOW, [], lambda rev: False)),
                           ("causeless", lambda: ready.causeless(self.work, NOW, lambda rev: False)),
                           ("problems", lambda: self.problems())):
            with self.subTest(name):
                got = keys(call())
                self.assertEqual([k for k in got if "feat-b" in k], ["unrouted-feat-b"] if name == "problems" else [])
                self.assertEqual("ready-feat-a" in got, name != "causeless")  # causeless: no repo, no spec read

    def test_a_report_named_only_in_a_tool_s_output_is_not_touched(self):
        db = self.work / "opencode.db"
        con = sqlite3.connect(db)
        con.execute("create table session_part (session_id text, type text, data text)")
        part = lambda path, said: json.dumps({"type": "tool", "state": {"input": {"filePath": path}, "output": said}})
        con.executemany("insert into session_part values (?, 'tool', ?)", [
            ("ses_a", part("/p/.work/feat-a/report.md", "")),
            ("ses_a", part("/p/docs/x.md", "/p/.work/feat-b/report-2.md")),
            ("ses_b", part("/p/docs/x.md", "see .work/feat-c/report.md"))])
        con.commit()
        con.close()
        self.assertEqual(ready.reports(db, ["ses_a", "ses_b"]), {"ses_a": "feat-a", "ses_b": ""})

    def test_a_verdict_no_log_line_routed(self):
        """A review's verdict sat 10 min and more with no line of `.work/coordinator-log.md` naming its batch since."""
        when = lambda m: time.strftime("%Y-%m-%d %H:%M", time.localtime(NOW - m * 60))
        for files, log, merged, want in [
            ({"review.md": (CN, 20)}, [], False, U),                                   # no log line names it
            ({"review.md": (RTM, 20)}, [], False, U),
            ({"review.md": ("CHANGES feat-a 3\n", 20)}, [], False, U),               # the reviewer brief's bare line
            ({"review.md": ("# r\n\n**Verdict: CHANGES NEEDED.** 1 major\n", 20)}, [], False, U),
            ({"review.md": ("# r\n\nVerdict: **CHANGES NEEDED: 1 major.**\n", 20)}, [], False, U),  # stars after it
            ({"review.md": ("GREEN WITH NOTES feat-a head=2222222\n", 20)}, [], False, U),
            ({"review.md": ("GATE PENDING feat-a head=2222222\n", 20)}, [], False, U),
            ({"review.md": (CN, 20)}, [("VERDICT feat-a CHANGES NEEDED: fix brief", 18)], False, []),  # routed
            ({"review.md": (CN, 20)}, [("SPAWN feat-a fix brief", 20)], False, []),  # in the review's own minute
            ({"review.md": (CN, 20)}, [("SPAWN feat-a READY FOR REVIEW", 25)], False, U),  # older than the verdict
            ({"review.md": (CN, 20)}, [("VERDICT feat-ab routed", 18)], False, U),   # another batch's line
            ({"review.md": (CN, 5)}, [], False, []),                                   # under 10 min
            ({"review.md": (CN, 25 * 60)}, [], False, []),                             # over a day
            ({"review.md": (RTM, 20)}, [], True, []),                                  # merged
            ({"review.md": ("x", 20)}, [], False, []),                                 # no verdict line
            ({"review.md": (CN, 40), "review-2.md": ("x", 20)}, [], False, []),        # the newest review wins
            ({"review.md": (CN, 20), "report-2.md": (READY, 12)}, [], False, []),      # the lane answered it since
            ({"review.md": ("READY TO MERGE feat-a head=PENDING\n", 20)}, [], False, []),  # pre-written
            ({"review.md": ("GREEN WITH NOTES feat-a (READY TO MERGE line follows)\n", 20)}, [], False, []),
            ({"review.md": ("GATE PENDING feat-a head=<sha>\n", 20)}, [], False, []),  # a head not filled in
            ({"review.md": ("**Verdict: GREEN WITH NOTES, pending the gate.** 4 nits\n", 20)}, [], False, []),
            ({"review.md": ("READY TO MERGE feat-a head=PENDING\n\nx\n\n" + RTM, 20)}, [], False, U),  # a draft on top
            ({"review.md": ("CHANGES feat-a 3\n\n" + RTM, 20)}, [], True, []),  # rounds append: the last one's head
        ]:
            with self.subTest(files=files, log=log, merged=merged):
                self.fresh()
                for name, (text, minutes) in files.items():
                    write(self.work / "feat-a" / name, text, minutes)
                write(self.work / "coordinator-log.md", "".join(f"{when(m)} {text}\n" for text, m in log))
                heads = []
                got = self.problems(merged=lambda rev: heads.append(rev) or merged)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertIn(str(self.work / "feat-a" / "review.md"), got[0])
                if "head=2" in files["review.md"][0]:
                    self.assertEqual(heads[0], "2222222")  # the verdict line's head first, then the branch

    def test_a_report_rewrite_hides_no_unrouted_verdict(self):
        """The lane's answer is a READY line the review's `head=` does not cover; the file times only with no head."""
        self.repo()
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.git("checkout", "-q", "-b", "feat-a")
        heads = {}
        for k in "ab":
            self.git("commit", "-q", "--allow-empty", "-m", k)
            heads[k] = self.git("rev-parse", "HEAD").strip()[:9]
        for said, review, want in [
            ("a", "CHANGES NEEDED feat-a head={a}\n", U),   # its report re-saved after the review: not answered
            ("b", "CHANGES NEEDED feat-a head={a}\n", []),  # a newer head's READY line: answered
            ("a", "READY TO MERGE feat-a head={b}\n", U),   # a review of a later head: not answered
            ("a", "CHANGES NEEDED feat-a\n", []),           # no head: the file times
            ("a", "READY TO MERGE feat-a head={b}\n\nVerdict: GREEN WITH NOTES (2 minors)\n", U),  # line 1's head
        ]:
            with self.subTest(said=said, review=review):
                shutil.rmtree(self.work / "feat-a", True)
                write(self.work / "feat-a" / "review.md", review.format(**heads), 20)
                write(self.work / "feat-a" / "report.md", READY.replace("head=2222222", f"head={heads[said]}"), 12)
                got = self.problems(merged=lambda rev: False)
                self.assertEqual([k for k in keys(got) if k.startswith("unrouted-")], want, got)

    def test_no_false_ready_for_a_shelled_reviewer_a_draft_a_closed_or_a_reviewed_head(self):
        """False `ready-<b>` shapes: a reviewer idle on its background shell (a `running` row of the OpenCode db's
        `job` table younger than JOB_MIN), a batch `CLOSED` unmerged, a READY line still a draft (`head=SHA`) its lane
        writes, a head a `Reviewed:` line judged; the last final READY line counts, and a real READY still alarms."""
        self.repo()
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        heads = {}  # a, then b on feat-a; c on another branch
        for name, branch in (("a", "feat-a"), ("b", None), ("c", "other")):
            if branch:
                self.git("checkout", "-q", "-b", branch, "main")
            self.git("commit", "-q", "--allow-empty", "-m", name)
            heads[name] = self.git("rev-parse", "HEAD").strip()[:9]
        self.git("checkout", "-q", "main")
        said = "From: `feat-a`\n\n## feat-a\n\nREADY FOR REVIEW feat-a head={a}\n"
        seen = "Verdict: **CHANGES NEEDED: 1 major.**\nReviewed: base `1111111`, head `{a}`.\n"
        sid = "ses_0000review01"
        for report, review, kid, job, want in [
            (said, None, ("Review feat-a", False), 30, []),                      # its reviewer on its own shell
            (said, None, ("Review feat-a", False), 300, ["ready-feat-a"]),       # ... a job row over JOB_MIN: lost
            (said.replace("{a}", "{c}") + "\nCLOSED feat-a: dropped\n", None, None, None, []),  # closed unmerged
            (said.replace("{a}", "{c}"), None, None, None, ["ready-feat-a"]),    # a real READY
            (said.replace("{a}", "SHA"), None, (LANE, True), None, []),          # a draft its lane writes
            (said, seen, None, None, []),                                        # its head reviewed (`Reviewed:`)
            (said + "\nRound 2\n\nREADY FOR REVIEW feat-a head={b}\n", seen, None, None, ["ready-feat-a"]),
        ]:
            with self.subTest(report=report[-30:], review=bool(review), kid=kid, job=job):
                shutil.rmtree(self.work / "feat-a", True)
                write(self.work / "feat-a" / "report.md", report.format(**heads), 20)
                if review:
                    write(self.work / "feat-a" / "review.md", review.format(**heads), 30)
                db = self.work / "oc.db"
                db.unlink(missing_ok=True)
                con = sqlite3.connect(db)
                con.execute("create table job (id text, session_id text, kind text, status text, time_created integer)")
                if job:
                    con.execute("insert into job values ('sh_1', ?, 'shell', 'running', ?)",
                                (sid, (NOW - job * 60) * 1000))
                con.commit()
                con.close()
                kids = [(sid, kid[0], (NOW - 60) * 1000, kid[1], "succeeded")] if kid else []
                got = self.problems(kids=kids, merged=lambda rev: ready.in_main(self.work.parent, rev),
                                    asks=lambda sids: {s: "feat-a" for s in sids},
                                    shells=lambda sids: ready.shelled(db, sids, NOW * 1000))
                self.assertEqual([k for k in keys(got) if not k.startswith("unrouted-")], want, got)

    def test_a_ready_report_whose_merge_would_say_no_cause_alarms_at_once(self):
        """`integrate.py`'s question (the spec at the READY line's head, else the `From:` line's refs), from the READY
        line on, before READY_MIN: an absolute path is no ref `cause.REF` takes."""
        for report, spec_file, merged, want in [
            (ABS, None, False, ["cause-feat-a"]),
            (ABS, "docs/specs/feat-a.md", False, []),       # the spec on its head is its cause
            (ABS, "docs/specs/done/feat-a.md", False, []),
            (ABS, None, True, []),                          # merged
            (ABS.replace("READY FOR", "Ready for"), None, False, []),  # no READY line yet: a draft
            (READY.replace("head=2222222", "head={}"), None, False, []),  # From: `feat-a`, its own id
        ]:
            with self.subTest(report=report[:30], spec=spec_file, merged=merged):
                self.fresh()
                self.repo()
                if spec_file:
                    write(self.work.parent / spec_file, "# feat-a\n")
                    self.git("add", "docs")
                self.git("commit", "-q", "--allow-empty", "-m", "the branch")
                write(self.work / "feat-a" / "report.md", report.format(self.git("rev-parse", "HEAD").strip()), 1)
                got = self.problems(merged=lambda rev: merged)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertIn("NO CAUSE", got[0])

    def test_a_ready_line_integrate_would_refuse_or_with_a_stale_base(self):
        """From the READY line on, as `cause-`: integrate.py's Try refusal (`cause.try_refusal`) or NO HANDOVER ROW
        (`ready-try-<batch>`), and a `base=` that is not `git merge-base <head> main`, so the review's diff from it
        would hold main's merged commits (`ready-base-<batch>`); a batch in main says nothing."""
        for try_, row, backlog, base, merged, want in [
            (OK_TRY, True, True, "fork", False, []),
            ("run `python3 tools/x.py`.", True, True, "fork", False, ["ready-try-feat-a"]),  # RELATIVE TRY
            (OK_TRY, False, True, "fork", False, ["ready-try-feat-a"]),  # no row, no `Row: none`, a BACKLOG row
            (OK_TRY, False, False, "fork", False, []),                  # ... no BACKLOG row: a tooling batch
            (OK_TRY, True, True, "start", False, ["ready-base-feat-a"]),  # its cut point under a merged main
            (OK_TRY, True, True, "later", False, ["ready-base-feat-a"]),  # main's tip, never merged in
            ("run `python3 tools/x.py`.", True, True, "start", True, []),  # merged: done
        ]:
            with self.subTest(try_=try_[:5], row=row, backlog=backlog, base=base, merged=merged):
                self.fresh()
                self.repo()
                root = self.work.parent
                write(root / "docs" / "BACKLOG.md", f"| 7 | `{'feat-a' if backlog else 'feat-b'}` | a row |\n")
                self.git("add", "-A"), self.git("commit", "-q", "-m", "start")
                shas = {"start": self.git("rev-parse", "HEAD").strip()}
                self.git("commit", "-q", "--allow-empty", "-m", "main moves")
                shas["fork"] = self.git("rev-parse", "HEAD").strip()
                self.git("checkout", "-q", "-b", "feat-a")
                write(root / "tools" / "x.py", "x\n")
                self.git("add", "tools"), self.git("commit", "-q", "-m", "the branch")
                head = self.git("rev-parse", "HEAD").strip()
                self.git("checkout", "-q", "main"), self.git("commit", "-q", "--allow-empty", "-m", "later")
                shas["later"] = self.git("rev-parse", "HEAD").strip()
                write(self.work / "feat-a" / "report.md", TRY.format(row="Row: none\n" if row else "", try_=try_,
                                                                     base=shas[base][:9], head=head[:9]), 1)
                got = self.problems(merged=lambda rev: merged)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertIn(str(self.work / "feat-a" / "report.md"), got[0])
                if want == ["ready-base-feat-a"]:
                    self.assertIn(f"merge-base {head[:9]} main", got[0])
                    self.assertIn(shas["fork"][:9], got[0])

    def test_a_ready_line_integrate_would_refuse_for_a_vault_miss(self):
        """`refused` asks `merge_vault.watch_refusal` (integrate.py's VAULT MISS) when the Try and the row pass, and
        saves its cache once a run (`save_watch`); a miss is `ready-try-<batch>` naming it."""
        for miss, want in [("", []), ("VAULT MISS: docs/x.md names no row", ["ready-try-feat-a"])]:
            with self.subTest(miss=miss):
                self.fresh()
                self.repo()
                self.git("commit", "-q", "--allow-empty", "-m", "start")
                head = self.git("rev-parse", "HEAD").strip()
                write(self.work / "feat-a" / "report.md", TRY.format(row="Row: none\n", try_=OK_TRY, base=head[:9],
                                                                     head=head[:9]), 1)
                asked, saved = [], []
                stub = type("MV", (), {"watch_refusal": staticmethod(lambda w, rev, git, st: asked.append(rev) or miss),
                                       "save_watch": staticmethod(lambda w, st: saved.append(st))})
                self.addCleanup(setattr, ready, "_vault", ready._vault)
                ready._vault = lambda: stub
                got = ready.refused(self.work, NOW, lambda rev: False)
                self.assertEqual((keys(got), asked, len(saved)), (want, [head[:9]], 1), got)
                if want:
                    self.assertIn("VAULT MISS: docs/x.md", got[0])

    def test_a_merged_batch_with_its_branch_pruned_is_quiet(self):
        """`in_main` reads a pruned branch as merged when main's log names it so; both alarms ask `ready.done`."""
        for kind in ["ready-shape", "unrouted"]:
            for subject, branch, quiet in [
                ("Log the feat-a merge.", False, True),                    # merged, its branch pruned
                ("Merge feat-b, feat-a: the branch's work.", False, True),  # integrate.py's merge
                ("Merge feat-a-r2: the branch's work.", False, True),      # its second round's branch
                ("Merge feat-a-r2-rev: the branch's work.", False, True),  # that round's review branch
                ("Merge feat-a-rev2: the branch's work.", False, True),    # its second review fix
                ("Merge feat-a-x: the branch's work.", False, False),      # another batch's
                ("Log the feat-ab merge.", False, False),                  # another batch's
                ("Merge branch 'feat-a'", False, False),                   # a half merge is no merge
                ("Log the feat-a merge.", True, False),                    # its branch lives a commit ahead
            ]:
                with self.subTest(kind=kind, subject=subject, branch=branch):
                    self.fresh()
                    self.repo()
                    self.git("commit", "-q", "--allow-empty", "-m", "start")
                    if branch:
                        self.git("checkout", "-q", "-b", "feat-a")
                        self.git("commit", "-q", "--allow-empty", "-m", "the next round")
                        self.git("checkout", "-q", "main")
                    self.git("commit", "-q", "--allow-empty", "-m", subject)
                    write(self.work / "feat-a" / ("report.md" if kind == "ready-shape" else "review.md"),
                          OLD if kind == "ready-shape" else CN, 20)
                    got = self.problems(merged=lambda rev: ready.in_main(self.work.parent, rev))
                    self.assertEqual(keys(got), [] if quiet else [f"{kind}-feat-a"], got)

    def test_shelled_reads_pi_running_shell_tool_parts_without_an_opencode_db(self):
        agent, xdg = self.work.parent / "pi-agent", self.work.parent / "xdg"
        folder = agent / "sessions" / "--p--"
        folder.mkdir(parents=True)
        ms = lambda m: int((NOW - m * 60) * 1000)
        for sid, events in (
            ("pi_rev1", [{"type": "session", "id": "pi_rev1", "timestamp": ms(40), "cwd": "/p"},
                         {"type": "message", "id": "a1", "timestamp": ms(30), "message": {"role": "assistant",
                          "stopReason": "toolUse", "timestamp": ms(30), "content": [
                              {"type": "toolCall", "id": "t1", "name": "bash", "arguments": {"command": "pytest"}}]}}]),
            ("pi_done", [{"type": "session", "id": "pi_done", "timestamp": ms(40), "cwd": "/p"},
                         {"type": "message", "id": "a1", "timestamp": ms(30), "message": {"role": "assistant",
                          "stopReason": "toolUse", "timestamp": ms(30), "content": [
                              {"type": "toolCall", "id": "t1", "name": "bash", "arguments": {"command": "pytest"}}]}},
                         {"type": "message", "id": "r1", "timestamp": ms(25), "message": {"role": "toolResult",
                          "toolCallId": "t1", "content": [{"type": "text", "text": "ok"}]}}]),
            ("pi_old", [{"type": "session", "id": "pi_old", "timestamp": ms(320), "cwd": "/p"},
                        {"type": "message", "id": "a1", "timestamp": ms(300), "message": {"role": "assistant",
                         "stopReason": "toolUse", "timestamp": ms(300), "content": [
                             {"type": "toolCall", "id": "t1", "name": "bash", "arguments": {"command": "pytest"}}]}}]),
        ):
            (folder / f"2026_{sid}.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PI_CODING_AGENT_DIR": str(agent), "XDG_DATA_HOME": str(xdg)}):
            got = ready.shelled(ready.role_data.default_db(), ["pi_rev1", "pi_done", "pi_old"], NOW * 1000)
        self.assertEqual(got, {"pi_rev1"})


if __name__ == "__main__":
    unittest.main()
