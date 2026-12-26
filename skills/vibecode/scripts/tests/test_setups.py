"""setups.json, the table /vibecode advises from: its three principles, and every setup deploys as picked."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
TABLE = json.loads((SKILL / "setups.json").read_text(encoding="utf-8"))
SEEDS = json.loads((SKILL / "templates/always/tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
SETUPS = TABLE["setups"]
TOP = {"top": 3, "mid": 2, "small": 1}


def modes(name):
    return {r: SETUPS[name]["modes"].get(r, SEEDS[r]["mode"]) for r in SEEDS}


def weeks(name):
    return {r: SETUPS[name]["budget_week"].get(r, SEEDS[r]["budget"]["week"]) for r in SEEDS}


def tier(name, role):
    return TOP[SETUPS[name].get("tiers", {}).get(role, TABLE["tiers"][role])]


def cap(name):
    return sum(w for r, w in weeks(name).items() if modes(name)[r] == "on")


def picks():
    for size, by_use in TABLE["advice"].items():
        for use, (rec, cheaper, more, more_is) in by_use.items():
            yield f"{size}/{use}", rec, cheaper, more, more_is


class Principles(unittest.TestCase):
    def test_every_name_is_a_setup_and_every_setup_is_whole(self):
        self.assertEqual(set(TABLE["sizes"]), set(TABLE["advice"]))
        for where, *names, more_is in picks():
            self.assertIn(more_is, ("checks", "hands"), where)
            for n in names:
                self.assertIn(n, SETUPS, where)
        for name, s in SETUPS.items():
            with self.subTest(setup=name):
                self.assertLessEqual({"scale", "executors", "reviewers", "tests", "gets", "risks", "speed"}, set(s))
                self.assertLessEqual(set(s["modes"]) | set(s["budget_week"]) | set(s.get("tiers", {})), set(SEEDS))
                self.assertLessEqual(set(s["modes"].values()), {"on", "on-request", "off"})

    def test_the_product_lead_and_the_reviewer_are_on_and_top_everywhere(self):
        for name, s in SETUPS.items():
            with self.subTest(setup=name):
                self.assertIn(s["reviewers"], ("all", "risky"))
                for role in ("product", "reviewer"):
                    self.assertEqual((modes(name)[role], tier(name, role)), ("on", TOP["top"]), role)

    def test_the_cheaper_one_cuts_executors_and_modes_before_a_judging_model(self):
        for where, rec, cheaper, _, _ in picks():
            with self.subTest(pick=where):
                self.assertLess(cap(cheaper), cap(rec))
                self.assertLessEqual(SETUPS[cheaper]["executors"], SETUPS[rec]["executors"])
                lowered = [r for r in TABLE["judging"] if tier(cheaper, r) < tier(rec, r)]
                if lowered:  # a judging model goes down only once nothing else is left to cut
                    self.assertEqual(SETUPS[cheaper]["executors"], 1, lowered)
                    self.assertTrue([r for r, m in modes(cheaper).items() if m == "on-request" != modes(rec)[r]])

    def test_more_executors_only_in_the_alternative_for_more_hands(self):
        for where, rec, cheaper, more, more_is in picks():
            with self.subTest(pick=where):
                self.assertEqual(SETUPS[more]["executors"] > SETUPS[rec]["executors"], more_is == "hands")
                self.assertGreaterEqual(cap(more), cap(rec))


def deploy(tmp, name):
    """Deploy setup `name` into `tmp / name`; deploy.py's run."""
    (tmp / "a.json").write_text(json.dumps(
        {"PROJECT": "demo", "SETUP": name, "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top",
         "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}), encoding="utf-8")
    return subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", tmp / name, tmp / "a.json"],
                          capture_output=True, text=True, encoding="utf-8", timeout=180)


# (scale, deployed file, a line it holds, a line it must not hold): the rules agree with each other (kit trial
# 2026-12-17: a product lead skipped a pass's gate as "a small task"; a builder left its ROADMAP commit on main ungated)
RULES = [
    # kit-trial-fixes-2 2.4: the reviewer runs a browser file through the gate; no browser tool, a fake view
    ("team", "docs/workflow/reviewer-brief.md", "gate.py run <head> --only <file>`, never the runner by hand", None),
    ("solo", "docs/HANDOVER.md", "on a fake view (a plain object for each element", None),
    # kit-trial-fixes-2 groups 2-3: a met ask, a quoted answer, a proposed row, a crash a page reaches
    ("solo", "docs/workflow/coordinator-core.md", '"Built so far" holds: say where', None),
    # fixes-5 review: the short form had lost both outcomes
    ("solo", "docs/workflow/coordinator-core.md", "say where, route nothing", None),
    ("solo", "docs/workflow/coordinator-core.md", "`.work/plan/<pass>/words.md`: a quote found there stands", None),
    ("team", "docs/workflow/coordinator-ops.md", "say where, route nothing", None),
    ("team", "docs/workflow/coordinator-ops.md", "`.work/plan/<pass>/words.md`: a quote found there stands", None),
    ("solo", "docs/workflow/product.md", "only on the owner's yes to that row", None),
    ("team", "docs/workflow/product.md", "your answer is that `PLANNED` line", None),
    ("team", "docs/workflow/reviewer-brief.md", "a hang a page action reaches is at least a major", None),
    ("solo", "AGENTS.md", "**never for a small task** (a pass is not one)", None),
    ("team", "AGENTS.md", "**never for a small task** (a pass is not one)", "except `docs/HANDOVER.md` step 7"),
    ("solo", "AGENTS.md", "Builders never commit to `main`, except `docs/HANDOVER.md` step 7", None),
    ("solo", "docs/HANDOVER.md", "`gate.py run <head>`", "<merge>"),
    ("solo", "docs/HANDOVER.md", "ship `main`'s gated head", "after a green merge"),
    ("team", "docs/workflow/integrator-brief.md", "gate.py run <head>`", "<merge>"),
    ("team", "docs/workflow/coordinator-more.md", "`gate.py run <head>`", "<merge>"),
    # a builder's plan lives in git-ignored `.work/` and stays: no delete outside `.work/` (the same trial)
    ("solo", ".gitignore", ".work/", None),
    ("team", ".gitignore", ".work/", None),
    ("solo", ".gitignore", "node_modules/\ntest-results/", None),  # a trial committed both (kit-trial-fixes-2 4.4)
    ("solo", "docs/workflow/product.md", "spec is at `docs/specs/done/<id>.md`, and cited there", None),  # 4.5
    ("solo", "docs/workflow/product.md", "is cancelled: take each recommended choice", None),  # 5.2: 8 retries
    ("team", "docs/HANDOVER.md", "the report stays untracked (`.work/` is git-ignored: never `git add -f`)", None),  # 5.5
    ("solo", "docs/HANDOVER.md", "plan in `.work/<id>/plan.md`", "docs/plans"),
    ("solo", "docs/HANDOVER.md", "moves it to `done/`).", "Delete the plan"),
    ("team", "docs/workflow/lane-brief.md", "Plan in `.work/<id>/plan.md`", "docs/plans"),
    ("team", "docs/workflow/lane-brief.md", "(`lane-more.md#4`), commit.", "delete the plan"),
    ("team", "docs/workflow/lane-more.md", "(test-first); commit, write the report", "delete the plan"),
    # the reviewer fixes its own minors after a green verdict; a merge takes only the head its review passed (A2)
    ("solo", "AGENTS.md", "| code or commits before its verdict |", "code, tests, commits"),
    ("team", "docs/HANDOVER.md", "only on the head that line names (`NOT REVIEWED`)", None),
    ("solo", "docs/workflow/reviewer-brief.md", "write that line last in your review file", None),
    ("team", "docs/workflow/integrator-brief.md", "`NOT REVIEWED`: the batch owes a review", None),
    # code changes with a test (A3), and a project's own tests keep their names and asserts (B4)
    ("solo", "docs/HANDOVER.md", "else the merge refuses: `NO TEST`", None),
    ("team", "docs/workflow/integrator-brief.md", "`NO TEST`: code changed and no test file did", None),
    ("team", "AGENTS.md", "old tests (pre-kit ones too) keep names and asserts", None),
    # the owner's ask beat by "top-down", and a lane cut from a parked batch (split-2-c)
    ("solo", ".opencode/commands/builder.md", "Build what the owner asks in this session first", "Build docs/BACKLOG.md top-down"),
    ("solo", "docs/HANDOVER.md", "the next row branches from `main`, never from it", None),
    # a folder's own rules live in its AGENTS.md, once: the root names them and holds none of theirs
    ("team", "AGENTS.md", "- **Nested rules:** `docs/`, `docs/workflow/`, `tools/` and `.opencode/`", "refuses an unknown argument"),
    ("solo", "AGENTS.md", "`.opencode/plugins/nested-rules.js`", "refuses an unknown argument"),
    ("team", "tools/AGENTS.md", "**refuses an unknown argument** (exit 2)", None),
    # a rule needed before the first read in a folder stays at the root; the folder's file keeps its corrective
    ("solo", "AGENTS.md", "**Each brief has one tracked copy** in `docs/workflow/`", None),
    ("team", "docs/workflow/AGENTS.md", "read it again from your own", "**Each brief has one tracked copy**"),
    ("solo", "docs/AGENTS.md", "read `docs/workflow/writing.md` before you write a doc", None),
    ("solo", ".opencode/AGENTS.md", "`python3 -I -X utf8 tools/work/roles.py gen`", "{{"),
    # a test log, a scratch script and an app run's data file go in `.work/<id>/` (existing-1-c 6, existing-2-c 3,
    # split-1-c 11: the owner's real data file nearly overwritten, a scratch script in the harness's scratchpad)
    ("team", "AGENTS.md", "A test log, a scratch script and an app run's data file go in `.work/<id>/`", None),
    # one place for a light row's `Fit:` line (split-1-c 25: under `Tech:` in two docs, under `Links:` in a brief)
    *(("solo", rel, "`Fit:` line under `Tech:`, above `Links:`", None) for rel in
      ("docs/specs/_template.md", "docs/workflow/architect.md", "docs/workflow/product.md", "docs/PLANNING.md")),
    # an architect widened a "change nothing" ask (existing-2-c 8); DRY against the layer rule, a shared UI helper
    # with no place, a two-line helper's copy argued as a major (split-2-c 3)
    ("solo", "docs/workflow/architect.md", "A brief that asks for no change", None),
    ("solo", "docs/workflow/architect.md", "into the lowest layer all its users may import", None),
    ("solo", "docs/ARCHITECTURE.md", "| UI helper two screens share |", None),
    ("solo", "docs/workflow/reviewer-brief.md", "A small helper copied in two places is a minor", None),
]


class EverySetupDeploys(unittest.TestCase):
    def test_the_deployed_rules_agree_on_a_pass_gate_and_main_commits(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        names = {"solo": next(n for n, s in SETUPS.items() if s["scale"] == "solo"),
                 "team": next(n for n, s in SETUPS.items() if s["scale"] != "solo")}
        for name in names.values():
            done = deploy(tmp, name)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for scale, rel, holds, never in RULES:
            with self.subTest(scale=scale, file=rel, holds=holds):
                text = (tmp / names[scale] / rel).read_text(encoding="utf-8")
                self.assertIn(holds, text)
                if never:
                    self.assertNotIn(never, text)

    def test_the_deployed_registry_holds_the_picked_modes_and_caps(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name in SETUPS:
            with self.subTest(setup=name):
                done = deploy(tmp, name)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                reg = json.loads((tmp / name / "tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
                self.assertEqual({r: v["mode"] for r, v in reg.items()}, modes(name))
                self.assertEqual({r: v["budget"]["week"] for r, v in reg.items()}, weeks(name))
                self.assertTrue((tmp / name / ".opencode/commands/builder.md").is_file())  # solo's or a lane's
                self.assertIn(f"setup {name}:", done.stdout)
                team = SETUPS[name]["scale"] != "solo"
                # every setup, solo too: the owner's entry point is in opencode's agent list (Tab) the moment setup
                # ends, soft gold, as a primary, and its command runs as it
                head = (tmp / name / ".opencode/agents/coordinator.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
                self.assertIn("\nmode: primary\n", head)
                self.assertIn('\ncolor: "#d7a657"\n', head)
                self.assertIn("\nagent: coordinator\n",
                              (tmp / name / ".opencode/commands/coordinator.md").read_text(encoding="utf-8"))
                start = (tmp / name / "docs/PROMPTS.md").read_text(encoding="utf-8").split("## Start here")[1].split("## ")[0]
                firsts = [l for l in start.splitlines() if l.startswith("**")]
                self.assertEqual([l.split(" on ")[0] for l in firsts],
                                 ["**1. Coordinator**", "**2. Product lead**"] if team else ["**1. Product lead**", "**2. Builder**"])
                self.assertNotIn("\n\n\n", start)
                planning = (tmp / name / "docs/PLANNING.md").read_text(encoding="utf-8")
                self.assertIn(HAND + ("`/coordinator`:" if team else "`/builder`:"), planning)
                # the list of what is coming, and the pointers to it (kit-port-audit r2 review, finding 1)
                self.assertTrue((tmp / name / "docs/PREVIEWS.md").is_file())
                # every setup: `/catchup` and the stages it follows, its project's name filled in
                catchup = (tmp / name / ".opencode/commands/catchup.md").read_text(encoding="utf-8")
                self.assertIn("`docs/workflow/catchup.md`", catchup)
                self.assertNotIn("{{", catchup)
                self.assertIn("## 4. Walk the decisions", (tmp / name / "docs/workflow/catchup.md").read_text(encoding="utf-8"))
                # not AGENTS.md: a pointer in its ROADMAP row (+36 B) fits, but leaves under 24 B of its 11 KB cap
                # (kit-port-audit r3, finding 1); ROADMAP and PLANNING point on
                for rel in ("docs/ROADMAP.md", "docs/PLANNING.md"):
                    self.assertIn("`docs/PREVIEWS.md`", (tmp / name / rel).read_text(encoding="utf-8"), rel)
                self.assertIn("tools/work/order.py reserve",
                              (tmp / name / "docs/workflow/product.md").read_text(encoding="utf-8"))  # finding 2
                # PROMPTS line 3 names each role command: a `subtask: true` one as a child session, the others as
                # making the session that role (finding 3); `/digest` and `/catchup` are reports, no role
                line = (tmp / name / "docs/PROMPTS.md").read_text(encoding="utf-8").splitlines()[2]
                head, own = line.split(" run as a child session of the one they are typed in")
                listed, child = head.rsplit(". ", 1)
                own = own.split(" make the session they are typed in that role")[0]
                for cmd in sorted((tmp / name / ".opencode/commands").glob("*.md")):
                    if cmd.stem in ("digest", "catchup"):
                        continue
                    sub = "\nsubtask: true\n" in cmd.read_text(encoding="utf-8").split("\n---\n", 1)[0]
                    self.assertRegex(listed, rf"`/{re.escape(cmd.stem)}[` ]", cmd.stem)  # `/ask <question>`
                    self.assertIn(f"`/{cmd.stem}`", child if sub else own, cmd.stem)
                    self.assertNotIn(f"`/{cmd.stem}`", own if sub else child, cmd.stem)


HAND = "Open a new session in this folder and type "


class HandOff(unittest.TestCase):
    """Rule 4: one sentence at every hop, and the keys advise.py prints are the keys the answers hold."""

    def test_the_sentence_at_each_hop_the_templates_do_not_render(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        reply = skill.split("## 7. Answer them")[1].split("\n## ")[0]
        for cmd in ("/coordinator", "/product"):
            self.assertIn(f"Open a new session in `<target>` and type `{cmd}`:", reply)
        self.assertLessEqual(len([l for l in reply.splitlines() if l.startswith("- ")]), 12,
                             "a warning, no wall: move the number and say why in the commit; never shorten a sentence for it")
        for rel in ("templates/team/docs/workflow/coordinator.md", "templates/team/dot-work/first-run.md",
                    "templates/solo/docs/workflow/coordinator.md", "templates/solo/dot-work/first-run.md"):  # the coordinator's Start for good; the tour's step 1
            self.assertIn(HAND + "`/product`:", (SKILL / rel).read_text(encoding="utf-8"))

    def test_the_tables_keys_are_the_answers_keys(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        answers = skill.split("## 6. Deploy")[1].split("```")[1]
        self.assertEqual(sorted(k["key"] for k in TABLE["keys"]), sorted(set(re.findall(r'"(M_[A-Z_]+)"', answers))))


class RemoteOptIn(unittest.TestCase):
    """kit-generic-remote: the set-up asks no install about another machine; Remote is an optional feature of the pick,
    and only its pick asks the second machine's three details and probes it. Off, a deploy holds none of it."""
    FEATURE = re.compile(r"remote-run|remote-brief|^## The second machine", re.M)  # its files and its doc lines

    def test_the_questions_name_no_machine_and_the_details_wait_for_the_remote_pick(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        interview = skill.split("## 3. The interview")[1].split("\n## ")[0]
        rows = [l.split("|")[1].strip() for l in interview.splitlines() if l.startswith("| ") and "---" not in l][1:]
        self.assertEqual(rows, ["Paying", "Pace"])
        pick = skill.split("## 5. Models and effort")[1].split("\n## ")[0]
        self.assertIn("**Remote**", pick.split("**Optional features")[1].split("\n\n")[0])
        remote = pick.split("**Remote picked (only then):**")[1].split("\n\n")[0]
        for asked in ("ssh host alias", "the repo path there", "its OS (options: macOS", "ssh -o ConnectTimeout=8"):
            with self.subTest(asked=asked):
                self.assertEqual(skill.count(asked), 1)
                self.assertIn(asked, remote)

    def test_a_deploy_with_remote_off_holds_no_file_and_no_doc_line_of_it(self):
        for remote in (False, True):  # on: the same scan finds it, so off proves something
            with self.subTest(remote=remote), tempfile.TemporaryDirectory() as tmp:
                answers = {"PROJECT": "demo", "SETUP": "team-2", "VAULT": False, "USAGE": "tokens", "TESTS": "e2e",
                           "REMOTE": remote, "REMOTE_HOST": "box" if remote else ""}
                Path(tmp, "a.json").write_text(json.dumps(answers), encoding="utf-8")
                app = Path(tmp, "app")
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", app,
                                       Path(tmp, "a.json")], capture_output=True, text=True, encoding="utf-8",
                                      timeout=180)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                files = [p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file() and ".git" not in p.parts]
                found = [f for f in files if "remote" in f] + [
                    f for f in files if f.startswith("docs/") and self.FEATURE.search(Path(app, f).read_text("utf-8"))]
                self.assertEqual(bool(found), remote, found)


class DeployedGate(unittest.TestCase):
    def test_a_gate_run_leaves_the_tree_clean_so_its_precheck_runs(self):
        """`gate.py` imports `lock.py`: run without -B (the docs' command) Python writes `tools/ci/__pycache__/`. The
        deployed `.gitignore` must hide it, else the precheck sees an untracked file and skips."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "a.json").write_text(json.dumps({"PROJECT": "demo", "SETUP": "team-2", "VAULT": False, "USAGE": "tokens"}),
                                    encoding="utf-8")
        app = tmp / "app"
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", app, tmp / "a.json"],
                              capture_output=True, text=True, encoding="utf-8", timeout=180)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        ci = app / "tools/ci/ci.json"
        config = json.loads(ci.read_text(encoding="utf-8"))
        config["precheck"] = f'"{sys.executable}" -c "import sys; print(\'precheck ran\'); sys.exit(1)"'
        ci.write_text(json.dumps(config, indent=1), encoding="utf-8")

        def git(*args):
            return subprocess.run(["git", "-C", str(app), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                   "commit.gpgsign=false", *args], capture_output=True, text=True, check=True).stdout
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-q", "-m", "deploy")
        git("checkout", "-q", "-b", "lane")  # a sha already in main skips its precheck
        git("commit", "-q", "--allow-empty", "-m", "lane")
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", "tools/ci/gate.py", "run", "HEAD"], cwd=app,
                             capture_output=True, text=True, encoding="utf-8", timeout=180)
        self.assertTrue((app / "tools/ci/__pycache__").is_dir(), "the run wrote no bytecode: the test proves nothing")
        self.assertEqual(git("status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(run.returncode, 6, run.stdout + run.stderr)
        self.assertIn("precheck ran", run.stdout + run.stderr)


class DefaultModels(unittest.TestCase):
    def test_no_default_starts_a_model_above_opus_or_xhigh(self):
        """The kit's defaults pick the top tier at `high`: a model above Opus (Fable) or `xhigh` runs only when the
        owner picks it. The tier's rule, its keys' efforts and the registry's hints name neither; the rule names
        Opus at `high` for a Claude provider and stays a rule (no model id) for any other."""
        rule = next(line for line in (SKILL / "SKILL.md").read_text(encoding="utf-8").splitlines()
                    if "Pick three tiers" in line)
        texts = {"SKILL.md tiers": rule, "setups.json": (SKILL / "setups.json").read_text(encoding="utf-8")}
        for path in (SKILL / "templates/always/tools/work/roles.json", SKILL.parents[1] / "tools/work/roles.json"):
            if path.is_file():
                texts[str(path.relative_to(SKILL.parents[1]))] = path.read_text(encoding="utf-8")
        for name, text in texts.items():
            with self.subTest(name):
                self.assertIsNone(re.search(r"(?i)\bfable\b|xhigh", text), name)
        self.assertRegex(rule, r"\*\*top\*\*[^*]*\bOpus\b[^*]*`high`")
        self.assertNotRegex(rule, r"(?i)claude-|\d+\.\d+|largest")  # a rule, not an id that goes stale


if __name__ == "__main__":
    unittest.main()
