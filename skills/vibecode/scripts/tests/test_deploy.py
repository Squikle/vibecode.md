"""deploy.py on a scratch target: what it warns about (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_opencode_min import fake_opencode

DEPLOY = Path(__file__).resolve().parents[1] / "deploy.py"
BASE = DEPLOY.parents[2].as_posix()  # the clone's skills folder: deploy.py's SKILL_BASE, which the tour names
REF_BASE = "/home/owner/vibecode.md/skills"  # 30 characters, the length the tour's 700 bytes were set at
SIZE = "a warning, no wall: move the number and say why in the commit; never shorten a sentence for it"
LONG_BASE = "/home/owner/" + "deep/" * 18 + "vibecode.md/skills"  # a clone 108 characters deep

MACHINE = "WARN machine:"  # the machine check a deploy ends with (test_machine_check): this machine's, not the deploy's


def run(*args, cwd=None, env=None):
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", *map(str, args)], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return done.returncode, done.stdout + done.stderr


def deploy(then=None, env=None, own=None, setup_dir=None, **models):
    """Deploys into a scratch folder (`env`: its `--env`; `own`: {path: text} the folder holds before; `setup_dir`: the
    pi setup chat's folder, `$VIBECODE_SETUP`); `then(target, out)` (or `then(target)`) runs on the deployed tree before
    it is removed."""
    tmp = Path(tempfile.mkdtemp())
    try:
        answers = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                   "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model", "M_COORD": "top/model",
                   "M_EXEC": "mid/model", "M_EXEC_HARD": "top/model", "M_BUILDER": "mid/model", "EXECUTORS": 1,
                   **models}
        answers = {k: v for k, v in answers.items() if v is not None}  # a key passed as None: left out
        (tmp / "a.json").write_text(json.dumps(answers), encoding="utf-8")
        for rel, text in (own or {}).items():
            (tmp / "p" / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / "p" / rel).write_text(text, encoding="utf-8")
        rc, out = run(DEPLOY, tmp / "p", tmp / "a.json", *(["--env", env] if env else []), cwd=tmp,
                      env={**os.environ, "VIBECODE_SETUP": str(setup_dir)} if setup_dir else None)
        if then is None or rc:
            return rc, out
        return then(tmp / "p", out) if then.__code__.co_argcount == 2 else then(tmp / "p")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class HandOffLast(unittest.TestCase):
    def test_the_last_line_is_the_hand_off_and_the_session_stops(self):  # split-1-b: the setup built it itself
        for scale, hop in (("solo", "/product"), ("team", "/coordinator")):
            with self.subTest(scale=scale):
                rc, out = deploy(SCALE=scale)
                self.assertEqual(rc, 0, out)
                last = out.rstrip().splitlines()[-1]
                self.assertTrue(last.startswith("HAND-OFF (") and "builds nothing" in last, last)
                self.assertTrue(last.endswith(f"and type `{hop}`."), last)

    def test_pi_hands_off_to_the_coordinator_solo_too(self):
        """The owner 2026-12-18: the setup chat "becomes my chat with coordinator"; in the `vibecode` CLI's setup chat
        (its files there, kit_install.pi_setup) the same chat goes on by itself."""
        setup = {".pi/prompts/vibecode.md": "x", ".pi/extensions/vibecode-setup/index.ts": "x"}
        for scale, own, want in (("solo", None, "and type `/coordinator`."),
                                 ("solo", setup, "Setup done: this chat goes on as `/coordinator` by itself once this turn ends."),
                                 ("team", setup, "Setup done: this chat goes on as `/coordinator` by itself once this turn ends.")):
            with self.subTest(scale=scale, setup=bool(own)):
                rc, out = deploy(env="pi", SCALE=scale, own=own, LOCAL_MACHINE="local", NOTES="-")  # the interview's all
                self.assertEqual(rc, 0, out)
                self.assertTrue(out.rstrip().splitlines()[-1].endswith(want), out[-400:])
                # every answer given: no file's own text reads as a placeholder (the Owner try: check-docs.py's comment)
                self.assertEqual([l for l in out.splitlines() if "UNFILLED" in l], [])


    def test_pi_setup_started_in_another_folder_moves_the_chat_to_the_target(self):
        """review3 N6, the owner's try 2026-12-18: `vibecode` in his home folder, the setup deployed into another one
        and the chat stayed in the home folder. The setup's folder (pi-setup/index.ts sets `$VIBECODE_SETUP`) gets the
        target in `.pi/vibecode-target`: the setup moves the chat there (a fork) and goes on as the coordinator."""
        start = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, start, True)
        for rel in (".pi/prompts/vibecode.md", ".pi/extensions/vibecode-setup/index.ts"):
            (start / rel).parent.mkdir(parents=True, exist_ok=True)
            (start / rel).write_text("x", encoding="utf-8")

        def then(target, out):
            target = target.resolve()
            self.assertTrue(out.rstrip().endswith(f"Setup done: this chat moves to `{target}` and goes on there as "
                                                  "`/coordinator` by itself once this turn ends."), out[-400:])
            self.assertEqual((start / ".pi/vibecode-target").read_text(encoding="utf-8").strip(), str(target))
            return "done"
        self.assertEqual(deploy(then, env="pi", setup_dir=start, LOCAL_MACHINE="local", NOTES="-"), "done")


    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_fresh_pi_deploy_calls_no_job_off_before_its_first_interval(self):
        """review3 N8, the owner's try 2026-12-18: a fresh project's first lines got `ALERT critical off: <job>, no beat
        yet` for each job (role-telemetry, coord-audit, flow-mine, watchdog). A job not yet due is not off: it gets its
        first limit from the alarm's first look; then it is, in alive.mjs (pi, OpenCode) and alive.py alike."""
        def then(target):
            work = target / ".work"
            js = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const [work, root] = process.argv.slice(2), now = Date.now(), far = now + 60000 * (1 + Math.max(...m.systems(root).map((s) => s.max_min)))
console.log(JSON.stringify([m.alerts(work, now, root), m.alerts(work, far, root), m.systems(root).length]))"""
            py = ("import json, sys, time; from pathlib import Path; sys.path.insert(0, 'tools/work'); import alive; "
                  "r = Path('.'); far = time.time() + 60 * (1 + max(s['max_min'] for s in alive.systems(r))); "
                  "print(json.dumps([alive.alerts(Path(sys.argv[1]), time.time(), r), alive.alerts(Path(sys.argv[1]), far, r)]))")
            got = []
            for cmd in (["node", "--input-type=module", "-e", js, str(target / "tools/work/alive.mjs"), str(work), str(target)],
                        [sys.executable, "-I", "-X", "utf8", "-c", py, str(work)]):
                done = subprocess.run(cmd, cwd=target, capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr[-600:])
                got.append(json.loads(done.stdout.strip().splitlines()[-1]))
            (now, later, count), (py_now, py_later) = got
            self.assertGreater(count, 0)
            self.assertEqual((now, py_now), ([], []))
            self.assertEqual(len(later), count, later)
            self.assertTrue(all("no beat yet" in x for x in later + py_later), later + py_later)
            return "done"
        self.assertEqual(deploy(then, env="pi", SCALE="team", LOCAL_MACHINE="local", NOTES="-"), "done")

class PiFilled(unittest.TestCase):
    """The owner's pi try 2026-12-18: a hand-made answers file left `{{M_EXEC}}` in the registry and no builder ran."""

    def test_pi_refuses_a_registry_left_unfilled_and_writes_nothing(self):
        rc, out = deploy(env="pi", M_EXEC=None, M_BUILDER=None)
        self.assertEqual(rc, 2, out)
        self.assertIn("UNFILLED, nothing deployed: tools/work/roles.json needs M_BUILDER, M_EXEC", out)
        rc, out = deploy(M_EXEC=None, M_BUILDER=None)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"UNFILLED placeholders: [A-Z_, ]*M_BUILDER, M_EXEC")


