"""`tools/work/roles.py` and its registry `roles.json`: the agent files, `helper.md` and the command models match the
registry (`check`); `set` regenerates them; `may` says no for a role that is off or on-request without an ask, and
warns (or, in `block` mode, says no) over a week's budget; and each role's promises hold in its generated agent file,
read the way opencode reads it (the last matching rule wins), in both git forms.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import coord_denies  # noqa: E402
import roles  # noqa: E402
import role_data  # noqa: E402

TOOL = HERE / "roles.py"
TEMPLATE = ROOT.name == "always" and (ROOT.parent / "team").is_dir()  # the kit's own copy: its groups, unfilled
RULE = re.compile(r'\{action: ("(?:[^"\\]|\\.)+"), resource: ("(?:[^"\\]|\\.)*"), effect: (\w+)\}')  # JSON strings
ALLOW_WORDS = ("Remove-Item", "rm", "pwsh", "pwsh.exe", "powershell", "powershell.exe", "glab", "gh")  # the coordinator's
PREFIXES = ("", "C:/x/git.exe ")  # an `.exe` command had text before it (2026-11-28), none on 2026-12-01 (`shell_note`)
RUNS = ("",)  # a read that must run: the command starts with its program (2026-12-01), so no prefix form
CHAIN = re.compile(r"\|\||&&|[|;]")
# The shapes a `*` may touch a letter in (any `.` or `python` let `*rm.*` through): an exe's or a script's path tail
# (`*python3*.exe`, `*roles.py`) or a python launcher before a script (`python*`, `python*roles.py`).
PATH_SHAPE = re.compile(r"^(\*[\w?]+\*?\.(exe|py)|python\*([\w?]+\.py)?)$")
DRIVEN = ("tools/work/roles.json", "tools/work/helper.md", ".opencode", "docs/workflow", "docs/PLANNING.md")
TREE = None  # what the registry drives: this checkout, or (in the kit) its groups merged
SOLO = None  # in the kit: the solo scale's merge, whose own `coordinator.md` a `roles.json` edit regenerates too
REG = {}
FILES = []


def merged(groups) -> Path:
    """The kit's `groups` copied into one temp tree, later groups over earlier ones, `dot-opencode` as `.opencode`."""
    tree = Path(tempfile.mkdtemp())
    for g in groups:
        for src in (ROOT.parent / g).rglob("*"):
            rel = src.relative_to(ROOT.parent / g)
            if src.is_file() and "__pycache__" not in rel.parts and rel.parts[0] in ("dot-opencode", "docs", "tools"):
                rel = Path(".opencode", *rel.parts[1:]) if rel.parts[0] == "dot-opencode" else rel
                (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, tree / rel)
    return tree


def setUpModule():
    global TREE, SOLO, REG, FILES
    TREE = ROOT
    if TEMPLATE:
        TREE, SOLO = merged(("always", "team", "reviewers")), merged(("always", "solo", "reviewers"))
    REG = json.loads((TREE / "tools/work/roles.json").read_text(encoding="utf-8"))
    FILES = [n for n, r in REG["roles"].items() if r["agent"].get("file") and roles.present(TREE, r)]


def tearDownModule():
    if TEMPLATE:
        for tree in (TREE, SOLO):
            shutil.rmtree(tree, ignore_errors=True)


def run(*args):
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    return done.returncode, done.stdout + done.stderr


def rules_of(role, tree=None):
    text = ((tree or TREE) / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8")
    return [(json.loads(act), json.loads(res), eff) for act, res, eff in RULE.findall(text)]


def wild(pat):
    return re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pat), re.I | re.S)


def decide(role, action, resource, tree=None):
    """opencode's reading: the base policy allows, then every matching rule in order, the last one wins.
    Like opencode 2.4.1, a `\\` reads as `/` in the rule and in the resource."""
    effect = "allow"
    for act, res, eff in rules_of(role, tree):
        if wild(act).fullmatch(action) and wild(res.replace("\\", "/")).fullmatch(resource.replace("\\", "/")):
            effect = eff
    return effect


def parts(cmd):
    """The subcommands opencode checks one by one (measured: `|`, `;`, `&&` split), quotes kept whole."""
    out, cur, quote, i = [], "", "", 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif CHAIN.match(cmd, i):
            out.append(cur.strip())
            cur, i = "", i + len(CHAIN.match(cmd, i).group(0))
            continue
        cur += c
        i += 1
    return [p for p in out + [cur.strip()] if p]


def shell(role, cmd, prefixes=PREFIXES, tree=None):
    """{allow} or {deny} (a set: one per prefix form): a chain is refused when any of its subcommands is; git-guard.js
    refuses a coordinator call with a TAB or a `\\`-newline that names roles.json, roles.py or gate_coord.py."""
    if role == "coordinator" and re.search(r"\t|\\\r?\n", cmd) and re.search(r"roles\.(json|py)|gate_coord\.py", cmd, re.I):
        return {"deny"}
    return {"deny" if any(decide(role, "shell", p + part, tree) == "deny" for part in parts(cmd)) else "allow"
            for p in prefixes}


def git_forms(verb_args):
    return [f"git {verb_args}", f"git -C C:/p/x-wt/y {verb_args}", f"git -C . {verb_args}"]


def present(*names):
    return [n for n in names if n in FILES]


CMD = re.compile(r"`((?:git|python3?|pwsh|npm|npx|docker|ssh|Select-String|Get-Content|rg) [^`]+)`")
NEG = re.compile(r"\b(never|don't|do not|no |not |refuse|forbid|instead of)\b", re.I)


def required(role):
    """The commands a role's own briefs tell it to run (backticked, a tool first), placeholders filled in; a command
    in a sentence that forbids it (never, not, ...) is skipped."""
    got = set()
    for rel in REG["roles"][role].get("briefs", []):
        p = TREE / rel
        for line in (p.read_text(encoding="utf-8").splitlines() if p.is_file() else []):
            for m in CMD.finditer(line):
                if not NEG.search(line[max(0, m.start() - 80):m.start()]):
                    got.add(re.sub(r"\[[^\]]*\]", "", re.sub(r"<[^>]*>", "x", m.group(1))).strip())
    return sorted(got)


