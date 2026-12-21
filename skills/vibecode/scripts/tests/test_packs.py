"""The opt-in packs (setups.json `packs`): a team deploy with none is the core alone; it checks, runs its tools and holds
no pack's file. Every pack on, the same holds with each pack's tools. An upgrade keeps the packs of a record from before
them, and a pack switched off in the record goes on --apply: its untouched files, never an edited one or a state file.
Run: python3 -X utf8 -m unittest discover -s scripts/tests -p test_packs.py."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
DEPLOY = SKILL / "scripts" / "deploy.py"
sys.path.insert(0, str(SKILL / "scripts"))
import kit_upgrade as ku  # noqa: E402

PY = [sys.executable, "-I", "-X", "utf8"]
SMOKE_S = 2.0  # s: the core deploy's smoke, as unittest times it (0.8 s measured on a laptop)
ALL = "vault,kmap,ci-farm,ops-watch,win-compat"
ANSWERS = {"PROJECT": "demo", "SETUP": "team-2", "USAGE": "tokens", "M_PRODUCT": "p/top", "M_REVIEW": "p/top",
           "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small", "M_COORD": "p/mid", "M_EXEC": "p/top",
           "M_EXEC_HARD": "p/top", "M_BUILDER": "p/top", "GATE_UNIT": "python3 -c pass", "LOCAL_MACHINE": "local",
           "NOTES": "-"}
CLIS = (["tools/work/roles.py", "check"], ["tools/work/roles.py", "show"], ["tools/ci/gate.py", "--help"],
        ["tools/ci/gate.py", "plan"], ["tools/ci/gate.py", "hosts"], ["tools/work/integrate.py", "--help"],
        ["tools/work/flow.py", "--help"], ["tools/work/review-pack.py", "--help"], ["tools/work/coord-beat.py", "--help"],
        ["tools/work/cost.py", "--help"], ["tools/work/session-audit.py", "--help"], ["tools/work/merge-log.py", "--help"])
PACK_CLIS = (["tools/kmap/kmap.py", "--help"], ["tools/vault/vaultify.py", "--help"],
             ["tools/work/alive.py", "--work", ".work"])
BROKEN = ("Traceback", "ImportError", "ModuleNotFoundError", "FileNotFoundError", "No such file")
# The import check: each tool's module run as a script's imports run it; a script with no `__main__` guard exits
IMPORT = """import contextlib, importlib.util, io, sys
from pathlib import Path
root, bad = Path.cwd(), []
for f in sorted((root / "tools").rglob("*.py")):
    if "tests" in f.parts or "__pycache__" in f.parts:
        continue
    sys.path[:] = [str(f.parent)] + [p for p in sys.path if not p.startswith(str(root))]
    spec = importlib.util.spec_from_file_location("m_" + f.stem.replace("-", "_"), f)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
    except SystemExit:
        pass
    except BaseException as e:
        bad.append(f"{f.relative_to(root).as_posix()}: {type(e).__name__}: {e}")
print("\\n".join(bad))
"""
NODE = """import { readdirSync } from "node:fs"
import { pathToFileURL } from "node:url"
for (const d of [".opencode/plugins", "tools/work"])
  for (const f of readdirSync(d).filter((f) => /\\.m?js$/.test(f))) await import(pathToFileURL(`${d}/${f}`).href)
