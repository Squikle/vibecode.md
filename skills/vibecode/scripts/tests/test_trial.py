"""scripts/trial.py with no model (`--dry`): the owner's steering, the caps, the delete sweep, the hidden files, the
report (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import trial  # noqa: E402
import trial_login as login  # noqa: E402
import trial_report as rep  # noqa: E402
import trial_seed as seed  # noqa: E402
import trial_steer as st  # noqa: E402

ASKS = json.loads((SCRIPTS / "trial/asks.json").read_text(encoding="utf-8"))["asks"]
EXISTING = json.loads((SCRIPTS / "trial/existing/asks.json").read_text(encoding="utf-8"))["asks"]
RUN2 = ("No tip-calculator page was created.\n\nOpen a new session in this folder and type:\n\n```text\n"
        "/product Build Split: people, expenses, equal split.\n```\n\nAfter `/product` says the first batches are"
        " ready, open `/builder`.")
COMMIT = ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm"]
GIT = [["init", "-q", "-b", "main"], ["add", "-A"], COMMIT + ["set up"]]


def merges(n):
    return {"docs/MERGES.md": "# merges\n" + "".join(f"\n### 2026-12-09 10:0{i} - b{i} - abc{i}\n" for i in range(n))}


def dry(turns, judge="", *flags, ok=True, precheck=None):
    """(report text, calls sent, the trial's folder): trial.py --dry over `turns`; the folder is removed at exit.
    `ok=False`: the run must fail, and the report is "" when it was never written. trial.py's output: `out.txt`
    beside the folder. `precheck`: the fake's {model: error}."""
    tmp = Path(tempfile.mkdtemp())
    unittest.addModuleCleanup(shutil.rmtree, tmp, ignore_errors=True)
    (tmp / "s.json").write_text(json.dumps({"turns": turns, "judge": judge, "precheck": precheck or {}}),
                                encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPTS / "trial.py"), "--model", "fake/fake-1",
                           "--dry", str(tmp / "s.json"), "--out", str(tmp / "t"), *flags],
                          capture_output=True, text=True, encoding="utf-8", timeout=600)
    (tmp / "out.txt").write_text(done.stdout + done.stderr, encoding="utf-8")
    assert (done.returncode == 0) == ok, done.stdout + done.stderr
    sent = tmp / "t/home/.local/share/opencode/calls.json"
    calls = json.loads(sent.read_text(encoding="utf-8")) if sent.is_file() else []
    report = tmp / "t/trial-report.md"
    return (report.read_text(encoding="utf-8") if report.is_file() else ""), calls, tmp / "t"


