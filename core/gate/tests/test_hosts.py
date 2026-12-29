"""`hosts.py` and `skips.py`: a part of another machine runs there or refuses with its fix, never here; a test each
part of its suite skipped is BLIND unless `blind-ok.json` lists it."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from test_gate import Base, Repo, core, gate, gate_part, gate_reds

hosts, skips = sys.modules["hosts"], sys.modules["skips"]
GOOD = {"name": "box", "ssh": "ci@box", "folder": "ci/gate", "os": "Linux"}


def local_sh() -> str | None:
    """A POSIX sh on this machine: on the PATH, else the one git's own install carries."""
    if found := shutil.which("sh"):
        return found
    try:
        libexec = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    root = Path(libexec).parents[2]
    return shutil.which("sh", path=str(root / "bin")) or shutil.which("sh", path=str(root / "usr" / "bin"))


SH = local_sh()


class Checks(unittest.TestCase):
    def test_a_host_entry_the_gate_would_misuse(self):
        for name, given, want in (("no name", [{**GOOD, "name": None}], "no name"),
                                  ("a name twice", [GOOD, GOOD], "name 'box' twice"),
                                  ("an ssh option", [{**GOOD, "ssh": "-oProxyCommand=x"}], "ssh '-oProxyCommand=x'"),
                                  ("the root", [{**GOOD, "folder": "/"}], "folder '/'"),
                                  ("out of its folder", [{**GOOD, "folder": "ci/../.."}], "folder 'ci/../..'"),
                                  ("the home's ~", [{**GOOD, "folder": "~/ci"}], "folder '~/ci'"),
                                  ("no os", [{**GOOD, "os": ""}], "no os")):
            with self.subTest(name), self.assertRaises(hosts.Refused) as e:
                hosts.hosts({"hosts": given})
            self.assertIn(f"a host with {want}: the owner, or their `build` chat when they ask there, adds it to `hosts` in .git/vibecode/machine.json", str(e.exception))
        old = {"name": "other", "ssh": "m", "repo": "src/app", "git": "m:src/app"}
        self.assertEqual(hosts.hosts({"hosts": [GOOD], "remote": old}),
                         [{**GOOD, "os": "linux"}, {"name": "other", "ssh": "m", "folder": "src/app", "os": "?",
                                                    "old": True}])

    def test_gate_py_hosts(self):
        """Each host's `look` and each part whose host is missing; exit 1 on any refusal, with its fix."""
        part = {"name": "e2e", "host": "other"}
        for name, config, answer, want, code in (
                ("none", {"parts": []}, None, "HOSTS none: no part runs on another machine", 0),
                ("ok", {"hosts": [GOOD]}, (0, "os=Linux\nfree_kb=10485760\n", ""),
                 "HOST box ci@box:ci/gate ok (linux, 10 GB free)", 0),
                ("unreachable", {"hosts": [GOOD]}, (255, "", "ssh: Could not resolve hostname box"),
                 "HOST box ci@box:ci/gate UNREACHABLE: host box unreachable (ci@box): ssh: Could not resolve hostname "
                 "box; fix: `ssh ci@box true` must work with no prompt", 1),
                ("no answer", {"hosts": [GOOD]}, "timeout", "UNREACHABLE: no answer in 60 s; fix: `ssh ci@box true`", 1),
                ("another os", {"hosts": [GOOD]}, (0, "os=Darwin\n", ""),
                 "REFUSED: its entry says os 'linux', the host says 'darwin'; fix: its `os` in hosts", 1),
                ("no tar there", {"hosts": [GOOD]}, (0, "os=Linux\nmissing=tar\n", ""),
                 "REFUSED: no tar there; fix: ask the owner to install it on the host; do it yourself only where `kit status` says that you may", 1),
                ("a part's host missing", {"hosts": [GOOD], "parts": [part]}, (0, "os=Linux\n", ""),
                 "PART e2e REFUSED: host 'other' is not in hosts; fix: the owner, or their `build` chat when they ask there, adds it to `hosts` in "
                 ".git/vibecode/machine.json: {\"name\": \"other\"", 1),
                ("a bad entry", {"hosts": [{**GOOD, "ssh": ""}]}, None, "HOSTS REFUSED: hosts: a host with ssh ''", 1)):
            def run(argv, **kw):
                if answer == "timeout":
                    raise subprocess.TimeoutExpired(argv, 60)
                return subprocess.CompletedProcess(argv, answer[0], answer[1], answer[2])
            with self.subTest(name):
                lines, got = hosts.check(config, run)
                self.assertIn(want, "\n".join(lines))
                self.assertEqual(got, code)

    def test_the_cli_and_the_plan(self):
        hook, out = core.load, io.StringIO()
        core.load = lambda path: {"hosts": [], "parts": [{"name": "e2e", "host": "box"}]}
        try:
            with contextlib.redirect_stdout(out):
                code = gate.main(["hosts"])
        finally:
            core.load = hook
        self.assertEqual((code, out.getvalue().split(":")[0]), (1, "PART e2e REFUSED"))
        with self.assertRaises(SystemExit) as e:
            hosts.resolve([{"name": "e2e", "host": "box"}], {}, [])
        self.assertEqual(str(e.exception), "part e2e: host 'box' is not in hosts (hosts: none): the owner, or their `build` chat when they ask there, adds it to `hosts` in "
                         ".git/vibecode/machine.json: {\"name\": \"box\", \"ssh\": \"<ssh target>\", \"folder\": \"<folder "
                         "under its home>\", \"os\": \"linux|darwin|..\"}; or run with --no-remote")
        parts, skipped = [{"name": "e2e", "host": "box"}], []
        hosts.resolve(parts, {"no_remote": True}, skipped)
        self.assertEqual((parts, skipped), ([], [{"name": "e2e", "off": True, "reason": "--no-remote"}]))
        parts = [{"name": "e2e", "host": "box"}]
        hosts.resolve(parts, {"hosts": [GOOD]}, [])
        self.assertTrue(parts[0]["remote"])  # a remote part's rules: no stop cap, no base check, no reuse

    def test_a_fetched_tar_stays_in_its_folder(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            for name in ("../out.xml", "a/../../b.xml", "/abs.xml", "junit/u.xml"):
                info = tarfile.TarInfo(name)
                info.size = 2
                tar.addfile(info, io.BytesIO(b"ok"))
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "t"
            self.assertEqual(hosts.unpack(data.getvalue(), tree), ["junit/u.xml"])
            self.assertEqual(sorted(p.name for p in tree.parent.rglob("*.xml")), ["u.xml"])


class Blind(unittest.TestCase):
    SPECS = [{"name": "unit", "suite": "unit"}, {"name": "unit-box", "suite": "unit"}, {"name": "lint"}]

    def arm(self, name, *ids, **more):
        return {"name": name, "skipped_ids": [{"id": i, "classname": "t", "file": "tests/t_a.py",
                                               "reason": f"no {name}"} for i in ids], **more}

    def test_blind(self):
        both = [self.arm("unit", "t::a", "t::b"), self.arm("unit-box", "t::a")]
        for name, parts, ok, changed, want in (
                ("skipped by each", both, set(), [], (1, [], [("t::a", False, False)])),
                ("listed in blind-ok.json", both, {"t::a"}, [], (0, [], [("t::a", True, False)])),
                ("its file in the diff", both, set(), ["tests/t_a.py"], (1, [], [("t::a", False, True)])),
                ("a part did not run", [both[0], {"name": "unit-box", "error": "unreachable"}], set(), [],
                 (0, ["unit"], [])),
                ("one part only, the other not planned", [both[0]], set(), [], (0, ["unit"], []))):
            with self.subTest(name):
                got = skips.blind(parts, self.SPECS, ok, lambda: changed)
                self.assertEqual((got["count"], got["unsure"], [(i["id"], i["listed"], i["red"]) for i in got["ids"]]),
                                 want)
        self.assertIsNone(skips.blind(both, [{"name": "unit"}], set(), list))
        red = skips.blind(both, self.SPECS, set(), lambda: ["tests/t_a.py"])
        self.assertEqual((skips.judged("GREEN", red), skips.judged("ERROR", red), skips.text(red)),
                         ("NEW-RED", "ERROR", "blind 1"))
        self.assertEqual(skips.lines(red), ["  BLIND unit t::a: skipped on every machine (unit: no unit; unit-box: no "
                                            "unit-box); NEW: this diff changed its file: make it run on one machine, "
                                            "or ask the coordinator to list it in .kit/blind-ok.json with its reason, by `kit own`"])
        self.assertEqual(skips.listed(Path("nope.json")), set())
        self.assertIsInstance(skips.listed(), set)  # the shipped blind-ok.json reads

    def test_no_password_goes_into_a_result(self):
        """Each of these is cut at 150 or 200 signs, and goes from the result into a chat."""
        text = "x" * 125 + " postgres://shop:%s@db/shop is away" % "Zebr1aGnu4Okapi7Zebr1aGnu4Okapi7Zebr1aGnu4Okapi7"
        with tempfile.TemporaryDirectory() as tmp:
            log, report = Path(tmp, "a.log"), Path(tmp, "a.xml")
            log.write_text(f"one\n{'y' * 50}{text}\n", encoding="utf-8")
            report.write_text(f'<testsuite><testcase classname="a" name="b"><failure message="{"y" * 50}{text}"/></testcase></testsuite>', encoding="utf-8")
            for name, said in (("the last line of a log", core.tail(log, 1)), ("a report", gate_part.parse_junit([report])["reds"][0]["error"]),
                               ("another machine", gate_part.hosts.said({"name": "far", "ssh": "far"}, 1, text))):
                with self.subTest(name):
                    self.assertIn("xxx postgres", said)
                    self.assertNotIn("Zebr", said)

    def test_junit_skips_by_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "u.xml"
            path.write_text('<testsuite><testcase classname="t" name="a" file="tests/t_a.py"><skipped message="no gpu"/>'
                            '</testcase><testcase classname="t" name="b"/></testsuite>', encoding="utf-8")
            got = gate_part.parse_junit([path])
        self.assertEqual((got["skipped"], got["skipped_ids"]),
                         (1, [{"id": "t::a", "classname": "t", "file": "tests/t_a.py", "reason": "no gpu"}]))


RUN = """import sys
from pathlib import Path
who, main = sys.argv[1], Path(sys.argv[2])
(main / f"ran-{who}.txt").write_text("ran")
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
cases = [("a", ""), ("b", f'<skipped message="no {who}"/>'), ("c", '<skipped message="here only"/>' if who == "here"
         else "")]
out.write_text("<testsuite>" + "".join(f'<testcase classname="t" name="{n}" file="tests/t_skip.py">{s}</testcase>'
                                       for n, s in cases) + "</testsuite>")
"""


@unittest.skipIf(not SH, "no POSIX sh on this machine (the host side, `hosts.HOST`, is sh)")
class Run(Base):
    """A whole gate with a part on a host: the transport is a local `sh -c` in place of ssh, the host's folder a
    temp folder."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"run.py": RUN, "tests/t_skip.py": "x"})
        self.repo.git("checkout", "-q", "-b", "lane")
        self.box = (self.main.parent / f"{self.main.name}-box").as_posix()
        if " " in self.box:
            self.skipTest(f"a host folder takes no space: {self.box}")
        py = Path(sys.executable).as_posix()
        part = {"cmd": "", "junit": ".work/junit/u.xml", "paths": ["*"], "suite": "unit", "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "remote": None, "stop_reds": 0, "cache": False,
                       "hosts": [{"name": "box", "ssh": "box", "folder": self.box, "os": "?"}],
                       "parts": [{**part, "name": "unit", "cmd": f'"{py}" -I run.py here "{self.main.as_posix()}"'},
                                 {**part, "name": "unit-box", "host": "box",
                                  "cmd": f'"{py}" -I run.py box "{self.main.as_posix()}"'}]}
        self.hooks2, self.here = (gate_reds.load_known, hosts.carrier), os.getcwd()
        gate_reds.load_known, hosts.carrier = (lambda: []), (lambda host: [SH, "-c"])
        os.chdir(self.main)

    def tearDown(self):
        gate_reds.load_known, hosts.carrier = self.hooks2
        os.chdir(self.here)
        shutil.rmtree(self.box, ignore_errors=True)
        super().tearDown()

    def gate(self) -> dict:
        sha = self.repo.commit("lane", {"tests/t_skip.py": "y"})
        plan = gate.build_plan(self.config, sha, "main", None, None)
        return gate.do_run(self.config, plan, False, False, "lane")

    def test_a_host_part_runs_there_and_its_skips_count(self):
        result = self.gate()
        box = next(p for p in result["parts"] if p["name"] == "unit-box")
        self.assertEqual((box["machine"], box["where"], box["passed"], box["skipped"], box.get("error")),
                         ("box", "remote", 2, 1, None))
        self.assertEqual(sorted(p.name for p in self.main.glob("ran-*.txt")), ["ran-box.txt", "ran-here.txt"])
        self.assertEqual(list((Path(self.box) / "runs").iterdir()), [])  # its run's folder cleaned
        blind = result["blind"]
        self.assertEqual([(i["id"], i["reasons"], i["red"]) for i in blind["ids"]],
                         [("t::b", {"unit": "no here", "unit-box": "no box"}, True)])
        self.assertEqual(result["verdict"], "NEW-RED")  # a test of this diff's file that no machine ran
        self.assertIn("blind 1", result["line"])

    def test_a_host_part_without_tests(self):
        """A lint there: its exit code counts, as its log shows that the command ran."""
        for cmd, verdict in (("true", "GREEN"), ("exit 0", "GREEN"), ("false", "NEW-RED")):
            with self.subTest(cmd):
                self.config["parts"] = [{"name": "lint", "host": "box", "cmd": cmd, "no_tests": True, "paths": ["*"], "light": True}]
                sha = self.repo.commit(cmd, {"tests/t_skip.py": cmd})
                result = gate.do_run(self.config, gate.build_plan(self.config, sha, "main", None, None), False, False, "lane")
                self.assertEqual(result["verdict"], verdict, result["parts"])

    def test_an_unreachable_host_never_runs_here(self):
        hosts.carrier = lambda host: [SH, "-c", "echo 'ssh: connect to host box port 22: Connection refused' >&2; "
                                                "exit 255"]
        result = self.gate()
        box = next(p for p in result["parts"] if p["name"] == "unit-box")
        self.assertIn("host box unreachable (box): ssh: connect to host box port 22: Connection refused; fix: `ssh box "
                      "true` must work", box["error"])
        self.assertEqual(sorted(p.name for p in self.main.glob("ran-*.txt")), ["ran-here.txt"])
        self.assertEqual((result["verdict"], result["blind"]["unsure"]), ("ERROR", ["unit"]))
        self.assertIn("blind 0 (? unit)", result["line"])
        self.assertEqual(core.opened(self.config, result["sha"]), [])  # nothing ran: no red of the commit
        plan = gate.build_plan({**self.config, "no_remote": True}, result["sha"], "main", None, None)
        self.assertEqual((plan["blocked"], [p["name"] for p in plan["parts"]]), ("", ["unit"]))  # what its fix names, works


if __name__ == "__main__":
    unittest.main()