RULES_FOR = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
console.log(JSON.stringify(m.rulesFor(process.argv[3], process.argv[2], new Set()).map(([f]) => f)))"""


def ts_node(node):
    """(this node runs a 1-line `.ts`, why not): pi loads its `.ts` extensions itself; a node without type stripping
    cannot run them here, so a check through it is skipped with the node's version, never by OS name."""
    if not node:
        return False, "no node"
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d, "probe.ts")
        probe.write_text("const n: number = 1; console.log(n)\n", encoding="utf-8")
        run_node = lambda *a: subprocess.run([node, *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
        ok = run_node(str(probe)).stdout.strip() == "1"
        return ok, f"node {run_node('--version').stdout.strip()} cannot run .ts (pi loads its extensions itself)"


NODE = shutil.which("node")
NODE_TS, NODE_TS_WHY = ts_node(NODE)


class PiEnv(unittest.TestCase):
    """`--env pi` (scripts/env_pi.py): every agent and context file the OpenCode deploy writes has its pi twin
    (templates/pi/docs/workflow/pi.md's map); a missing one fails. An OpenCode deploy has no `.pi/`."""

    def twins(self, p):
        prompts = {f.name: f.read_text(encoding="utf-8") for f in (p / ".pi/prompts").glob("*.md")}
        for f in (p / ".opencode/commands").glob("*.md"):
            with self.subTest(command=f.name):
                self.assertIn(f.name, prompts)
        for f in (p / ".opencode/agents").glob("*.md"):
            body = f.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
            with self.subTest(agent=f.name):
                self.assertTrue(any(body in t for t in prompts.values()), f.name)
        for f in p.rglob("AGENTS.md"):
            rel = f.relative_to(p).as_posix()
            with self.subTest(rules=rel):
                if rel == "AGENTS.md":  # pi loads the working folder's own
                    continue
                twin = p / ".pi/AGENTS.md" if rel.startswith(".opencode/") else f
                self.assertTrue(twin.is_file(), rel)
                if not NODE_TS:  # the twin is checked; only the extension's run needs a node that runs `.ts`
                    self.skipTest(NODE_TS_WHY)
                got = subprocess.run([NODE, "--input-type=module", "-e", RULES_FOR,  # the extension, nearest one
                                      str(p / ".pi/extensions/nested-rules.ts"), str(p), str(twin.parent)],
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual((json.loads(got.stdout or "null") or [None])[0], str(twin), got.stderr)
        rc, out = run(p / "tools/work/roles.py", "check", cwd=p)
        self.assertEqual(rc, 0, out)
        return json.loads((p / ".pi/settings.json").read_text(encoding="utf-8")), sorted(prompts)

    def test_each_opencode_agent_and_rules_file_has_its_pi_twin(self):
        for scale, env, answer in (("team", "pi", {}), ("solo", None, {"ENV": "pi"})):  # solo: the answers' ENV
            with self.subTest(scale=scale, env=env):
                out = deploy(lambda p: (self.twins(p), run(p / "tools/work/roles.py", "gen", cwd=p)), env=env,
                             SCALE=scale, M_COORD="prov/coord-model", M_PRODUCT="prov/lead-model", **answer)
                (cfg, prompts), (rc, again) = out
                self.assertEqual(cfg["defaultProvider"] + "/" + cfg["defaultModel"],
                                 "prov/coord-model" if scale == "team" else "prov/lead-model")
                self.assertIn("coordinator.md" if scale == "team" else "product.md", prompts)
                self.assertNotIn("wrote .pi/", again)  # gen again: nothing left to write

    def test_opencode_alone_has_no_pi_and_an_unknown_env_stops(self):
        self.assertEqual(deploy(lambda p: sorted(x.name for x in p.glob(".pi*"))), [])
        rc, out = deploy(env="vim")
        self.assertEqual(rc, 2, out)
        self.assertIn("--env takes opencode | claude | pi", out)

    def test_pi_upgrade_prints_no_opencode_compaction_or_scope_lines(self):
        """H8: on a pi project, `deploy.py upgrade --apply` drops OpenCode compaction WARNs and the
        `machine_check.py scope --yes .../.config/opencode/AGENTS.md` ask."""
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            home, pi_dir, systmp = t / "home", t / "pi-agent", t / "systmp"
            (home / ".config/opencode").mkdir(parents=True)
            pi_dir.mkdir(parents=True)
            systmp.mkdir(parents=True)
            (home / ".config/opencode/AGENTS.md").write_text("Don't spawn subagents.\n", encoding="utf-8")
            (home / ".config/opencode/opencode.json").write_text("{}\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
            env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                       XDG_CACHE_HOME=str(home / ".cache"), PI_CODING_AGENT_DIR=str(pi_dir),
                       TMPDIR=str(systmp), TEMP=str(systmp), TMP=str(systmp))
            answers = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                       "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model",
                       "M_COORD": "top/model", "M_EXEC": "mid/model", "M_EXEC_HARD": "top/model",
                       "M_BUILDER": "mid/model", "EXECUTORS": 1, "LOCAL_MACHINE": "local", "NOTES": "-"}
            (t / "a.json").write_text(json.dumps(answers), encoding="utf-8")
            for seat, want_oc in (("opencode", True), ("pi", False)):
                with self.subTest(env=seat):
                    p = t / f"proj-{seat}"
                    rc, out = run(DEPLOY, p, t / "a.json", "--env", seat, env=env)
                    self.assertEqual(rc, 0, out)
                    rc, out = run(DEPLOY, "upgrade", p, "--apply", env=env)
                    self.assertEqual(rc, 0, out)
                    self.assertEqual("WARN machine: compaction:" in out, want_oc, out)
                    self.assertEqual("WARN machine: rules" in out and ".config/opencode/AGENTS.md" in out, want_oc, out)
                    self.assertEqual("machine_check.py scope --yes" in out, want_oc, out)

    def test_pi_setup_and_initial_deploy_skip_opencode_compaction_and_scope_lines(self):
        """Finding 4a: pi setup (`--install --env pi`, before deploy) and initial `--env pi` deploy skip OpenCode
        compaction WARNs and the `.config/opencode/AGENTS.md` scope ask; `.work/seat.json` `env: pi` is recognized."""
        mc = DEPLOY.parent.parent / "templates/always/tools/work/machine_check.py"
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            home, pi_dir, systmp = t / "home", t / "pi-agent", t / "systmp"
            (home / ".config/opencode").mkdir(parents=True)
            pi_dir.mkdir(parents=True)
            systmp.mkdir(parents=True)
            (home / ".config/opencode/AGENTS.md").write_text("Don't spawn subagents.\n", encoding="utf-8")
            (home / ".config/opencode/opencode.json").write_text("{}\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
            env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                       XDG_CACHE_HOME=str(home / ".cache"), PI_CODING_AGENT_DIR=str(pi_dir),
                       TMPDIR=str(systmp), TEMP=str(systmp), TMP=str(systmp))
            p = t / "proj-setup"
            rc, out = run(DEPLOY, "--install", p, "--env", "pi", env=env)
            self.assertEqual(rc, 0, out)
            rc, out = run(mc, "check", "--root", p, env=env)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("WARN machine: compaction:", out)
            self.assertFalse("WARN machine: rules" in out and ".config/opencode/AGENTS.md" in out, out)
            self.assertNotIn("machine_check.py scope --yes", out)
            seat_only = t / "proj-seat"
            (seat_only / ".work").mkdir(parents=True)
            (seat_only / ".work/seat.json").write_text('{"env":"pi"}\n', encoding="utf-8")
            rc, out = run(mc, "check", "--root", seat_only, env=env)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("WARN machine: compaction:", out)
            self.assertNotIn(".config/opencode/AGENTS.md", out)
            answers = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                       "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model",
                       "M_COORD": "top/model", "M_EXEC": "mid/model", "M_EXEC_HARD": "top/model",
                       "M_BUILDER": "mid/model", "EXECUTORS": 1, "LOCAL_MACHINE": "local", "NOTES": "-"}
            (t / "a.json").write_text(json.dumps(answers), encoding="utf-8")
            rc, out = run(DEPLOY, p, t / "a.json", "--env", "pi", env=env)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("WARN machine: compaction:", out)
            self.assertFalse("WARN machine: rules" in out and ".config/opencode/AGENTS.md" in out, out)
            self.assertNotIn("machine_check.py scope --yes", out)

    def test_pi_coordinator_and_tour_hop_instead_of_opening_a_new_session(self):
        """Finding 1: on pi, neither coordinator.md, coordinator-core.md, PLANNING.md nor tour.py tells the owner
        'Open a new session in this folder'; OpenCode keeps its wording."""
        for scale in ("solo", "team"):
            with self.subTest(scale=scale):
                def check_pi(p):
                    rc, tour = run(p / "tools/work/tour.py", cwd=p)
                    self.assertEqual(rc, 0, tour)
                    texts = {rel: (p / rel).read_text(encoding="utf-8") for rel in (
                        "docs/workflow/coordinator.md", "docs/workflow/coordinator-core.md",
                        ".work/first-run.md", "docs/PLANNING.md", ".pi/prompts/coordinator.md")}
                    texts["tour"] = tour
                    return texts
                pi_texts = deploy(check_pi, env="pi", SCALE=scale, M_COORD="prov/c", M_PRODUCT="prov/p",
                                  M_BUILDER="prov/b", M_EXEC="prov/e", M_EXEC_HARD="prov/eh",
                                  M_REVIEW="prov/r", M_INTEG="prov/i", M_HELPER="prov/h", EXECUTORS=1)
                for name, text in pi_texts.items():
                    self.assertNotIn("Open a new session in this folder", text, f"{scale} {name}")
                self.assertIn("hop", pi_texts["docs/workflow/coordinator.md"])
                self.assertIn("hop", pi_texts["tour"])
                oc_texts = deploy(lambda p: ((p / "docs/workflow/coordinator.md").read_text(encoding="utf-8"),
                                             (p / ".work/first-run.md").read_text(encoding="utf-8")),
                                  env="opencode", SCALE=scale)
                for text in oc_texts:
                    self.assertIn("Open a new session in this folder and type `/product`:", text)


def tree(root):
    """{relative posix path: sha256} of a deployed tree, .git left out."""
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}