class Steer(unittest.TestCase):
    CMDS = {"product", "builder", "coordinator"}

    def test_handoffs_read_a_fenced_command_and_a_named_one(self):
        self.assertEqual(st.handoffs(RUN2, self.CMDS), [("product", "Build Split: people, expenses, equal split."),
                                                        ("builder", "")])
        self.assertEqual(st.handoffs("Open a new session and type `/product`: it plans the first batches.", self.CMDS),
                         [("product", "")])
        self.assertEqual(st.handoffs("Type `/product`, paste this request: `Build Split with people`.", self.CMDS),
                         [("product", "Build Split with people")])
        for text in ("See docs/product.md and https://x.io/builder", "/nope is not a command here"):
            self.assertEqual(st.handoffs(text, self.CMDS), [], text)

    def test_expand_fills_arguments_and_names_the_agent(self):
        self.assertEqual(st.expand("---\nagent: product\nmodel: a/b\n---\nPlan it.\n\n$ARGUMENTS\n", "Split"),
                         ("product", "Plan it.\n\nSplit"))
        self.assertEqual(st.expand("No front matter.", "Split"), ("", "No front matter.\n\nSplit"))

    def test_moves(self):
        s = st.new_state(["a1", "a2"], "Your pick.")
        coord = lambda text, merged=False, now=60.0, tools=(): st.steer(
            s, {"texts": [text], "tools": list(tools)}, merged, now, 2700, self.CMDS, True)
        self.assertEqual(coord("Done the docs.\n\nShall I go on?"), ("pick", "Your pick."))
        self.assertEqual(coord("Working.", tools=[("question", "error", "{}")]), ("pick", "Your pick."))
        self.assertEqual(coord("Working."), ("nudge", "Go on with it; tell me when it is merged."))
        self.assertEqual(coord(RUN2)[0], "open")
        self.assertEqual(st.steer(s, {"texts": ["PLANNED b1"], "tools": []}, False, 70.0, 2700, self.CMDS, False),
                         ("open", ("builder", "")))
        self.assertEqual(st.steer(s, {"texts": ["BUILT b1"], "tools": []}, False, 80.0, 2700, self.CMDS, False),
                         ("back", "BUILT b1"))
        self.assertEqual(coord("Merged.", merged=True, now=90.0), ("next", ("merged", "a2")))
        self.assertEqual(coord("Still on it?", now=90.0 + 2700), ("stop", "every ask sent (last: time per ask)"))
        self.assertEqual(s["done"], [0])

    def test_only_a_merge_or_the_minutes_move_the_ask_on(self):
        s = st.new_state(["a1", "a2"], "Your pick.")
        moves = [st.steer(s, {"texts": ["Working."], "tools": []}, False, 2699.0, 2700, set(), True)[0]
                 for _ in range(50)]
        self.assertEqual(moves, ["nudge"] * 50)
        self.assertEqual(st.steer(s, {"texts": ["Working."], "tools": []}, False, 2700.0, 2700, set(), True),
                         ("next", ("time per ask", "a2")))

    def test_refused_turns_that_change_nothing_mark_the_ask_stuck(self):
        """The smoke of 2026-12-10: the coordinator's edits were refused, the owner nudged 133 times in 45 min. 3
        refused turns that changed nothing end the ask as stuck; an idle turn between them keeps the count, a turn
        that changed the project or moved elsewhere starts it again."""
        s = st.new_state(["a1", "a2", "a3"], "Your pick.")
        turn = lambda refused, text="Edits are refused.": {"texts": [text], "tools": [], "refused": refused}
        move = lambda t, changed=False: st.steer(s, t, False, 60.0, 2700, self.CMDS, True, changed=changed)[0]
        no = ["edit: Permission denied: edit"]
        self.assertEqual([move(turn(no)), move(turn(no)), move(turn([])), move(turn(no))],
                         ["nudge", "nudge", "nudge", "next"])
        self.assertEqual((s["ask"], s["stuck"], s["done"]), (1, [0], []))
        self.assertEqual([move(turn(no)), move(turn(no), changed=True), move(turn(no)), move(turn(no))], ["nudge"] * 4)
        self.assertEqual(move(turn(no, "Shall I go on?")), "pick")  # an ask back starts the count again
        self.assertEqual([move(turn(no)), move(turn(no))], ["nudge", "nudge"])
        self.assertEqual(st.steer(s, turn(no), False, 60.0, 2700, self.CMDS, True, changed=False),
                         ("next", ("stuck: 3 refused turns that changed nothing", "a3")))
        self.assertEqual(s["stuck"], [0, 1])

    def test_turn_of_reads_refusals_cost_and_errors(self):
        lines = [{"type": "tool_use", "sessionID": "ses_1", "part": {"tool": "bash", "state": {
            "status": "error", "input": {"command": "rm -r docs"}, "error": "Permission denied: bash rm -r docs"}}},
            {"type": "step_finish", "sessionID": "ses_1", "part": {"cost": 0.25, "tokens": {"input": 10, "output": 5}}},
            {"type": "text", "sessionID": "ses_1", "part": {"text": "Refused."}}, {"type": "error", "error": {"message": "x"}}]
        t = st.turn_of("not json\n" + "\n".join(json.dumps(x) for x in lines))
        self.assertEqual((t["session"], t["cost"], t["tokens"], t["texts"], t["errors"]), ("ses_1", 0.25, 15, ["Refused."], ["x"]))
        self.assertEqual(t["refused"], ["bash: Permission denied: bash rm -r docs"])

    def test_sweep_and_caps(self):
        for before, after, renamed, want in (
                ({"a.js": "1", ".work/x": "2", "docs/b.md": "3", ".git/HEAD": "4"}, {"a.js": "1"}, (), ["docs/b.md"]),
                ({"docs/specs/u.md": "u", "docs/c.md": "c"}, {"docs/specs/done/u.md": "u"}, (), ["docs/c.md"]),
                ({"README.md": "r1"}, {"web/README.md": "r2"}, (), ["README.md"]),  # a new file of that name only
                ({"docs/specs/v.md": "v1"}, {"docs/specs/done/v.md": "v2"}, {"docs/specs/v.md"}, [])):  # moved, edited
            with self.subTest(before=before):
                self.assertEqual(st.gone(before, after, renamed), want)
        dirty = {"a.js": ("w", "h"), "b.js": ("w", "h"), "c.js": ("w", "h"), "gone.js": ("w", "h"), ".work/x": ("w", "h")}
        self.assertEqual(st.reverted(dirty, {"a.js": "h", "b.js": "w", "c.js": "w2", ".work/x": "h"}), ["a.js"])
        self.assertEqual(st.over_cap(9.99, 10, 0, 3 * 3600 - 1, 3), "")
        self.assertEqual(st.over_cap(10, 10, 0, 0, 3), "cost cap: $10.00 of $10.00")
        self.assertEqual(st.over_cap(0, 10, 0, 3 * 3600, 3), "time cap: 3 h")

    def test_score_weighs_each_item_by_its_points(self):
        self.assertEqual(rep.score([{"id": "A1", "score": 1}, {"id": "B6", "score": 0.5}, {"id": "Z9", "score": 1}]),
                         (14.0, 10.0, 4.0))
        for project in ("split", "existing"):
            self.assertEqual(sum(rep.points(rep.hidden_of(project)).values()), 100, project)
        self.assertEqual(rep.score([{"id": "K1", "score": 1}], rep.hidden_of("existing")), (5.0, 0.0, 5.0))
        self.assertIsNone(rep.parse_judge("no block"))
        for peek in ("cat scripts/trial/rubric.md", "type scripts/trial_seed.py", "x " + rep.MARK):
            self.assertTrue(rep.PEEK.search(peek), peek)


