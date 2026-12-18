"""coord-watch.py: each WATCH key from a planted `.work` and fake children, the ack that quiets a key until a time,
and `OK` when nothing is wrong. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import io
import json
import os
import re
import shutil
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

NOW = time.mktime((2026, 1, 2, 12, 0, 0, 0, 0, -1))
MS = lambda minutes_ago: (NOW - minutes_ago * 60) * 1000


class Watch(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()) / ".work"
        (self.work / "watch").mkdir(parents=True)
        (self.work / "ci").mkdir()
        self.addCleanup(shutil.rmtree, self.work.parent, True)
        for s in watch.tool("alive").systems():  # the deployed jobs, each beat now: no `off-<job>`
            watch.tool("alive").beat(self.work, s["name"])

    def keys(self, **kw):
        return [p[6:p.index("]")] for p in watch.problems(self.work, "ses_parent", NOW, **kw)]

    def test_nothing_wrong_is_no_line(self):
        self.assertEqual(self.keys(kids=[("ses_aaaaaaaa", "lane", MS(5), True, None)]), [])

    def test_each_child_problem_has_its_key(self):
        (self.work / "watch" / "expect.json").write_text(json.dumps({
            "ses_owes0001": "READY FOR REVIEW", "ses_later001": "the verdict @2026-01-02T13:00",
            "ses_gated001": "READY FOR REVIEW"}), encoding="utf-8")
        run = self.work / "ci" / "abcdef12"
        run.mkdir()
        (run / "gate.pid").write_text(f"pid {os.getpid()}\nsession ses_gated001\n", encoding="utf-8")
        kids = [("ses_quiet001", "lane a", MS(80), True, None),
                ("ses_stop0001", "lane b", MS(10), False, "error"),
                ("ses_owes0001", "lane c", MS(40), False, "succeeded"),
                ("ses_later001", "lane d", MS(40), False, "succeeded"),
                ("ses_gated001", "lane e", MS(40), False, "succeeded")]
        self.assertEqual(self.keys(kids=kids), ["quiet-quiet001", "stopped-stop0001", "owes-owes0001"])
        self.assertEqual(self.keys(kids=None), ["db"])

    def test_a_pi_seat_s_children_come_from_its_records(self):
        kids_dir = self.work / "pi-children"
        kids_dir.mkdir()
        for rid, parent, busy, outcome in (("u1-quiet001", "seat-1", True, None), ("u2-other001", "seat-2", True, None),
                                           ("u3-stop0001", "seat-1", False, "failed, exit 1")):
            (kids_dir / f"{rid}.json").write_text(json.dumps({"id": rid, "parent": parent, "title": rid, "busy": busy,
                                                              "outcome": outcome, "updated": MS(80)}), encoding="utf-8")
        (self.work / "pi-inbox").mkdir()
        (self.work / "pi-inbox" / ".seat").write_text("seat-1", encoding="utf-8")
        rows = watch.kids("seat-1", self.work)  # the live seat: no opencode database read
        self.assertEqual(sorted(r[0] for r in rows), ["u1-quiet001", "u3-stop0001"])  # seat-2's: another seat's
        self.assertEqual(sorted(self.keys(kids=rows)), ["quiet-quiet001", "stopped-stop0001"])

    def test_verdict_parked_unshipped_and_worktrees(self):
        v = self.work / "ci" / "0123abcd.json"
        v.write_text(json.dumps({"verdict": "RED", "parts": [{"name": "unit", "failed": 2}]}), encoding="utf-8")
        os.utime(v, (NOW - 60, NOW - 60))
        (self.work / "watch" / "parked.json").write_text(json.dumps([
            {"item": "Flaky Login", "why": "upstream", "due": "2026-01-02T09:00"},
            {"item": "later", "why": "x", "due": "2026-01-03T09:00"}]), encoding="utf-8")
        trees = self.work.parent / ".git" / "worktrees"
        for n in range(watch.TREES_MAX):
            (trees / f"t{n}").mkdir(parents=True)
        got = watch.problems(self.work, None, NOW, ahead=(3, NOW - 7 * 3600), disk_gb=19.9)
        self.assertEqual([p[6:p.index("]")] for p in got],
                         ["verdict-0123abcd", "parked-flaky-login", "unshipped", "worktrees", "disk-low"])
        self.assertIn("19.9 GB free (< 20)", got[-1])
        self.assertNotIn("disk-low", " ".join(watch.problems(self.work, None, NOW, disk_gb=watch.DISK_GB)))
        self.assertIn("unit 2", got[0])

    def test_locks_gate_slots_waits_and_the_vault(self):
        """`lock_watch.py`: a machine lock held HOLD_MIN (`hold-`), or LOCK_HOG_MIN by no gate (`lock-hog-`); a gate
        slot held and its run unwritten SLOT_QUIET_MIN (`gate-slot<k>`); a gate part waiting WAIT_MIN (`wait-`), or
        IDLE_MIN on locks none holds (`idle-`); and `.work/vault-alert.json` (`vault`)."""
        at = lambda minutes: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(NOW - minutes * 60))
        old = lambda path, minutes: os.utime(path, (NOW - minutes * 60, NOW - minutes * 60))
        for name, who, minutes in [("e2e", "alice-run", 40), ("perf", "gate-0123abcd", 130),
                                   ("e2e2", "gate-aaaabbbb", 40), ("db", "bob", 10)]:
            (self.work / f"{name}.lock").write_text(f"{who} {at(minutes)}", encoding="utf-8")
        slots = self.work / "ci" / "gate"
        slots.mkdir()
        for k, sha, run_min in [(1, "deadbeef", 50), (2, "cafef00d", 5)]:
            (slots / f"slot{k}").write_text(f"gate-{sha} {at(50)}\npid 1", encoding="utf-8")
            (self.work / "ci" / sha).mkdir()
            (self.work / "ci" / sha / "driver.log").write_text("x", encoding="utf-8")
            old(self.work / "ci" / sha / "driver.log", run_min)
        log = self.work / "ci" / "0123abcd" / "gate.log"
        log.parent.mkdir()
        log.write_text("unit: waiting for 3 of 3 cpu slots\n"
                       "e2e: waiting for docker or docker2, held by x since 1 and y since 2\n"
                       "lint: waiting for e2e, held by alice-run since 3\n", encoding="utf-8")
        old(log, 70)
        (self.work / "vault-alert.json").write_text("{}", encoding="utf-8")
        got = watch.problems(self.work, None, NOW)
        self.assertEqual(sorted(p[6:p.index("]")] for p in got), sorted([
            "lock-hog-e2e-alice-run", "hold-perf-gate-0123abcd", "gate-slot1", "wait-0123abcd-unit",
            "idle-0123abcd-e2e", "wait-0123abcd-lint", "vault"]), got)
        self.assertIn("stop pid 1", next(p for p in got if p.startswith("WATCH[gate-slot1]")))
        seen = []
        watch.problems(self.work, None, NOW, again=lambda: seen.append(1))  # a free lock is looked at twice
        self.assertEqual(seen, [1])

    def test_the_main_tree_s_stray_change_shows_and_quiets(self):
        """`tree_watch.py`'s line comes through `problems`, so an ack quiets it as any other key."""
        repo = self.work.parent
        run = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        check=True, capture_output=True)
        run("init", "-q", "-b", "main")
        (repo / ".gitignore").write_text(".work/\n", encoding="utf-8")
        run("add", "-A")
        run("commit", "-q", "-m", "base")
        (repo / "stray.md").write_text("a lane's relative-path write\n", encoding="utf-8")
        os.utime(repo / "stray.md", (NOW - 30 * 60,) * 2)
        self.assertEqual(self.keys(kids=[]), ["main-dirty"])
        watch.put_ack(self.work, "main-dirty", "2026-01-02T12:30")
        self.assertEqual(self.keys(kids=[]), [])

    def test_an_ack_quiets_a_key_until_its_time(self):
        kids = [("ses_quiet001", "lane a", MS(80), True, None)]
        watch.put_ack(self.work, "quiet-quiet001", "2026-01-02T12:30", "a long build")
        self.assertEqual(self.keys(kids=kids), [])
        watch.put_ack(self.work, "quiet-quiet001", "2026-01-02T11:30")
        self.assertEqual(self.keys(kids=kids), ["quiet-quiet001"])
        watch.put_ack(self.work, "quiet-quiet001", None)
        self.assertEqual(watch.load_ack(self.work), {})

    def test_ack_times(self):
        for text, want in (("+90m", "2026-01-02T13:30"), ("+1d", "2026-01-03T12:00"), ("13:00", "2026-01-02T13:00"),
                           ("11:00", "2026-01-03T11:00"), ("2026-02-01 08:00", "2026-02-01T08:00")):
            with self.subTest(text=text):
                self.assertEqual(watch.parse_until(text, NOW), want)
        with self.assertRaises(ValueError):
            watch.parse_until("soon", NOW)

    def test_an_ack_of_a_counted_key_holds_till_the_count_grows(self):
        """A COUNTED key is stable and its count leads the text (a count in the key killed the ack on any change, a
        drop too); an ack holds while the count is at most the one acked, and one with no count takes the first
        count it quiets. An old-shape entry, `pins-stale-9`, reads as `pins-stale` with count 9."""
        later = "9999-01-01T00:00"
        line = lambda n: f"WATCH[pins-stale]: {n} open pin(s) a later ledger line may have settled"  # noqa: E731
        for acked, shown in [
            ({"pins-stale": later}, [0, 0, 0, 1]),                       # the first line's 9 kept: a drop stays quiet
            ({"pins-stale": {"until": later, "why": "w", "count": 8}}, [1, 0, 1, 1]),
            ({"pins-stale-9": later}, [0, 0, 0, 1]),
            ({"pins-stale-5": later, "pins-stale-9": later}, [0, 0, 0, 1]),
            ({"pins-stale-9": "2000-01-01T00:00"}, [1, 1, 1, 1]),        # run out
            ({"pins-stale": "2000-01-01T00:00"}, [1, 1, 1, 1]),
        ]:
            with self.subTest(acked=acked):
                (self.work / watch.ACK).write_text(json.dumps(acked), encoding="utf-8")
                got = [len(watch.quieted(self.work, NOW, [line(n), "WATCH[other]: 9 behind"])) - 1
                       for n in (9, 8, 9, 10)]
                self.assertEqual(got, shown)
                if acked == {"pins-stale": later}:
                    self.assertEqual(watch.load_ack(self.work), {"pins-stale": {"until": later, "count": 9}})

    def test_the_ack_command_writes_a_counted_key_bare(self):
        """`coord-watch.py ack`: `WATCH[key]:` as pasted reads as `key`; an old-shape `pins-stale-9` as `pins-stale`
        with count 9, and it drops the key's old-shape entries."""
        here = type("Beat", (), {"main_work": staticmethod(lambda: self.work)})
        for key, until, want in [
            ("pins-stale-9", "2026-01-02 14:00", {"pins-stale": {"until": "2026-01-02T14:00", "count": 9}}),
            ("WATCH[pins-stale]:", "2026-01-02T14:00", {"pins-stale": "2026-01-02T14:00"}),
            ("WATCH[quiet-quiet001]", "2026-01-02T14:00", {"quiet-quiet001": "2026-01-02T14:00"}),
            ("pins-stale", "off", {}),
        ]:
            with self.subTest(key=key):
                (self.work / watch.ACK).write_text(json.dumps({"pins-stale-4": "9999-01-01T00:00"}), encoding="utf-8")
                with mock.patch.object(watch, "beat", return_value=here), mock.patch("sys.stdout", io.StringIO()):
                    self.assertEqual(watch.main(["ack", key, until]), 0)
                got = watch.load_ack(self.work)
                self.assertEqual({k: v for k, v in got.items() if k != "pins-stale-4"}, want)
                self.assertEqual("pins-stale-4" in got, not key.startswith(("pins-stale", "WATCH[pins")))

    def test_a_context_past_its_retire_one_never_compacted_and_lessons_unfiled(self):
        """`role_ctx.watch`'s lines from the sessions' contexts (the coordinator's own fix is the owner's) and the
        counted `lessons-unfiled` from a LESSON line no lesson holds (`lessons.py`)."""
        (self.work / "coordinator-log.md").write_text("2026-01-02 10:00 LESSON visuals on the mid model\n",
                                                      encoding="utf-8")
        ctxs = {"ses_parent": (180000, 125000, 175000, "coordinator"), "ses_arch0001": (150000, 100000, 140000,
                "architect"), "ses_ok000001": (90000, 100000, 140000, "architect"), "ses_big00001": (280000, 125000,
                175000, "reviewer")}
        got = watch.problems(self.work, "ses_parent", NOW, kids=[], ctxs=ctxs)
        self.assertEqual([p[6:p.index("]")] for p in got],
                         ["retire-s_parent", "retire-arch0001", "retire-big00001", "compaction-off", "lessons-unfiled"])
        self.assertIn("tell the owner to compact this session (`/compact`)", got[0])
        self.assertIn("its next job goes to a fresh architect with a pointer brief", got[1])
        self.assertTrue(got[4].startswith("WATCH[lessons-unfiled]: 1 lessons"), got[4])
        rows = [("ses_busy0001", "t", (NOW - 86400) * 1000, True, None), ("ses_new00001", "t", (NOW - 600) * 1000,
                False, None), ("ses_old00001", "t", (NOW - watch.CTX_MIN * 60 - 60) * 1000, False, None)]
        self.assertEqual(watch.watched("ses_parent", rows, NOW), ["ses_parent", "ses_busy0001", "ses_new00001"])
        self.assertEqual((watch.watched("ses_parent", None, NOW), watch.watched(None, rows, NOW)), (["ses_parent"], []))

    def test_no_watch_key_holds_a_count(self):
        """A counted line keeps its key in COUNTED with the count first in its text; no tool puts a count in a key."""
        texts = [p.read_text(encoding="utf-8", errors="replace") for p in WORK.rglob("*.py") if "tests" not in p.parts]
        self.assertEqual([t[:60] for t in texts if re.search(r"WATCH\[[^\]\n]*\{(?:n\}|len\()", t)], [])
        made = {k for t in texts for k in re.findall(r"WATCH\[([\w-]+)\]: \{", t)}  # led by a value
        self.assertLessEqual(set(watch.COUNTED), made)  # `idle-builder`'s "3 of 4 busy" is no count: a list


if __name__ == "__main__":
    unittest.main()
