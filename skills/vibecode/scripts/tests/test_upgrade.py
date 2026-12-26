"""deploy.py upgrade and status (scripts/kit_upgrade.py): each output word, the exit codes, the project's state left
byte-equal, every template classed (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit_fixes  # noqa: E402
import kit_upgrade as ku  # noqa: E402
from test_deploy import DEPLOY, run  # noqa: E402

ANSWERS = {"PROJECT": "demo", "SCALE": "team", "REVIEWERS": "all", "TESTS": "unit", "VAULT": False,
           "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model"}
CODE, DOC, AGENT = "tools/work/roles.py", "AGENTS.md", ".opencode/agents/reviewer.md"
STATE = "docs/LESSONS.md"  # the project's once written: an upgrade writes it only when it is new to the project
PARK = f".work/kit-upgrade/{ku.version()}/"
PROFILE = ".opencode/owner-profile.md"  # machine-local: owner_profile.py sync writes it where the global lacks the rules
NEWEST_FIRST = ["-c", "versionsort.suffix=-beta", "tag", "--sort=-v:refname"]  # a release before its betas (README)


def home_env(home: Path, rules: str | None) -> dict:
    """A fake home whose global rules file holds `rules` (None: no file), so no test reads or writes the owner's; no
    OPENCODE_* variable either (a work tool's OPENCODE_CONFIG_CONTENT names rules files owner_profile.py reads)."""
    if rules is not None:
        write(home, ".config/opencode/AGENTS.md", rules)
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
    return dict(env, HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"))


def tree(p: Path) -> dict:
    return {f.relative_to(p).as_posix(): f.read_bytes() for f in p.rglob("*") if f.is_file() and ".git" not in f.parts}


def record(p: Path, change) -> None:
    rec = json.loads((p / ku.RECORD).read_text(encoding="utf-8"))
    change(rec["files"])
    (p / ku.RECORD).write_text(json.dumps(rec), encoding="utf-8")


def write(p: Path, path: str, text: str) -> None:
    (p / path).parent.mkdir(parents=True, exist_ok=True)
    (p / path).write_text(text, encoding="utf-8", newline="\n")


def older(p: Path, path: str, text: str) -> None:
    """`path` as a deploy from before its fix left it, recorded as deployed: without `text` (in a registry: without
    that key); with no `text`, not deployed at all."""
    if not text:
        (p / path).unlink()
        return record(p, lambda f: f.pop(path, None))
    old = (p / path).read_text(encoding="utf-8")
    if path.endswith(".json"):
        doc = json.loads(old)
        for r in doc["roles"].values():
            for part in ("budget", "agent"):
                r.get(part, {}).pop(json.loads(text), None)
        old = json.dumps(doc, indent=2) + "\n"
    write(p, path, old.replace(text, ""))
    record(p, lambda f: f.update({path: ku.sha((p / path).read_bytes(), path)}))


def old_code(p):  # the kit changed a file the project left as deployed
    write(p, DOC, "old\n")
    record(p, lambda f: f.update({DOC: ku.sha(b"old\n")}))


def dropped(p):  # the kit no longer ships a file the project left as deployed
    write(p, "tools/work/gone.py", "x\n")
    record(p, lambda f: f.update({"tools/work/gone.py": ku.sha(b"x\n")}))


def new_file(p):  # the kit added a file
    (p / CODE).unlink()
    record(p, lambda f: f.pop(CODE))


def new_state(p):  # the kit added a state file after this deploy: not in the record
    (p / STATE).unlink()
    record(p, lambda f: f.pop(STATE))


def set_model(p):  # roles.py set rewrites the agents and the commands' heads: not an edit
    rc, out = run(p / "tools/work/roles.py", "set", "coordinator", "model=other/model", cwd=p)
    assert rc == 0, out


def no_record(p):  # deployed by 2.3.0 or older, then a kit file edited
    (p / ku.RECORD).unlink()
    write(p, CODE, "mine\n")


class Upgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "a.json").write_text(json.dumps(ANSWERS), encoding="utf-8")
        rc, out = run(DEPLOY, cls.tmp / "fresh", cls.tmp / "a.json")
        assert rc == 0, out
        cls.kit = ku.render(ku.answers_of(json.loads((cls.tmp / "fresh" / ku.RECORD).read_text(encoding="utf-8"))["answers"]))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def kit_text(self, path):
        return self.kit[path].encode("utf-8")

    def test_each_word(self):
        """(word, the change, the plan's line, status's exit and counts, what --apply leaves)."""
        cases = [
            ("SAME", lambda p: None, None, 0, "0 behind, 0 edited, 0 missing", []),
            ("SAME", set_model, None, 0, "0 behind, 0 edited, 0 missing", []),
            ("UPDATED", lambda p: write(p, AGENT, "mine\n"), f"UPDATED {AGENT} (generated from tools/work/roles.json, "
             f"changed since the deploy, the old file moved to {PARK}old/{AGENT})", 1,
             "1 behind", [(AGENT, "kit"), (PARK + "old/" + AGENT, b"mine\n")]),
            ("UPDATED", old_code, f"UPDATED {DOC}", 1, "1 behind", [(DOC, "kit")]),
            ("REMOVED", dropped, "REMOVED tools/work/gone.py", 1, "1 behind", [("tools/work/gone.py", None)]),
            ("EDITED", lambda p: write(p, DOC, "mine\n"), f"EDITED {DOC} (kept; the kit's text: {PARK}{DOC})", 0,
             "0 behind, 1 edited", [(DOC, b"mine\n"), (PARK + DOC, "kit:" + DOC)]),
            ("ADDED", new_file, f"ADDED {CODE}", 1, "1 behind, 0 edited, 0 missing", [(CODE, "kit")]),
            ("ADDED", lambda p: (p / CODE).unlink(), f"ADDED {CODE} (missing)", 1, "0 behind, 0 edited, 1 missing",
             [(CODE, "kit")]),
            ("ADDED", new_state, f"ADDED {STATE} (a new state file: the project's from then on)", 1,
             "1 behind, 0 edited, 0 missing", [(STATE, "kit")]),
            ("SAME", lambda p: (p / STATE).unlink(), None, 0, "0 behind, 0 edited, 0 missing", [(STATE, None)]),
            ("DIFFERS", no_record, f"DIFFERS {CODE} (origin unknown, the old file moved to {PARK}old/{CODE})", 1,
             "KIT none", [(CODE, "kit"), (PARK + "old/" + CODE, b"mine\n")]),
        ]
        for n, (word, change, line, rc_status, counted, after) in enumerate(cases):
            with self.subTest(word=word, n=n):
                p = self.tmp / f"case{n}"
                shutil.copytree(self.tmp / "fresh", p)
                change(p)
                extra = [self.tmp / "a.json", "--take-kit"] if word == "DIFFERS" else []
                before = tree(p)
                rc, out = run(DEPLOY, "upgrade", p, *extra)
                self.assertEqual((rc, tree(p)), (0, before), out)  # the plan changes nothing
                lines = out.splitlines()
                self.assertEqual([l for l in lines if l.split(" ")[0] in ku.WORDS], [line] if line else [], out)
                self.assertRegex(lines[[l.startswith("KIT ") for l in lines].index(True) - 1], r"^SAME \d+$")
                rc, out = run(DEPLOY, "status", p)
                self.assertEqual(rc, rc_status, out)
                self.assertIn(counted, out.splitlines()[0])
                rc, out = run(DEPLOY, "upgrade", p, *extra, "--apply")
                self.assertEqual(rc, 0, out)
                for path, want in after:
                    want = self.kit_text(path) if want == "kit" else self.kit_text(want[4:]) if isinstance(want, str) else want
                    self.assertEqual((p / path).read_bytes() if (p / path).exists() else None, want, path)
                rc, out = run(DEPLOY, "status", p)
                self.assertEqual(rc, 0, out)  # applied: nothing behind or missing, a record

    def test_a_saved_copy_is_never_written_over(self):
        """Edited and upgraded again under one version number: each edit has its copy, and the plan names its place."""
        p = self.tmp / "twice"
        shutil.copytree(self.tmp / "fresh", p)
        said, folders = [], ("old", "old-2", "old-3")
        for n in range(3):
            write(p, AGENT, f"mine {n}\n")
            rc, out = run(DEPLOY, "upgrade", p, "--apply")
            self.assertEqual(rc, 0, out)
            said.append(out)
        self.assertEqual({k: v for k, v in tree(p / PARK).items() if k.endswith(AGENT)},
                         {f"{f}/{AGENT}": f"mine {n}\n".encode() for n, f in enumerate(folders)})
        for out, folder in zip(said, folders):
            self.assertIn(f"the old file moved to {PARK}{folder}/{AGENT})", out)

    def test_an_added_role_is_kept_and_regenerated(self):
        """A role `roles.py add` made lives in the project's registry (a kept file): an upgrade keeps it and writes its
        agent file from it, its brief and command read from the project."""
        p = self.tmp / "added"
        shutil.copytree(self.tmp / "fresh", p)
        rc, out = run(p / CODE, "add", "sec", "--from", "reviewer", cwd=p)
        self.assertEqual(rc, 0, out)
        agent = p / ".opencode/agents/sec.md"
        want = agent.read_bytes()
        write(p, ".opencode/agents/sec.md", "mine\n")
        rc, out = run(DEPLOY, "upgrade", p)
        self.assertIn("UPDATED .opencode/agents/sec.md (generated from tools/work/roles.json)", out.splitlines(), out)
        rc, out = run(DEPLOY, "upgrade", p, "--apply")
        self.assertEqual((rc, agent.read_bytes()), (0, want), out)
        self.assertIn("sec", json.loads((p / "tools/work/roles.json").read_text(encoding="utf-8"))["roles"])
        self.assertEqual(run(p / CODE, "check", cwd=p)[0], 0)

    def test_usage_and_no_record_refusals(self):
        p = self.tmp / "norec"
        shutil.copytree(self.tmp / "fresh", p)
        (p / ku.RECORD).unlink()
        for args, rc_want in ((["upgrade", p], 2), (["status", p], 1), (["upgrade", p, "--take-kit"], 2), (["upgrade", p, "--force"], 2),
                              (["upgrade", self.tmp / "a-folder-with-nothing"], 2), (["status"], 2)):
            with self.subTest(args=args[:1] + [str(a)[-12:] for a in args[1:]]):
                rc, out = run(DEPLOY, *args)
                self.assertEqual(rc, rc_want, out)

    def test_a_plain_apply_leaves_take_kit_open(self):
        """No record: a plain --apply keeps each differing file DIFFERS (behind: status exits 1), so a later --take-kit
        still takes the code; --keep-mine keeps a doc, which reads EDITED. A generated agent is moved to old/."""
        p = self.tmp / "plain"
        shutil.copytree(self.tmp / "fresh", p)
        no_record(p)
        write(p, DOC, "mine\n")
        write(p, AGENT, "my agent\n")
        steps = [(["upgrade", p, self.tmp / "a.json", "--apply"], 1, "2 behind, 0 edited, 0 missing; 2 of origin unknown",
                  [(CODE, b"mine\n"), (DOC, b"mine\n"), (AGENT, "kit"), (PARK + "old/" + AGENT, b"my agent\n")]),
                 (["upgrade", p, "--take-kit", "--apply"], 1,
                  "1 behind, 0 edited, 0 missing; 1 of origin unknown: upgrade --keep-mine --apply keeps yours",
                  [(CODE, "kit"), (PARK + "old/" + CODE, b"mine\n"), (DOC, b"mine\n"), (PARK + DOC, "kit:" + DOC)]),
                 (["upgrade", p, "--keep-mine", "--apply"], 0, "0 behind, 1 edited, 0 missing", [(DOC, b"mine\n")])]
        for args, rc_status, counted, after in steps:
            with self.subTest(args=args[2:]):
                rc, out = run(DEPLOY, *args)
                self.assertEqual(rc, 0, out)
                for path, want in after:
                    want = self.kit_text(path) if want == "kit" else self.kit_text(want[4:]) if isinstance(want, str) else want
                    self.assertEqual((p / path).read_bytes(), want, path)
                rc, out = run(DEPLOY, "status", p)
                self.assertEqual(rc, rc_status, out)
                self.assertIn(counted, out.splitlines()[0])

    def test_no_record_the_answers_setup_gives_its_shape(self):
        """The answers file of a first set-up names only `SETUP`: a solo project stays solo, an unknown name writes nothing."""
        p, a = self.tmp / "shape", self.tmp / "shape.json"
        said = {k: v for k, v in ANSWERS.items() if k not in ("SCALE", "EXECUTORS", "REVIEWERS", "TESTS")}
        a.write_text(json.dumps({**said, "SETUP": "solo"}), encoding="utf-8")
        rc, out = run(DEPLOY, p, a)
        self.assertEqual(rc, 0, out)
        (p / ku.RECORD).unlink()
        old = tree(p)
        a.write_text(json.dumps({**said, "SETUP": "solo-9"}), encoding="utf-8")
        rc, out = run(DEPLOY, "upgrade", p, a, "--apply")
        self.assertEqual((rc, tree(p)), (2, old), out)
        a.write_text(json.dumps({**said, "SETUP": "solo"}), encoding="utf-8")
        rc, out = run(DEPLOY, "upgrade", p, a, "--take-kit", "--keep-mine", "--apply")
        self.assertEqual(rc, 0, out)
        self.assertEqual([x for x in out.splitlines() if x.startswith(("ADDED", "DIFFERS"))], [], out)
        got = json.loads((p / ku.RECORD).read_text(encoding="utf-8"))["answers"]
        self.assertEqual((got["SCALE"], got["EXECUTORS"], got["REVIEWERS"], got["TESTS"]), ("solo", 1, "risky", "unit"))

    def test_previous_tag_upgrades_and_keeps_the_state_byte_equal(self):
        """A project deployed by the newest tag with no record (before the record existed) is current after
        `--apply --take-kit`, then `--keep-mine --apply` for its docs; every file that is not the kit's is byte-equal,
        and the old code and agents are moved, not lost."""
        repo = ku.SKILL.parent.parent
        tags = subprocess.run(["git", "-C", str(repo), *NEWEST_FIRST, "--list", "v*"],
                              capture_output=True, text=True).stdout.split()
        tags = [t for t in tags if subprocess.run(["git", "-C", str(repo), "cat-file", "-e",  # a tag with kit_upgrade.py
                                                   f"{t}:skills/vibecode/scripts/kit_upgrade.py"],  # writes a record
                                                  capture_output=True).returncode]
        if not tags:
            self.skipTest("no tag older than the record in this checkout")
        zp = self.tmp / "tag.zip"
        subprocess.run(["git", "-C", str(repo), "archive", "--format=zip", "-o", str(zp), tags[0], "skills/vibecode"],
                       check=True, capture_output=True)
        with zipfile.ZipFile(zp) as z:
            z.extractall(self.tmp / "tag")
        p = self.tmp / "tagged"
        rc, out = run(self.tmp / "tag/skills/vibecode/scripts/deploy.py", p, self.tmp / "a.json")
        self.assertEqual(rc, 0, out)
        for path in ("docs/BACKLOG.md", "docs/HANDOVER.md", "docs/DECISIONS.md", "docs/QUESTIONS.md", "docs/ROADMAP.md",
                     "docs/MERGES.md", "docs/specs/a.md", "docs/kmap/modules.md", ".work/lessons.md"):
            write(p, path, "the project's own\n")
        for path in ("tools/ci/ci.json", "tools/ci/known-reds.json", "tools/jobs/jobs.json", "tools/work/roles.json"):
            if (p / path).is_file():  # the seeds a project fills: still JSON (roles.py gen reads the registry)
                write(p, path, (p / path).read_text(encoding="utf-8") + "\n\n")
        cls = ku.classes()
        keep = {k: v for k, v in tree(p).items() if ku.class_of(k, cls) != "owned" and k != ku.RECORD}
        old = tree(p)
        rc, out = run(DEPLOY, "upgrade", p, self.tmp / "a.json")
        self.assertEqual((rc, tree(p)), (0, old), out)
        self.assertTrue(any(l.startswith(("DIFFERS", "ADDED")) for l in out.splitlines()), out)
        rc, out = run(DEPLOY, "upgrade", p, self.tmp / "a.json", "--apply", "--take-kit",
                      env=home_env(self.tmp / "bare-home", None))
        self.assertEqual(rc, 0, out)
        self.assertEqual((p / PROFILE).read_bytes(), self.kit_text("docs/workflow/owner-profile.md"), out)
        rules = "- Off your words: x\n- Line 1 = the answer\n"  # 2 of the 3 markers: the global has the rules
        rc, out2 = run(DEPLOY, "upgrade", p, "--apply", env=home_env(self.tmp / "ruled-home", rules))
        self.assertEqual((rc, (p / PROFILE).exists()), (0, False), out2)
        now = tree(p)
        self.assertEqual({k: now.get(k) for k in keep}, keep)  # the project's state, byte for byte
        docs = []
        for line in out.splitlines():
            path = line.split(" ")[1] if line.startswith(("DIFFERS", "UPDATED .opencode/agents/")) else None
            if path and old.get(path) is not None:
                with self.subTest(path=path):  # code, agents: the kit's text, the old one moved; docs: kept, kit's parked
                    if path.startswith(ku.CODE):  # an agent: generated from the project's registry, not the kit's
                        self.assertEqual(now[PARK + "old/" + path], old[path])
                        if line.startswith("DIFFERS"):
                            self.assertEqual(now[path], self.kit_text(path))
                    else:
                        docs.append(path)
                        self.assertEqual((now[path], now[PARK + path]), (old[path], self.kit_text(path)))
        rc, out = run(DEPLOY, "status", p)
        self.assertEqual(rc, 1 if docs else 0, out)  # a doc of origin unknown is behind until kept or merged
        rc, out = run(DEPLOY, "upgrade", p, "--keep-mine", "--apply")
        self.assertEqual(rc, 0, out)
        self.assertEqual({k: tree(p).get(k) for k in keep}, keep)
        rc, out = run(DEPLOY, "status", p)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, rf"^KIT \S+ \(kit \S+\): 0 behind, {len(docs)} edited, 0 missing")

    def test_status_names_each_fix_an_older_deploy_lacks(self):
        """A deploy from before each fix (its files missing or older copies, as deployed): status and the plan name
        each issue with its step; after --apply only a fix in a file the upgrade never writes (the registry) is. The
        machine's lines follow status and --apply."""
        p, cls, env = self.tmp / "older", ku.classes(), home_env(self.tmp / "older-home", None)
        shutil.copytree(self.tmp / "fresh", p)
        for _, _, files in kit_fixes.FIXES:
            for path, text in files:
                older(p, path, text)
        every = [f"fix missing (CHANGELOG upgrade step {s}): {i}: " for s, i, _ in kit_fixes.FIXES]
        kept = [w for w, (_, _, files) in zip(every, kit_fixes.FIXES)  # a state file it holds, never rewritten
                if any(ku.class_of(f, cls) != "owned" and t for f, t in files)]
        for args, want in ((["status", p], every), (["upgrade", p], every), (["upgrade", p, "--apply"], kept),
                           (["status", p], kept)):
            with self.subTest(args=[args[0], *args[2:]], want=len(want)):
                rc, out = run(DEPLOY, *args, env=env)
                lines = out.splitlines()
                named = [next((w for w in every if l.startswith(w)), l) for l in lines if l.startswith("fix missing")]
                self.assertEqual(named, want, out)
                self.assertEqual(any(l.startswith(("machine:", "WARN machine:")) for l in lines),
                                 args[0] == "status" or "--apply" in args, out)

    def test_a_fresh_deploy_is_current(self):
        """Each scale, and a setup whose modes `roles.py set` writes after the deploy: status is green and names no
        missing fix; only the machine's lines follow."""
        for n, extra in enumerate(({"SCALE": "solo"}, {"SCALE": "fleet", "TESTS": "perf", "VAULT": True},
                                   {"SETUP": "team-1"}, {"SETUP": "solo-lean"})):
            with self.subTest(**extra):
                (self.tmp / f"s{n}.json").write_text(json.dumps({**ANSWERS, **extra}), encoding="utf-8")
                rc, out = run(DEPLOY, self.tmp / f"s{n}", self.tmp / f"s{n}.json")
                self.assertEqual(rc, 0, out)
                rc, out = run(DEPLOY, "status", self.tmp / f"s{n}")
                lines = out.splitlines()
                self.assertEqual((rc, lines[0]), (0, f"KIT {ku.version()} (kit {ku.version()}): 0 behind, 0 edited, 0 missing"))
                self.assertEqual([l for l in lines[1:] if not l.startswith(("machine:", "WARN machine:"))], [], out)
                rec = json.loads((self.tmp / f"s{n}" / ku.RECORD).read_text(encoding="utf-8"))
                self.assertNotIn("SKILL_BASE", rec["answers"])  # the machine's skill path stays out of a tracked file