class Rules(unittest.TestCase):
    def test_the_files_match_the_registry(self):
        """In the kit, each scale's merge: a `roles.json` edit regenerated in the team merge alone left solo's
        `coordinator.md` with the old denies, seen only by a deploy test."""
        for tree in filter(None, (TREE, SOLO)):
            with self.subTest(tree="solo" if tree == SOLO else "team"):
                rc, out = run("--registry", str(tree / "tools/work/roles.json"), "check")
                self.assertEqual(rc, 0, out)
                self.assertTrue((tree / ".opencode/agents/coordinator.md").is_file())  # the file that drifted is checked

    def test_every_agent_keeps_the_ladder(self):
        self.assertIn("helper", FILES)
        for role in FILES:
            with self.subTest(role=role):
                text = (TREE / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8")
                asks = [act for act, res, eff in rules_of(role) if eff == "ask"]  # only its `agent.ask`, and only
                self.assertEqual(asks, REG["roles"][role]["agent"].get("ask", []))  # in a role the owner answers:
                self.assertTrue(not asks or REG["roles"][role]["agent"].get("question"), role)  # nobody answers a
                kept = REG["roles"][role]["agent"].get("keep", [])  # spawned session; a kept action: allowed outright
                for action in ("skill", "execute", "playwright_*", "serena_*", "generate_image"):
                    if action not in kept:
                        self.assertEqual(decide(role, action, "*"), "deny")
                for act, res, eff in rules_of(role):
                    if act == "shell" and res != "*":                       # a word is whole, never a substring:
                        for tok in res.split(" "):                          # no `*` touching a letter, but inside a
                            if re.search(r"\*[A-Za-z]|[A-Za-z]\*", tok):   # flag, a path shape, npx's 2nd-npx deny
                                second = eff == "deny" and re.fullmatch(r"(\*[ \"'])?npx \*npx\*( \*)?", res)
                                self.assertTrue(tok.startswith("-") or PATH_SHAPE.match(tok) or second  # or the coordinator's
                                                or res in coord_denies.SELF_RULES, (res, tok))  # own policy's files
                r = REG["roles"][role]
                self.assertEqual(decide(role, "question", "*"), "allow" if r["agent"].get("question") else "deny")
                self.assertEqual(decide(role, "websearch", "x"),
                                 "allow" if role in ("architect", "product", "librarian", "designer") else "deny")
                want = [f"model: {roles.model_line(r)}"] if r["agent"].get("pin_model", True) else []
                self.assertEqual(re.findall(r"(?m)^model: .*$", text.split("\n---\n", 1)[0]), want)
                self.assertEqual("## Hand reads to `helper`" in text, role != "helper")  # every role hands reads over
                self.assertIn("**A refused call is not an answer.**", text)  # a refusal never reads as "not found"

    def test_a_kept_action_beats_a_global_deny(self):
        """A global agent of the same name loads first and the project's rules append to it, the last match winning:
        a kept action with no rule of its own stayed denied by the global one, and an upgrade's `gen` dropped a
        project's own allows. So each kept action gets an allow, and a role with no `keep` allows no whole action."""
        self.assertTrue([r for r in FILES if REG["roles"][r]["agent"].get("keep")], "no role with agent.keep")
        common = [act for act, _ in REG["common_deny"]]
        for role in FILES:
            kept = REG["roles"][role]["agent"].get("keep", [])
            with self.subTest(role=role):
                own = rules_of(role)
                self.assertEqual([act for act, res, eff in own if res == "*" and eff == "allow"], kept)
                for act in dict.fromkeys(common + kept):
                    under = [(act, "*", "deny"), *own]  # the global agent's deny first, then this file's rules
                    last = [eff for a, res, eff in under if res == "*" and wild(a).fullmatch(act)][-1]
                    self.assertEqual(last, "allow" if act in kept else "deny", act)

    def test_a_worktree_removal_waits_for_the_owner(self):
        """The coordinator keeps `opencode_*` (one allow), which let `opencode_worktree_remove` run with no prompt, its
        `force` too (it deletes modified and untracked files). Its `agent.ask` adds an ask after that allow, so the
        last match asks in each scale's file, over a global agent's allow; no role's last match for it is an allow."""
        tool = "opencode_worktree_remove"
        for tree in filter(None, (TREE, SOLO)):
            for role in [r for r in FILES if (tree / ".opencode" / "agents" / f"{r}.md").is_file()]:
                with self.subTest(tree="solo" if tree == SOLO else "team", role=role):
                    own = rules_of(role, tree)
                    under = [("opencode_*", "*", "allow"), *own]  # a global agent's allow first, then this file's
                    last = [eff for act, res, eff in under if res == "*" and wild(act).fullmatch(tool)][-1]
                    self.assertNotEqual(last, "allow")
                    if role == "coordinator":
                        self.assertEqual(last, "ask")
                        self.assertGreater(own.index((tool, "*", "ask")), own.index(("opencode_*", "*", "allow")))

    def test_who_never_pushes_resets_or_merges(self):
        for verbs, who in ((("push origin main", "push"), ("builder", "reviewer", "plan-review", "pregroomer", "helper")),
                           (("reset --hard HEAD~1",), ("reviewer", "plan-review", "pregroomer", "helper")),
                           # not the reviewer: its brief has it merge main before its verdict
                           (("merge main",), ("plan-review", "pregroomer", "helper"))):
            for role in present(*who):
                for cmd in [c for v in verbs for c in git_forms(v)]:
                    self.assertEqual(shell(role, cmd), {"deny"}, (role, cmd))

    def test_every_command_a_brief_requires_is_allowed(self):
        """A deny must never break what the role's own brief tells it to do (the reviewer's `git merge main`)."""
        for role in [r for r in FILES if REG["roles"][r].get("briefs")]:
            for cmd in required(role):
                self.assertEqual(shell(role, cmd, RUNS), {"allow"}, (role, cmd))

    def test_git_bans_come_from_one_list(self):
        """Every banned git subcommand goes through `git_deny`, which writes both forms (`git <v>`, `git -C <p> <v>`)."""
        for name in FILES:
            a = REG["roles"][name]["agent"]
            self.assertFalse([r[0] for r in a.get("shell_rules", []) if "git " in r[0]], name)
            for verb in a.get("git_deny", []):
                v = verb.replace("*", "x")
                self.assertEqual(shell(name, f"git -C C:/w {v} y"), {"deny"}, (name, verb))
                self.assertEqual(shell(name, f"git {v} y"), {"deny"}, (name, verb))

    def test_brief_bans_hold(self):
        bans = {"builder": ["pull", "config core.bare true", "worktree remove x", "checkout main", "switch main",
                            "clean -fdx"],
                "reviewer": ["worktree remove x"], "integrator": ["worktree remove x"]}
        for role in present(*bans):
            for cmd in [c for v in bans[role] for c in git_forms(v)]:
                self.assertEqual(shell(role, cmd), {"deny"}, (role, cmd))

    def test_real_lookups_run(self):
        lookups = ["rg -n parseConfig src", 'rg -n "a|b" docs', "git log --oneline -5",
                   "Select-String -Pattern model docs/ARCHITECTURE.md", "git -C C:/p/x-wt/y log --oneline -5 | Select-String Fix"]
        chained = ("git -C C:/p/x-wt/y log", "cd C:/p/x-wt/y; git log")  # the helper's form: no `-C`
        for role in FILES:
            for cmd in ([c.replace(*chained) for c in lookups] if role == "helper" else lookups):
                self.assertEqual(shell(role, cmd, RUNS), {"allow"}, (role, cmd))
        for role in present("builder", "reviewer"):
            self.assertEqual(shell(role, "git merge main", RUNS), {"allow"}, role)  # a lane merges main when it must
        for cmd in ("git log -3", "cd .; git status --short", "cd x; git show HEAD:docs/a.md", "rg -n parse src",
                    "Get-Content docs/a.md -TotalCount 40", "python3 -I -X utf8 tools/kmap/kmap.py x --level 3",
                    "cd C:/p/x-wt/y; rg -n x docs", "cd C:/p/x-wt/y; git log -5"):
            self.assertEqual(shell("helper", cmd, RUNS), {"allow"}, cmd)

    def test_helper_only_reads(self):
        for cmd in ("Set-Content a.md x", "Get-Content a.md > b.md", "python -I -c 1", "python3 -I -c 1",
                    "Remove-Item -Recurse x", "python3 -I -X utf8 -m pip install x",
                    "git -C . checkout main", "git commit -m x", "npm ci",
                    # each subcommand of a chain is checked alone (measured), and every word is whole
                    "Get-Content a.md; npm ci", "git log -1 && git push", "git log | Out-File x.txt", "rg x | sh",
                    "Get-Content a.md; sh", "git log -1 && sh", "del x.txt", "iex x", "curl x",
                    "git clean -fdx -e org x", "npm ci --prefix rg x", "git stash", "git -C . restore src/a.ts",
                    "git branch -D main", "git -C . worktree add ../x", "python -I -c \"import os\" tools/work/map.py x",
                    "python3 -I -c \"import os\" tools/work/map.py x", "python3", "python3 -I",
                    # no `git -C` read (it is `cd <folder>; git ...`), and a `cd` chains nothing in
                    "git -C . log -1", "cd x; git tag log", "cd x; git push", "'x' | cd -Path {evil}", "cd {evil}"):
            self.assertEqual(shell("helper", cmd), {"deny"}, cmd)
        for path in ("src/a.ts", "C:/p/x/.work/x/review.md"):
            self.assertEqual(decide("helper", "edit", path), "deny")

    def test_every_named_tool_exists(self):
        """A `tools/...py` path a kit doc or registry names is a file in one of the kit's groups (a moved tool)."""
        if not TEMPLATE:
            self.skipTest("the kit's own check: a deployed tree lacks the groups it did not take")
        groups = [g for g in ROOT.parent.iterdir() if g.is_dir()]
        have = {p.relative_to(g).as_posix() for g in groups for p in g.rglob("*.py")}
        for g in groups:
            for p in g.rglob("*"):
                if p.suffix in (".json", ".md") and p.is_file():
                    for m in re.finditer(r"(?<![\w/.-])(tools/[\w./-]+?\.py)\b", p.read_text(encoding="utf-8")):
                        self.assertIn(m.group(1), have, p)

    def test_general_gets_no_skills_list(self):
        """A session spawned without a role's agent runs as the built-in `general`: its override only drops the skills."""
        cfg = json.loads((TREE / ".opencode" / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["agent"]["general"], {"permission": {"skill": {"*": "deny"}}})

    def test_a_child_session_may_call_helper(self):
        """OpenCode refuses a subagent call past `experimental.subagent_depth` (default 1: "Subagent depth limit
        reached"), so a lane or a reviewer, itself a child, could hand no read to `helper`. The project config sets
        at least SUBAGENT_DEPTH and keeps an owner's deeper one and the other keys; a top-level `subagent_depth` (which
        `opencode-ai` keeps over the experimental one) moves in."""
        cfg = json.loads((TREE / ".opencode" / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["experimental"]["subagent_depth"], roles.SUBAGENT_DEPTH)
        self.assertEqual(roles.SUBAGENT_DEPTH, 2)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".opencode").mkdir()
        for before, want in [(None, 2), ({}, 2), ({"experimental": {"subagent_depth": 1, "x": 1}}, 2),
                             ({"experimental": {"subagent_depth": 3}}, 3), ({"experimental": {"subagent_depth": "x"}}, 2),
                             ({"subagent_depth": 1}, 2), ({"subagent_depth": 4, "experimental": {"x": 1}}, 4),
                             ({"experimental": None}, 2)]:
            with self.subTest(before=before):
                p = tmp / ".opencode" / "opencode.json"
                p.unlink(missing_ok=True)
                if before is not None:
                    p.write_text(json.dumps(before), encoding="utf-8")
                got = json.loads(roles.general_config(tmp))
                self.assertEqual(got["experimental"]["subagent_depth"], want)
                self.assertNotIn("subagent_depth", got)
                self.assertEqual(got["experimental"].get("x"), ((before or {}).get("experimental") or {}).get("x"))

    def test_no_program_hides_behind_an_allowed_word(self):
        """The leading `*` of `* rg` also holds the program, so a script ran behind a read word (roles.json `allowlist`)."""
        smuggled = ["python tools/ci/gate.py ship rg", "python -m pip install x cat", "python x.py ls",
                    "py -m http.server cat", "python -m foo tools/kmap/kmap.py x", "C:\\x\\python.exe evil.py rg",
                    "python x.py git log", "python evil.py python -I -X utf8 tools/kmap/kmap.py x",
                    "uv run x.py cat", "git push origin python -I tools/work/map.py", "python tools/work/map.py src > o.md",
                    "pip install x rg",
                    # the launcher is `python3` (C1): its own forms, and no bare `python` is left behind it
                    "python3 tools/ci/gate.py ship rg", "python3 -m foo tools/kmap/kmap.py x", "C:\\x\\python3.exe evil.py rg",
                    "python3 evil.py python3 -I -X utf8 tools/kmap/kmap.py x", "git push origin python3 -I tools/work/map.py",
                    "python3 tools/work/map.py src > o.md", "python -I -X utf8 tools/kmap/kmap.py x",
                    "python tools/work/map.py src",
                    # an allowed program runs or writes through its own flags, or the shell runs an argument
                    "rg --pre ./evil.ps1 foo", "rg --pre=evil foo", "rg --pre-glob *.md --pre x foo", "rg --hostname-bin=evil -n x",
                    "git -C . -c core.pager=evil log", "git -c core.pager=evil log", "git -C C:/x -c alias.l=!evil l",
                    "git --config-env=core.pager=X log", "git --exec-path=. log", "git -C . -c diff.external=evil.exe diff",
                    "git diff --output=x.md", "git log -p --output x.md", "git diff --ext-diff", "git show --ext-diff x",
                    "git grep -Oevil foo", "git grep -nOevil foo", "git grep --open-files-in-pager=evil foo",
                    "rg foo >out.md", "rg foo 2>e.txt", "rg foo *>a.txt", "cat x >>y", "rg foo (Get-Date)", "rg foo a(Get-Date)",
                    "rg foo $(date)", "rg foo \"$(date)\"", "rg foo `date`", "Get-Content -Path {evil}", "cat -Path {evil}",
                    "ls x {evil}", "Select-String x -Path {evil}", "GIT_PAGER=evil git log", "RIPGREP_CONFIG_PATH=x rg foo",
                    "& .\\evil.ps1 rg", "perl x.pl rg", "ruby x.rb cat", "wscript x.js rg", "cscript x.vbs rg", "wsl ls",
                    "mshta x.hta rg", "rundll32 x.dll,y rg", "Invoke-Command {x} rg", "xargs evil < f rg", "sudo cat x",
                    # got through live on macOS, zsh and bash alike (roles.json `shell_measured_mac`), and their kin
                    "touch x ls", "zsh -c 'touch x' cat", "osascript -e 'do shell script \"x\"' rg", "command touch x cat",
                    "open -g x ls", "tee x < a.md cat", "mkdir x ls", "eval 'x' cat", "exec x cat", "source x.sh ls",
                    "cp a.md b.md ls", "mv a.md b.md ls", "find . -delete rg", "sed -i x a.md cat", "awk x a.md cat",
                    "dash -c x ls", "ln -s a b ls", "chmod +x a cat", "launchctl load x ls", "wget x cat",
                    "touch x python3 -I -X utf8 tools/work/map.py x",
                    # an allow holds a `*` only last: a program before an allowed word, named or not, quoted, escaped
                    # or wrapped, and any verb behind `git -C <path>`
                    "hostname rg", "whoami Get-Content x", "hostname git log -1", "evil.exe rg", "evil.exe Get-Content x",
                    "N''ew-Item x Get-Content", "N''ew-Item x.txt rg", "Ne`w-Item x.txt rg", "t''ouch x ls", "t\\ouch x cat",
                    "nice 'touch' x ls", "time 'touch' x ls", "\\\\rg x", "hostname cd x",
                    "git -C . symbolic-ref HEAD refs/heads/x log", "git -C . reflog expire --all log",
                    "git -C . update-index --chmod=+x log", "git -C . gc --prune=now log", "git -C . tag log",
                    "git -C . branch log", "git -C . remote show"]
        for role in [r for r in FILES if REG["roles"][r]["agent"].get("shell_allow")]:
            for cmd in smuggled:
                self.assertEqual(shell(role, cmd), {"deny"}, (role, cmd))
            for cmd in (". .\\evil.ps1 rg", "start .\\evil.exe rg"):  # pwsh syntax, an alias: no `.exe` text in front
                self.assertEqual(decide(role, "shell", cmd), "deny", (role, cmd))
            # a listed name the shell rebuilds, quoted, escaped, by path or by expansion (`shell_measured_mac`)
            for cmd in ("'touch' x ls", "\"zsh\" -c 'touch x' cat", "'perl' -e 'x' cat", "\\touch x ls",
                        "/usr/bin/touch x ls", "${u:-touch} x ls"):
                self.assertEqual(decide(role, "shell", cmd), "deny", (role, cmd))
            for cmd in ("rg -n foo src", "git log -3", "python3 -I -X utf8 tools/kmap/kmap.py x",
                        "python3 tools/work/map.py src", "python3 -I -X utf8 tools/work/find.py x", "rg -c foo src",
                        "rg -n start src", "rg -n --glob *.md x .", "cd .; git log -3 --output-indicator-new=+",
                        "git diff main -- x", "git log --format=%h -- x", "cat x", "head -n 5 x", "ls src"):
                self.assertEqual(shell(role, cmd, RUNS), {"allow"}, (role, cmd))

    def test_an_allow_holds_a_star_only_last(self):
        """A `*` first or in the middle of an allow lets a program run before the word (`* rg`) or any verb after
        `git -C *`; only an allow's last character may be one."""
        for role in [r for r in FILES if REG["roles"][r]["agent"].get("shell_allow")]:
            bad = [res for act, res, eff in rules_of(role) if act == "shell" and eff == "allow" and "*" in res[:-1]]
            self.assertFalse(bad, role)

    def test_no_climbing_out_of_an_edit_allowlist(self):
        for role in FILES:
            edit = REG["roles"][role]["agent"].get("edit")
            for allowed in (edit.get("only", []) if isinstance(edit, dict) else []):
                base = allowed.replace("*/", "C:/x/").replace("*", "a.md")
                self.assertEqual(decide(role, "edit", base), "allow", (role, base))
                self.assertEqual(decide(role, "edit", base.replace("a.md", "../../src/a.ts")), "deny", (role, base))

    def test_every_shipped_budget_is_a_seed(self):
        """The kit's budgets are a starting guess, not this project's history: `may` says so until the owner sets one."""
        if not TEMPLATE:
            self.skipTest("a deployed registry holds the owner's own budgets")
        for name, r in REG["roles"].items():
            self.assertIs(r["budget"].get("seed"), True, name)

    def test_no_body_names_a_model_or_a_price(self):
        """The owner picks the models at deploy: a body states the cost rule, prices stay in model-prices.json."""
        lit = re.compile(r"\b(haiku|sonnet|opus|fable|gpt-?\d|gemini|llama|qwen)\b|\$\d", re.I)
        texts = {"tools/work/helper.md": (TREE / "tools/work/helper.md").read_text(encoding="utf-8")}
        for role in FILES:
            texts[role] = (TREE / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]
        for where, text in texts.items():
            self.assertIsNone(lit.search(re.sub(r"`[^`]*`", "", text)), where)  # a code span: a filled-in model id

    def test_a_subagent_roles_command_runs_as_its_child_session(self):
        """A command with no `agent:` runs in the calling session on the command's model (`/ask` switched a
        coordinator's own session to the small model): a subagent role's command names its agent and `subtask: true`;
        a primary role's command makes the session it is typed in that role (its agent: colour, permissions), so it
        names its agent with no `subtask:`. A role this checkout lacks (solo: no lane brief, so no builder agent; its
        `/builder` runs in the owner's own session) is skipped."""
        for role, r in REG["roles"].items():
            if not roles.present(TREE, r):
                continue
            for c in r.get("commands", []):
                p = TREE / ".opencode" / "commands" / f"{c}.md"
                if not p.is_file():
                    continue
                head = p.read_text(encoding="utf-8").split("---\n")[1]
                with self.subTest(command=c):
                    self.assertEqual(f"agent: {role}\n" in head, bool(r["agent"].get("file")))
                    self.assertEqual("subtask: true\n" in head, r["agent"].get("mode") == "subagent")

    def test_pi_gets_each_command_with_its_roles_body_only_where_pi_is_deployed(self):
        """pi has no agent files (docs/workflow/pi.md): `.pi/prompts/<c>.md` is the command's description, the role's
        whole agent body, then the command's text; `.pi/settings.json` starts on the seat role's model. No `.pi/`:
        nothing. Every OpenCode agent file and command has its twin there (a missing one fails)."""
        want, cfg = roles.expected(REG, TREE), roles.config_dir(TREE)
        here = lambda reg: {n: r for n, r in reg["roles"].items() if roles.present(TREE, r)}
        pi_of = lambda root, reg=REG: roles.roles_pi.files(reg, root, here(reg), want, cfg, roles.HEADER)

        def strict(head):
            """{key: value} of a frontmatter as YAML reads it: a `"..."` value is a JSON string; a plain one holding
            `: ` or ` #`, or starting with an indicator, is not YAML, and pi skips that whole prompt."""
            out = {}
            for line in (l for l in head if not l.startswith("#")):
                k, sep, v = line.partition(": ")
                self.assertTrue(sep and k.isidentifier(), line)
                bad = ": " in v or " #" in v or (v[:1] and v[:1] in "-?:,[]{}#&*!|>'\"%@`")
                self.assertFalse(bad and not v.startswith('"'), f"not YAML, pi skips the prompt: {line}")
                out[k] = json.loads(v) if v.startswith('"') else v
            return out

        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(roles.roles_pi.on(tmp))
            got = pi_of(Path(tmp))
            prompts = {p.name: roles.roles_pi.split(t) for p, t in got.items() if p.parent.name == "prompts"}
            for name, (head, body) in prompts.items():
                with self.subTest(frontmatter=name):
                    strict(head)
                with self.subTest(handover=name):  # the OpenCode command's line alone, and it names no single env
                    self.assertLessEqual(body.count(".work/seat-handover.md"), 1)
                    self.assertNotIn("vibecode switch opencode", body)
            owners = {c: n for n, r in here(REG).items() for c in r.get("commands", [])}
            for src in {p for p in want if p.parent == cfg / "commands"} | set((cfg / "commands").glob("*.md")):
                with self.subTest(command=src.stem):
                    head, body = prompts[src.name]
                    own = roles.roles_pi.split(want.get(src) or src.read_text(encoding="utf-8"))
                    self.assertEqual(strict(head), {"description": l[len("description: "):]
                                                    for l in own[0] if l.startswith("description: ")})
                    last = roles.roles_pi.HOP_LINE if src.stem == "coordinator" else ""  # the owner's one chat: hop
                    self.assertTrue(body.rstrip().endswith((own[1].strip() + "\n\n" + last).strip()), src)
                    r = REG["roles"].get(owners.get(src.stem), {"agent": {}})
                    self.assertEqual(body.startswith(roles.HEAD_TITLE), bool(r["agent"].get("file")), src)
            for agent in (p for p in want if p.parent == cfg / "agents"):
                with self.subTest(agent=agent.stem):
                    self.assertTrue(any(roles.roles_pi.split(want[agent])[1].strip() in b for _, b in prompts.values()))
            reg = json.loads(json.dumps(REG))
            for model, effort, keys in (("prov/some-id", "high", {"defaultProvider": "prov", "defaultModel": "some-id",
                                                                   "defaultThinkingLevel": "high"}),
                                        ("prov/some-id#low", "fast", {"defaultProvider": "prov", "defaultModel": "some-id"}),
                                        ("{" + "{M_COORD}}", None, {})):  # split: a deploy fills a whole one
                with self.subTest(model=model, effort=effort):
                    reg["roles"]["product"].update(model=model, effort=effort)  # no lane brief in tmp: /product first
                    self.assertEqual(json.loads(pi_of(Path(tmp), reg)[Path(tmp, ".pi", "settings.json")]), keys)

    def test_pin_model_false_leaves_the_model_to_the_session(self):
        """`agent.pin_model: false` writes no `model:` line, so the session keeps the model the owner opened it on (a
        coordinator whose owner picks per session); unset, the role's pin. `model` still feeds `show` and the costs."""
        r = json.loads(json.dumps(REG["roles"]["architect"]))
        for pin, want in ((None, [f"model: {roles.model_line(r)}"]), (False, [])):
            with self.subTest(pin_model=pin):
                r["agent"].pop("pin_model", None)
                if pin is not None:
                    r["agent"]["pin_model"] = pin
                head = roles.agent_file(REG, "architect", r, root=TREE).split("\n---\n", 1)[0]
                self.assertEqual(re.findall(r"(?m)^model: .*$", head), want)

    def test_every_agent_file_has_its_roles_own_colour(self):
        """Each role keeps one colour in opencode's UI (`color` in its agent file; opencode otherwise picks one): no
        two roles share one, and the coordinator is soft gold (`#d7a657`, the owner's pick 2026-12-09: the ochre read brown), so the owner's entry point stands out."""
        colours = {n: r.get("color") for n, r in REG["roles"].items() if r["agent"].get("file")}
        self.assertEqual(colours["coordinator"], "#d7a657")
        self.assertEqual(len(set(colours.values())), len(colours), colours)
        for role in FILES:
            head = (TREE / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
            with self.subTest(role=role):
                self.assertRegex(colours[role] or "", r"^#[0-9a-f]{6}$")
                self.assertIn(f'\ncolor: "{colours[role]}"\n', head + "\n")

    def test_only_the_helper_has_a_shell_allowlist(self):
        """Only the helper refuses every command first; another role's allow reopens a delete its own deny closed (the
        coordinator: one file under `.work/` or the OS temp folder; a script by `pwsh -File`, its interpreters denied;
        the reads of `glab` and `gh`, `coord_denies.READS`)."""
        for name in FILES:
            rules = [(res, eff) for act, res, eff in rules_of(name) if act == "shell"]
            self.assertEqual(("*", "deny") in rules, name == "helper", name)
            allows = [res for res, eff in rules if eff == "allow"]
            if name != "helper":
                self.assertTrue(all(r.split(" ")[0] in ALLOW_WORDS for r in allows), (name, allows))
                self.assertEqual(bool(allows), name == "coordinator", (name, allows))

    def test_the_spawned_briefs_point_at_helper(self):
        for role in present("builder", "reviewer", "integrator"):
            first = REG["roles"][role]["briefs"][0]
            self.assertIn("tools/work/helper.md", (TREE / first).read_text(encoding="utf-8"), first)

    def test_every_brief_points_at_the_helper_rule_instead_of_restating_it(self):
        """The helper rule is a count (`tools/work/helper.md`); a brief that restated it as "use it, don't be shy" let a
        session read 5 files itself before it thought of a helper."""
        lines = [(f.name, l) for f in TREE.glob("docs/**/*.md") for l in f.read_text(encoding="utf-8").splitlines()
                 if "**Hand reads to `helper`**" in l]
        for name, line in lines:
            self.assertTrue("rule" in line and "`tools/work/helper.md`" in line and "shy" not in line, (name, line))
        text = (TREE / "tools" / "work" / "helper.md").read_text(encoding="utf-8")
        self.assertIn("**3rd file you will not edit**", text)

    def test_edits_stay_in_their_lane(self):
        for role, mine, theirs in (
                ("plan-review", [".work/plan/p1/plan-review.md", "C:/p/x/.work/plan/p1/plan-review.md"],
                 ["docs/specs/x.md", "C:/p/x-wt/y/docs/BACKLOG.md", "src/a.ts"]),
                ("pregroomer", [".work/groom/x.md", "C:/p/x/.work/groom/x.md"], ["docs/specs/x.md", "src/a.py"]),
                ("librarian", ["docs/ARCHITECTURE.md"], ["src/a.ts", "tools/work/roles.py"])):
            self.assertEqual({decide(role, "edit", p) for p in mine}, {"allow"}, role)
            self.assertEqual({decide(role, "edit", p) for p in theirs}, {"deny"}, role)

    def test_every_agent_starts_with_its_brief_and_this_projects_rules(self):
        """The body is the session's system prompt, which a compaction keeps. Measured in a project: architects read
        their brief in 0 of 7 sessions (the agent named it only in `description:`, which the caller sees), children
        followed machine-wide rules over their brief (no subagents, memory first, code-index tools) and an architect
        searched `find /`. So each body opens with its brief, this project's rules over machine-wide ones for role
        work (security and the work tool's own rules still hold) and the roots it searches."""
        for role in FILES:
            r = REG["roles"][role]
            body = (TREE / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]
            head = body.lstrip("\n").split("\n\n", 1)[0]
            brief = next((b for b in r.get("briefs", []) if (TREE / b).is_file()), None)
            with self.subTest(role=role):
                self.assertTrue(head.startswith("## This role, every turn\n"), head[:200])
                self.assertEqual(f"read `{brief}` before any other step" in head, bool(brief), head)
                if brief:
                    self.assertIn("**Start reads**", (TREE / brief).read_text(encoding="utf-8"), brief)
                for said in ("this project's `AGENTS.md` and your brief win over a machine-wide rules file",
                             "\"no subagents\"", "\"memory first\"", "a memory hit is a lead, never a source",
                             "Security, credential and policy rules, the work tool's own rules, plugins and skills,"
                             " and honesty still hold", "never the filesystem root (`find /`)"):
                    self.assertIn(said, " ".join(head.split()))
                self.assertEqual("the main tree's `.work/<task>/`" in head, r["agent"].get("edit") != "none", head)

    def test_every_writing_role_writes_its_scratch_and_reports_under_work(self):
        """`.work/` is run state (AGENTS.md); a role writes a script before it runs it (never a pipe into python).
        Measured: a librarian's scan script under `.work/<task>/` was refused twice (`Permission denied: edit`: its
        allowlist was `*.md`), and a designer's the same. OpenCode 2.4.5 checks an edit in the session's tree by its
        relative path and one outside it (the main tree's `.work/` from a worktree) by its absolute path (a fake-model
        probe), so both forms are allowed; code stays out of an allowlist role's reach."""
        scratch = [".work/t/scan.py", ".work/t/report.md", "C:/p/x/.work/t/data.json", "/Users/o/p/x/.work/t/scan.py"]
        for role in FILES:
            edit = REG["roles"][role]["agent"].get("edit", "any")
            if edit == "none":
                continue
            with self.subTest(role=role):
                self.assertEqual({p: decide(role, "edit", p) for p in scratch}, dict.fromkeys(scratch, "allow"))
                if isinstance(edit, dict) and "only" in edit:
                    self.assertEqual({decide(role, "edit", p) for p in ("src/a.ts", "C:/p/x/src/a.ts")}, {"deny"})

    def test_no_role_searches_the_filesystem_root(self):
        """An architect ran `find /` for a file its brief could have pathed: every role is refused it, chained or not."""
        for role in FILES:
            for cmd in ("find / -name x.md", "find /", "cd x && find / -name y 2>/dev/null", "sudo find / -type f"):
                self.assertEqual(shell(role, cmd), {"deny"}, (role, cmd))
            if not REG["roles"][role]["agent"].get("shell_allow"):  # the helper's allowlist has no `find`
                for cmd in ("find . -name x.md", "find /Users/o/p -name x.md", "find docs -name '*.md'"):
                    self.assertEqual(shell(role, cmd, RUNS), {"allow"}, (role, cmd))

    def test_only_builder_and_integrator_change_the_roles(self):
        self.assertEqual(set(REG["protect"]["may_edit"]), {"builder", "integrator"})
        protected = [".opencode/agents/builder.md", "C:/p/x-wt/y/.opencode/commands/reviewer.md",
                     "tools/work/roles.json", "C:/p/x-wt/y/tools/work/roles.json"]
        for role in FILES:
            want = "allow" if role in REG["protect"]["may_edit"] else "deny"
            self.assertEqual({decide(role, "edit", p) for p in protected}, {want}, role)
            for cmd in ("python3 -I -X utf8 tools/work/roles.py set builder mode=on", "python3 tools/work/roles.py gen",
                        "python -I tools/work/roles.py gen", "C:\\Py\\python3.exe -I tools/work/roles.py gen",
                        "C:\\Py\\python.exe tools/work/roles.py set builder mode=on",
                        "python3 tools/work/roles.py add sec --from reviewer", "python -I tools/work/roles.py remove sec"):
                self.assertEqual(shell(role, cmd), {want}, (role, cmd))
        if "reviewer" in FILES:  # it fixes minors itself (GREEN WITH NOTES), but never its own rules
            self.assertEqual(decide("reviewer", "edit", "C:/p/x-wt/y/src/a.ts"), "allow")
            self.assertEqual(decide("reviewer", "edit", "C:/p/x-wt/y/.opencode/agents/reviewer.md"), "deny")

    def test_the_spend_roles_come_from_the_registry(self):
        """role_data counts a session under its agent's role when the registry names it (a role `roles.py add` made
        too), else `other`; a role counted as another (`spend_as`) is no agent of its own."""
        reg = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))
        self.assertEqual(role_data.ROLES, {n for n, r in reg["roles"].items() if "spend_as" not in r})
        self.assertEqual(role_data.role_of("sec", None, None, roles=role_data.names(reg)), "other")
        reg["roles"]["sec"] = dict(reg["roles"]["helper"], **{"from": "helper"})
        self.assertEqual(role_data.role_of("sec", None, None, roles=role_data.names(reg)), "sec")


def week_db(path, usd, agent="builder"):
    name = role_data.main_work(ROOT).parent.name  # what `projects.folder` takes as this project by default
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, agent text, title text, directory text, time_created integer,"
                     " time_updated integer, model text, cost real);"
                     "create table session_message (id text, session_id text, type text, seq integer, data text);")
    now = int(time.time() * 1000)
    db.execute("insert into session_v2 values ('s1', ?, 'X', ?, ?, ?, '{\"providerID\":\"anthropic\"}', ?)",
               (agent, f"C:/p/{name}-wt/x", now, now, usd))
    db.execute("insert into session_v2 values ('s2', ?, 'Y', 'D:/elsewhere', ?, ?,"
               " '{\"providerID\":\"anthropic\"}', 999)", (agent, now, now))  # another project's: never counted
    db.commit()
    db.close()
    return path


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.tree = self.tmp / "t"
        for rel in DRIVEN:
            src, dst = TREE / rel, self.tree / rel
            if src.is_dir():
                shutil.copytree(src, dst)
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        self.reg = str(self.tree / "tools/work/roles.json")
        self.no_db = ["--db", str(self.tmp / "none.db")]
        self.git("init", "-q", "-b", "main")  # `may` checks the tree it runs in against `main` (spawn_check.py)
        self.commit()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def roles(self, *args):
        return run("--registry", self.reg, *args)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.tree), *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "x")

    def test_may_stops_when_the_agent_cannot_start_in_this_tree(self):
        """Hermes `skipped_nonspawnable`: a missing or stale agent is no reason to fall back to `general`."""
        role = next(n for n, r in REG["roles"].items() if r["agent"].get("file") and r["mode"] == "on"
                    and (self.tree / ".opencode" / "agents" / f"{n}.md").is_file())
        rc, out = self.roles(*self.no_db, "may", role)
        self.assertTrue(rc == 0 and "fix: " not in out, out)
        self.git("switch", "-q", "-c", "old")  # the session sits on `old` while `main` moves on in the kit
        self.git("switch", "-q", "main")
        (self.tree / "tools" / "work" / "new.py").write_text("", encoding="utf-8")
        self.commit()
        self.git("switch", "-q", "old")
        rc, out = self.roles(*self.no_db, "may", role)
        self.assertTrue(rc == 1 and "differs from main" in out and "fix: " in out, out)
        self.git("switch", "-q", "main")
        (self.tree / ".opencode" / "agents" / f"{role}.md").unlink()
        rc, out = self.roles(*self.no_db, "may", role)
        self.assertTrue(rc == 1 and f"no .opencode/agents/{role}.md" in out and "fix: " in out, out)

    def test_check_fails_on_a_spawned_role_the_registry_lacks(self):
        """A doc naming role `<x>` spawns it: one missing from the registry runs unguarded."""
        self.assertEqual(self.roles("check")[0], 0)
        doc = self.tree / "docs" / "workflow" / "x.md"
        doc.write_text("A big question goes to a sculptor (role `sculptor`).\n", encoding="utf-8")
        rc, out = self.roles("check")[:2]
        self.assertEqual(rc, 1)
        self.assertIn("role `sculptor` is not in the registry", out)

    def test_set_regenerates_and_may_answers(self):
        self.assertEqual(self.roles("set", "architect", "model=anthropic/claude-opus-5-5", "effort=max")[0], 0)
        for kind in ("agents", "commands"):
            text = (self.tree / ".opencode" / kind / "architect.md").read_text(encoding="utf-8")
            self.assertIn("model: anthropic/claude-opus-5-5#max", text, kind)
        self.assertEqual(self.roles("check")[0], 0)
        self.assertEqual(self.roles("set", "helper", "mode=off")[0], 0)
        rc, out = self.roles(*self.no_db, "may", "helper")
        self.assertTrue(rc == 1 and "helper is off" in out, out)
        self.roles("set", "helper", "mode=on-request")
        self.assertEqual(self.roles(*self.no_db, "may", "helper")[0], 1)
        rc, out = self.roles(*self.no_db, "may", "helper", "--asked")
        self.assertTrue(rc == 0 and "budget was not checked" in out, out)
        self.assertIn("uncalibrated", out)  # a shipped budget is a seed until the owner sets their own
        self.assertNotEqual(self.roles("set", "helper", "mode=sometimes")[0], 0)
        for pair in ("model=provider/model#max", "alt.quick=provider/model#high"):
            with self.subTest(pair=pair):  # a variant is `effort`, or the agent tool's own field: never in the id
                rc, out = self.roles("set", "architect", pair)
                self.assertTrue(rc != 0 and "no #variant" in out, out)
        import roles  # a bare id (the owner's pi try 2026-12-18): the one provider the roles run on, else refused
        one = {"roles": {"a": {"model": "claude-agent/opus"}, "b": {"model": "{{" + "M_EXEC}}"}}}  # built: deploy.py fills a literal marker
        self.assertEqual(roles.set_keys(one, "b", ["model=haiku"])["roles"]["b"]["model"], "claude-agent/haiku")
        two = {"roles": {"a": {"model": "claude-agent/opus"}, "b": {"model": "openai/gpt"}}}
        with self.assertRaisesRegex(SystemExit, r"write it as <provider>/haiku \(claude-agent or openai here\)"):
            roles.set_keys(two, "b", ["model=haiku"])

    def test_on_main_a_call_commits_the_files_it_changed_and_no_other(self):
        """The owner's pi try 2026-12-18: the main guard refused the coordinator's hand commit of roles.json and its agent
        files; an owner's file changed before the call stays uncommitted, a lane branch commits its own batch."""
        import roles
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                            capture_output=True, text=True, check=True).stdout
            for rel in ("tools/work/roles.json", ".pi/prompts/builder.md", ".opencode/agents/builder.md", "src.py"):
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_text("v1\n", encoding="utf-8")
            git("init", "-q", "-b", "main"), git("add", "-A"), git("commit", "-q", "-m", "first")
            (t / ".opencode/agents/builder.md").write_text("owner's\n", encoding="utf-8")
            before = roles.dirty(t)
            for rel in ("tools/work/roles.json", ".pi/prompts/builder.md", "src.py"):
                (t / rel).write_text("v2\n", encoding="utf-8")
            roles.commit_own(t, before, "set builder model=a/b")
            self.assertEqual(git("show", "--name-only", "--format=%s", "HEAD").split(),
                             ["Run", "roles.py", "set", "builder", "model=a/b.", ".pi/prompts/builder.md",
                              "tools/work/roles.json"])
            self.assertEqual(sorted(git("status", "--porcelain").splitlines()),
                             [" M .opencode/agents/builder.md", " M src.py"])
            git("switch", "-q", "-c", "lane")
            self.assertIsNone(roles.dirty(t))
        for word, want in (("false", False), ("true", True)):  # a bool: the string "false" is truthy, a cap left on
            with self.subTest(cap_resume=word):
                self.assertEqual(self.roles("set", "designer", f"budget.cap_resume={word}")[0], 0)
                reg = json.loads(Path(self.reg).read_text(encoding="utf-8"))
                self.assertIs(reg["roles"]["designer"]["budget"]["cap_resume"], want)
        self.assertEqual(self.roles(*self.no_db, "may", "nobody")[0], 2)
        rc, out = self.roles("show", "--no-db")
        self.assertTrue(rc == 0 and all(f"| {n} |" in out for n, r in REG["roles"].items() if roles.present(self.tree, r)), out)

    def test_an_owner_word_is_held_shown_and_dropped(self):
        """`roles.py word` holds the owner's word the coordinator may not `set` (`protect`), with the line the owner
        runs; `may` and `show` print it; a drop needs the owner's words. `may` prints no `Lessons:` line (no lessons
        register); `ctx` without a database is unknown, never a stop."""
        lane = present("builder", "reviewer")[0]
        rc, out = self.roles("word", "designer", "model=p/mid", "kind=visual", "visuals on the mid model")
        self.assertTrue(rc == 0 and "roles.py set designer alt.visual=p/mid" in out, out)
        rc, out = self.roles("word", lane, "model=p/mid", "all builds on mid")
        self.assertTrue(rc == 0 and f"roles.py set {lane} model=p/mid" in out, out)
        self.assertIn("roles.json still lists", out)
        self.assertNotIn(f"each fresh {lane} spawn runs on p/mid", out)
        for args, said in ((["designer", "model=nope", "x"], "model=<provider/id>"), (["nobody", "model=p/m", "x"],
                           "no role 'nobody'"), (["designer", "model=p/m", "kind=Two Words", "x"], "one lowercase word"),
                           (["designer", "model=p/m", "kind=visual"], "the owner's words"),
                           (["drop", "9", "never mind"], "no word #9"), (["drop", "1"], "word [<role>")):
            with self.subTest(args=args):
                rc, out = self.roles("word", *args)
                self.assertTrue(rc == 2 and said in out, out)
        rc, out = self.roles(*self.no_db, "may", lane)
        self.assertIn(f'owner word #2 {lane}: p/mid "all builds on mid": pass `model=p/mid`', out)
        self.assertNotRegex(out, r"(?m)^Lessons:")
        rc, out = self.roles("show", "--no-db")
        self.assertIn('Owner words (roles.py word; the spawn gate holds each):\n#1 designer kind visual: p/mid "visuals', out)
        self.assertEqual(self.roles("word", "drop", "1", "forget the split")[0], 0)
        self.assertEqual(self.roles("word"), (0, f'#2 {lane}: p/mid "all builds on mid"\n'))
        self.assertEqual(self.roles(*self.no_db, "ctx", "--session", "ses_x")[0], 0)
        self.assertEqual(self.roles("ctx", "--bogus")[0], 2)

    def test_the_owners_set_settles_the_word_it_supersedes(self):
        """A word held for a role's model, then the owner's own `roles.py set` of that model (another one, later): the
        word is dropped, so the spawn gate never refuses the registry's newer model on the older word. A set of
        another key, another role or another kind keeps each word."""
        lane = present("builder", "reviewer")[0]
        for args in ([lane, "model=p/mid", "all builds on mid"], [lane, "model=p/top", "kind=visual", "visuals on top"],
                     ["designer", "model=p/mid", "designs on mid"]):
            self.assertEqual(self.roles("word", *args)[0], 0)
        held = lambda: [l.split(" ")[0] for l in self.roles("word")[1].splitlines()]  # noqa: E731
        prompt = self.tmp / "p.txt"
        prompt.write_text("Build it.\nKind: other\n", encoding="utf-8")
        gate = lambda: self.roles(*self.no_db, "gate", "--agent", lane, "--caller", "ses_c",  # noqa: E731
                                  "--prompt-file", str(prompt))[1]
        self.assertIn("but the owner said p/mid", gate())
        for pairs, said, left in ((["effort=high"], "", ["#1", "#2", "#3"]),
                                  (["alt.other=p/x"], "", ["#1", "#2", "#3"]),
                                  (["model=p/small"], f'word #1 {lane}: p/mid "all builds on mid" settled', ["#2", "#3"]),
                                  (["alt.visual=p/x"], "kind visual: p/top", ["#3"])):
            with self.subTest(pairs=pairs):
                rc, out = self.roles("set", lane, *pairs)
                self.assertEqual(rc, 0, out)
                self.assertEqual(said in out and "settled" in out, bool(said), out)
                self.assertEqual(held(), left)
        self.assertNotIn("the owner said", gate())

    def test_the_spawn_gate_refuses_general_off_and_unasked_and_logs_each(self):
        """`roles.py gate` (the spawn-gate plugin's call): only exit 1 with a `gate: ` line refuses; a call it cannot
        judge without the database (a resume's role, the caller's) is a `skip`; every decision is one log line. Each
        rule's cases: test_role_gate.py."""
        prompt = self.tmp / "p.txt"
        self.roles("set", "helper", "mode=on-request")
        self.roles("budget", "block")  # the budget is read: no database makes an allowed spawn a `skip`
        for agent, session, text, rc, said in (
                ("general", None, "go", 1, "gate: general is no role; fix: spawn the role's own agent"),
                ("general", "ses_old", "go on", 0, ""),                     # a resume keeps its agent: a skip
                ("helper", None, "read x", 1, "gate: helper is on-request and the prompt has no `Asked:` line; fix: only on"),
                ("helper", None, 'read x\nAsked: owner 12-08 "read it"\n', 0, ""),
                ("someone", None, "hi", 0, "")):                                          # an agent of no role
            with self.subTest(agent=agent, session=session, text=text):
                prompt.write_text(text, encoding="utf-8")
                args = ["gate", "--agent", agent, "--caller", "ses_c", "--prompt-file", str(prompt)]
                got = self.roles(*self.no_db, *args, *(["--session", session] if session else []))[:2]
                self.assertEqual(got[0], rc, got)
                self.assertTrue(got[1].strip().startswith(said), got)
        self.roles("set", "helper", "mode=off")
        prompt.write_text('Asked: owner "x"', encoding="utf-8")
        rc, out = self.roles(*self.no_db, "gate", "--agent", "helper", "--prompt-file", str(prompt))[:2]
        self.assertTrue(rc == 1 and "helper is off; fix: ask the owner" in out, out)
        log = (self.tree / ".work" / "telemetry" / "spawn-gate.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual([l.split(" ", 6)[5:6] + [l.split(" ")[4]] for l in log],
                         [["refuse", "fresh"], ["skip", "resume"], ["refuse", "fresh"], ["skip", "fresh"],
                          ["skip", "fresh"], ["refuse", "fresh"]])
        rc, out = self.roles("gate", "--stats")[:2]
        self.assertIn("0 passed, 3 refused, 3 skipped, 0 ERROR", out)
        self.assertRegex(out, r"(?m)^general +1 +0 +0 +0$")
        self.assertRegex(out, r"(?m)^may +2 +0 +0 +0$")

    def test_add_copies_a_role_never_wider_and_remove_leaves_none_of_its_files(self):
        """`add <name> --from <role>`: the source's agent block, brief and command under the new name; never wider (no
        name-bound grant, `on-request`, a seed budget, no colour); the spawn gate holds the source's rules for it.
        `remove` takes its agent and command files and keeps the brief, the owner's text. Each refusal names its fix."""
        if "reviewer" not in FILES:
            self.skipTest("no reviewer in this checkout")
        reg_file, agents, cmds = Path(self.reg), self.tree / ".opencode" / "agents", self.tree / ".opencode" / "commands"
        brief = self.tree / "docs" / "workflow" / "sec.md"
        src_brief = next(b for b in REG["roles"]["reviewer"]["briefs"] if (self.tree / b).is_file())
        prompt = self.tmp / "p.txt"
        with self.subTest(verb="add"):
            rc, out = self.roles("add", "sec", "--from", "reviewer")
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.roles("check")[0], 0)
            r = json.loads(reg_file.read_text(encoding="utf-8"))["roles"]["sec"]
            self.assertEqual((r["mode"], r.get("color"), r["budget"]["seed"], r["from"], r["briefs"]),
                             ("on-request", None, True, "reviewer", ["docs/workflow/sec.md"]))
            self.assertEqual(rules_of("sec", self.tree), rules_of("reviewer", self.tree))
            self.assertEqual(brief.read_text(encoding="utf-8"), (self.tree / src_brief).read_text(encoding="utf-8"))
            command = (cmds / "sec.md").read_text(encoding="utf-8")
            self.assertTrue("agent: sec" in command and "docs/workflow/sec.md" in command and src_brief not in command,
                            command)
            self.assertEqual(out.count("commands/sec.md"), 1, out)  # `gen` says it wrote the command; `add` not again
        if "product" in FILES:
            with self.subTest(verb="add", src="product"):  # the copy names only its own brief: no other source brief
                self.assertEqual(self.roles("add", "zp", "--from", "product")[0], 0)
                r = json.loads(reg_file.read_text(encoding="utf-8"))["roles"]["zp"]
                said = re.findall(r"docs/[\w/.-]+\.md", r["agent"]["description"] + (cmds / "zp.md").read_text(
                    encoding="utf-8"))
                self.assertEqual((r["briefs"], sorted(set(said) - {"docs/workflow/zp.md"} & set(
                    REG["roles"]["product"]["briefs"]))), (["docs/workflow/zp.md"], []), r["agent"]["description"])
        granted = next((n for n in REG["protect"]["may_edit"] if n in FILES), None)
        if granted:
            with self.subTest(verb="add", grant=granted):  # a name-bound grant stays with its name
                self.assertEqual(self.roles("add", "copy", "--from", granted)[0], 0)
                self.assertEqual(decide(granted, "edit", "tools/work/roles.json", self.tree), "allow")
                self.assertEqual(decide("copy", "edit", "tools/work/roles.json", self.tree), "deny")
                self.assertEqual(shell("copy", "python3 tools/work/roles.py set copy mode=on", tree=self.tree), {"deny"})
        with self.subTest(verb="may"):
            rc, out = self.roles(*self.no_db, "may", "sec")
            self.assertTrue(rc == 1 and "sec is on-request" in out, out)
            rc, out = self.roles(*self.no_db, "may", "sec", "--asked")
            self.assertTrue(rc == 0 and "agent: sec" in out and "uncalibrated" in out, out)
        for n in (1, 2, 3):  # the source's own rule (rounds) holds for the copy: a 4th round goes to the owner
            (self.tree / ".work" / "b1").mkdir(parents=True, exist_ok=True)
            (self.tree / ".work" / "b1" / f"review-{n}.md").write_text("Verdict: CHANGES NEEDED\n", encoding="utf-8")
        for text, said in (("review x", "gate: sec is on-request"),
                           ('Review .work/b1/ again\nAsked: owner 12-18 "a security pass"\n', "gate: .work/b1 already")):
            with self.subTest(verb="gate", text=text):
                prompt.write_text(text, encoding="utf-8")
                rc, out = self.roles(*self.no_db, "gate", "--agent", "sec", "--caller", "ses_c", "--prompt-file",
                                     str(prompt))[:2]
                self.assertTrue(rc == 1 and out.startswith(said), out)
        before = reg_file.read_bytes()
        for args, said in ((("add", "sec", "--from", "reviewer"), "sec is a role already"),
                           (("add", "sec-two", "--from", "nobody"), "no role 'nobody'"),
                           (("add", "sec-two", "--from", "coordinator"), "bound to its name"),
                           (("add", "Sec_2", "--from", "reviewer"), "a name is lowercase"),
                           (("add", "lane", "--from", "reviewer"), "lane stands for builder"),
                           (("add", "general", "--from", "reviewer"), "general is opencode's own agent"),
                           (("add", "sec-two"), "add <name> --from <role>"),
                           (("remove", "reviewer"), "mode=off"),
                           (("remove", "nobody"), "no role 'nobody'")):
            with self.subTest(verb="refuse", args=args):
                rc, out = self.roles(*args)
                self.assertTrue(rc != 0 and said in out and "fix: " in out, out)
                self.assertEqual(reg_file.read_bytes(), before)
        with self.subTest(verb="remove"):
            rc, out = self.roles("remove", "sec")
            self.assertEqual(rc, 0, out)
            self.assertFalse((agents / "sec.md").exists() or (cmds / "sec.md").exists(), out)
            self.assertNotIn("sec", json.loads(reg_file.read_text(encoding="utf-8"))["roles"])
            self.assertEqual(self.roles("check")[0], 0)
            self.assertTrue(brief.is_file() and "docs/workflow/sec.md" in out, out)
        with self.subTest(verb="remove", brief="deleted"):  # its files go even when the owner deleted its brief first
            self.assertEqual(self.roles("add", "sec-b", "--from", "reviewer")[0], 0)
            (brief.parent / "sec-b.md").unlink()
            rc, out = self.roles("remove", "sec-b")
            self.assertEqual(rc, 0, out)
            self.assertFalse((agents / "sec-b.md").exists() or (cmds / "sec-b.md").exists(), out)
            self.assertEqual(self.roles("check")[0], 0)

    def test_a_star_beside_a_letter_is_only_a_known_path_shape(self):
        for tok, ok in (("*python3*.exe", True), ("*roles.py", True), ("*tools?up.py", True), ("python*", True),
                        ("python*roles.py", True), ("*rm.*", False), ("*del*", False), ("*python*", False),
                        ("x.*py", False)):
            self.assertEqual(bool(PATH_SHAPE.match(tok)), ok, tok)

    def test_may_names_the_agent_and_warns_after_a_credit_failure(self):
        """A resume keeps its own agent, so `may` names the one a fresh spawn takes; one credit failure fails every
        session on that provider, so a role on it gets a warning until a reply there runs again. The lane role is one
        this tree has an agent for (solo: the reviewer)."""
        lane = present("builder", "reviewer")[0]
        self.roles("set", "researcher", "model=paid/m-1", "mode=on")
        self.roles("set", lane, "model=other/m-2")
        for replies, role, warned in (([True], "researcher", True), ([True], lane, False),
                                      ([True, False], "researcher", False), ([], "researcher", False)):
            db = self.tmp / f"c{len(replies)}{role}.db"
            c = sqlite3.connect(db)
            c.execute("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                      " time_created integer, time_updated integer, model text, cost real)")
            c.execute("create table session_message (id text, session_id text, type text, seq integer,"
                      " time_created integer, data text)")
            now = int(time.time() * 1000)
            for i, failed in enumerate(replies):
                err = ',"error":{"message":"Your credit balance is too low to access the API."}' if failed else ""
                c.execute("insert into session_message values (?, 's1', 'assistant', ?, ?, ?)",
                          (f"m{i}", i, now - 1000 + i, '{"providerID":"paid"' + err + "}"))
            c.commit()
            c.close()
            rc, out = self.roles("--db", str(db), "may", role)
            self.assertEqual(rc, 0, out)
            self.assertIn(f"agent: {lane}" if role == lane else "agent: general (no project agent file)", out)
            self.assertEqual("failed on credits" in out, warned, (replies, role, out))

    def test_a_spent_budget_warns_and_blocks_on_word(self):
        lane = present("builder", "reviewer")[0]  # a lane role this tree has an agent for (solo: the reviewer)
        spent = ["--db", str(week_db(self.tmp / "w.db", 12.5, lane))]
        self.roles("set", lane, "mode=on", "budget.week=10")
        self.assertEqual(json.loads(Path(self.reg).read_text(encoding="utf-8"))["budget_mode"], "warn")
        rc, out = self.roles(*spent, "may", lane)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("uncalibrated", out)  # set budget.week: the owner's own number
        self.assertIn(f"over budget: {lane} $12.50 of $10/week (API $12.50, list $0.00, 1 runs)", out)
        self.assertIn(f"over budget: {lane} $12.50",
                      (self.tree / ".work" / "telemetry" / "budget.log").read_text(encoding="utf-8"))
        self.assertEqual(self.roles("budget", "block")[0], 0)
        rc, out = self.roles(*spent, "may", lane)
        self.assertTrue(rc == 1 and "ask the owner" in out, out)
        self.roles("set", lane, "budget.week=100")
        self.assertEqual(self.roles(*spent, "may", lane)[0], 0)
        rc, out = self.roles(*spent, "show")
        self.assertIn("| 1 | 12 | 0 |", out)  # s2 (another project's, $999) is not counted
        reg = json.loads(Path(self.reg).read_text(encoding="utf-8"))
        self.assertEqual([l.split(" | ")[0][2:] for l in out.splitlines()[2:] if l.startswith("| ")],
                         [n for n, r in reg["roles"].items() if roles.present(self.tree, r)], "show lists this tree's roles")

    def test_solo_builder_sessions_count_against_build(self):
        """Solo's `/builder` runs on OpenCode's `build` agent; role_data books its sessions as `builder` (the brief's
        "You are the builder"), so `build`'s budget reads them through roles.json `spend_as` (kit-trial-fixes #8)."""
        self.assertEqual(role_data.role_of("build", "You are the builder of demo. Read AGENTS.md", "x"), "builder")
        spent = ["--db", str(week_db(self.tmp / "w.db", 12.5))]
        self.roles("set", "build", "budget.week=10")
        self.roles("budget", "block")
        rc, out = self.roles(*spent, "may", "build")
        self.assertTrue(rc == 1 and "over budget: build $12.50" in out, out)

    def test_gen_writes_the_kits_dot_opencode(self):
        """The kit keeps the folder un-dotted, `dot-opencode/` (deploy.py), so gen and check there read and write it
        and leave no stray `.opencode/` beside it."""
        (self.tree / ".opencode").rename(self.tree / "dot-opencode")
        (self.tree / "dot-opencode" / "agents" / "architect.md").write_text("stale\n", encoding="utf-8")
        rc, out = self.roles("check")
        self.assertEqual(rc, 1, out)
        self.assertIn("drift: dot-opencode/agents/architect.md", out)
        self.assertEqual(self.roles("gen")[0], 0)
        self.assertFalse((self.tree / ".opencode").exists())
        self.assertEqual(self.roles("check"), (0, "roles: the files match the registry\n"))

    def test_the_coordinator_runs_only_its_projects_own_sends(self):
        """`coordinator.agent.outward_allow` (the project's own sends, docs/workflow/tools.md) runs, with any argument
        after its words; the kit's outward denies and the project's `outward_deny` hold around it, and every other
        deny still wins behind its words."""
        if "coordinator" not in FILES:
            self.skipTest("no coordinator agent in this tree")
        mine = "glab mr comment 12 --body-file .work/mr.md"
        for cmd, want in (("python3 tools/publish.py", "allow"), (mine, "deny"), ("git push origin main", "deny")):
            self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {want}, cmd)
        reg = json.loads(Path(self.reg).read_text(encoding="utf-8"))
        reg["roles"]["coordinator"]["agent"]["outward_allow"] = ["glab mr comment 12"]
        reg["roles"]["coordinator"]["agent"]["outward_deny"] = ["tickets create", "chat * --confirm"]
        Path(self.reg).write_text(json.dumps(reg), encoding="utf-8")
        self.assertEqual(self.roles("gen")[0], 0)
        for cmd, want in ((mine, "allow"), ("glab mr comment 12", "allow"), ("python3 tools/publish.py", "allow"),
                          ("glab mr comment 13 --body x", "deny"), ("git push origin main", "deny"),
                          (f"{mine} && git push", "deny"), ("glab mr comment 12 x git rm y", "deny"),
                          ("tickets create --title x", "deny"), ("chat post 4", "allow"),
                          ("chat post 4 --confirm", "deny"), ("tickets view 3", "allow")):
            self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {want}, cmd)
        self.assertEqual(self.roles("check")[0], 0)

    def test_the_coordinator_writes_no_file_that_holds_its_own_policy(self):
        """kit-spawn-guards r2 #4: the edit tool's deny (`protect.edit`) left the shell: a redirect, `sed -i`, `tee`,
        `cp`/`mv` or a script naming the registry, the agent files, `opencode.json` or the guard code. Each such call
        is refused, last among its shell rules, so neither `outward_allow` nor an allow before it lets one by. A
        script that names none of them can still write one: review catches that (docs/workflow/tools.md)."""
        if "coordinator" not in FILES:
            self.skipTest("no coordinator agent in this tree")
        reg = json.loads(Path(self.reg).read_text(encoding="utf-8"))
        reg["roles"]["coordinator"]["agent"]["outward_allow"] = ["glab mr comment 12", "python3 tools/x.py"]
        Path(self.reg).write_text(json.dumps(reg), encoding="utf-8")
        self.assertEqual(self.roles("gen")[0], 0)
        for path in ("tools/work/roles.json", "./tools/work/roles.json", "/abs/p/tools/work/roles.json", "roles.json",
                     "tools\\work\\roles.json", ".opencode/agents/coordinator.md", ".opencode/plugins/git-guard.js",
                     "opencode.json", "opencode.jsonc", "tools/work/role_gate.py", "tools/work/gate_coord.py",
                     "tools/work/coord_denies.py", "tools/work/git_argv.mjs"):
            for cmd in (f"echo '{{}}' > {path}", f"echo x >> {path}", f"sed -i 's/a/b/' {path}", f"sed -i.bak s/a/b/ {path}",
                        f"echo x | tee {path}", f"tee -a {path} < .work/x", f"cp .work/r.json {path}",
                        f"mv .work/r.json {path}", f"python3 -c \"open('{path}', 'w').write('{{}}')\"",
                        f"python3 tools/x.py > {path}", f"glab mr comment 12 > {path}",
                        f"cat > .work/w.py <<'EOF'\nopen('{path}', 'w')\nEOF",
                        # the writers besides a redirect, `sed`, `perl`, `tee`, `cp`/`mv` and `-c`: any call
                        # naming one is refused, so these are too
                        f"rm {path}", f"ln -sf .work/r.json {path}", f"dd if=.work/r of={path}", f"truncate -s 0 {path}",
                        f"rsync .work/r.json {path}", f"install .work/r.json {path}", f"node -e \"w('{path}')\"",
                        f"awk -i inplace 1 {path}", f"patch {path} .work/p.diff", f"Set-Content {path} x",
                        f"add-content {path} x", f"'x' | Out-File {path}", f"Copy-Item .work/r.json {path}",
                        f"new-item -Force {path}"):
                with self.subTest(cmd=cmd):
                    self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {"deny"}, cmd)
        entry = "tools/work/roles.py"  # r4 #2: the spawn gate's entry point: no write to it, its calls still run
        for cmd in (f"echo x > {entry}", f"echo x >> {entry}", f"sed -i 's/a/b/' {entry}", f"sed -i.bak s/a/b/ {entry}",
                    f"echo x | tee {entry}", f"cp .work/r.py {entry}", f"mv .work/r.py {entry}",
                    f"python3 -c \"open('{entry}', 'w')\"", f"cat > .work/w.py <<'EOF'\nopen('{entry}', 'w')\nEOF"):
            self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {"deny"}, cmd)
        for path in (entry, "tools/work/gate_coord.py", "tools/work/roles.json"):  # r5: any sed or perl, any flags
            for cmd in (f"sed -E -i '' s/a/b/ {path}", f"sed -Ei s/a/b/ {path}", f"sed -i '' s/a/b/ {path}",
                        f"sed -i.bak s/a/b/ {path}", f"perl -pi -e s/a/b/ {path}", f"sed\t-i s/a/b/ {path}",
                        f"sed \\\n-i s/a/b/ {path}", f"sed\\\n-i s/a/b/ {path}", f"sed  -i s/a/b/ {path}"):
                self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {"deny"}, cmd)
        for path in (entry, "tools/work/gate_coord.py", ".opencode/plugins/spawn-gate.js"):
            self.assertEqual(decide("coordinator", "edit", path, self.tree), "deny", path)
        for cmd in ("python3 tools/x.py", "python3 -I -X utf8 tools/work/roles.py check", "git log -3",
                    "python3 tools/work/flow.py sessions", "python3 -I -X utf8 tools/work/roles.py may builder",
                    "python3 -I -X utf8 tools/work/roles.py show", "python3 tools/work/roles.py show > .work/roles.txt",
                    "sed\t-n 1p docs/x.md"):
            self.assertEqual(shell("coordinator", cmd, RUNS, self.tree), {"allow"}, cmd)

    def test_check_finds_a_hand_edit(self):
        f = self.tree / ".opencode" / "agents" / "architect.md"
        line = f"model: {roles.model_line(REG['roles']['architect'])}"
        f.write_text(f.read_text(encoding="utf-8").replace(line, line + "x"), encoding="utf-8")
        (self.tree / ".opencode" / "agents" / "stray.md").write_text("---\n---\n", encoding="utf-8")
        ask = self.tree / ".opencode" / "commands" / "ask.md"
        ask.write_text(ask.read_text(encoding="utf-8").replace("subtask: true\n", ""), encoding="utf-8")
        rc, out = self.roles("check")
        self.assertEqual(rc, 1, out)
        self.assertIn("drift: .opencode/agents/architect.md", out)
        self.assertIn("stray.md (not in the registry)", out)
        self.assertIn("drift: .opencode/commands/ask.md", out)
        self.assertEqual(self.roles("gen")[0], 0)
        self.assertIn("subtask: true\n", ask.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