class Envs(unittest.TestCase):
    """`--env`: opencode is the deploy with no flag, file for file; claude adds a Claude Code twin to every agent,
    command and folder rules file OpenCode gets; pi adds `.pi/` and its group (its twins: `PiEnv`), OpenCode's files as
    they are."""

    def test_each_env_against_the_plain_deploy(self):
        plain = deploy(lambda t: tree(t), SCALE="team", REVIEWERS="all", M_COORD="anthropic/claude-opus-4-5")
        for env in ("opencode", "claude", "pi"):
            with self.subTest(env=env):
                got = deploy(lambda t: (tree(t), {p.relative_to(t).as_posix(): p.read_text(encoding="utf-8")
                                                  for p in t.rglob("CLAUDE.md")}),
                             env=env, SCALE="team", REVIEWERS="all", M_COORD="anthropic/claude-opus-4-5")
                files, rules = got
                self.assertEqual([p for p, t in rules.items() if "@AGENTS.md" not in t], [])
                differs = {p for p in files.keys() | plain.keys() if files.get(p) != plain.get(p)}
                if env == "opencode":
                    self.assertEqual(differs, set())
                    continue
                want = {"tools/work/kit.json"} | ({"docs/workflow/coordinator.md", ".work/first-run.md", "docs/PLANNING.md"}
                                                  if env == "pi" else set())
                self.assertEqual({p for p in differs if p in plain}, want)  # its record's ENV (and pi's hop wording)
                if env == "claude":
                    self.assertEqual(twins_missing(plain, files), [])

    def test_a_claude_deploy_names_its_start_and_agents_load_their_model(self):
        def look(t):
            return ((t / ".claude/agents/coordinator.md").read_text(encoding="utf-8"),
                    json.loads((t / "tools/work/kit.json").read_text(encoding="utf-8")))
        rc, out = run(DEPLOY, "x", "y", "--env", "vim")
        self.assertEqual(rc, 2, out)
        agent, record = deploy(look, env="claude", SCALE="team", M_COORD="anthropic/claude-opus-4-5")
        self.assertIn("\nname: coordinator\n", agent)
        self.assertIn("\nmodel: claude-opus-4-5\n---\n", agent)
        self.assertEqual(json.dumps(record).count('"ENV": "claude"'), 1, record)
        rc, out = deploy(env="claude", SCALE="team")
        self.assertTrue(out.rstrip().endswith("with `claude --agent coordinator` and type `/coordinator`."), out[-300:])

    def test_a_claude_deploy_into_a_projects_own_claude_settings(self):
        """Its own JSON: the kit's hooks join it, the rest stays, `.claude/` is written, one ⚠️ line. Not JSON: kept
        as it is, nothing under `.claude/`, a ⚠️ line, and the HAND-OFF names no agent file."""
        mine = {"permissions": {"allow": ["Bash(npm test)"]},
                "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}}
        for name, text in (("json", json.dumps(mine)), ("not json", "{ mine, half written")):
            with self.subTest(own=name):
                def look(t, out):
                    return ((t / ".claude/settings.json").read_text(encoding="utf-8"),
                            (t / ".claude/agents/product.md").is_file(), out)
                got, agents, out = deploy(look, env="claude", own={".claude/settings.json": text})
                warn = [l for l in out.splitlines() if l.startswith("⚠️ your own .claude/settings.json")]
                self.assertEqual(len(warn), 1, out[-1500:])
                if name == "json":
                    s = json.loads(got)
                    self.assertEqual(s["permissions"], mine["permissions"])
                    self.assertEqual([h["hooks"][0]["command"] for h in s["hooks"]["PreToolUse"]][0], "echo mine")
                    self.assertIn("tools/work/claude_hook", json.dumps(s["hooks"]["PreToolUse"][1:]))
                    self.assertIn("tools/work/claude_hook", json.dumps(s["hooks"]["SessionStart"]))
                    self.assertTrue(agents)
                    self.assertTrue(out.rstrip().endswith("with `claude --agent product` and type `/product`."))
                else:
                    self.assertEqual((got, agents), (text, False))
                    self.assertTrue(out.rstrip().endswith("` and type `/product`."), out[-300:])
                    self.assertNotIn("--agent", out.rstrip().splitlines()[-1])

    def test_a_claude_start_reads_a_newer_seat_handover_first(self):
        for scale in ("team", "solo"):
            with self.subTest(scale=scale):
                text = deploy(lambda t: (t / "CLAUDE.md").read_text(encoding="utf-8"), env="claude", SCALE=scale)
                self.assertIn("if `.work/seat-handover.md` exists and is newer than the checkpoint"
                              " (`.work/coordinator-now.md`), read it first", text)


def twins_missing(opencode, claude):
    """The OpenCode files of a deploy with no Claude twin in `claude`'s: an agent, a command, a folder's AGENTS.md (its
    CLAUDE.md must import it)."""
    want = {}
    for p in opencode:
        if p.startswith((".opencode/agents/", ".opencode/commands/")):
            want[p] = ".claude/" + p.split("/", 1)[1]
        elif p == "AGENTS.md" or p.endswith("/AGENTS.md"):
            want[p] = p[:-len("AGENTS.md")] + "CLAUDE.md"
    return sorted(f"{p} -> {c}" for p, c in want.items() if c not in claude)


class PlanReviewerModel(unittest.TestCase):
    def test_a_plan_reviewer_on_the_authors_model_warns_and_deploys(self):
        rc, out = deploy()  # both blank: both fall back to M_REVIEW
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in out.splitlines() if l.startswith("WARN") and not l.startswith(MACHINE)],
                         ["WARN: the plan reviewer runs on the product lead's model (top/model): set M_PLANREV "
                          "to another model when you have one, so the review sees other blind spots"])

    def test_different_models_do_not_warn(self):
        rc, out = deploy(M_PLANREV="other/model")
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in out.splitlines() if "WARN" in l and not l.startswith(MACHINE)], [], out)