"""


def own_env(tmp: Path) -> dict:
    """This test's own HOME and git identity, no OPENCODE_* variable: a deploy never reads or writes the account's."""
    home = tmp / "home"
    home.mkdir(exist_ok=True)
    git = {"user.name": "t", "user.email": "t@t", "init.defaultBranch": "main", "commit.gpgsign": "false"}
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local" / "share"), GIT_CONFIG_COUNT=str(len(git)))
    for i, (key, value) in enumerate(git.items()):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = key, value
    return env


def run(cmd: list, cwd: Path, env: dict) -> tuple:
    done = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300)
    return done.returncode, done.stdout + done.stderr


def deploy(tmp: Path, name: str, env: dict, *extra, **more) -> tuple:
    (tmp / "a.json").write_text(json.dumps({**ANSWERS, **more}), encoding="utf-8")
    rc, out = run(PY + [DEPLOY, tmp / name, tmp / "a.json", *extra], tmp, env)
    return rc, out, tmp / name


def pack_files(groups=ku.GROUPS) -> dict:
    """{pack: its deployed paths}: each file of these template groups a pack's `paths` name, but a kit unit test (a
    deploy writes only the smoke)."""
    every = {d for g in groups for r in ku.templates(g) if "tests" not in (d := ku.deployed(g, r)).split("/")[:-1]}
    table = ku.packs()
    return {n: {p for p in every if n in ku.packs_of(p, table)} for n in table}


def answers(p: Path, change) -> None:
    rec = json.loads((p / ku.RECORD).read_text(encoding="utf-8"))
    change(rec["answers"])
    (p / ku.RECORD).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")


class Trees(unittest.TestCase):
    """A core-only and an all-packs team deploy, made once."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.env = own_env(cls.tmp)
        cls.core = deploy(cls.tmp, "core", cls.env, WIN_COMPAT=False)  # every pack off, on Windows too
        cls.full = deploy(cls.tmp, "full", cls.env, "--with", ALL)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def works(self, p: Path, clis) -> float:
        """check-docs, the smoke, each CLI with nothing missing, each tool and plugin importable: the smoke's seconds."""
        rc, out = run(PY + ["tools/work/check-docs.py"], p, self.env)
        self.assertEqual((rc, [l for l in out.splitlines() if "WARN" in l or "ERROR" in l]), (0, []), out[-1500:])
        rc, out = run(PY + ["-m", "unittest", "discover", "-s", "tools/work/tests", "-p", "test_kit_smoke.py"], p, self.env)
        self.assertEqual(rc, 0, out[-1500:])
        for cli in clis:
            with self.subTest(cli=" ".join(cli)):
                _, got = run(PY + cli, p, self.env)
                self.assertEqual([w for w in BROKEN if w in got], [], got[-1500:])
        self.assertEqual(run(PY + ["-c", IMPORT], p, self.env), (0, "\n"))
        if shutil.which("node"):
            self.assertEqual(run(["node", "--input-type=module", "-e", NODE], p, self.env), (0, ""))
        return float(re.search(r"^Ran \d+ tests? in ([\d.]+)s", out, re.M).group(1))

    def test_the_core_alone_checks_runs_its_tools_and_holds_no_pack(self):
        rc, out, p = self.core
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("packs: vault off, kmap off, ci-farm off, ops-watch off, win-compat off", out)
        self.assertNotIn("background jobs: ", out)
        held = sorted(f for files in pack_files().values() for f in files if (p / f).exists())
        self.assertEqual(held, [])
        for gone in ("tools/vault", "tools/kmap", "tools/jobs"):
            self.assertFalse((p / gone).exists(), gone)
        self.assertLess(self.works(p, CLIS), SMOKE_S)
        rc, hosts = run(PY + ["tools/ci/gate.py", "hosts"], p, self.env)
        self.assertEqual(rc, 0, hosts)
        self.assertTrue(hosts.startswith("HOSTS none: "), hosts)
        rc, plan = run(PY + ["tools/ci/gate.py", "plan"], p, self.env)
        self.assertEqual(rc, 0, plan)

    def test_with_no_ci_farm_a_part_of_another_host_refuses_and_no_remote_runs_it_here_or_not_at_all(self):
        """gate.py's farm_off: a `host` part never runs here in its host's stead, a `split` one runs whole here."""
        p = self.tmp / "farm"
        shutil.copytree(self.core[2], p, symlinks=True)
        ci = json.loads((p / "tools/ci/ci.json").read_text(encoding="utf-8"))
        parts = {x["name"]: x for x in ci["parts"]}
        parts["types"]["host"], parts["unit"]["split"] = "box", ["box", "box2"]
        (p / "tools/ci/ci.json").write_text(json.dumps(ci, indent=1) + "\n", encoding="utf-8")
        for args, rc_want, want, absent in (
                ([], 1, "part types: `host` needs the ci-farm pack (tools/ci/hosts.py)", "PLAN "),
                (["--no-remote"], 0, "  run  unit [host]: ", "run  types")):
            with self.subTest(args=args):
                rc, out = run(PY + ["tools/ci/gate.py", "plan", *args], p, self.env)
                self.assertEqual(rc, rc_want, out)
                self.assertIn(want, out)
                self.assertNotIn(absent, out)
                self.assertNotIn("unit-box", out)
        rc, hosts = run(PY + ["tools/ci/gate.py", "hosts"], p, self.env)
        self.assertEqual((rc, hosts.split(":")[0]), (1, "HOSTS none"), hosts)

    def test_every_pack_on_checks_and_runs_each_pack_s_tools(self):
        rc, out, p = self.full
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("packs: vault on, kmap on, ci-farm on, ops-watch on, win-compat on", out)
        for name, files in pack_files(("always", "team")).items():  # an OpenCode team's (pi's in its own group)
            with self.subTest(pack=name):
                self.assertEqual(sorted(f for f in files if not (p / f).is_file()), [])
        self.works(p, CLIS + PACK_CLIS)

    def test_a_record_from_before_the_packs_keeps_each_one(self):
        p = self.tmp / "legacy"
        shutil.copytree(self.full[2], p, symlinks=True)
        answers(p, lambda a: [a.pop(x["answer"]) for x in ku.packs().values()])
        rc, out = run(PY + [DEPLOY, "upgrade", p], self.tmp, self.env)
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("packs: vault on (kept), kmap on (kept), ci-farm on (kept), ops-watch on (kept), win-compat on "
                      "(kept)", out)
        self.assertRegex(out, r"(?m)^KIT \S+ \(kit \S+\): 0 behind, 0 edited, 0 missing")
        rc, out = run(PY + [DEPLOY, "status", p], self.tmp, self.env)
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("(kept)", out)

    def test_a_pack_switched_off_goes_but_an_edited_file_and_the_state_stay_and_it_comes_back(self):
        """Every pack off: the untouched files go, the docs read as the core's; the project's edited file stays (its
        sibling imports gone, the plan says to delete it or turn its pack on) and each state file stays byte-equal."""
        p = self.tmp / "switch"
        shutil.copytree(self.full[2], p, symlinks=True)
        edited, cls = "tools/kmap/kmap_list.py", ku.classes()
        (p / edited).write_text((p / edited).read_text(encoding="utf-8") + "# the project's line\n", encoding="utf-8")
        state = {f for files in pack_files().values() for f in files if ku.class_of(f, cls) != "owned"}
        self.assertIn("tools/jobs/jobs.json", state)
        kept = {f: (p / f).read_bytes() for f in {edited} | state if (p / f).is_file()}
        (p / "tools/vault/__pycache__").mkdir(exist_ok=True)  # the removed modules' bytecode: it goes with them
        (p / "tools/vault/__pycache__/vault_app.cpython-3.pyc").write_bytes(b"")
        answers(p, lambda a: a.update({x["answer"]: False for x in ku.packs().values()}))
        rc, out = run(PY + [DEPLOY, "upgrade", p, "--apply"], self.tmp, self.env)
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("packs: vault off, kmap off, ci-farm off, ops-watch off, win-compat off", out)
        self.assertIn(f"EDITED {edited} (pack kmap off: yours now; delete it, or turn the pack on)", out)
        self.assertEqual({f: (p / f).read_bytes() for f in kept}, kept)
        left = sorted(f for files in pack_files().values() for f in files if (p / f).exists())
        self.assertEqual(left, sorted(kept))
        held = {f.split("/")[0] + "/" + f.split("/")[1] for f in kept}  # a folder a kept file holds stays
        self.assertEqual(sorted(d for d in ("tools/vault", "tools/kmap", "tools/jobs", "docs/kmap") if (p / d).exists()),
                         sorted(held))
        core = self.core[2]
        for doc in ("docs/workflow/tools.md", "docs/PLANNING.md", ".opencode/agents/coordinator.md"):
            self.assertEqual((p / doc).read_bytes(), (core / doc).read_bytes(), doc)
        self.assertRegex(run(PY + [DEPLOY, "status", p], self.tmp, self.env)[1],
                         r"(?m)^KIT \S+ \(kit \S+\): 0 behind, 0 edited, 0 missing")
        mine = p / ".work" / "mine" / "kmap_list.py"  # the project's pick: its file set aside, the pack off
        mine.parent.mkdir(parents=True)
        (p / edited).rename(mine)
        self.works(p, CLIS)
        answers(p, lambda a: a.update(KMAP=True))  # back on: the kit's files again, the state as it was
        rc, out = run(PY + [DEPLOY, "upgrade", p, "--apply"], self.tmp, self.env)
        self.assertEqual(rc, 0, out[-2000:])
        self.assertEqual(sorted(f for f in pack_files(("always", "team"))["kmap"] if not (p / f).is_file()), [])
        self.assertEqual({f: (p / f).read_bytes() for f in state & set(kept)}, {f: kept[f] for f in state & set(kept)})
        self.assertRegex(run(PY + [DEPLOY, "status", p], self.tmp, self.env)[1],
                         r"(?m)^KIT \S+ \(kit \S+\): 0 behind, 0 edited, 0 missing")


