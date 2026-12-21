"""`tools/work/spawn_gate_check.py` (`roles.py gate --check`): the shipped plugin and registry pass, and a missing
setting refuses with its fix. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_spawn_gate_check.py`."""
import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import role_gate  # noqa: E402
import spawn_gate_check  # noqa: E402


class Check(unittest.TestCase):
    """`roles.py gate --check` on the shipped files: the plugin sends `--model` (run through node when it is on
    PATH) and the capped roles set `cap_resume`; the twin with both missing refuses with each fix."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def check(self, reg_path, root, node=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = spawn_gate_check.main(reg_path, root, node)
        return code, out.getvalue()

    def test_the_shipped_registry_caps_the_planning_roles_resumes(self):
        shipped = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))["roles"]
        self.assertEqual({r: shipped[r]["budget"].get("cap_resume") for r in spawn_gate_check.CAPPED},
                         dict.fromkeys(spawn_gate_check.CAPPED, True))

    def test_the_shipped_plugin_and_registry_pass(self):
        code, out = self.check(HERE / "roles.json", HERE.parents[1])
        self.assertEqual(code, 0, out)
        self.assertIn("cap_resume: architect true, product true, designer true", out)
        if shutil.which("node"):
            self.assertIn("sends --model (run through node)", out)

    def test_a_missing_setting_refuses_with_its_fix(self):
        plugin = spawn_gate_check.plugin_of(HERE.parents[1]).read_text(encoding="utf-8")
        line = '        if (e.input?.model) args.push("--model", String(e.input.model))\n'
        self.assertEqual(plugin.count(line), 1)
        (self.tmp / ".opencode" / "plugins").mkdir(parents=True)
        (self.tmp / ".opencode" / "plugins" / "spawn-gate.js").write_text(plugin.replace(line, ""), encoding="utf-8")
        reg = copy.deepcopy(json.loads((HERE / "roles.json").read_text(encoding="utf-8")))
        del reg["roles"]["designer"]["budget"]["cap_resume"]
        reg["roles"]["product"]["budget"]["cap_resume"] = False  # a choice, not a miss
        (self.tmp / "roles.json").write_text(json.dumps(reg), encoding="utf-8")
        for how, node in (("run", None), ("read", "")):
            if how == "run" and not shutil.which("node"):
                continue
            with self.subTest(how):
                code, out = self.check(self.tmp / "roles.json", self.tmp, node)
                self.assertEqual(code, 1)
                self.assertEqual([ln.split(";")[0] for ln in out.splitlines()], [
                    "gate check: spawn-gate.js " + ("called roles.py gate without --model p/probe#check"
                                                    if how == "run" else "never sends --model"),
                    "gate check: designer has no budget.cap_resume in tools/work/roles.json, so its resumes are "
                    "never capped"])
                self.assertIn('fix: add `if (e.input?.model) args.push("--model"', out)
                self.assertIn("roles.py set designer budget.cap_resume=true", out)

    def test_a_registry_from_before_require_yes_is_named_with_its_fix(self):
        """plan-yes reads `budget.require_yes` (role_gate.py): an upgrade keeps a project's registry, so a planning
        role with no such key would lose the owner's yes in silence; `false` is a choice and passes."""
        reg = copy.deepcopy(json.loads((HERE / "roles.json").read_text(encoding="utf-8")))
        del reg["roles"]["architect"]["budget"]["require_yes"]
        reg["roles"]["product"]["budget"]["require_yes"] = False
        self.assertEqual(spawn_gate_check.yes_problems(reg), [
            "architect has no budget.require_yes in tools/work/roles.json, so the coordinator starts it fresh with no "
            "yes of the owner's; fix: python3 -I -X utf8 tools/work/roles.py set architect budget.require_yes=true "
            "(false: no yes needed)"])
        self.assertEqual(spawn_gate_check.yes_problems(json.loads((HERE / "roles.json").read_text(encoding="utf-8"))),
                         [])

    def test_check_with_more_words_still_checks(self):
        """`gate --check x` fell through to the per-call gate, which crashed on the missing `--prompt-file`, logged
        `ERROR` and exited 0 with no line: a check that silently passed."""
        for args in (["--check"], ["--check", "x"], ["x", "--check"]):
            with self.subTest(args=args):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = role_gate.run(HERE / "roles.json", args, self.tmp / "none.db", HERE.parents[1], {})
                self.assertIn("cap_resume: architect true, product true, designer true", out.getvalue())
                self.assertEqual(code, 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