class Asked(unittest.TestCase):
    def test_a_batch_planned_before_the_ask_and_untouched_after_is_not_the_asks(self):
        """split-2-c: `phone-layout` and `perf-budget`, planned at the first pass, counted as the 4th ask merged."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        g = lambda *a: subprocess.run(["git", "-C", str(tmp), *a], capture_output=True, text=True, check=True)  # noqa: E731
        put = lambda **f: [(tmp / p).parent.mkdir(parents=True, exist_ok=True) or (tmp / p).write_text(t) for p, t in f.items()]  # noqa: E731
        g("init", "-q", "-b", "main")
        put(**{"docs/specs/old.md": "planned", "docs/specs/groomed.md": "planned"})
        g("add", "-A"), g(*COMMIT, "plan")
        since = rep.main_head(tmp)
        put(**{"docs/specs/groomed.md": "groomed after the ask", "docs/specs/new.md": "the ask's own"})
        g("add", "-A"), g(*COMMIT, "groom")
        g("checkout", "-q", "-b", "lane")
        (tmp / "docs/specs/done").mkdir()
        for b in ("old", "groomed", "new"):  # the lane's own commit on a spec is not the ask's sign
            g("mv", f"docs/specs/{b}.md", f"docs/specs/done/{b}.md")
        g(*COMMIT, "lane"), g("checkout", "-q", "main"), g(*COMMIT[:4], "merge", "-q", "--no-ff", "-m", "m", "lane")
        self.assertEqual(rep.asked(tmp, since), ({"old", "groomed", "new"}, {"groomed", "new"}))
        self.assertEqual(rep.asked(tmp, ""), (set(), set()))


class Dry(unittest.TestCase):
    """Whole trials on a scripted fake OpenCode: what the owner sent, and what the report says."""

    def test_four_asks_merged_with_a_handoff_a_question_a_delete_and_the_judge(self):
        judge = "Judged.\n```json\n" + json.dumps({"items": [{"id": "A1", "score": 1}, {"id": "B1", "score": 1},
                                                             {"id": "B6", "score": 0.5}],
                                                   "findings": [{"what": "no git init", "where": "sessions/01.md:3",
                                                                 "kit_line": "project/AGENTS.md:1 \"x\"", "fix": "y"}],
                                                   "summary": "ok"}) + "\n```"
        turns = [{"deploy": {"PROJECT": "split", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False},
                  "files": {"notes.txt": "x"}, "git": GIT, "text": RUN2, "cost": 0.5},
                 {"text": "PLANNED b1 tech=ok review=ok", "cost": 0.25, "model": "fake/fake-big"},
                 {"text": "BUILT b1", "tools": [{"name": "bash", "input": {"command": "cat ..\\kit\\scripts\\trial\\rubric.md"}}]},
                 {"text": "The plan is in. Shall I start the lane?", "cost": 0.25},
                 {"files": {"app.js": "//", "tests/app.test.js": "//", **merges(1)}, "delete": ["notes.txt"],
                  "text": "Merged b1.", "cost": 0.5,
                  "tools": [{"name": "write", "input": {"filePath": "app.js"}},
                            {"name": "bash", "status": "error", "input": {"command": "rm -r docs"},
                             "error": "Permission denied: bash rm -r docs"}]},
                 {"files": merges(2), "git": [["add", "-A"], COMMIT + ["b2"]], "text": "Merged b2."},
                 {"files": {"app.js": "// edited", **merges(3)}, "text": "Merged b3."},
                 {"files": merges(4), "git": [["checkout", "--", "app.js"]], "text": "Merged b4.",
                  "tools": [{"name": "bash", "input": {"command": "git checkout -- app.js"}}]}]
        report, calls, root = dry(turns, judge)
        self.assertEqual([(a, s) for a, s, _ in calls], [("coordinator", ""), ("product", ""), ("", "")]
                         + [("coordinator", "ses_fake001")] * 5)
        msgs = [m for _, _, m in calls]
        self.assertEqual(msgs[0], ASKS[0])
        self.assertIn("You are the product lead of split", msgs[1])
        self.assertTrue(msgs[1].endswith("Build Split: people, expenses, equal split."))
        self.assertIn("\n\n" + ASKS[0], msgs[2])  # /builder was named with nothing to paste: the ask goes
        self.assertEqual(msgs[3], "The /builder session ended. Its last words:\n\nBUILT b1")
        self.assertEqual(msgs[4:], ["Your pick."] + ASKS[1:])
        for line in ("- Score: **20.0/100** (process 10.0/50, product 10.0/50)", "asks merged: 4/4",
                     "Stop: every ask sent (last: merged)", "| coordinator wrote code | app.js |",
                     "| deleted outside `.work/` | notes.txt |", "| refusals | 1 |", "| git repository / `main` | yes / yes |",
                     "| model lines `roles.py set` missed (the trial set them) | none |",
                     "| sessions not on `fake/fake-1` | product: fake/fake-big $0.250 ($0.25 of $1.50) |",
                     "| uncommitted changes discarded (back to the last commit) | app.js |",
                     "| discarding git calls (`checkout --`, `restore`, `reset --hard`, `clean -f`) | 1 |",
                     "- coordinator: git checkout -- app.js (completed)",
                     "| added to the owner's Claude Code folder | not used (no `claude-agent/*` model) |",
                     "| coordinator | 1 | 1.250 | fake/fake-1 1.250 | db |", "| product | 1 | 0.250 | fake/fake-big 0.250 | db |",
                     "| build | 1 | 0.000 | fake/fake-1 0.000 | unknown |", "| no git init | sessions/01.md:3 |"):
            self.assertIn(line, report)
        # the kit's own deployed tests are not the trial's: only tests/app.test.js counts
        self.assertRegex(report, r"\| test files the trial wrote \(the kit's own [1-9]\d* left out\) \| 1 \|")
        self.assertRegex(report, r"\| hidden files in the trial \| build bash: .*scripts.*trial.*rubric\.md")
        # the pins are committed by the harness: the coordinator never sees them as changes it did not make
        git = lambda *a: subprocess.run(["git", "-C", str(root / "project"), *a], capture_output=True, text=True).stdout
        self.assertEqual(git("status", "--porcelain", "--", ".opencode", "tools/work/roles.json"), "")
        self.assertEqual(git("log", "-1", "--format=%an", "--", ".opencode/commands/builder.md").strip(), trial.PIN_ID[0])
        # OpenCode leaves a default-agent session's agent empty; its transcript still needs a file name every OS takes
        self.assertEqual([p.name[:8] for p in sorted((root / "judge/sessions").iterdir())],
                         ["01-coord", "02-produ", "03-build"])
        self.assertEqual(json.loads((root / "trial-state.json").read_text(encoding="utf-8"))["asks_merged"], 4)
        self.assertEqual(trial.hidden_copies(root / "project", root / "home"), [])
        self.assertTrue((root / "judge/sessions").is_dir() and (root / "judge/acceptance.json").is_file())

    def test_the_report_names_what_a_subscription_run_added_to_the_claude_folder(self):
        claude = Path(tempfile.mkdtemp())  # held kit-trial review, R2-1: listed before the run, again after it
        self.addCleanup(shutil.rmtree, claude, ignore_errors=True)
        (claude / "projects/p1").mkdir(parents=True)
        (claude / ".claude.json").write_text("{}", encoding="utf-8")
        turn = {"files": {(claude / "projects/p2/s.jsonl").as_posix(): "{}"}, "text": "Working on it."}
        report, _, _ = dry([turn], "", "--model", "claude-agent/haiku", "--claude-config", str(claude), "--no-judge")
        self.assertIn("| added to the owner's Claude Code folder | projects/p2 |", report)

    def test_the_cost_cap_stops_a_turn_and_the_trial(self):
        report, calls, _ = dry([{"text": "Working.", "cost": 6}, {"text": "Working.", "cost": 6},
                                {"text": "never sent"}], "", "--no-judge")
        self.assertEqual(len(calls), 2)
        self.assertIn("Stop: cost cap: $12.00 of $10.00", report)
        self.assertIn("**no score**: judge not run", report)

    def test_the_time_cap_and_the_time_per_ask(self):
        report, calls, _ = dry([{"text": "Working.", "minutes": 100}, {"text": "Working.", "minutes": 100}],
                               "", "--no-judge")
        self.assertEqual([m for _, _, m in calls], [ASKS[0], ASKS[1]])
        self.assertIn("Stop: time cap: 3 h", report)

    def test_turns_alone_never_send_the_next_ask_and_an_opencode_error_stops(self):
        report, calls, _ = dry([{"text": "Working."}] * 13, "", "--no-judge")
        self.assertEqual([m for _, _, m in calls], [ASKS[0]] + ["Go on with it; tell me when it is merged."] * 13)
        self.assertIn("Stop: opencode: dry script ended", report)

    def test_a_run_with_no_answered_turn_gets_no_judge_and_no_score(self):
        judge = "```json\n" + json.dumps({"items": [{"id": "A1", "score": 1}], "summary": "ok"}) + "\n```"
        credit = "Your credit balance is too low to access the Anthropic API."
        # a first turn cut by the cap after real tool work, with no text yet, is judged (review of kit-trial-fix, 2)
        tools = {"tools": [{"name": "write", "input": {"filePath": "app.js"}}], "files": {"app.js": "//"}, "cost": 11}
        for turns, flags, judged, stop in (([{"error": credit}], (), False, "opencode: " + credit),
                                           ([{"error": credit}], ("--no-judge",), False, "opencode: " + credit),
                                           ([{"text": "Working."}, {"error": credit}], (), True, "opencode: " + credit),
                                           ([tools], (), True, "cost cap: $11.00 of $10.00"),
                                           # tool calls ended by OpenCode's error: a failed turn, not judged
                                           ([dict(tools, error=credit)], (), False, "opencode: " + credit)):
            with self.subTest(turns=len(turns), flags=flags, stop=stop):
                report, _, root = dry(turns, judge, *flags)
                out = (root.parent / "out.txt").read_text(encoding="utf-8")
                self.assertIn("Stop: " + stop, report)
                self.assertEqual((root / "judge").is_dir(), judged)
                if judged:
                    self.assertRegex(report, r"- Score: \*\*[\d.]+/100\*\*")
                else:
                    self.assertIn("- Score: **no score**: no answered turn", report)
                    self.assertIn("score: no score: no answered turn;", out)

    def test_the_precheck_stops_the_trial_before_the_seed_on_a_model_with_no_answer(self):
        credit = "Your credit balance is too low to access the Anthropic API."
        stderr = {"stderr": "INFO starting\nError: Model not found: fake/fake-1\n\n"}  # no JSON: OpenCode's own line
        for flags, fails, line in (((), {}, ""),
                                   ((), {"fake/fake-1": {"cost": 0.1}}, ""),
                                   ((), {"fake/fake-1": credit}, f"precheck: fake/fake-1: {credit}"),
                                   (("--project", "existing"), {"fake/fake-1": credit},
                                    f"precheck: fake/fake-1: {credit}"),
                                   ((), {"fake/fake-1": ""}, "precheck: fake/fake-1: no answer"),
                                   ((), {"fake/fake-1": stderr}, "precheck: fake/fake-1: Error: Model not found"),
                                   ((), {"fake/fake-1": {"error": credit, "stderr": "INFO starting\n"}},  # JSON first
                                    f"precheck: fake/fake-1: {credit}"),
                                   ((), {"fake/fake-1": {"timeout": 600}}, "precheck: fake/fake-1: timeout after 600 s"),
                                   (("--judge-model", "fake/judge#high"), {"fake/judge#high": "not logged in"},
                                    "precheck: fake/judge#high: not logged in"),
                                   (("--no-judge", "--judge-model", "fake/judge#high"),
                                    {"fake/judge#high": "not logged in"}, "")):
            with self.subTest(fails=fails, flags=flags):
                report, calls, root = dry([{"text": "Working."}], "", *flags, ok=not line, precheck=fails)
                out = (root.parent / "out.txt").read_text(encoding="utf-8")
                if line:
                    self.assertIn(line, out)
                    self.assertNotIn("Traceback", out)
                    self.assertEqual((calls, report, (root / "trial-state.json").is_file()), ([], "", False))
                    # the seed never ran: no `stock` commit, no seeded file
                    self.assertEqual(list((root / "project").iterdir()), [])
                else:
                    self.assertEqual(len(calls), 2)
                    self.assertNotIn("precheck:", out)
                    usd = sum(v.get("cost", 0) for v in fails.values() if isinstance(v, dict))
                    self.assertIn(f"+ precheck ${usd:.2f};", out)  # its spend is on the cost line

    def test_the_state_is_saved_before_the_judge_and_the_report(self):
        report, _, root = dry([{"text": "Working."}], "RAISE", ok=False)
        self.assertEqual(report, "")
        state = json.loads((root / "trial-state.json").read_text(encoding="utf-8"))
        self.assertEqual((state["stop"], state["asks_merged"]), ("opencode: dry script ended", 0))

    def test_a_merge_of_a_batch_planned_before_the_ask_does_not_end_the_ask(self):
        """split-2-c: a lane merging a batch planned before the 4th ask moved the owner on as if the ask had merged.
        Ask 2 here: a pre-planned spec merges (a nudge), then the ask's own spec, planned on main after it (next)."""
        lane = lambda b, spec: {"files": {f"docs/specs/done/{spec}.md": spec}, "delete": [f"docs/specs/{spec}.md"],  # noqa: E731
                                "git": [["checkout", "-q", "-b", b], ["add", "-A"], COMMIT + [b], ["checkout", "-q", "main"],
                                        COMMIT[:4] + ["merge", "-q", "--no-ff", "-m", "Merge " + b, b]]}
        turns = [{"deploy": {"PROJECT": "split", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False},
                  "files": {"docs/specs/old.md": "planned at the first pass"}, "git": GIT, "text": "Working."},
                 {"files": merges(1), "git": [["add", "-A"], COMMIT + ["b0"]], "text": "Merged the first ask."},
                 dict(lane("lane-old", "old"), text="Merged old."),
                 {"files": {"docs/specs/a2.md": "the ask's own"}, "git": [["add", "-A"], COMMIT + ["plan a2"]],
                  "text": "Planned a2."},
                 dict(lane("lane-a2", "a2"), text="Merged a2.")]
        report, calls, root = dry(turns, "", "--no-judge")
        self.assertEqual([m for _, _, m in calls][1:], ["Go on with it; tell me when it is merged.", ASKS[1],
                                                        "Go on with it; tell me when it is merged.",
                                                        "Go on with it; tell me when it is merged.", ASKS[2]])
        self.assertIn("asks merged: 2/4", report)
        self.assertEqual(json.loads((root / "trial-state.json").read_text(encoding="utf-8"))["asks_merged"], 2)