class Switches(unittest.TestCase):
    def test_a_fresh_deploy_s_answers_win_compat_on_windows_alone(self):
        cases = (  # (the answers, --with, on Windows, the packs on)
            ({}, set(), False, set()),
            ({}, set(), True, {"WIN_COMPAT"}),
            ({"WIN_COMPAT": False}, set(), True, set()),
            ({"KMAP": True}, {"vault"}, False, {"KMAP", "VAULT"}),
            ({"VAULT": "yes"}, set(), False, set()),  # only true turns one on
        )
        for given, picked, windows, want in cases:
            with self.subTest(given=given, picked=picked, windows=windows):
                got = ku.pack_answers(given, picked, windows)
                self.assertEqual(set(got), {x["answer"] for x in ku.packs().values()})
                self.assertEqual({k for k, v in got.items() if v is True}, want)
        tmp = Path(tempfile.mkdtemp())  # and a real deploy that names no pack, on the OS this runs on
        self.addCleanup(shutil.rmtree, tmp, True)
        rc, out, p = deploy(tmp, "p", own_env(tmp))
        self.assertEqual(rc, 0, out[-2000:])
        on = json.loads((p / ku.RECORD).read_text(encoding="utf-8"))["answers"]["WIN_COMPAT"]
        self.assertEqual((on, (p / ".opencode/plugins/relpath-guard.js").is_file()), (os.name == "nt",) * 2)

    def test_an_unknown_pack_deploys_nothing(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for extra in (["--with", "bogus"], ["--with", "kmap,bogus"], ["--with"]):
            with self.subTest(extra=extra):
                rc, out, p = deploy(tmp, "p", own_env(tmp), *extra)
                self.assertEqual(rc, 2, out)
                self.assertIn("deploy.py --with takes vault,kmap,ci-farm,ops-watch,win-compat", out)
                self.assertFalse(p.exists())


if __name__ == "__main__":
    unittest.main()
