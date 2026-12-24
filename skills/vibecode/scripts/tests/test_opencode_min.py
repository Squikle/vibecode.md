"""The OpenCode the kit needs: `jobs.py` (before its first `opencode api` call) and `deploy.py --install` stop on an
older or unreadable `opencode --version` with one line, never OpenCode's help text; the minimum is one number in
`jobs.py`, `kit_install.py` and the README's Install (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[2]
KIT = SKILL.parents[1]
JOBS = SKILL / "templates/always/tools/jobs/jobs.py"
INSTALL = KIT / "machine/command/kit_install.py"
sys.path.insert(0, str(JOBS.parent))
import jobs  # noqa: E402

OC_CLI = SKILL / "templates/always/tools/work/oc_cli.py"
NO_SERVER = {"OC_CLI_SERVER": ""}  # the fake on PATH is this world's only OpenCode: no server to refuse it against
PACER_CLI = SKILL / "templates/opencode-global/plugins/pacer/oc_cli.py"  # installed beside pacer.py, which runs alone
RUNS_OPENCODE = re.compile(r"""shutil\.which\(\s*["']opencode["']\s*\)|\[\s*["']opencode["']\s*,""")
RUNS_OWN = {"oc_cli.py": "the check itself",
            "trial_login.py": "a trial runs its own standalone OpenCode, in a scratch home with its own database"}
COMMAND = ["command/addons.py", "command/kit_install.py", "command/vibecode_cli.py", "plugins/pacer/pacer.py"]  # below machine/
CALLERS = [  # jobs.py: through oc_cli.opencode(), which calls which()
           "templates/always/tools/work/cache-ttl.py",
           "templates/always/tools/work/friction.py", "templates/always/tools/work/role_data.py",
           "templates/always/tools/work/session-audit.py", "templates/always/tools/work/tokens-since.py",
           "templates/opencode-global/plugins/pacer/pacer.py", "templates/team/tools/work/coord-beat.py"]
HELP = "Usage: opencode <command>\n  run    start a session\n"  # what an OpenCode without `api` answers
FAKE = f"""import sys
if sys.argv[1:] == ["--version"]:
    print(open({{version!r}}, encoding="utf-8").read())
elif sys.argv[1:2] == ["api"] and {{has_api}}:
    print('{{{{"data": []}}}}')
else:
    print({HELP!r})
    sys.exit(1)
"""


def fake_opencode(folder: Path, version: str) -> str:
    """An `opencode` in `folder` whose `--version` prints `version`; `api` answers only from the minimum on (else its
    help, exit 1, as an older OpenCode does). Returns a PATH with `folder` first."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "version.txt").write_text(version, encoding="utf-8")
    nums = re.search(r"(\d+)\.(\d+)\.(\d+)", version)
    has_api = bool(nums) and tuple(map(int, nums.groups())) >= tuple(map(int, jobs.MIN_OPENCODE.split(".")))
    (folder / "fake.py").write_text(FAKE.format(version=str(folder / "version.txt"), has_api=has_api), encoding="utf-8")
    if os.name == "nt":
        (folder / "opencode.cmd").write_text(f'@"{sys.executable}" "{folder / "fake.py"}" %*\n', encoding="utf-8")
    else:
        exe = folder / "opencode"
        exe.write_text(f"#!{sys.executable}\n" + (folder / "fake.py").read_text(encoding="utf-8"), encoding="utf-8")
        exe.chmod(0o755)
    return str(folder) + os.pathsep + os.environ.get("PATH", "")


CASES = [  # (what `opencode --version` prints, the version the stop line names; None: it passes)
    ("opencode v1.18.34", "1.18.34"), ("2.4.0", "2.4.0"), (jobs.MIN_OPENCODE, None), ("opencode v2.4.1", None),
    ("2.5.0-beta.1", None), ("3.0.0", None), ("opencode dev build", "unreadable"), ("", "unreadable"),
]


class OpenCodeMin(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def assert_stop(self, text, found, who):
        self.assertEqual(len(text.strip().splitlines()), 1, text)
        for must in (f"{who}: found OpenCode {found},", f"needs {jobs.MIN_OPENCODE} or later", jobs.UPDATE_OPENCODE):
            self.assertIn(must, text)
        self.assertNotIn("Usage", text)

    def test_each_version_stops_or_passes_in_jobs_and_in_install(self):
        man = {**jobs.load(), "prefix": "demo:"}
        for i, (version, found) in enumerate(CASES):
            path = fake_opencode(self.tmp / f"bin{i}", version)
            with self.subTest(tool="jobs", version=version), mock.patch.dict(os.environ, {"PATH": path, **NO_SERVER}), \
                    mock.patch.object(jobs, "CHECKED", []):
                if found is None:
                    self.assertIn('"data"', jobs.api("experimental.automation.list"))
                else:
                    for call in (lambda: jobs.api("experimental.automation.list"),
                                 lambda: jobs.sync(man, True, work=self.tmp / "work")):
                        with self.assertRaises(jobs.OldOpenCode) as stop, contextlib.redirect_stdout(io.StringIO()):
                            call()
                        self.assertEqual(stop.exception.code.count("\n"), 0, stop.exception.code)
                        self.assert_stop(stop.exception.code, found, "jobs")
            with self.subTest(tool="install", version=version):
                env = {**os.environ, "PATH": path, **NO_SERVER, "XDG_CONFIG_HOME": str(self.tmp / f"config{i}"),
                       "HOME": str(self.tmp / "home"), "USERPROFILE": str(self.tmp / "home")}
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SKILL / "scripts/deploy.py"), "--install"],
                                      env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
                skill = self.tmp / f"config{i}/opencode/skills/vibecode"
                if found is None:
                    self.assertEqual((done.returncode, skill.is_dir()), (0, True), done.stdout + done.stderr)
                else:
                    self.assertEqual((done.returncode, done.stdout, skill.exists()), (1, "", False), done.stderr)
                    self.assert_stop(done.stderr, found, "install")

    def test_a_dry_run_names_an_old_opencode_and_still_prints_the_calls(self):
        path = fake_opencode(self.tmp / "bin", "1.18.34")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"PATH": path, **NO_SERVER}), mock.patch.object(jobs, "CHECKED", []), \
                contextlib.redirect_stdout(out):
            self.assertEqual(jobs.sync({**jobs.load(), "prefix": "demo:"}, False, work=self.tmp / "work"), 0)
        self.assertEqual(out.getvalue().count("found OpenCode 1.18.34, the kit needs"), 1, out.getvalue())
        self.assertIn("jobs: dry run; --apply makes these calls", out.getvalue())
        self.assertIn("is no second coordinator", out.getvalue())
        self.assertNotIn("Usage", out.getvalue())

    def test_every_tool_that_runs_opencode_checks_its_major_line_first(self):
        """A machine ran a stale major line first on PATH beside a newer server (measured): the tools' calls hit the
        same session database through another version. Each tool finds `opencode` through oc_cli.which(), and it refuses
        that with every `opencode` on PATH (tools/work/tests/test_machine_check.py); the pacer holds an equal copy."""
        found = sorted(p.relative_to(KIT).as_posix() for top in (SKILL, KIT / "machine") for p in top.rglob("*.py") if "tests" not in p.parts
                       and p.name not in RUNS_OWN and RUNS_OPENCODE.search(p.read_text(encoding="utf-8")))
        self.assertEqual(found, [], "find `opencode` with oc_cli.which()")
        for top, callers in ((SKILL, CALLERS), (KIT / "machine", COMMAND)):
            self.assertEqual(sorted(p.relative_to(top).as_posix() for p in top.rglob("*.py") if "tests" not in p.parts
                                    and re.search(r"\boc_cli\"?\)?\.(which|mismatch|opencode)\(", p.read_text(encoding="utf-8"))
                                    and p.name not in ("jobs.py", *RUNS_OWN)), callers)
        self.assertEqual(PACER_CLI.read_bytes(), OC_CLI.read_bytes(), "the pacer's copy of oc_cli.py")

    def test_one_minimum_in_jobs_install_and_the_readme(self):
        """Read as text (a deployed jobs.py cannot import the skill's scripts): one number per file, the same in all."""
        got = {p.name: re.findall(pat, p.read_text(encoding="utf-8"), re.M) for p, pat in (
            (JOBS, r'^MIN_OPENCODE = "(\d+\.\d+\.\d+)"'), (INSTALL, r'^MIN_OPENCODE = "(\d+\.\d+\.\d+)"'),
            (KIT / "README.md", r"OpenCode v?(\d+\.\d+\.\d+)"))}
        self.assertEqual([len(v) for v in got.values()], [1, 1, 1], got)
        self.assertEqual(len({v[0] for v in got.values()}), 1, got)
        update = {re.findall(r'^UPDATE_OPENCODE = "(.+)"', p.read_text(encoding="utf-8"), re.M)[0] for p in (JOBS, INSTALL)}
        self.assertEqual(len(update), 1, update)


if __name__ == "__main__":
    unittest.main()