class DeployedDocsFit(unittest.TestCase):
    """A fresh deploy passes its own budget check: AGENTS.md went over its 10 KB by 0.3 KB, seen only on a real run."""
    NAMES = {"PROJECT": "household-budget-tracker", "OWNER": "Alexandra Petrova", "M_HELPER": "claude-agent/haiku#low",
             "DATE": "2026-12-17", "EXECUTORS": "2", "LOCAL_MACHINE": "16 cores, 64 GB", "NOTES": "two lanes fit",
             "M_BUILDER": "mid/model", "M_COORD": "top/model", "M_EXEC": "mid/model", "REMOTE_MACHINE": "box",
             "REMOTE_PATH": "/srv/p", "REMOTE_OS": "linux", "IDEA": "A budget app for two."}  # every answer SKILL.md gives: check-docs reds a `{{KEY}}` left

    def test_each_scale_passes_check_docs(self):
        for scale, rev, tests, remote in (("solo", "all", "e2e", False), ("team", "all", "e2e", False),
                                          ("fleet", "all", "perf", True)):  # the vault and reviewers add the most
            with self.subTest(scale=scale):
                rc, out = deploy(lambda p: run(p / "tools/work/check-docs.py", cwd=p), SCALE=scale, REVIEWERS=rev,
                                 TESTS=tests, REMOTE=remote, REMOTE_HOST="box" if remote else "", VAULT=True,
                                 **self.NAMES)
                self.assertEqual(rc, 0, out)