class Classes(unittest.TestCase):
    def test_every_template_has_a_class(self):
        cls = ku.classes()
        for group in ku.GROUPS:
            for rel in ku.templates(group):
                with self.subTest(template=f"{group}/{rel.as_posix()}"):
                    self.assertIn(ku.class_of(ku.deployed(group, rel), cls), ("owned", "state"))

    def test_each_fix_names_a_text_the_kit_ships_and_its_upgrade_step(self):
        """kit_fixes.FIXES stays true: each text is in the kit's own file at each scale that ships it, each fix ships
        at the team scale, and its step is in the CHANGELOG's newest upgrade list."""
        log = (ku.SKILL.parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
        steps = re.findall(r"(?m)^(\d+)\. ", log[log.index("### Upgrade"):log.index("\n## v")])
        for scale in ("team", "solo"):
            kit = ku.render(ku.answers_of({**ANSWERS, "SCALE": scale}))
            for step, issue, files in kit_fixes.FIXES:
                shipped = [(path, text) for path, text in files if path in kit]
                self.assertEqual((str(step) in steps, bool(shipped) or scale == "solo"), (True, True), issue)
                for path, text in shipped:
                    self.assertIn(text, kit[path], (scale, path))

    def test_optional_tools_are_owned_folders(self):
        cls = ku.classes()
        for path, switch in cls["optional"].items():
            with self.subTest(path=path):
                self.assertEqual((ku.class_of(path + "x", cls), set(switch)), ("owned", {"answer", "what"}))


class InstallLines(unittest.TestCase):
    def test_readme_installs_the_release_before_its_betas_and_follows_moved_tags(self):
        """Each README install line takes `v3.0.0` over `v3.0.0-beta.10`, sorts as the previous-tag test does, and
        fetches with `--force` (a plain `fetch --tags` keeps a moved tag)."""
        lines = (DEPLOY.parents[3] / "README.md").read_text(encoding="utf-8").splitlines()
        sorts = [re.search(r"git (?:-C \S+ )?((?:-c \S+ )*tag --sort=[^\s),]+)", l) for l in lines if "tag --sort" in l]
        fetches = [l for l in lines if "fetch --tags" in l]
        self.assertEqual((len(sorts), len(fetches)), (2, 2))  # the older kit's two shells; the first box leaves it to `vibecode install`
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q",
                            "--allow-empty", "-m", "t"], check=True)
            for t in ("v2.3.0", "v3.0.0-beta.1", "v3.0.0-beta.10", "v3.0.0"):
                subprocess.run(["git", "-C", d, "tag", t], check=True)
            for m in sorts:
                with self.subTest(line=m.group(0)):
                    out = subprocess.run(["git", "-C", d, *m.group(1).split()], capture_output=True, text=True).stdout
                    self.assertEqual(out.split()[:2], ["v3.0.0", "v3.0.0-beta.10"])
                    self.assertEqual(m.group(1).split(), NEWEST_FIRST)
        for line in fetches:
            self.assertIn("fetch --tags --force", line)


if __name__ == "__main__":
    unittest.main()
