"""`tools/work/provider.py` (`roles.py provider`): the one switch, the per-role model map, the adapters' policy and
argv, and the refusals that name their fix (CLI missing, not signed in, no model). No real CLI runs.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_provider.py`."""
import contextlib
import copy
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import provider  # noqa: E402
import roles  # noqa: E402

REG = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))
ROOT = HERE.parents[1]  # the project (in the kit: templates/always)
AGY = provider.ADAPTERS["agy"]


def usage(status):
    return lambda argv, **kw: subprocess.CompletedProcess(argv, 0, json.dumps({"status": status}), "")


class Switch(unittest.TestCase):
    def test_a_project_that_sets_nothing_runs_every_role_on_opencode(self):
        reg = copy.deepcopy(REG)
        reg.pop("provider")
        for role, r in reg["roles"].items():
            with self.subTest(role):
                self.assertEqual(provider.lane_model(reg, role), ("opencode", r["model"]))

    def test_the_switch_moves_only_the_roles_with_a_model_for_that_provider(self):
        reg = copy.deepcopy(REG)
        reg["provider"] = "agy"
        self.assertEqual(provider.lane_model(reg, "builder"), ("agy", REG["roles"]["builder"]["models"]["agy"]))
        self.assertEqual(provider.lane_model(reg, "reviewer"), ("opencode", REG["roles"]["reviewer"]["model"]))

    def test_every_adapter_declares_whether_its_provider_allows_a_model_proxy(self):
        for name, a in provider.ADAPTERS.items():
            with self.subTest(name):
                self.assertIsInstance(a.model_proxy, bool)
                self.assertTrue(a.proxy_source)
        self.assertFalse(AGY.model_proxy)