class FirstRunNote(unittest.TestCase):
    """Rules 13, 15, 18, 19: a fresh deploy writes the note; its tour fits, names what exists, and goes at the end."""

    def walk(self, p, base=BASE):
        """The caps count the install path at REF_BASE's length, so the clone's own folder (a deep worktree) never
        turns them red or green."""
        note = (p / ".work/first-run.md").read_text(encoding="utf-8")
        self.assertIn(base, note)
        self.assertLessEqual(len(note.replace(base, REF_BASE).encode()), 4096, SIZE)
        self.assertNotIn("{{", note)
        roles = json.loads((p / "tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
        steps = re.split(r"^## \d+\n", note, flags=re.M)[1:]
        for i, step in enumerate(steps, 1):
            text = re.sub(r"^when: .*\n|\{role:[\w-]+\}", "", step).strip()
            self.assertLessEqual(len(text.split()), 80, f"step {i}: {SIZE}")
            for cmd in re.findall(r"`/(\w+)`", step):
                self.assertTrue((p / f".opencode/commands/{cmd}.md").is_file(), f"step {i}: /{cmd}")
            for rid in re.findall(r"\{role:([\w-]+)\}", step):
                self.assertIn(rid, roles, f"step {i}")
            rc, out = run(p / "tools/work/tour.py", *(["done"] if i > 1 else []), cwd=p)
            self.assertEqual(rc, 0, out)
            self.assertLessEqual(len(out.rstrip("\n").replace(base, REF_BASE).encode()), 700, f"step {i}: {SIZE}")
            self.assertIn(text, out, f"step {i}: the text is never cut")
            self.assertNotRegex(out, r",\s*,", f"step {i}: a cut brief left its comma (r2 review, nit 8)")
        rc, out = run(p / "tools/work/tour.py", "done", cwd=p)
        self.assertIn("tour is over", out)
        self.assertFalse((p / ".work/first-run.md").exists())
        return len(steps)

    def test_a_fresh_deploy_tours_each_scale(self):
        for scale, steps in (("team", 5), ("fleet", 5), ("solo", 4)):
            with self.subTest(scale=scale):
                self.assertEqual(deploy(self.walk, SCALE=scale, REVIEWERS="all"), steps)
        with self.subTest(clone="108 characters deep"):
            self.assertEqual(deploy(lambda p: self.walk(p, LONG_BASE), SCALE="team", REVIEWERS="all",
                                    SKILL_BASE=LONG_BASE), 5)

    def test_a_folder_with_a_backlog_or_a_coordinators_log_gets_no_note(self):
        # and docs/log/order.md is there after it, the project's own kept (kit-trial-fixes-2 4.1: none, no order check)
        for rel, log in (("docs/BACKLOG.md", "- kept WORD line\n"), (".work/coordinator-log.md", None)):
            with self.subTest(rel=rel):
                tmp = Path(tempfile.mkdtemp())
                try:
                    (tmp / "p" / rel).parent.mkdir(parents=True)
                    (tmp / "p" / rel).write_text("x\n", encoding="utf-8")
                    if log:
                        (tmp / "p/docs/log").mkdir(parents=True)
                        (tmp / "p/docs/log/order.md").write_text(log, encoding="utf-8")
                    (tmp / "a.json").write_text(json.dumps({"SCALE": "team", "VAULT": False}), encoding="utf-8")
                    rc, out = run(DEPLOY, tmp / "p", tmp / "a.json")
                    self.assertEqual(rc, 0, out)
                    self.assertIn("first-run note: none", out)
                    self.assertFalse((tmp / "p/.work/first-run.md").exists())
                    order = (tmp / "p/docs/log/order.md").read_text(encoding="utf-8")
                    self.assertTrue(order.startswith(log or "# Order words\n"), order)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)


class JobsSync(unittest.TestCase):
    """A fresh team deploy names `jobs.py sync --apply`: until it ran, the alive check says `no beat yet` for each job
    and the alive alarm puts those lines in every prompt (kit-port-watch r2 review, finding 1); solo has no alarm."""

    def test_a_team_deploy_prints_the_jobs_step_its_alarm_names(self):
        sync = "python3 -I -X utf8 tools/jobs/jobs.py sync --apply"
        for scale in ("team", "solo"):
            with self.subTest(scale=scale):
                tmp = Path(tempfile.mkdtemp())
                try:
                    (tmp / "a.json").write_text(json.dumps({"PROJECT": "demo", "SCALE": scale, "VAULT": False}),
                                                encoding="utf-8")
                    rc, out = run(DEPLOY, tmp / "p", tmp / "a.json")
                    self.assertEqual(rc, 0, out)
                    step = [l for l in out.splitlines() if l.startswith("background jobs: ")]
                    if scale == "solo":
                        self.assertEqual(step, [])
                        continue
                    self.assertEqual(len(step), 1, out)
                    # deploy.py prints the resolved target: macOS's temp folder /var/... is /private/var/...
                    self.assertIn(f"run `{sync}` in {(tmp / 'p').resolve()} once", step[0])
                    (tmp / "p/.work/watch").mkdir(parents=True, exist_ok=True)  # the alarm looked long ago: past N8's grace
                    (tmp / "p/.work/watch/alive-since").write_text("1\n", encoding="utf-8")
                    rc, alarm = run(tmp / "p/tools/work/alive.py", "--work", tmp / "p/.work", cwd=tmp / "p")
                    lines = alarm.splitlines()
                    self.assertEqual(rc, 0, alarm)
                    self.assertGreater(len(lines), 0)
                    for line in lines:  # each one the step clears, and the step is the one it names
                        self.assertRegex(line, rf"^ALERT critical off: [\w-]+, no beat yet; restart: {re.escape(sync)}$")
                    self.assertIn(sync, (tmp / "p/.work/first-run.md").read_text(encoding="utf-8"))
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn(f"`{sync}`", (DEPLOY.parents[1] / "SKILL.md").read_text(encoding="utf-8"))  # §6 step 4

    def test_a_pi_seat_names_no_sync_and_its_alarm_names_the_coordinator_s_chat(self):
        """The owner's pi try 2026-12-18: `jobs.py sync --apply` made 4 machine-wide `demo:*` automations that outlived the
        project; a pi deploy runs the jobs in the coordinator's pi chat (.pi/extensions/jobs.ts)."""
        def then(p, out):
            step = [l for l in out.splitlines() if l.startswith("background jobs: ")]
            self.assertEqual(len(step), 1, out)
            self.assertIn(".pi/extensions/jobs.ts", step[0])
            self.assertNotIn("run `python3", step[0])
            (p / ".work/watch").mkdir(parents=True, exist_ok=True)  # the alarm looked long ago: past N8's grace
            (p / ".work/watch/alive-since").write_text("1\n", encoding="utf-8")
            rc, alarm = run(p / "tools/work/alive.py", "--work", p / ".work", cwd=p)
            self.assertEqual(rc, 0, alarm)
            self.assertTrue(alarm.strip(), alarm)
            for line in alarm.splitlines():
                self.assertRegex(line, r"^ALERT critical off: [\w-]+, no beat yet; restart: open the coordinator's pi chat")
            return 0, out
        rc, out = deploy(then, env="pi", SCALE="team")
        self.assertEqual(rc, 0, out)


class VaultOff(unittest.TestCase):
    """`VAULT: false` leaves the vault out but keeps its two doc readers for kmap; cause.py reads a spec's Try itself
    (the vault's parser imports it from there)."""

    def test_the_readers_stay_and_kmap_and_cause_import(self):
        def look(p):
            have = sorted(x.name for x in (p / "tools/vault").iterdir())
            code = ("import sys; sys.path[:0] = ['tools/work', 'tools/kmap', 'tools/vault']; import cause, kmap_build, "
                    "vault_parse; print(cause.spec_try('**Try:** click it')); print(vault_parse.spec_try('**Try:** click it'))")
            return have, run("-c", code, cwd=p)
        have, (rc, out) = deploy(look)
        self.assertEqual(have, ["vault_parse.py", "vault_text.py"])
        self.assertEqual((rc, out), (0, "click it\n" * 2))


class MainBranch(unittest.TestCase):
    """The workflow's tools want `main`; a git with no init.defaultBranch (a macOS one) made `master` on a real run."""

    def test_every_git_init_names_main(self):
        rc, out = deploy(VAULT=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("git init -b main", out)
        for doc in (DEPLOY.parents[1] / "SKILL.md", DEPLOY.parents[3] / "README.md"):
            text = doc.read_text(encoding="utf-8")
            self.assertIn("`git init -b main`", text, doc.name)
            self.assertNotIn("`git init`", text, doc.name)

    def test_a_folder_in_no_repository_gets_one_on_main_and_one_inside_is_kept(self):
        """kit-coord-fix r2 review, finding 2: deploy.py makes the repository itself, no model step."""
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "a.json").write_text(json.dumps({"PROJECT": "demo", "SCALE": "solo", "VAULT": False}), "utf-8")
            (tmp / "p").mkdir()
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                   "GIT_COMMITTER_EMAIL": "t@t"}  # a machine with no git identity
            rc, out = run(DEPLOY, tmp / "p", tmp / "a.json", env=env)
            self.assertEqual(rc, 0, out)
            self.assertIn("git: `git init -b main` done", out)
            self.assertTrue((tmp / "p/.git").is_dir(), out)
            self.assertEqual((tmp / "p/.git/HEAD").read_text(encoding="utf-8").strip(), "ref: refs/heads/main")
            # the owner's pi try 2026-12-18: no first commit, `roles.py may builder` failed on `bad revision 'HEAD'`
            self.assertRegex(out, r"first commit: committed [0-9a-f]+ `Set up the vibecode workflow.`")
            git = lambda *a: subprocess.run(["git", "-C", str(tmp / "p"), *a], capture_output=True, text=True).stdout
            self.assertEqual(git("log", "--format=%s"), "Set up the vibecode workflow.\n")
            self.assertEqual(git("status", "--short"), "")
            rc, out = run(DEPLOY, tmp / "p/sub", tmp / "a.json", env=env)
            self.assertEqual(rc, 0, out)
            self.assertIn("git: kept: the folder is in the repository", out)
            # review3 N2: a folder inside a repository gets no kit commit in that parent; the line says why
            self.assertIn("first commit: none: the folder is inside the repository", out)
            self.assertEqual(git("log", "--format=%s"), "Set up the vibecode workflow.\n")
            self.assertFalse((tmp / "p/sub/.git").exists(), out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_existing_git_repo_gets_kit_commit_without_staging_dirty_owner_files(self):
        """Finding 9: deploying into an existing git repo (with commits, or 0-commit) commits the kit files only
        and never stages a dirty, untracked, or pre-staged owner file."""
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "a.json").write_text(json.dumps({"PROJECT": "demo", "SCALE": "solo", "VAULT": False}), "utf-8")
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                   "GIT_COMMITTER_EMAIL": "t@t"}
            g = lambda d, *a: subprocess.run(["git", "-C", str(d), *a], env=env, capture_output=True, text=True, check=True).stdout
            # 1. Existing repo with commits + dirty tracked + pre-staged + untracked owner files
            repo = tmp / "exist"
            repo.mkdir()
            g(repo, "init", "-q", "-b", "main")
            (repo / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
            g(repo, "add", "calc.py")
            g(repo, "commit", "-q", "-m", "init")
            (repo / "calc.py").write_text("def add(a, b): return a + b  # wip\n", encoding="utf-8")
            (repo / "staged.py").write_text("x = 1\n", encoding="utf-8")
            g(repo, "add", "staged.py")
            (repo / "notes.txt").write_text("mine\n", encoding="utf-8")
            rc, out = run(DEPLOY, repo, tmp / "a.json", env=env)
            self.assertEqual(rc, 0, out)
            self.assertIn("git: kept: the folder is in the repository", out)
            self.assertRegex(out, r"first commit: committed [0-9a-f]+ `Set up the vibecode workflow.`")
            self.assertEqual(g(repo, "log", "--format=%s").splitlines(), ["Set up the vibecode workflow.", "init"])
            committed = set(g(repo, "show", "--name-only", "--format=", "HEAD").splitlines())
            for kit_f in ("AGENTS.md", "tools/work/kit.json", "docs/log/order.md", ".gitignore"):
                self.assertIn(kit_f, committed)
            for own_f in ("calc.py", "staged.py", "notes.txt"):
                self.assertNotIn(own_f, committed)
            self.assertEqual(sorted(g(repo, "status", "--short").splitlines()),
                             [" M calc.py", "?? notes.txt", "A  staged.py"])
            # 2. Existing 0-commit repo (`git init` only) gets HEAD of kit files only; owner file stays untracked
            zero = tmp / "zero"
            zero.mkdir()
            g(zero, "init", "-q", "-b", "main")
            (zero / "calc.py").write_text("x = 1\n", encoding="utf-8")
            rc, out = run(DEPLOY, zero, tmp / "a.json", env=env)
            self.assertEqual(rc, 0, out)
            self.assertRegex(out, r"first commit: committed [0-9a-f]+ `Set up the vibecode workflow.`")
            self.assertEqual(g(zero, "log", "--format=%s").splitlines(), ["Set up the vibecode workflow."])
            committed0 = set(g(zero, "show", "--name-only", "--format=", "HEAD").splitlines())
            self.assertIn("AGENTS.md", committed0)
            self.assertNotIn("calc.py", committed0)
            self.assertEqual(g(zero, "status", "--short").splitlines(), ["?? calc.py"])
            # 3. review3 N2: a file the kit adds lines to that held the owner's uncommitted edits stays out of the commit
            own = tmp / "own"
            own.mkdir()
            g(own, "init", "-q", "-b", "main")
            (own / ".gitignore").write_text("build/\n", encoding="utf-8")
            g(own, "add", ".gitignore")
            g(own, "commit", "-q", "-m", "init")
            (own / ".gitignore").write_text("build/\nsecret.env\n", encoding="utf-8")
            (own / ".gitattributes").write_text("*.bin binary\n", encoding="utf-8")
            rc, out = run(DEPLOY, own, tmp / "a.json", env=env)
            self.assertEqual(rc, 0, out)
            self.assertRegex(out, r"first commit: committed [0-9a-f]+ `Set up the vibecode workflow.`; left out, they "
                                  r"held your uncommitted edits: \.gitattributes, \.gitignore")
            committed3 = set(g(own, "show", "--name-only", "--format=", "HEAD").splitlines())
            self.assertIn("AGENTS.md", committed3)
            self.assertEqual(committed3 & {".gitignore", ".gitattributes"}, set())
            self.assertIn("secret.env", (own / ".gitignore").read_text(encoding="utf-8"))
            self.assertEqual(sorted(g(own, "status", "--short").splitlines()), [" M .gitignore", "?? .gitattributes"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


CARD = ".opencode/skills/this-project/SKILL.md"
CARD_DIRS = [".opencode/", ".opencode/skills/", ".opencode/skills/this-project/"]


def git(cwd, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                           "-c", "maintenance.auto=false", *args],  # after a commit git tidies up on its own, while the files are compared
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def snap(root):
    """Every folder, and every file with its bytes' hash and write time, under root, `.git/` included."""
    out = {}
    for d, dirs, files in os.walk(root):
        rel = Path(d).relative_to(root).as_posix()
        pre = "" if rel == "." else rel + "/"
        out.update({pre + x + "/": "dir" for x in dirs})
        out.update({pre + f: (hashlib.sha256((Path(d) / f).read_bytes()).hexdigest(), (Path(d) / f).stat().st_mtime_ns)
                    for f in files})
    return out


def changed(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


class Lite(unittest.TestCase):
    """`deploy.py --lite`: one hidden card, nothing else written; `--lite-check`, `--lite-detach`; growing it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def target(self, kind, repo=False):
        p = Path(tempfile.mkdtemp(dir=self.tmp)) / kind
        p.mkdir()
        files = {"empty": {},
                 "own": {"README.md": "# Mine\n", "AGENTS.md": "# Mine\n", "CLAUDE.md": "# Mine too\n",
                         ".gitignore": "node_modules/\n", ".opencode/opencode.json": "{}\n"},
                 "foreign": {CARD: "---\nname: this-project\ndescription: mine\n---\n"},
                 "claude": {"CLAUDE.md": "# Mine too\n", "main.py": "print(1)\n"},
                 "deployed": {"docs/BACKLOG.md": "# Backlog\n"},
                 "ignored": {".gitignore": ".opencode/\n", "main.py": "print(1)\n"},
                 "sub": {"sub/main.py": "print(1)\n", "main.py": "print(1)\n"},
                 "nested": {"tools/CLAUDE.md": "# Mine\n", "docs/AGENTS.md": "# My rules\n", "main.py": "print(1)\n"}}[kind]
        for rel, text in files.items():
            (p / rel).parent.mkdir(parents=True, exist_ok=True)
            (p / rel).write_text(text, encoding="utf-8")
        if repo:
            git(p, "init", "-q", "-b", "main")
            if files:
                git(p, "add", "-A")
                git(p, "commit", "-q", "-m", "start")
        return p

    def lite(self, mode, folder, **answers):
        if mode != "--lite":
            return run(DEPLOY, mode, folder)
        a = self.tmp / "answers.json"
        a.write_text(json.dumps({"PROJECT": "demo", "DATE": "2026-12-01", **answers}), encoding="utf-8")
        return run(DEPLOY, "--lite", folder, a)

    def test_attach_writes_the_card_alone(self):
        for kind, repo, rc_want, made in (("empty", False, 0, CARD_DIRS + [CARD]),
                                          ("own", True, 0, CARD_DIRS[1:] + [CARD]),
                                          ("foreign", False, 1, []), ("deployed", False, 0, [])):
            with self.subTest(kind=kind):
                p = self.target(kind, repo)
                before = snap(p)
                rc, out = self.lite("--lite", p)
                self.assertEqual(rc, rc_want, out)
                self.assertEqual(changed(before, snap(p)), sorted(made), out)
                rc, out = self.lite("--lite", p)  # a second run writes nothing
                self.assertEqual(rc, rc_want, out)
                self.assertEqual(changed(before, snap(p)), sorted(made), out)

    def test_the_card_keeps_its_sizes(self):
        p = self.target("empty")
        self.assertEqual(self.lite("--lite", p)[0], 0)
        card = (p / CARD).read_bytes()
        desc = re.search(rb'^description: "(.*)"$', card, re.M).group(1)
        standing = card[card.index(b"## Standing lines"):]
        self.assertLessEqual(len(desc), 157, SIZE)
        self.assertLessEqual(len(card), 1200, SIZE)
        self.assertLessEqual(len(standing), 600, SIZE)
        self.assertIn(b'vibecode/scale: "lite"', card)
        rc, out = self.lite("--lite-check", p)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"description: {len(desc)} B (cap 157)", out)

    def test_check_fails_over_a_cap(self):
        for what, grow in (("card", lambda p: (p / CARD).write_bytes((p / CARD).read_bytes().ljust(4097, b"x"))),
                           ("folder", lambda p: (p / CARD).with_name("more.md").write_bytes(b"x" * 21 * 1024))):
            with self.subTest(what=what):
                p = self.target("empty")
                self.lite("--lite", p)
                grow(p)
                rc, out = self.lite("--lite-check", p)
                self.assertEqual(rc, 1, out)
                self.assertIn(f"{what}: {4097 if what == 'card' else (p / CARD).stat().st_size + 21 * 1024} B", out)
                self.assertIn("OVER", out)

    def test_this_machine_only_excludes_it_once(self):
        for kind, folder, line in (("empty", "", "/.opencode/skills/this-project/"),
                                   ("sub", "sub", "/sub/.opencode/skills/this-project/"), ("ignored", "", None)):
            with self.subTest(kind=kind):
                p = self.target(kind, repo=True)
                (p / "start.txt").write_text("x\n", encoding="utf-8")
                git(p, "add", "-A")
                git(p, "commit", "-q", "-m", "start")
                exclude = p / ".git/info/exclude"
                old = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
                for _ in range(2):
                    rc, out = self.lite("--lite", p / folder, GIT="machine")
                    self.assertEqual(rc, 0, out)
                lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
                self.assertEqual([l for l in lines if "this-project" in l], [line] if line else [])
                self.assertEqual(git(p, "status", "--short"), "")
                before = snap(p)
                rc, out = self.lite("--lite-detach", p / folder)
                self.assertEqual(rc, 0, out)
                self.assertEqual((exclude.read_text(encoding="utf-8") if exclude.exists() else ""), old)
                gone = set(changed(before, snap(p))) - {".git/info/exclude"}
                self.assertEqual(gone, {f"{folder}/{x}".lstrip("/") for x in CARD_DIRS + [CARD]})

    def grow(self, kind, repo=False, **lite):
        """Attach lite, then a solo deploy whose answers name neither the project nor the idea."""
        p = self.target(kind, repo)
        self.assertEqual(self.lite("--lite", p, WHAT="A budget app for two.", **lite)[0], 0)
        card = (p / CARD).read_bytes()
        a = self.tmp / "solo.json"
        a.write_text(json.dumps({"SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                                 "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model",
                                 **{k: v for k, v in DeployedDocsFit.NAMES.items() if k not in ("PROJECT", "IDEA", "M_HELPER")}}),
                     encoding="utf-8")
        rc, out = run(DEPLOY, p, a)
        self.assertEqual(rc, 0, out)
        return p, card, out

    def test_growing_keeps_the_card_and_asks_nothing_twice(self):
        for source, idea in (("owner", '"A budget app for two."'),
                             ("inferred", '"(inferred from the folder) A budget app for two."')):
            with self.subTest(source=source):
                p, card, out = self.grow("empty", SOURCE=source)
                want = re.sub(rb"^- Work of several sessions.*\n", b"", card, flags=re.M)
                self.assertEqual((p / CARD).read_bytes(), want.replace(b'scale: "lite"', b'scale: "solo"'))
                self.assertIn(CARD, (p / "docs/PROMPTS.md").read_text(encoding="utf-8"))
                vision = (p / "docs/VISION.md").read_text(encoding="utf-8")
                self.assertIn("# demo: the vision", vision)
                self.assertIn(idea, vision)
                self.assertNotIn("⚠️", out)
                rc, docs = run(p / "tools/work/check-docs.py", cwd=p)  # the deployed budget holds over a card
                self.assertEqual(rc, 0, docs)
        rc, prompts = deploy(lambda q: (0, (q / "docs/PROMPTS.md").read_text(encoding="utf-8")))
        self.assertNotIn(CARD, prompts)

    def test_growing_over_an_own_agents_or_claude_md_warns(self):
        for kind, warn in (("own", "⚠️ your own AGENTS.md is kept"), ("claude", "no longer reads your CLAUDE.md")):
            with self.subTest(kind=kind):
                p, _, out = self.grow(kind)
                self.assertEqual((p / "CLAUDE.md").read_text(encoding="utf-8"), "# Mine too\n")
                self.assertEqual(len([l for l in out.splitlines() if l.startswith("⚠️")]), 1, out)
                self.assertIn(warn, out)
                if kind == "own":
                    self.assertEqual((p / "AGENTS.md").read_text(encoding="utf-8"), "# Mine\n")

    def test_a_deployed_tree_has_the_folders_rules_and_keeps_the_owners(self):
        p, _, out = self.grow("nested")
        for rel in ("docs/AGENTS.md", "docs/workflow/AGENTS.md", "tools/AGENTS.md", ".opencode/AGENTS.md"):
            with self.subTest(file=rel):
                self.assertTrue((p / rel).is_file(), out)
        self.assertEqual((p / "docs/AGENTS.md").read_text(encoding="utf-8"), "# My rules\n")
        self.assertEqual((p / "tools/CLAUDE.md").read_text(encoding="utf-8"), "# Mine\n")
        self.assertIn("your own docs/AGENTS.md is kept, so the kit's rules for docs/ are not loaded", out)
        self.assertIn("the kit's tools/AGENTS.md is written beside your own tools/CLAUDE.md", out)
        self.assertEqual(len([l for l in out.splitlines() if "AGENTS.md" in l and l.startswith("⚠️")]), 2, out)

    def test_growing_a_card_of_this_machine_only_brings_it_into_git(self):
        p, _, out = self.grow("sub", repo=True, GIT="machine")
        self.assertNotIn("this-project", (p / ".git/info/exclude").read_text(encoding="utf-8"))
        self.assertIn("lite card: removed /.opencode/skills/this-project/ from", out)
        self.assertEqual(git(p, "ls-files", CARD).strip(), CARD)

    def test_a_foreign_card_is_never_detached(self):
        p = self.target("foreign")
        before = snap(p)
        rc, out = self.lite("--lite-detach", p)
        self.assertEqual(rc, 1, out)
        self.assertEqual(changed(before, snap(p)), [])


KIT = DEPLOY.parents[3]
VERSION = (DEPLOY.parents[1] / "VERSION").read_text(encoding="utf-8").strip()


class Install(unittest.TestCase):
    """`deploy.py --install [--upgrade] [<folder>]` into a temporary XDG_CONFIG_HOME, never the owner's own."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {**os.environ, "XDG_CONFIG_HOME": str(self.tmp / "config"),
                    "PATH": fake_opencode(self.tmp / "bin", "2.9.9")}  # not this machine's OpenCode: install checks it
        self.skill, self.command = self.tmp / "config/opencode/skills/vibecode", self.tmp / "config/opencode/commands/vibecode.md"

    def install(self, *args):
        return run(DEPLOY, "--install", *args, env=self.env)

    def test_nothing_there_then_a_copy_there_then_told_to_upgrade(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"copied the skill ({VERSION}) to {self.skill.as_posix()}", out)
        self.assertEqual(self.command.read_bytes(), (KIT / "commands/vibecode.md").read_bytes())
        self.assertTrue((self.skill / "scripts/deploy.py").is_file())
        self.assertEqual(list(self.skill.rglob("__pycache__")), [])
        (self.skill / "VERSION").unlink()  # an older copy: no VERSION file, one file of its own
        (self.skill / "old.md").write_text("old\n", encoding="utf-8")
        before = snap(self.tmp / "config")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"a copy is there already: installed before 2.1.0, this one {VERSION}; nothing changed", out)
        self.assertEqual(changed(before, snap(self.tmp / "config")), [])
        rc, out = self.install("--upgrade")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"replaced the skill (before 2.1.0) with {VERSION}", out)
        self.assertFalse((self.skill / "old.md").exists())
        self.assertEqual((self.skill / "VERSION").read_text(encoding="utf-8").strip(), VERSION)
        rc, out = run(self.skill / "scripts/deploy.py", "--install", "--upgrade", env=self.env)  # from the copy itself
        self.assertEqual(rc, 2, out)
        self.assertIn("run it from a clone", out)
        self.assertTrue((self.skill / "scripts/deploy.py").is_file())

    def test_global_puts_the_coordinator_agent_in_every_folder_and_keeps_an_edited_one(self):
        """`--global`: the coordinator is a global agent (not a command), primary, coloured, with no model line; a
        rerun keeps the owner's edit, `--force` restores the kit's."""
        agent, kit = self.tmp / "config/opencode/agents/coordinator.md", KIT / "machine/agents/coordinator.md"
        rc, out = run(DEPLOY, "--global", env=self.env)
        self.assertEqual(rc, 0, out)
        self.assertEqual(agent.read_bytes(), kit.read_bytes())
        head = agent.read_text(encoding="utf-8").split("\n---\n", 1)[0] + "\n"
        self.assertIn("\nmode: primary\n", head)
        self.assertIn('\ncolor: "#d7a657"\n', head)
        self.assertNotIn("\nmodel:", head)
        self.assertFalse((self.tmp / "config/opencode/commands/coordinator.md").exists())
        agent.write_text("mine\n", encoding="utf-8")
        rc, out = run(DEPLOY, "--global", env=self.env)
        self.assertEqual((rc, agent.read_text(encoding="utf-8")), (0, "mine\n"), out)
        self.assertIn("agents/coordinator.md", out.split("kept", 1)[1])
        rc, out = run(DEPLOY, "--global", "--force", env=self.env)
        self.assertEqual((rc, agent.read_bytes()), (0, kit.read_bytes()), out)

    def test_global_refuses_the_accounts_own_config_without_real_home(self):
        """Lesson 677: a run that isolated only XDG_DATA_HOME wrote into the owner's real config. In-process, with the
        account's profile patched to a scratch folder: a broken guard writes there, never into the real one."""
        import contextlib
        import importlib.util
        import io
        from unittest import mock
        spec = importlib.util.spec_from_file_location("kit_install_t", DEPLOY.parent / "kit_install.py")
        k = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(k)
        acct = self.tmp / "acct"
        agent = acct / ".config/opencode/agents/coordinator.md"
        for args, rc, made in (([], 2, False), (["--force"], 2, False), (["--real-home"], 0, True)):
            with self.subTest(args=args), mock.patch.object(k, "real_home", return_value=acct), \
                    mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(acct / ".config")}):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(k.install_global(args), rc, out.getvalue() + err.getvalue())
                self.assertEqual(agent.is_file(), made)
                self.assertEqual("add --real-home" in err.getvalue(), not made, err.getvalue())
        code = (f"import sys; sys.path.insert(0, {str(DEPLOY.parent)!r}); import kit_install as k; print(k.real_home())")
        fake = str(self.tmp / "fakehome")
        rc, out = run("-c", code, env={**os.environ, "HOME": fake, "USERPROFILE": fake})
        self.assertEqual(rc, 0, out)
        self.assertNotEqual(out.strip(), fake, "real_home() follows HOME or USERPROFILE: a test could not isolate")

    def test_the_project_folder_is_made_or_left_as_it_is(self):
        for name, files in (("new", {}), ("there", {"notes.txt": "mine\n"}), ("with space/deeper", {})):
            with self.subTest(name=name):
                p = self.tmp / "projects" / name
                for rel, text in files.items():
                    (p / rel).parent.mkdir(parents=True, exist_ok=True)
                    (p / rel).write_text(text, encoding="utf-8")
                before = snap(p) if files else None
                rc, out = self.install(p)
                self.assertEqual(rc, 0, out)
                if files:
                    self.assertEqual(changed(before, snap(p)), [])
                    self.assertIn(f"the project folder {p.resolve().as_posix()} is there already: left as it is", out)
                else:
                    self.assertEqual(list(p.iterdir()), [])
                    self.assertIn(f"made the project folder {p.resolve().as_posix()}", out)


