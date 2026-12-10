"""role-telemetry.py over a tiny opencode database built here (no real sessions): roles by agent, old name, brief and
title tag (a spawn is never the coordinator by a guess); each call's kind; flags against a baseline, alerted once;
inline helpers; reads off the knowledge map; session smells; step columns.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "role-telemetry.py"
sys.path.insert(0, str(TOOL.parent))
import role_data  # noqa: E402
import telemetry_rules  # noqa: E402

NAME = role_data.main_work(TOOL.parents[2]).parent.name  # this project's folder (roles.json `projects`)
HOME = f"C:/w/{NAME}"
WT = f"C:/w/{NAME}-wt/x/"  # a worktree of it: `telemetry_rules.checkout()` strips this prefix


def shell(cmd, out=""):
    return {"type": "tool", "name": "shell", "state": {"status": "completed", "input": {"command": cmd},
                                                       "content": [{"type": "text", "text": out}]}}


def read(path, out="", **rng):
    return {"type": "tool", "name": "read", "state": {"status": "completed", "input": {"path": path, **rng},
                                                      "content": [{"type": "text", "text": out}]}}


def write(path, content="x"):
    return {"type": "tool", "name": "write", "state": {"status": "completed", "input": {"path": path, "content": content}}}


def edit(path, new="x"):
    return {"type": "tool", "name": "edit", "state": {"status": "completed",
                                                      "input": {"path": path, "oldString": "a", "newString": new}}}


LK = "python3 -I -X utf8 tools/work/lk.py "
DOCS_GREP = "git grep -n minimap -- docs/"
SESSIONS = {  # id: (agent, title, brief, [parts]); a list in parts is one step
    "s-prod": ("product", "", "go", [shell(DOCS_GREP)] * 3 + [shell("python3 -I -X utf8 tools/work/find.py minimap")]),
    "s-plan": ("planner", "", "go", [read("docs/DECISIONS.md"), read("docs/DECISIONS.md", offset=10, limit=20)]),
    "s-lane": ("general", "", "You are executor E1 of p. Read AGENTS.md and docs/workflow/lane-brief.md", [
        shell('git grep -n "function mapContainer" -- src'),
        shell("Get-Content docs/DECISIONS.md"),
        shell("Get-Content docs/DECISIONS.md -TotalCount 20"),
        shell("git grep -n minimap -- docs/; git grep -n mapContainer -- src/scene/view"),   # MIXED
        shell("Get-Content src/model/minimap.ts | Select-String class"),   # a class word in another segment: no match
        shell("python -c \"print(1)\""),
        shell("Start-Sleep 30"),
        shell(LK + "look mapContainer"),
        read(WT + "src/model/minimap.ts"), read(WT + "src/ui/far.ts"),
        read(WT + "AGENTS.md"), read(WT + "docs/workflow/lane-brief.md")]),
    "s-arch": ("general", "", "You are the architect of p. Read AGENTS.md and docs/workflow/architect.md", []),
    "s-cto": ("general", "CTO2 gate", "hello", [shell("git worktree list")]),
    "s-coord": ("general", "", "You are the coordinator of p", [shell("cd C:/x; git worktree list | Select -First 3")]),
    "s-none": ("general", "misc", "hi", [shell("ls")]),
}


def build_db(path, sessions, now):
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                     " time_updated integer);"
                     "create table session_message (id text, session_id text, type text, seq integer,"
                     " time_created integer, data text);"
                     "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                     " time_created integer, data text);")
    for sid, (agent, title, brief, parts) in sessions.items():
        db.execute("insert into session_v2 values (?, null, ?, ?, ?, ?)", (sid, agent, title, HOME, now))
        db.execute("insert into session_message values (?, ?, 'user', 0, ?, ?)",
                   (f"{sid}-u", sid, now, json.dumps({"text": brief})))
        flat = [(n, q) for n, p in enumerate(parts) for q in (p if isinstance(p, list) else [p])]
        for i, (step, p) in enumerate(flat):
            db.execute("insert into session_part values (?, ?, ?, ?, ?, ?)",
                       (f"{sid}-a{step}", sid, i, p["type"], now + i, json.dumps(p)))
    db.commit()
    db.close()


SPAWN = "You are a subagent spawned by another session.\n"
NOW = "`.work/coordinator-now.md`"
ROLE_CASES = [  # (agent, title, brief, parent, want)
    ("general", "PLAN1 planner batch", SPAWN + f"You are the planner for p.\n2. The Rules section of {NOW}.", "ses_1",
     "product"),
    ("general", "Coordinator entry point setup", SPAWN + "You are the coordinator here.", "ses_1", "other"),
    ("build", "coordinator handover", f"You are the new coordinator, taking over. Do every step of {NOW}", None,
     "coordinator"),
    ("build", "coordinator resume", "You are the **coordinator** (my entry point)." + " Act as it did." * 30
     + "\n5. Only when a step needs them: `docs/workflow/reviewer-brief.md`", None, "coordinator"),  # who, first
    ("coder", "Coordinator entry point setup", "You are the coordinator of p: my entry point.", None, "coordinator"),
    ("", "Coordinator entry point setup", None, None, "coordinator"),   # the anchored title alone
    ("coordinator", "", "go", "ses_1", "coordinator"),                  # the `agent` column is a fact
    ("", "Fix the coordinator's ledger", None, None, "other"),          # the title pattern is anchored
    ("", "", f"Read the rules in {NOW} first.", None, "other"),          # naming the checkpoint makes no coordinator
    ("general", "", "You are the designer of p. Read docs/workflow/designer.md", None, "designer"),
    ("general", "", "You are the researcher of p.", None, "researcher"),
    ("", "RESEARCH tools", None, None, "researcher"),
]

W = rf"cd C:\w\{NAME}-wt\lreds2; "
SCRATCH = r"C:\Users\u\AppData\Local\Temp\claude\7b\2a\scratchpad\out.txt"
SAVED = r"C:\Users\u\.local\share\opencode\shell\a6\sh_239a.out"
CALLS = [  # (role, call, want): (kind, rule, the command named); None: RAW
    # docs-grep: a sweep of `docs/` or `docs/specs/`; one named doc searched for a term is the way
    ("builder", DOCS_GREP, ("REPLACEABLE", "docs-grep", DOCS_GREP)),
    ("builder", W + "Select-String -Path docs\\specs\\*.md -Pattern 'pill' | select -First 5",
     ("REPLACEABLE", "docs-grep", "Select-String -Path docs\\specs\\*.md -Pattern 'pill' | select -First 5")),
    ("builder", 'rg -n "minimap" docs', ("REPLACEABLE", "docs-grep", 'rg -n "minimap" docs')),
    ("builder", W + 'git grep -ln "specs/done" -- tools tests | Select -First 8', None),   # quoted text, code
    ("builder", W + 'git grep -n "debug.ts" -- docs/ARCHITECTURE.md docs/architecture | Select -First 5', None),
    ("builder", W + "Get-Content tools/work/lane-brief.md; Select-String -Path docs/BACKLOG.md -Pattern 'reds' | "
     "select -First 5; Get-ChildItem -Recurse docs/specs -Filter '*reds*' | % FullName", None),
    ("builder", "foreach ($f in $fs) { git grep -n minimap -- docs/ }", None),            # inside braces: no command
    ("librarian", 'git grep -n -c "link-routes-api" -- docs src tools | Select-Object -First 8', None),  # code too
    ("builder", "$s = @'\ngit grep -n minimap -- docs/\n'@\n$s | Out-File C:/x/a.txt", "ADHOC"),  # a here-string
    ("builder", "git grep -n minimap -- docs/; git grep -n mapContainer -- src/scene/view",
     ("MIXED", "docs-grep", DOCS_GREP)),                                                    # a lookup no rule covers
    # review-diff: a whole range, no stat, no path; `git log` never
    ("reviewer", "cd C:\\w\\p; git log --oneline 5dd688e0c..HEAD; git diff 5dd688e0c..HEAD",
     ("REPLACEABLE", "review-diff", "git diff 5dd688e0c..HEAD")),
    ("reviewer", "git --no-pager diff cfeaa5e96 6257ffab7 | Select -First 400",
     ("REPLACEABLE", "review-diff", "git --no-pager diff cfeaa5e96 6257ffab7 | Select -First 400")),
    ("reviewer", "git diff --stat 48f01238d 32da42cdc -- tools/ci tests/test_plan.py", None),
    ("reviewer", "git cat-file -s 19c64c1ab:AGENTS.md; git cat-file -s 72fb38d9d:AGENTS.md", None),
    ("reviewer", 'git diff --no-index -U0 "$s\\vbase\\api.md" "$s\\va\\api.md" | Select-Object -First 8', None),
    ("reviewer", "git diff src/board/capture.ts src/theme/board.ts | Select-String '^[+-]'", None),
    ("builder", "git diff 5dd688e0c..HEAD", None),                                         # a reviewer-only rule
    # code-def-grep: one definition name over a top folder or a source root at most (`wide`)
    ("builder", 'git grep -n "function mapContainer" -- src',
     ("REPLACEABLE", "code-def-grep", 'git grep -n "function mapContainer" -- src')),
    ("builder", 'rg -n "def try_in" app/src', ("REPLACEABLE", "code-def-grep", 'rg -n "def try_in" app/src')),
    ("builder", 'git grep -n "export function surface"',
     ("REPLACEABLE", "code-def-grep", 'git grep -n "export function surface"')),
    ("builder", f'git grep -n "function mapContainer" -- {WT}src',                          # `checkout()`: a worktree
     ("REPLACEABLE", "code-def-grep", f'git grep -n "function mapContainer" -- {WT}src')),
    ("builder", 'git grep -n "function mapContainer" -- C:/other/src', None),               # another checkout
    ("builder", 'git grep -n "function leadFor\\|function leadStep" -- src/scene', None),    # an alternation
    ("builder", "git grep -n -e 'pillsRoom' -e 'interface LabelsOut' -- . | Select -First 9", None),
    ("reviewer", W + 'git grep -n -A14 "def try_in" -- tools/ci/gate.py | Select-Object -First 22', None),  # a file
    ("reviewer", 'Select-String -Path tools/work/telemetry_sessions.py -Pattern "def write_outputs" -Context 0,12', None),
    # doc-whole-read: a doc that is searched (`SEARCHED`), read whole; an assignment or `(...)[a..b]` is a range
    ("builder", "Get-Content docs/DECISIONS.md", ("REPLACEABLE", "doc-whole-read", "Get-Content docs/DECISIONS.md")),
    ("builder", "cat docs\\QUESTIONS.md -Raw", ("REPLACEABLE", "doc-whole-read", "cat docs\\QUESTIONS.md -Raw")),
    ("builder", "$a = Get-Content docs/ARCHITECTURE.md; $a[32..36]", None),
    ("builder", "(Get-Content docs/DECISIONS.md)[10..40]", None),
    ("builder", "Get-Content docs/specs/telemetry.md", None),                               # its brief reads it whole
    ("builder", "Get-Content docs/PLANNING.md", None),                                      # not a searched doc
    ("builder", "Get-Content docs/DECISIONS.md | Select-Object -First 40", None),
    # status-sweep, session-peek (coordinator): the worktrees, a loop of `git log -1`, the opencode database
    ("coordinator", "git worktree list", ("REPLACEABLE", "status-sweep", "git worktree list")),
    ("coordinator", "foreach ($b in git branch --format '%(refname:short)') { git log -1 --format=%cr $b }",
     ("REPLACEABLE", "status-sweep", "foreach ($b in git branch --format '%(refname:short)') { git log -1 "
      "--format=%cr $b }")),
    ("coordinator", "Get-ChildItem C:\\w\\p\\.work\\ci\\*.json | Select -Last 5", None),
    ("builder", "git worktree list", None),
    ("coordinator", 'sqlite3 C:/u/opencode.db "select id from session"',
     ("REPLACEABLE", "session-peek", 'sqlite3 C:/u/opencode.db "select id from session"')),
    # backlog-edit: a script writing BACKLOG, not `order.py`
    ("product", "Set-Content docs/BACKLOG.md $rows", ("REPLACEABLE", "backlog-edit", "Set-Content docs/BACKLOG.md $rows")),
    # own-output-whole: the session's own saved output read whole when big
    ("product", ("read", {"path": SCRATCH}, 20000), ("REPLACEABLE", "own-output-whole", SCRATCH)),
    ("architect", ("read", {"filePath": SAVED}, 13000), ("REPLACEABLE", "own-output-whole", SAVED)),
    ("product", ("read", {"path": SCRATCH}, 5000), ("BUILTIN", "read-whole", SCRATCH)),
    ("product", ("read", {"path": SAVED, "limit": 11}, 20000), ("BUILTIN", "read", SAVED)),
    ("builder", "Start-Sleep 30", ("REPLACEABLE", "polling", "Start-Sleep 30")),
    ("builder", "Start-Sleep 20; Get-Content C:/P/.work/x/gate.log -Tail 3",               # the notice replaces both
     ("REPLACEABLE", "polling", "Start-Sleep 20")),
    # a bare test run: no rule until `lk.py` has a `test` subcommand (`raw-pytest`, kit-port-flow)
    ("builder", "python -m pytest tests -q; Get-Content src/a.ts -TotalCount 9", None),
    ("builder", LK + "look mapContainer", "ROLE-TOOL"),
]

LANE = f"You are **SMELL**, a builder lane on {NAME}. Read tools/work/lane-brief.md"
REVIEW = "You review one batch. Read tools/work/reviewer-brief.md"
REPORT = f"C:/w/{NAME}/.work/349/report.md"
TEST = "python3 -I -X utf8 -m unittest discover -s tools/work/tests"
SMELLS = [  # (rule, brief, parts, ci_at): one session per rule; None: a clean one that trips none
    ("one-call-run", LANE, [shell(f"cd C:/x; git grep -n name{i} -- src", out="a.ts:1") for i in range(3)] +
     [read(f"C:/x/f{i}.ts", out="x", offset=1) for i in range(3)], None),   # 5 lookups, each could join the one before
    (None, LANE, [shell(f"git grep -n name{i} -- src", out=f"a.ts:1 name{i + 1}") for i in range(9)], None),  # a chain
    (None, LANE, [shell(f"echo {i}") for i in range(20)], None),                           # no lookups: no run
    (None, LANE, [shell(f"git grep -n name{i} -- src", out="No files found") for i in range(9)], None),  # retries
    (None, LANE, [shell(f"git grep -n a{i} -- src; git grep -n b{i} -- src") for i in range(9)], None),
    ("cd-prefix", LANE, [[shell(f"cd C:/w/x; echo {i}"), shell(f"echo b{i}")] for i in range(10)], None),
    ("rewrite", LANE, [[write("C:/x/a.md"), shell(f"echo {i}")] for i in range(3)], None),
    ("test-first", REVIEW, [shell(TEST), edit("C:/x/a.md")], None),
    ("big-output", LANE, [shell("git diff main", out="+" * 15000)], None),
    ("same-cmd", LANE, [[shell("git status -sb"), shell(f"echo {i}")] for i in range(3)], None),
    ("gate-unbacked", LANE, [write(REPORT, "GATE abcdef12 GREEN 4 parts")], None),       # no record
    (None, LANE, [edit(REPORT, "GATE abcdef12 BUSY 4 parts")], 60),                        # a rerun rewrote the record
    ("gate-unbacked", LANE, [shell(f"Add-Content {REPORT} 'GATE abcdef12 GREEN 4 parts'")], None),  # by script
    ("gate-unbacked", LANE, [shell(f"$p = \"{REPORT}\"; [IO.File]::AppendAllText($p, 'GATE abcdef12 GREEN')")], None),
    (None, LANE, [shell("$f='C:/x/t.py'; $s='GATE abcdef12 GREEN .md'; [IO.File]::WriteAllText($f,$s)")], None),
    (None, LANE, [write(REPORT, "GATE abcdef12 GREEN 4 parts")], -60),                     # the verdict came first
    (None, REVIEW, [edit("C:/x/a.md"), shell(TEST), [shell(LK + "look mapContainer"),
     shell("cd C:/x; git grep -n mapContainer -- src", out="+" * 14999)], [write("C:/x/a.md"), write("C:/x/b.md")],
     [shell("git status -sb"), write("C:/x/a.md")], shell("git status -sb"),
     shell("python3 tools/ci/gate.py run HEAD 'GATE abcdef12 GREEN'")], None),
]


class RoleTelemetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "opencode.db"
        self.now = int(time.time() * 1000)
        self.build(SESSIONS)
        self.seen = self.dir / "seen"
        self.seen.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, sessions):
        self.db.unlink(missing_ok=True)
        build_db(self.db, sessions, self.now)

    def run_tool(self, *args):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "--db", str(self.db), "--since", "1h",
                               "--seen-dir", str(self.seen), "--ci-dir", str(self.dir / "ci"), *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, done.stdout + done.stderr

    def roles(self, *args):
        rc, out = self.run_tool("--json", *args)
        return json.loads(out)["roles"]

    def test_roles_by_agent_alias_brief_title(self):
        r = self.roles()
        self.assertEqual(r["product"]["sessions"], 2)          # `product`, and `planner` by its old name
        self.assertEqual(r["builder"]["sessions"], 1)          # the lane brief
        self.assertEqual(r["architect"]["sessions"], 1)        # the old CTO title tag; a session with no call never counts
        self.assertEqual((r["coordinator"]["sessions"], r["other"]["sessions"]), (1, 1))
        self.assertTrue("cto" not in r and "planner" not in r)

    def test_a_spawn_is_never_the_coordinator_by_a_guess(self):
        for agent, title, brief, parent, want in ROLE_CASES:
            with self.subTest(title=title, brief=(brief or "")[:40]):
                self.assertEqual(role_data.role_of(agent, brief, title, parent), want)

    def test_classification(self):
        for role, call, want in CALLS:
            tool, inp, n = call if isinstance(call, tuple) else ("shell", {"command": call}, 0)
            with self.subTest(role=role, call=str(call)[:60]):
                got = telemetry_rules.classify(tool, inp, role, n)
                self.assertEqual(got, want if isinstance(want, tuple) else (want or "RAW", got[1], ""))

    def test_wide_and_checkout(self):
        for p, want in [("", True), ("src", True), ("app/src", True), ("src/scene/view", False),
                        ("tools/ci/gate.py", False), ("README.md", False)]:
            with self.subTest(p=p):
                self.assertEqual(telemetry_rules.wide(p), want)
        self.assertEqual(telemetry_rules.path_of(WT + "src\\model"), "src/model")
        self.assertEqual(telemetry_rules.path_of(f"C:/w/{NAME}/src/"), "src")

    def test_summary_and_examples(self):
        r = self.roles()
        lane, prod = r["builder"], r["product"]
        self.assertEqual(lane["rules"], {"code-def-grep": 1, "doc-whole-read": 1, "polling": 1})
        self.assertEqual((lane["adhoc"], lane["role_tool"], lane["mixed"]), (1, 1, 1))
        self.assertEqual(prod["rules"], {"docs-grep": 3, "searched-doc-whole": 1})   # a ranged read is fine
        self.assertEqual((prod["role_tool"], prod["share"]), (1, 0.8))              # 4 of its 5 calls
        self.assertEqual(r["coordinator"]["rules"], {"status-sweep": 1})            # a coordinator-only rule
        self.assertEqual(r["other"]["rules"], {})
        rc, out = self.run_tool("--examples", "coordinator", "status-sweep")
        self.assertTrue(rc == 0 and "- `git worktree list | Select -First 3`" in out, out)  # the command, not the head
        rc, out = self.run_tool("--examples", "planner", "searched-doc-whole")
        self.assertEqual(rc, 0, out)
        self.assertIn("# product / searched-doc-whole: 1 examples (of 1)", out)
        self.assertIn("- `docs/DECISIONS.md`", out)
        self.assertIn("| Replaceable | Mixed | Share |", self.run_tool()[1])
        self.assertEqual(self.run_tool("--sinse", "1h")[0], 2)

    def test_flags_and_state_alert_once(self):
        rc, out = self.run_tool("--flag-min", "2")
        self.assertEqual(rc, 1, out)
        self.assertIn("- NEW product: 4 replaceable calls (80% of its shell calls); top docs-grep x3 -> find.py", out)
        state = self.dir / "state.json"
        rc, out = self.run_tool("--flag-min", "2", "--state", str(state))
        self.assertTrue(rc == 0 and "replaceable calls" not in out, out)           # the first run is the baseline
        self.build({**SESSIONS, "s-prod2": ("product", "", "go", [shell(DOCS_GREP)] * 6
                                            + [shell("git grep -n x -- docs/specs")])})
        log = self.dir / "log" / "tooluse.md"
        rc, out = self.run_tool("--flag-min", "2", "--state", str(state), "--log", str(log))
        self.assertEqual(rc, 1, out)
        self.assertIn("- NEW product: 11 replaceable calls", out)
        line = log.read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(line, r"^\d{4}-\d\d-\d\d \d\d:\d\d TOOLUSE flag=share role=product rule=docs-grep n=11 "
                               r"share=0\.\d+ hint=\"find\.py <term> / kmap\.py <topic>\"$")
        rc, out = self.run_tool("--flag-min", "2", "--state", str(state))
        self.assertTrue(rc == 0 and "- product: 11 replaceable calls" in out, out)  # alerted once
        old = json.loads(state.read_text(encoding="utf-8"))
        state.write_text(json.dumps({k: v for k, v in old.items() if k != "rules"}), encoding="utf-8")  # older rules
        for _ in range(2):                                                          # redone once, and logged
            rc, out = self.run_tool("--flag-min", "2", "--state", str(state), "--log", str(log))
            self.assertTrue(rc == 0 and "replaceable calls" not in out, out)
        redone = [x for x in log.read_text(encoding="utf-8").splitlines() if "rebaseline" in x]
        self.assertEqual(len(redone), 1, redone)
        self.assertTrue(redone[0].endswith(" TOOLUSE rebaseline rules=telemetry-precise"), redone)

    def test_inline_helpers_and_silent_roles(self):
        more = {f"s-h{i}": ("general", "", "You are executor E1", [shell("function cut($s) { $s }; cut 1")] * 4)
                for i in range(3)}
        more.update({f"s-q{i}": ("general", "", "You are the librarian of p", [shell("ls")]) for i in range(3)})
        self.build(more)
        rc, out = self.run_tool()
        self.assertEqual(rc, 1, out)
        self.assertIn("| `cut` | 12 | 3 | builder |", out)
        self.assertIn("NEW inline helper `cut` typed 12 times in 3 sessions (builder): a missing tool?", out)
        self.assertIn("NEW librarian: 3 sessions and no tools/ script call at all", out)

    def test_offmap_reads_need_the_map(self):
        self.assertEqual(self.roles()["builder"]["mapped_sessions"], 0)             # it never asked kmap
        (self.seen / "s-lane.json").write_text(json.dumps({"paths": ["src/model/minimap.ts"]}), encoding="utf-8")
        lane = self.roles()["builder"]
        self.assertEqual((lane["reads"], lane["offmap"]), (2, 1))                  # start reads never count

    def test_session_smells(self):
        for rule, brief, parts, ci_at in SMELLS:
            with self.subTest(rule=rule, first=str(parts[0])[:80]):
                ci = self.dir / "ci"
                for f in ci.glob("*.json"):
                    f.unlink()
                if ci_at is not None:
                    ci.mkdir(exist_ok=True)
                    (ci / "abcdef12.json").write_text(json.dumps({"at": self.now // 1000 + ci_at, "verdict": "GREEN"}))
                self.build({"s-x": ("general", "", brief, parts)})
                rc, out = self.run_tool("--json")
                got = {f["key"].split(":")[0] for f in json.loads(out)["session_flags"]}
                self.assertEqual(got, {rule} if rule else set(), out)

    def test_step_columns(self):
        self.build({"s-long": ("general", "", LANE, [shell(f"echo {i}") for i in range(100)] + [
            [shell(LK + "look mapContainer"), shell("git grep -n mapContainer -- src")]]),
            "s-short": ("general", "", LANE, [[shell("rg x"), shell("echo 1")]])})
        lane = self.roles()["builder"]
        self.assertEqual((lane["steps"], lane["one_call"], lane["over_100"]), (102, 100, 1))
        self.assertEqual((lane["lk_look"], lane["greps"]), (1, 2))
        rc, out = self.run_tool()
        self.assertIn("| 1-call steps | 1-command lookups in a row | Over 100 steps | lk look : greps |", out)
        self.assertIn("| 98% | 0 | 1 | 1 : 2 |", out)


if __name__ == "__main__":
    unittest.main()