class Cmd(unittest.TestCase):
    def run_cmd(self, reg, rest, call):
        saved, out = [], io.StringIO()
        with mock.patch.object(provider, "PACER", Path(tempfile.gettempdir()) / "no-pacer-here.py"), \
                contextlib.redirect_stdout(out):
            code = provider.cmd(reg, rest, saved.append, call)
        return code, saved, out.getvalue()

    def test_a_switch_saves_and_a_switch_back_restores_opencode(self):
        reg = copy.deepcopy(REG)
        with mock.patch.object(AGY, "exe", lambda: "agy"):
            code, saved, out = self.run_cmd(reg, ["agy", "gemini-x"], usage("SUCCESS"))
        self.assertEqual((code, len(saved), reg["provider"]), (0, 1, "agy"))
        self.assertEqual(reg["roles"]["builder"]["models"]["agy"], "gemini-x")
        self.assertIn("ext_lane.py", out)
        self.assertIn("model proxy: no", out)
        code, saved, out = self.run_cmd(reg, ["opencode"], usage("ERROR"))
        self.assertEqual((code, reg["provider"]), (0, "opencode"))
        self.assertIn("subagent", out)

    def test_a_missing_or_signed_out_cli_or_no_model_is_refused_with_its_fix_and_nothing_saved(self):
        reg = copy.deepcopy(REG)
        for exe, call, rest, fix in [(None, usage("SUCCESS"), ["agy"], AGY.fix_missing),
                                     ("agy", usage("ERROR"), ["agy"], AGY.fix_signin),
                                     ("agy", lambda *a, **k: (_ for _ in ()).throw(OSError()), ["agy"], AGY.fix_signin)]:
            with self.subTest(fix), mock.patch.object(AGY, "exe", lambda exe=exe: exe):
                code, saved, out = self.run_cmd(reg, rest, call)
                self.assertEqual((code, saved), (2, []))
                self.assertIn(fix, out)
        reg["roles"]["builder"].pop("models")
        with mock.patch.object(AGY, "exe", lambda: "agy"):
            code, saved, out = self.run_cmd(reg, ["agy"], usage("SUCCESS"))
        self.assertEqual((code, saved), (2, []))
        self.assertIn("roles.py provider agy <model>", out)
        self.assertEqual(reg.get("provider"), REG["provider"])

    def test_an_unknown_provider_stops_with_the_list(self):
        with self.assertRaises(SystemExit) as e:
            self.run_cmd(copy.deepcopy(REG), ["nope"], usage("SUCCESS"))
        self.assertIn("opencode|agy", str(e.exception))

    def test_roles_py_provider_writes_the_registry(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        path = tmp / "roles.json"
        roles.save(copy.deepcopy(REG), path)
        with mock.patch.object(provider, "PACER", tmp / "none.py"), mock.patch.object(AGY, "exe", lambda: "agy"), \
                mock.patch.object(provider.subprocess, "run", usage("SUCCESS")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(roles.main(["provider", "agy", "--registry", str(path)]), 0)
        self.assertEqual(roles.load(path)["provider"], "agy")


class AgyAdapter(unittest.TestCase):
    def test_the_policy_denies_pushes_commits_and_the_guarded_trees_over_its_allows(self):
        pol = AGY.policy("/w/lane", ["/w/main", "/w/lane/.git"])["permissions"]
        deny = "\n".join(pol["deny"])
        for verb in ("push", "send-pack", "update-ref", "commit"):
            self.assertIn(verb, deny)
        self.assertIn("write_file(/w/main)", pol["deny"])
        self.assertIn("write_file(/w/lane/.git)", pol["deny"])
        self.assertIn(f"write_file({Path('/w/lane')})", pol["allow"])

    def test_the_policy_refuses_shared_git_state_and_installs_but_not_their_words(self):
        """The source project's gemini-sandbox review, round 2: `git config`, tags, other branches and `npm install` reach what
        every lane shares; a path or a flag with the same word passes."""
        rules = [re.compile(r[len("command(regex:"):-1]) for r in AGY.policy("/w", [])["permissions"]["deny"]
                 if r.startswith("command(regex:")]
        for cmd, refused in [
            ("git push", True), ("git -C /x commit -m y", True), ("git config user.name x", True),
            ("git -C /x tag v1", True), ("git branch -D main", True), ("git branch -f main HEAD", True),
            ("git branch --move a b", True), ("npm install left-pad", True), ("npm ci", True), ("npm.cmd i -D x", True),
            ("npm upgrade", True), ("rm -rf x", True), ("git status", False), ("git branch", False),
            ("git diff -- config/settings.json", False), ("git log --tags", False), ("npm run build", False),
            ("npx vitest run", True), ("npx --no vitest run", False), ("npx", True),  # npx-guard: `--no` only
            ("npx --yes biome", True), ("npx.cmd --no-install biome", True), ("cd web; npx --no vitest; npx biome", True),
            ("uvx ruff", True), ("pipx run cowsay", True),
            ("npm --prefix web install x", True), ("npm --silent i x", True), ("npm -w web add x", True),  # review 2
            ("npm --prefix web run build", False),
            ("pip install x", True), ("python3 -m pip install -e .", True), ("/p/.venv/bin/pip3.12 uninstall x", True),
            ("pip.exe -q install x", True), ("uv pip install x", True), ("pip list", False), ("pip freeze", False),
            ("python3 -m pytest tests/test_pip_install.py", False),  # the venv a lane runs its tests with
        ]:
            with self.subTest(cmd):
                self.assertEqual(any(r.fullmatch(cmd) for r in rules), refused)

    def test_the_test_python_runs_and_its_venv_is_read_but_never_written(self):
        """The source project's lesson 714: the lane runs the project's test python; its venv is in agy's workspace
        (`--add-dir`: agy's terminal reads nothing outside it), readable, never writable. A python in no venv (no
        `pyvenv.cfg` above its folder) only runs."""
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / "env"
            (venv / "bin").mkdir(parents=True)
            (venv / "pyvenv.cfg").write_text("home = x\n", encoding="utf-8")
            for name, py, env in [("a venv's", venv / "bin" / "python", venv),
                                  ("in no venv", Path(tmp) / "bin" / "python", None), ("none", None, None)]:
                with self.subTest(name):
                    pol = AGY.policy("/w/lane", ["/w/main"], py)["permissions"]
                    a = AGY.argv("agy", "do it", "m", "s.json", 60, "l.log", None, py)
                    self.assertEqual(f"command({py})" in pol["allow"], py is not None)
                    self.assertEqual([r for r in pol["allow"] if r.startswith("read_file(")],
                                     [f"read_file({env})"] if env else [])
                    self.assertEqual(f"write_file({env})" in pol["deny"], env is not None)
                    self.assertEqual(a[a.index("--add-dir") + 1:a.index("--add-dir") + 2] if "--add-dir" in a else [],
                                     [str(env)] if env else [])

    def test_a_model_has_a_profile_and_one_with_none_takes_the_default(self):
        """The owner 2026-12-10: calibrate per model, and "compact sooner for gemini". A Gemini lane gets a smaller
        budget, cut in fresh conversations (agy has no headless compaction key); the measured cost shows on
        `roles.py provider`."""
        gem = provider.profile("gemini-4-carbon-high")
        self.assertEqual((gem["steps"], gem["brief_kb"], gem["compact"], gem["effort"]), (40, 8, 0.5, None))
        self.assertEqual(gem["cost"][0]["5h"], 45)
        self.assertEqual(provider.profile("some-new-model"), provider.PROFILE)
        line = provider.profile_line(AGY, "gemini-4-carbon-high")
        for part in ("40 steps", "brief up to 8 KB", "compaction a fresh conversation from the lane's handoff every 20 "
                     "steps, up to 2 (agy has no headless compaction key", "effort high (the id's)", "5h 45%, week 11%"):
            self.assertIn(part, line)
        self.assertIn("compaction none, one conversation (agy", provider.profile_line(AGY, "some-new-model"))
        for steps, compact, want in [(40, 0.5, [20, 20]), (40, None, [40]), (40, 0.3, [12, 12, 12, 4]), (60, 1, [60]),
                                     (3, 0.1, [1, 1, 1])]:
            with self.subTest(steps=steps, compact=compact):
                self.assertEqual(provider.parts({"steps": steps, "compact": compact}), want)
        self.assertEqual(AGY.argv("agy", "p", "m", "s", 60, "l", "low")[-2:], ["--effort", "low"])

    def test_the_effort_is_the_ids_suffix_or_a_flag_never_both(self):
        """The source project's gemini-sandbox review, round 2: which of the id's suffix and `--effort` agy obeys is unverified.
        A profile's `effort` on a suffixed id swaps the suffix, so moving a model to `medium` is a data change."""
        for model, given, row, want in [
            ("gemini-4-carbon-high", None, None, ("gemini-4-carbon-high", None)),
            ("gemini-4-carbon-high", None, "medium", ("gemini-4-carbon-medium", None)),
            ("gemini-4-carbon-high", "low", "medium", ("gemini-4-carbon-low", None)),  # --effort wins
            ("gemini-9", None, None, ("gemini-9", "medium")),  # an unsuffixed Gemini id: `medium`
            ("gemini-9", None, "low", ("gemini-9", "low")),
            ("claude-x", None, None, ("claude-x", None)),  # the CLI's own default
        ]:
            with self.subTest(model=model, given=given, row=row), \
                    mock.patch.dict(provider.PROFILES, {model: {"effort": row}}):
                self.assertEqual(AGY.run_as(model, given), want)
        with mock.patch.dict(provider.PROFILES, {"gemini-4-carbon-high": {"effort": "medium"}}):
            self.assertIn("effort medium (the id's), runs as gemini-4-carbon-medium",
                          provider.profile_line(AGY, "gemini-4-carbon-high"))

    def test_an_unread_usage_or_transcript_says_why(self):
        group = '{"command": {"data": {"groups": [{"name": "G", "buckets": [{"window": "5h", "remaining_fraction": %s}]}]}}}'
        for before, after, want in [("", "x", "unread: no output"), ("{}", "{}", "unread: KeyError 'command'"),
                                    (group % 75, group % 0.5, "unread: remaining_fraction out of 0-1"),
                                    (group % 0.75, group % 0.5, "G 5h 25.0%")]:
            with self.subTest(want):
                self.assertEqual(AGY.drop(before, after), "agy usage drop: " + want)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.object(AGY, "brain", tmp / "brain"):
            self.assertEqual(AGY.transcript("not json", tmp / "t"), "transcript: none (no conversation_id in the reply)")
            said = AGY.transcript('{"conversation_id": "zz"}', tmp / "t")
        self.assertTrue(said.startswith(f"transcript: none ({tmp / 'brain' / 'zz'}") and said.endswith("FileNotFoundError)"))

    def test_playwright_mcp_logs_are_ignored(self):
        """The source project's gemini-sandbox review: OpenCode's Playwright MCP writes `.playwright-mcp/` logs in its start
        folder, 174 untracked files that failed a lane's detector."""
        ignore = next(p for p in (ROOT / ".gitignore", ROOT / "gitignore") if p.is_file())
        self.assertIn(".playwright-mcp/", ignore.read_text(encoding="utf-8").splitlines())

    def test_argv_runs_headless_with_the_policy_and_a_timeout(self):
        a = AGY.argv("agy", "do it", "m", "s.json", 60, "l.log")
        self.assertEqual(a[:3], ["agy", "-p", "do it"])
        for pair in (["--mode", "auto"], ["--settings", "s.json"], ["--print-timeout", "60s"], ["--model", "m"]):
            self.assertIn(pair, [a[i:i + 2] for i in range(len(a))])

    def test_outcome_reads_status_and_counts_soft_denies_over_stderr_and_the_reply(self):
        reply = json.dumps({"status": "SUCCESS", "response": "ok\nMatches user-configured deny rule"})
        self.assertEqual(AGY.outcome(reply, "push denied\nfine"), (True, "SUCCESS", 2))
        self.assertEqual(AGY.outcome("not json", ""), (False, "NO-JSON", 0))
        self.assertEqual(AGY.outcome('{"status": "ERROR"}', ""), (False, "ERROR", 0))


if __name__ == "__main__":
    unittest.main()