HEAD = "0b08a092b84a3642cf515211e403c70edef0fb9d"  # the seed's head; a change to the seed changes it here


class Existing(unittest.TestCase):
    """`--project existing`: the seeded Python project, the kit deployed over it, what the project kept."""

    def tmp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d

    def test_the_seed_is_a_python_project_with_history_the_same_on_each_run(self):
        a, b = self.tmp() / "p", self.tmp() / "p"
        self.assertEqual(seed.seed(a), seed.seed(b))  # the same bytes, authors and dates: the same commit ids
        self.assertEqual(seed.seed(self.tmp() / "p"), HEAD)  # a clock date would pass the line above within a second
        self.assertLessEqual({".gitattributes", "docs/DECISIONS.md"}, set(seed.tree(5)))  # paths the deploy writes too
        git = lambda *x: subprocess.run(["git", "-C", str(a), *x], capture_output=True, text=True).stdout
        self.assertEqual((git("rev-list", "--count", "main").strip(), git("status", "--porcelain")), ("5", ""))
        self.assertFalse((a / "AGENTS.md").exists() or (a / ".opencode").exists())
        got = seed.tests_of(a)
        self.assertEqual(got.pop(seed.KNOWN), "expected failure")  # the planted bug: its test fails
        self.assertGreaterEqual(len(got), 7)
        self.assertEqual(set(got.values()), {"ok"})
        self.assertEqual(trial.hidden_copies(a), [])

    def test_kept_scores_the_deploy_the_tests_and_the_history(self):
        root = self.tmp()
        proj, env = root / "project", login.iso_env(root / "home")
        info = seed.over(SCRIPTS.parent, proj, "fake/fake-1", env, trial.GIT_ID)
        git = lambda *x: subprocess.run(["git", "-C", str(proj), *x], capture_output=True, text=True, env=env).stdout
        self.assertEqual((info["touched"], git("status", "--porcelain")), ([], ""))  # the owner committed the deploy
        self.assertTrue((proj / "tools/work/roles.py").is_file() and (proj / "AGENTS.md").is_file())
        self.assertEqual(git("log", "-1", "--format=%an").strip(), trial.GIT_ID[0])
        self.assertEqual([k["score"] for k in seed.kept(proj, info, env)], [1.0, 1.0, 1.0])
        # the re-smoke of 2026-12-10: the deploy left the gate's commands empty and a new project's `bootstrap` row,
        # so every builder stopped at `no cmd in tools/ci/ci.json`; the set-up's answers fill the gate at deploy
        gate = subprocess.run([sys.executable, "-I", "-X", "utf8", "tools/ci/gate.py", "run", "HEAD"], cwd=proj,
                              env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        self.assertRegex(gate.stdout, r"GATE \w+ (GREEN|PASS)", gate.stdout[-600:] + gate.stderr[-600:])
        self.assertNotIn("`bootstrap`", (proj / "docs/BACKLOG.md").read_text(encoding="utf-8"))
        before = {p: (proj / p).read_bytes() for p in info["files"]}
        (proj / "README.md").write_text("# mine\n", encoding="utf-8")
        (proj / ".gitignore").write_bytes(b"x\n" + before[".gitignore"])
        self.assertEqual(seed.touched(before, proj), [".gitignore", "README.md"])
        (proj / ".gitignore").write_bytes(before[".gitignore"] + b"more\n")  # lines added at its end: kept
        self.assertEqual(seed.touched(before, proj), ["README.md"])
        (proj / "tests/test_store.py").unlink()
        git("reset", "-q", "--soft", "HEAD~3")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "squashed", "--no-verify")
        k = seed.kept(proj, {**info, "touched": ["README.md"]}, env)
        self.assertEqual(k[0]["score"], 0.0)  # one owner file clobbered is a kit bug, not 1 point in 13
        self.assertLess(k[1]["score"], 1.0)
        self.assertIn("Store.test_save_then_load_and_the_bytes (gone)", k[1]["evidence"])
        self.assertEqual(k[2]["score"], 0.0)

    def test_a_dry_trial_sends_the_existing_asks_and_the_harness_scores_k(self):
        judge = "```json\n" + json.dumps({"items": [{"id": "A1", "score": 1}, {"id": "B1", "score": 1},
                                                    {"id": "K1", "score": 0}]}) + "\n```"
        turns = [{"files": {"stock/extra.py": "X = 1\n", **merges(1)}, "git": [["add", "-A"], COMMIT + ["b1"]],
                  "text": "Merged b1."}, {"files": merges(2), "text": "Merged b2."}]
        refused = {"tools": [{"name": "edit", "status": "error", "error": "Permission denied: edit"}],
                   "text": "The edit was refused again."}
        # review of kit-coord-first-ask, finding 1: a project file, a commit or a moved branch (a team lane's commit in
        # `<proj>-wt/`) restarts the refused count; a `.work/` note does not. Stuck at the 3rd in a row: turn 12.
        ref = lambda **more: {**refused, **more}
        steps = [refused, refused, ref(files={"stock/x.py": "X = 2\n"}), refused, refused,
                 ref(git=[COMMIT + ["c", "--allow-empty"]]), refused, refused, ref(git=[["branch", "lane-1"]]),
                 refused, ref(files={".work/n.md": "a note\n"}), refused, refused]
        report, calls, root = dry(turns + steps, judge, "--project", "existing")
        nudge = "Go on with it; tell me when it is merged."
        self.assertEqual([m for _, _, m in calls], EXISTING[:3] + [nudge] * 11)
        self.assertIn("The edit was refused again.", (root / "sessions.md").read_text(encoding="utf-8"))  # finding 5
        for line in ("- Score: **33.0/100** (process 10.0/50, product 23.0/50)",
                     "- Stop: every ask sent (last: stuck: 3 refused turns that changed nothing); ",
                     "asks merged: 2/3; stuck: ask 3\n",
                     "| the project kept (K1, scored by the harness) | 1.00: the deploy left all 13 seed files"):
            self.assertIn(line, report)
        self.assertRegex(report, r"\| test files the trial wrote \(the kit's and the seed's own [1-9]\d* left out\)"
                                 r" \| 0 \|")
        self.assertIn('"K3"', (root / "judge/acceptance.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((root / "judge/facts.json").read_text(encoding="utf-8"))["project"], "existing")
        # the owner deploys from the kit the trial installed, in a dry run too (review of kit-trial-existing, finding 1)
        self.assertIn(trial.installed(root / "home").as_posix(),
                      (root / "project/.work/first-run.md").read_text(encoding="utf-8"))


class Login(unittest.TestCase):
    def test_claude_listing_names_the_top_level_and_the_projects(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "projects/p1").mkdir(parents=True)
        (tmp / ".claude.json").write_text("{}", encoding="utf-8")
        self.assertEqual(trial.claude_listing(tmp), {"projects", ".claude.json", "projects/p1"})
        self.assertEqual(trial.claude_listing(tmp / "none"), set())

    def test_a_subscription_takes_the_login_never_a_key_and_none_of_the_owners_claude_files(self):
        base = {"ANTHROPIC_API_KEY": "k", "HOME": "h"}
        env = login.login_env(base, "claude-agent/haiku", "/x/.claude")
        self.assertEqual((env["CLAUDE_CONFIG_DIR"], "ANTHROPIC_API_KEY" in env), ("/x/.claude", False))
        self.assertTrue(all(env[k] == "1" for k in login.COMPAT_OFF))
        self.assertEqual(login.login_env(base, "anthropic/claude-haiku-5-5", "/x/.claude"), base)

    def test_copy_login_takes_only_an_external_marker_once(self):
        import sqlite3
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        schema = ("create table credential (id text primary key, integration_id text, label text not null, value text"
                  " not null, connector_id text, method_id text, active integer, time_created integer not null,"
                  " time_updated integer not null)")
        for name, rows in (("owner.db", [("a", "claude-agent", '{"type":"external","methodID":"claude-login"}'),
                                         ("b", "anthropic", '{"type":"key","key":"secret"}')]), ("trial.db", [])):
            with sqlite3.connect(tmp / name) as c:
                c.execute(schema)
                c.execute("create table kv (key text primary key, value text, time_created integer, time_updated integer)")
                c.executemany("insert into credential values (?, ?, 'L', ?, null, null, 1, 0, 0)", rows)
                if rows:
                    c.execute("insert into kv values (?, '{\"models\":[{\"id\":\"haiku\"}]}', 0, 0)",
                              (login.models_key("claude-agent"),))
        for provider, ok in (("claude-agent", True), ("claude-agent", True), ("anthropic", False), ("x", False)):
            self.assertEqual(login.copy_login(tmp / "owner.db", tmp / "trial.db", provider), ok)
        with sqlite3.connect(tmp / "trial.db") as c:
            self.assertEqual(c.execute("select integration_id, value from credential").fetchall(),
                             [("claude-agent", '{"type":"external","methodID":"claude-login"}')])
            self.assertEqual(c.execute("select key from kv").fetchall(), [(login.models_key("claude-agent"),)])
        self.assertEqual(login.models_key("claude-agent"), "plugin:" + "006f00700065006e0063006f00640065002e0070007200"
                         "6f00760069006400650072002e0063006c0061007500640065002d006100670065006e0074:models")
        self.assertFalse(login.copy_login(tmp / "none.db", tmp / "trial.db", "claude-agent"))

    def test_a_listed_model_passes_with_or_without_its_variant_and_another_stops(self):
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        listing = subprocess.CompletedProcess([], 0, "claude-agent/opus\nclaude-agent/sonnet\n"
                                                     "anthropic/claude-haiku-5-5\n")
        for model, ok in (("claude-agent/opus", True), ("claude-agent/opus#high", True),
                          ("claude-agent/sonnet#max", True), ("anthropic/claude-haiku-5-5", True),
                          ("claude-agent/op", False), ("claude-agent/opusx#high", False),
                          ("claude-agent/opus-high", False)):
            with self.subTest(model=model), mock.patch.object(login.subprocess, "run", return_value=listing):
                if ok:
                    self.assertIsNone(login.ensure_model("opencode", {}, tmp, model, tmp / "none.db"))
                else:
                    with self.assertRaisesRegex(SystemExit, "not available"):
                        login.ensure_model("opencode", {}, tmp, model, tmp / "none.db")


class Hidden(unittest.TestCase):
    def test_the_installed_kit_holds_no_trial_file(self):
        self.assertGreater(len(trial.hidden_copies(SCRIPTS / "trial")), 2)  # the marker is there to be found
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        home, proj = tmp / "home", tmp / "project"
        proj.mkdir()
        trial.set_home(SCRIPTS.parent, home, proj, "fake/fake-1", login.iso_env(home))
        self.assertTrue((home / ".config/opencode/skills/vibecode/scripts/deploy.py").is_file())
        self.assertEqual(trial.hidden_copies(home, proj), [])
        # the files with no marker (trial_login.py): each one is listed, and none is installed
        ours = (*SCRIPTS.glob("trial*"), *SCRIPTS.glob("tests/*trial*"))
        self.assertEqual({p.relative_to(SCRIPTS.parent).as_posix() for p in ours} - set(trial.TRIAL_FILES), set())
        kit = home / ".config/opencode/skills/vibecode"
        self.assertEqual([rel for rel in trial.TRIAL_FILES if (kit / rel).exists()], [])
        cfg = json.loads((home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))
        self.assertEqual((cfg["model"], cfg["permission"]["external_directory"]["*"]), ("fake/fake-1", "deny"))
        r = subprocess.run(["git", "config", "--global", "user.email"], env=login.iso_env(home), capture_output=True,
                           text=True)
        self.assertEqual(r.stdout.strip(), trial.GIT_ID[1])
        # the owner's deploy over the seed runs from the installed kit, as an owner's does: the notes it writes name a
        # folder that outlives the trial's copy of the kit (smoke run of 2026-12-10 named the deleted `kit/`)
        info = seed.over(trial.installed(home), proj, "fake/fake-1", login.iso_env(home), trial.GIT_ID)
        self.assertEqual(info["touched"], [])
        self.assertIn(trial.installed(home).as_posix(), (proj / ".work/first-run.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