class FirstScreen(unittest.TestCase):
    """The README opens with the block to paste (rule 1 of the onboarding spec); one version in three places."""

    def test_the_block_stands_right_after_the_title_and_the_version(self):
        lines = (KIT / "README.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[0].startswith("# ") and lines[2].startswith("**v") and lines[4].startswith("## "), lines[:5])
        fence = lines.index("```text", 5)
        self.assertLessEqual(len([l for l in lines[5:fence] if l.strip()]), 3, SIZE)
        end = lines.index("```", fence + 1)
        block = "\n".join(lines[fence + 1:end]) + "\n"
        self.assertLessEqual(len(block.encode("utf-8")), 1200, SIZE)
        for must in ('python3 -c "import sys; print(sys.version_info[:2])"', "git --version", "opencode --version",
                     "node --version", "git pull --ff-only", "bin/vibecode install", "bin\\vibecode.cmd install",
                     "https://opencode.ai/docs/", "Open a new terminal in your project's folder and type vibecode"):
            self.assertIn(must, block)
        for never in ("--global", "deploy.py", "/vibecode\""):  # the older kit's way: a stranger gets the new one
            self.assertNotIn(never, block)

    def test_one_version_in_version_readme_and_changelog(self):
        readme = re.match(r"\*\*v(\S+)\*\*", (KIT / "README.md").read_text(encoding="utf-8").splitlines()[2])
        log = re.search(r"^## v(\S+)", (KIT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual((readme.group(1), log.group(1)), (VERSION, VERSION))
        tags = subprocess.run(["git", "-c", "versionsort.suffix=-beta", "tag", "--list", "v*", "--sort=-v:refname"],
                              cwd=KIT, capture_output=True, text=True).stdout.split()
        if tags:  # VERSION's major is the newest tag's: a project's record then names the major it was deployed by
            self.assertEqual(VERSION.split(".")[0], tags[0][1:].split(".")[0], tags[0])


if __name__ == "__main__":
    unittest.main()
