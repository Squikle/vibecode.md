"""`flow.py ready-check` (`ready_check.py`): a report's shape, a hand-numbered decision, the regate a merge of main
needs, and the quick tests, each the check its merge or gate runs, on scratch repos.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

WORK = kit_tree.WORK
spec = importlib.util.spec_from_file_location("ready_check", WORK / "ready_check.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

GOOD = ('From: `rc`; Owner 2026-01-02 19:4x: "check it first"\nRow: none\n\n## rc\n\n'
        "Try on the board: from `/home/x/proj` run `python3 tools/work/flow.py ready-check rc`\n\n"
        "| `rc` | one call says what a merge would refuse |\n")
DEC = "# Decisions\n\n| # | Decision |\n|---|---|\n| 1 | one |\n| 2 | two |\n\n## Rejected, do not try again\n"
TOKEN = "| " + "DNEW-" + "rc | a token |\n"  # split: no line of this file is a token a merge would number
CONFIG = {"docs_only": ["docs/*", "*.md"], "ready_tests": [["tests"]]}


def rmtree(path: Path) -> None:
    shutil.rmtree(path, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))


class Ready(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp)
        self.repo, self.main = self.tmp / "repo", self.tmp / "main"
        (self.main / ".work" / "rc").mkdir(parents=True)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
            self.git("config", k, v)
        git = rc.git
        rc.git = lambda *a, check=False: subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True,
                                                        text=True, encoding="utf-8", check=check)
        self.addCleanup(setattr, rc, "git", git)
        self.gated, self.exits = [], []  # merge_gate.check and exit_checks.run have their own tests: stubbed here
        for mod, name, stub in ((rc.merge_gate, "check", lambda *a, **k: self.gated.append((a, k)) or None),
                                (rc.exit_checks, "run", lambda *a: self.exits.append(a) or [])):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, stub)

    def git(self, *a) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, files: dict, msg: str) -> str:
        for rel, text in files.items():
            if text is None:  # the file deleted
                (self.repo / rel).unlink()
                continue
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def test_a_report_with_a_placeholder_fails(self):
        """`placeholder` (`cause.placeholder`): a report whose `## Suites` holds a `*_PENDING` token or nothing fails,
        so an unfinished report never reaches a reviewer; a counted one passes."""
        base = self.commit({"README.md": "x\n"}, "base")
        head = self.commit({"tools/x.py": "x\n"}, "head")
        for suites, want in [("- 4 passed\n", "PASS"), ("SUITES_PENDING\n", "FAIL report holds SUITES_PENDING"),
                             ("", "FAIL report holds empty ## Suites")]:
            with self.subTest(suites=suites):
                (self.main / ".work" / "rc" / "report.md").write_text(
                    f"From: `rc`\nRow: none\n\n## Suites\n{suites}\nREADY FOR REVIEW rc head={head}\n", encoding="utf-8")
                got = {name: (said, fix) for name, said, fix in rc.checks("rc", head, base, None, self.main)}
                self.assertEqual(got["placeholder"], (want, "finish the report; the READY line is written last"))

    def test_a_spaced_or_em_dash_path_is_one_file_of_the_diff(self):
        """ship-split-paths: `checks` cut `git diff --name-only` with `.split()`, so a path with a space was several
        files and an em-dash path a quoted one; read with `-z`, one path per NUL, in a project whose own folder has a
        space and an em dash, each is one file."""
        self.repo = self.tmp / "a project — x"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
            self.git("config", k, v)
        base = self.commit({"README.md": "x\n"}, "base")
        self.git("checkout", "-q", "-b", "rc")
        spaced = ["docs/How it works/a note.md", "docs/a — b.md"]
        head = self.commit({p: p for p in spaced}, "spaced")
        got = {name: said for name, said, _ in rc.checks("rc", head, base, None, self.main)}
        self.assertEqual(got["diff"], f"PASS {len(spaced)} files")

    def test_the_report_checks_name_what_a_merge_refuses(self):
        for report, fails in [
            (GOOD, set()),
            (GOOD.replace('`rc`; Owner 2026-01-02', 'Owner, 2026-01-02'), set()),      # a dated quote alone
            (GOOD.replace('`rc`; Owner 2026-01-02 19:4x: "check it first"', 'Owner (paraphrase)'), {"from"}),
            ("## rc\n\n" + GOOD, {"from", "row"}),                                    # a title on top
            (GOOD.replace("Row: none", "Row: 412").replace("| `rc` |", "rc:"), {"row-line"}),
            (GOOD.replace("Row: none", "Row: 412"), set()),
            (GOOD.replace("Row: none\n", ""), {"row"}),
            (GOOD.replace("Try on the board:", "Base `ca4acea`. Try on the board:"), {"try", "try-lines"}),
            (GOOD + "A `Try on the board:` mid-line in backticks is prose.\n", set()),
            (GOOD.replace("from `/home/x/proj` run", "run"), {"integrate-try"}),     # RELATIVE TRY
        ]:
            with self.subTest(report=report[:60], fails=fails):
                got = rc.report_checks("rc", report, self.main)
                self.assertEqual({name for name, why, _ in got if why}, fails, got)
                self.assertEqual([n for n, *_ in got], ["from", "row", "row-line", "try", "try-lines", "integrate-try"])

    def test_checks_read_the_heads_diff_from_its_base_and_ask_for_their_settings(self):
        """A head in its base FAILs `diff`; no report FAILs `report`; no tree FAILs `tests`; a config with no
        `ready_tests` FAILs `tests` with the key to set (a missing setting never passes silently)."""
        base = self.commit({"tools/ci/ci.json": json.dumps(CONFIG)}, "base")
        head = self.commit({"src/a.py": "x\n"}, "head")
        bare = self.commit({"tools/ci/ci.json": "{}"}, "no ready_tests")
        (self.main / ".work" / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
        for at, since, tree, fails in [(head, base, None, {"tests"}), (head, head, None, {"diff", "tests"}),
                                       (bare, base, self.repo, {"tests", "existing-tests"})]:  # ci.json edited
            with self.subTest(at=at[:7], since=since[:7], tree=tree):
                got = {name: said for name, said, _ in rc.checks("rc", at, since, tree, self.main)}
                self.assertEqual({n for n, s in got.items() if s.startswith("FAIL")}, fails, got)
                self.assertIn("no worktree" if tree is None else "no `ready_tests`", got["tests"])
        (self.main / ".work" / "rc" / "report.md").unlink()
        got = {name: said for name, said, _ in rc.checks("rc", head, base, None, self.main)}
        self.assertTrue(got["report"].startswith("FAIL no "), got)

    def test_the_tree_s_quick_tests_and_its_dirt(self):
        base = self.commit({"tools/ci/ci.json": json.dumps(CONFIG)}, "base")
        head = self.commit({"src/a.py": "x\n"}, "head")
        ran, real = [], rc.run_tests
        self.addCleanup(setattr, rc, "run_tests", real)
        for red, dirt, fails in [("", False, set()), ("FAIL: test_x", False, {"tests"}), ("", True, {"tree"})]:
            with self.subTest(red=red, dirt=dirt):
                rc.run_tests = lambda tree, args: ran.append(args) or (red, "" if red else "tests 3 tests: OK")
                if dirt:
                    (self.repo / "src" / "a.py").write_text("y\n", encoding="utf-8")
                got = {name: said for name, said, _ in rc.checks("rc", head, base, self.repo, self.main)}
                self.assertEqual({n for n, s in got.items() if s.startswith("FAIL") and n != "report"}, fails, got)
        self.assertEqual(ran, [["tests"]] * 3)

    def test_a_hand_numbered_decision_fails(self):
        """Two lanes wrote one number by hand; the second clashed at its merge: a numbered DECISIONS row the head adds
        over its fork from main (`git merge-base main <head>`, whatever the base says) fails; `| DNEW-<branch> |`
        passes, and a row reworded keeps its number."""
        for lane, main, fails in [
            (TOKEN, None, ""),
            ("| 3 | by hand |\n", None, "adds row 3 by hand (its fork's last: 2)"),
            ("| 2 | again |\n", None, "adds row 2 by hand (its fork's last: 2)"),   # a number main has: a clash
            ("", None, ""),
            (TOKEN, "| 3 | main's |\n", ""),  # main merged into the branch: main's 3 is no hand row
        ]:
            with self.subTest(lane=lane, main=main):
                self.tearDown_repo()
                base = self.commit({"docs/DECISIONS.md": DEC}, "base")
                self.git("checkout", "-q", "-b", "rc")
                head = self.commit({"docs/DECISIONS.md": DEC.replace("| 2 | two |\n", "| 2 | two, reworded |\n" + lane)},
                                   "lane")
                if main:
                    self.git("checkout", "-q", "main")
                    self.commit({"docs/DECISIONS.md": DEC.replace("| 2 | two |\n", "| 2 | two |\n" + main)}, "main's")
                    self.git("checkout", "-q", "rc")
                    self.git("merge", "-q", "-X", "theirs", "main", "-m", "merge main")
                    head = self.git("rev-parse", "HEAD")
                got = {name: said for name, said, _ in rc.checks("rc", head, base, None, self.main)}
                self.assertEqual(got["decisions"], f"FAIL docs/DECISIONS.md {fails}" if fails else "PASS", got)

    def tearDown_repo(self):
        """A fresh repo in place for the next subtest."""
        rmtree(self.repo)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
            self.git("config", k, v)

    def test_ready_check_says_whether_main_since_the_gated_base_needs_a_regate(self):
        """A gated head merges as is when main since its gate's base (`since` of `.work/ci/<sha8>.json`) touched only
        `docs_only` files (`tools/ci/ci.json`) the branch's own diff does not touch (a doc both touch shares its
        budget); else OWED AT MERGE, the merge's one gate; TODO with no whole gate."""
        for main_files, mine, gated, said in [
            (["docs/x.md", "README.md"], ["src/a.py"], True, "PASS main since the gated base"),
            ([], ["src/a.py"], True, "PASS main since the gated base"),
            (["src/b.py", "docs/x.md"], ["src/a.py"], True, "OWED AT MERGE: main since the gated base"),
            (["docs/x.md"], ["docs/x.md"], True, "OWED AT MERGE: main since the gated base"),
            (["docs/x.md"], ["src/a.py"], False, "TODO no whole gate of"),
        ]:
            with self.subTest(main_files=main_files, mine=mine, gated=gated):
                self.tearDown_repo()
                shutil.rmtree(self.main / ".work" / "ci", ignore_errors=True)
                base = self.commit({"seed.txt": "x\n"}, "base")
                self.git("checkout", "-q", "-b", "rc")
                head = self.commit({"src/a.py": "x\n"}, "lane")
                self.git("checkout", "-q", "main")
                self.commit({f: "x\n" for f in main_files}, "main moves")
                if gated:
                    (self.main / ".work" / "ci").mkdir(parents=True)
                    (self.main / ".work" / "ci" / f"{head[:8]}.json").write_text(json.dumps({"since": base}),
                                                                                 encoding="utf-8")
                got = rc.regate(head, self.main, mine, CONFIG["docs_only"])
                self.assertTrue(got.startswith(said), got)
                self.assertEqual("no regate needed" in got, got.startswith("PASS"), got)
                self.assertEqual("the merge gates once" in got, said.startswith("OWED"), got)
                said_, fix = next((s, f) for n, s, f in rc.checks("rc", head, base, None, self.main) if n == "regate")
                self.assertEqual(fix.startswith("none for the lane"), said_.startswith("OWED"), fix)  # no regate asked

    def test_a_head_holding_main_regates_from_its_fork(self):
        """A gate's `--base` behind main, the head holding main: main's files up to the head's fork are in the gated
        head itself, so they ask no regate; a file main changed after the fork does."""
        base = self.commit({"seed.txt": "x\n"}, "base")
        self.commit({"src/b.py": "x\n"}, "main moves")
        self.git("checkout", "-q", "-b", "rc", base)
        self.commit({"src/a.py": "x\n"}, "lane")
        self.git("merge", "-q", "main", "-m", "merge main")
        head = self.git("rev-parse", "HEAD")
        (self.main / ".work" / "ci").mkdir(parents=True)
        (self.main / ".work" / "ci" / f"{head[:8]}.json").write_text(json.dumps({"since": base}), encoding="utf-8")
        self.git("checkout", "-q", "main")
        self.assertTrue(rc.regate(head, self.main, ["src/a.py"], ["docs/*"]).startswith("PASS"))
        self.commit({"src/c.py": "x\n"}, "main moves again")
        self.assertIn("(src/c.py)", rc.regate(head, self.main, ["src/a.py"], ["docs/*"]))

    def test_a_conflict_with_main_fails_unless_integrate_settles_it(self):
        """integrate.py's CONFLICTS LEFT before the merge: `git merge-tree` of main and the head; a file it keeps
        main's side of (`SHARED`) or DECISIONS that `merge_text.dec_union` settles passes."""
        for path, ours, theirs, said in [
            ("src/a.py", "main\n", "lane\n", "FAIL 1 file(s) conflict with main: src/a.py"),
            ("docs/HANDOVER.md", "main\n", "lane\n", "PASS"),
            ("docs/DECISIONS.md", DEC + "| 3 | main's |\n", DEC + TOKEN, "PASS"),
            ("src/a.py", "x\n", "x\n", "PASS"),
        ]:
            with self.subTest(path=path, ours=ours):
                self.tearDown_repo()
                base = self.commit({path: DEC if path.endswith("DECISIONS.md") else "x\n"}, "base")
                self.git("checkout", "-q", "-b", "rc")
                head = self.commit({path: theirs}, "lane")
                self.git("checkout", "-q", "main")
                self.commit({path: ours}, "main's")
                root = rc.ROOT
                rc.ROOT = self.repo
                try:
                    self.assertEqual(rc.conflicts(head), said)
                    got = {name: s for name, s, _ in rc.checks("rc", head, base, None, self.main)}
                finally:
                    rc.ROOT = root
                self.assertEqual(got["conflicts"], said)

    def test_the_gate_and_the_exit_checks_run_on_the_head(self):
        """`merge_gate.check` against main (integrate.py's NO GATE ON HEAD; a gate still running is a TODO), and the
        exit checks (`exit_checks.run`) on the report and the `--brief`, only when a report is there."""
        base = self.commit({"tools/ci/ci.json": json.dumps(CONFIG)}, "base")
        head = self.commit({"src/a.py": "x\n"}, "head")
        brief = self.tmp / "brief.md"
        got = {name: said for name, said, _ in rc.checks("rc", head, base, None, self.main, brief)}
        self.assertEqual((got["gate"], self.exits), ("PASS", []))
        (args, kw), = self.gated
        self.assertEqual((args[1:], kw), ((str(self.main / ".work" / "ci"), head), {"main": "main"}))
        (self.main / ".work" / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
        for why, said in [("GATE NOT DONE: running", "TODO GATE NOT DONE: running"),
                          ("NO GATE ON HEAD x: no gate at all", "FAIL NO GATE ON HEAD x: no gate at all")]:
            rc.merge_gate.check = lambda *a, **k: why
            rc.exit_checks.run = lambda *a: self.exits.append(a) or [("siblings", "WARN a hit", "fix")]
            got = {name: s for name, s, _ in rc.checks("rc", head, base, None, self.main, brief)}
            self.assertEqual((got["gate"], got["siblings"]), (said, "WARN a hit"))
        self.assertEqual(self.exits[-1], (rc.git, "rc", head, base, None, self.main, GOOD, brief))

    def test_the_tree_s_dirt_names_a_spaced_path_as_written(self):
        """`git status -z`: a path with a space is named as written, not quoted (quoted-paths-4)."""
        self.commit({"tools/ci/ci.json": json.dumps(CONFIG), "src/a b.py": "x\n"}, "base")
        (self.repo / "src" / "a b.py").write_text("y\n", encoding="utf-8")
        self.assertEqual(rc.dirty(self.repo), [" M src/a b.py"])

    def test_the_command_prints_each_check_and_exits_by_them(self):
        """`flow.py ready-check <id>`: one line per check, a fix under each FAIL, the last line its verdict."""
        self.commit({"tools/ci/ci.json": json.dumps(CONFIG)}, "base")
        self.git("checkout", "-q", "-b", "rc")
        self.commit({"src/a.py": "x\n"}, "head")
        self.git("checkout", "-q", "main")
        root = rc.ROOT
        rc.ROOT = self.repo
        self.addCleanup(setattr, rc, "ROOT", root)
        (self.repo / ".work" / "rc").mkdir(parents=True)
        (self.repo / ".work" / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
        out = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout  # git is there
        self.assertTrue(out)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = rc.main(["rc"])
        lines = buf.getvalue().splitlines()
        self.assertEqual(code, 1, lines)  # no worktree at the head: `tests` FAILs
        self.assertTrue(lines[0].startswith("READY-CHECK rc head="), lines)
        self.assertTrue(any(line.startswith("FAIL tests") for line in lines), lines)
        self.assertTrue(lines[-1].startswith("READY-CHECK rc FAIL 1"), lines)
        self.assertEqual(rc.main(["--nope"]), 2)

    def test_a_move_of_main_owes_the_merge_s_gate_not_the_lane_s(self):
        """A move of main under a gated head is OWED AT MERGE, a pass: the merge gates once, the lane's READY stands on
        its gate (the `--ready` refusal of a regate TODO is gone, `main` refuses the flag). Only a FAIL fails."""
        owed = ("OWED AT MERGE: main since the gated base 3cd118c8 touches 17 file(s) the gate tests (a); the merge "
                "gates once")
        for said, code in (("PASS fine", 0), ("FAIL red", 1), (owed, 0),
                           ("TODO no whole gate of 3cd118c8 with a base (x): gate it, then rerun", 0)):
            with self.subTest(said=said[:20]):
                self.assertEqual(rc.verdict([("regate", said, "fix")]), code)
                out = io.StringIO()
                with mock.patch.object(rc, "git", lambda *a, **k: subprocess.CompletedProcess(a, 0, "a" * 40, "")), \
                        mock.patch.object(rc, "tree_at", lambda head: None), \
                        mock.patch.object(rc, "checks", lambda *a: [("regate", said, "fix")]), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(rc.main(["rc", "--head", "h", "--base", "b"]), code)
                    self.assertEqual(rc.main(["rc", "--head", "h", "--base", "b", "--ready"]), 2)  # the flag is gone
                self.assertEqual("OWED AT MERGE 1" in out.getvalue(), said.startswith("OWED"), out.getvalue())

    def test_non_python_project_uses_green_gate_for_tests_item(self):
        """A non-Python project (empty ready_tests, or non-Python commands) with configured gate parts satisfies
        `tests` via its green gate on the head; without a green gate or with no gate parts it still FAILs."""
        vitest_parts = [{"name": "types", "cmd": "npx --no tsc --noEmit"}, {"name": "unit", "cmd": "npx --no vitest run"}]
        base = self.commit({"README.md": "x\n"}, "base")
        (self.main / ".work" / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
        for label, cfg, gate_res, want_prefix, want_word in [
            ("empty ready_tests + green gate", {"ready_tests": [], "parts": vitest_parts},
             {"sha": None, "verdict": "GREEN", "mode": "auto", "parts": [{"name": "types"}, {"name": "unit"}]},
             "PASS ", "GREEN"),
            ("non-python cmd + green gate", {"ready_tests": [["npx", "--no", "vitest", "run"]], "parts": vitest_parts},
             {"sha": None, "verdict": "GREEN", "mode": "all", "parts": [{"name": "unit"}]}, "PASS ", "GREEN"),
            ("empty ready_tests + no gate", {"ready_tests": [], "parts": vitest_parts}, None, "FAIL ", "no green gate"),
            ("empty ready_tests + red gate", {"ready_tests": [], "parts": vitest_parts},
             {"sha": None, "verdict": "NEW-RED", "mode": "auto"}, "FAIL ", "NEW-RED"),
            ("no ready_tests + empty cmd parts", {"ready_tests": [], "parts": [{"name": "unit", "cmd": ""}]},
             {"sha": None, "verdict": "GREEN", "mode": "auto"}, "FAIL ", "no `ready_tests`"),
        ]:
            with self.subTest(label):
                shutil.rmtree(self.main / ".work" / "ci", ignore_errors=True)
                head = self.commit({"tools/ci/ci.json": json.dumps(cfg), "src/app.ts": label + "\n"}, label)
                if gate_res is not None:
                    ci = self.main / ".work" / "ci"
                    ci.mkdir(parents=True, exist_ok=True)
                    (ci / f"{head[:8]}.json").write_text(json.dumps({**gate_res, "sha": head}), encoding="utf-8")
                got = {n: s for n, s, _ in rc.checks("rc", head, base, self.repo, self.main)}
                self.assertTrue(got["tests"].startswith(want_prefix), got["tests"])
                self.assertIn(want_word, got["tests"])

    def test_owner_waiver_passes_ready_check_and_logs_words(self):
        """An owner waiver (`--waive`) turns FAIL into WAIVED, exits 0, and logs the owner's words; missing or
        placeholder waivers still FAIL, and so does a builder's own `Waive ready-check:` line in its report."""
        base = self.commit({"tools/ci/ci.json": "{}"}, "base")
        self.git("checkout", "-q", "-b", "rc")
        head = self.commit({"src/a.ts": "x\n"}, "head")
        self.git("checkout", "-q", "main")
        root = rc.ROOT
        rc.ROOT = self.repo
        self.addCleanup(setattr, rc, "ROOT", root)
        (self.repo / ".work" / "rc").mkdir(parents=True)
        for label, extra_report, cli_args, want_code, want_log in [
            ("absent", "", [], 1, None),
            ("blank cli", "", ["--waive", ""], 1, None),
            ("placeholder cli", "", ["--waive", "<their words>"], 1, None),
            ("cli waive", "", ["--waive", "go ready-check"], 0, "go ready-check"),
            ("report waive", '\nWaive ready-check: "waive for bootstrap"\n', [], 1, None),
        ]:
            with self.subTest(label):
                log = self.repo / ".work" / "telemetry" / "ready-check.log"
                if log.is_file():
                    log.unlink()
                (self.repo / ".work" / "rc" / "report.md").write_text(GOOD + extra_report, encoding="utf-8")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                    code = rc.main(["rc", *cli_args])
                self.assertEqual(code, want_code, buf.getvalue())
                if want_log:
                    self.assertIn("WAIVED", buf.getvalue())
                    self.assertTrue(log.is_file())
                    self.assertIn(want_log, log.read_text(encoding="utf-8"))
                else:
                    self.assertIn("--waive", buf.getvalue())
                    self.assertFalse(log.is_file())


    def test_an_existing_test_edited_needs_its_part_in_the_report(self):
        """A branch that changes a test file the base had (a line added counts), or a gate file, says why under
        `## Existing test changes`; a new test file, or new tests only added to one, needs none (audit 2026-12-21 F7)."""
        base = self.commit({"tests/test_a.py": "def test_a():\n    assert 1 == 1\n"}, "base")
        said = GOOD + "\n## Existing test changes\n\n- `tests/test_a.py::test_a`: the spec's new bound\n"
        for label, files, report, want in [
            ("a new test file", {"tests/test_b.py": "def test_b():\n    assert 2\n"}, GOOD, "PASS"),
            ("a test added to an existing file",
             {"tests/test_a.py": "def test_a():\n    assert 1 == 1\n\n\ndef test_b():\n    assert 2\n"}, GOOD,
             "PASS"),
            ("edited", {"tests/test_a.py": "def test_a():\n    assert 1\n"}, GOOD,
             "FAIL the branch edits tests/test_a.py and its report's `## Existing test changes` part does not name"),
            ("edited, said why", {}, said, "PASS"),
            ("a heading, no line", {}, GOOD + "\n## Existing test changes\n\n## Next\n", "FAIL the branch edits"),
            ("ci.json edited", {"tools/ci/ci.json": "{}"}, GOOD, "FAIL the branch edits tests/test_a.py, tools/ci/ci.json"),
        ]:
            with self.subTest(label):
                head = self.commit(files, label)
                (self.main / ".work" / "rc" / "report.md").write_text(report, encoding="utf-8")
                got = {n: s for n, s, _ in rc.checks("rc", head, base, self.repo, self.main)}
                self.assertTrue(got["existing-tests"].startswith(want), got["existing-tests"])

    def test_a_waiver_never_waives_a_check_a_merge_refuses_a_test_by(self):
        """A skip added, a gate list edited, a test gone, an existing test weakened or edited unexplained each FAIL as
        the merge refuses them, and stay FAIL under `--waive`: only the coordinator's integrate.py flag or the report's
        part lets one through. The other FAIL rows of the same run still turn WAIVED."""
        test = "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(len(\"a\"), 1)\n"
        base = self.commit({"tests/test_a.py": test, "tools/ci/known-reds.json": "{}"}, "base")
        for label, files, row, want in [
            ("skip added", {"tests/test_a.py": test.replace("    def test_a", "    @unittest.skip('red')\n    def test_a")},
             "test-skip", "FAIL TEST SKIP ADDED: tests/test_a.py"),
            ("gate list edited", {"tools/ci/known-reds.json": '{"x": 1}'}, "gate-lists",
             "FAIL GATE LISTS: the branch edits tools/ci/known-reds.json"),
            ("test gone", {"tests/test_a.py": test.replace("test_a(", "check_a(")}, "test-gone", "FAIL TEST GONE: test_a"),
            ("existing weakened", {"tests/test_a.py": test.replace("self.assertEqual(len(\"a\"), 1)", "pass")},
             "test-weakened", "FAIL EXISTING TESTS WEAKENED: tests/test_a.py::A.test_a"),
            # m3 review MF2: a renamed test file reached no row (`git diff` without `--no-renames`)
            ("renamed, emptied", {"tests/test_a.py": None, "tests/test_a2.py": test.replace(
                "self.assertEqual(len(\"a\"), 1)", "pass")}, "test-weakened", "FAIL EXISTING TESTS WEAKENED"),
            ("renamed out of the pattern", {"tests/test_a.py": None, "a_checks.py": test}, "test-gone",
             "FAIL TEST GONE"),
            ("existing edited", {"tests/test_a.py": test.replace(", 1)", ", 1 or 2)")}, "existing-tests",
             "FAIL the branch edits tests/test_a.py"),
        ]:
            with self.subTest(label):
                self.git("checkout", "-q", "-B", "rc", base)
                head = self.commit(files, label)
                (self.main / ".work" / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
                rows = rc.checks("rc", head, base, None, self.main, waive="go ready-check")
                got = {n: s for n, s, _ in rows}
                self.assertTrue(got[row].startswith(want), got[row])
                self.assertTrue(got["tests"].startswith("WAIVED"), got["tests"])  # no worktree: waived as before
                self.assertEqual(rc.verdict(rows), 1)


class ReadyLine(unittest.TestCase):
    """`flow.py ready` (`ready_write.py`): a tool writes the done line `ready.py` reads, last in the report and once,
    only after `ready-check` passed (briefs that named another shape, `READY <id> kit=<sha>`, raised false alarms)."""

    def test_the_line_goes_last_once_and_only_after_ready_check(self):
        spec = importlib.util.spec_from_file_location("ready_write", WORK / "ready_write.py")
        rw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rw)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        for case, check_rc, code in (("written", 0, 0), ("last already", 0, 0), ("ready-check failed", 1, 1),
                                     ("base not under head", 0, 1), ("no report", 0, 1), ("usage", 0, 2)):
            with self.subTest(case):
                tmp = Path(tempfile.mkdtemp())
                self.addCleanup(rmtree, tmp)
                repo, work = tmp / "repo", tmp / "main" / ".work"
                repo.mkdir()
                git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                                                 "-c", "commit.gpgsign=false", *a], env=env, capture_output=True,
                                                text=True, check=True).stdout.strip()  # noqa: E731
                git("init", "-q")
                for i in (0, 1):
                    git("commit", "-q", "--allow-empty", "-m", f"c{i}")
                b, h = git("log", "--reverse", "--format=%H").split()
                line = f"READY FOR REVIEW rc base={b[:12]} head={h[:12]}"
                report = GOOD + (f"\n{line}\n" if case == "last already" else "")
                (work / ("." if case == "no report" else "rc")).mkdir(parents=True, exist_ok=True)
                if case != "no report":
                    (work / "rc" / "report.md").write_text(report, encoding="utf-8")
                argv = {"usage": [f"head={h}"], "base not under head": [f"base={h}", f"head={b}"]}.get(
                    case, [f"base={b[:9]}", f"head={h[:9]}"])
                checked, out = [], io.StringIO()
                with mock.patch.object(rw, "ROOT", repo), \
                        mock.patch.object(rw.ready_check, "main", lambda a: checked.append(a) or check_rc), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(rw.main(["rc", *argv], work=work), code)
                if case == "no report":
                    continue
                text = (work / "rc" / "report.md").read_text(encoding="utf-8")
                if code:
                    self.assertEqual((text, out.getvalue()), (report, ""))  # nothing written, nothing printed
                    continue
                self.assertEqual(checked, [["rc", "--head", h[:12], "--base", b[:12]]])
                self.assertEqual((out.getvalue().strip(), text.count(line), text.rstrip().splitlines()[-1]),
                                 (line, 1, line))
                self.assertEqual(rw.ready.ready_line(text)[0].strip(), line)

    def test_ready_forwards_owner_waiver_to_ready_check(self):
        spec = importlib.util.spec_from_file_location("ready_write", WORK / "ready_write.py")
        rw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rw)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, tmp)
        repo, work = tmp / "repo", tmp / "main" / ".work"
        repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                                         "-c", "commit.gpgsign=false", *a], env=env, capture_output=True,
                                        text=True, check=True).stdout.strip()  # noqa: E731
        git("init", "-q")
        for i in (0, 1):
            git("commit", "-q", "--allow-empty", "-m", f"c{i}")
        b, h = git("log", "--reverse", "--format=%H").split()
        (work / "rc").mkdir(parents=True)
        (work / "rc" / "report.md").write_text(GOOD, encoding="utf-8")
        checked, out = [], io.StringIO()
        with mock.patch.object(rw, "ROOT", repo), \
                mock.patch.object(rw.ready_check, "main", lambda a: checked.append(a) or 0), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rw.main(["rc", f"base={b[:9]}", f"head={h[:9]}", "--waive", "go ready"], work=work), 0)
            self.assertEqual(rw.main(["rc", f"base={b[:9]}", f"head={h[:9]}", "--nope"], work=work), 2)
        self.assertEqual(checked, [["rc", "--head", h[:12], "--base", b[:12], "--waive", "go ready"]])


if __name__ == "__main__":
    unittest.main()
