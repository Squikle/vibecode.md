"""What OpenCode itself loads from a deployed tree, per layout, asked of the installed `opencode` (`debug agents`,
`debug config`, `--standalone` with a temporary home, so the owner's own config and server stay out):

| layout | started in | loads |
|---|---|---|
| root install | the repository's top | every agent, every plugin, `.opencode/` as a config folder, its `AGENTS.md` |
| a part (`.vibecode/<part>/`) | the part | the same |
| a part | the repository's top | none of the part's; the global coordinator, whose Start says to restart in the part |

OpenCode drops a broken file without a word (an agent whose head holds `{{M_COORD}}` is not listed), so a gap here is
silent in use. `debug` names no command: the commands ride on `.opencode/` being a config folder. A watched
`AGENTS.md` is the file OpenCode would read; that its text reaches the model is the canary step in `CHANGELOG.md`.
Skipped when `opencode` is not on PATH. Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1].parent
OPENCODE = shutil.which("opencode")
ANSWERS = {"PROJECT": "demo", "SETUP": "team-2", "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top",
           "M_COORD": "p/top", "M_EXEC": "p/mid", "M_EXEC_HARD": "p/top", "M_REVIEW": "p/top", "M_REVIEW_DELTA": "p/mid",
           "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small", "M_BUILDER": "p/mid"}
# logfmt quotes a value only when it must (a backslash or a space): a macOS temp path comes bare
LOADED = re.compile(r'msg="loading plugin" id=(?:"([^"]+)"|(\S+))')
# older OpenCode logs `watcher subscribe`; 2.6.6 (seen 2026-12-21) logs `watcher started ... type=file` for each instruction file
WATCHED = re.compile(r'message="watcher (?:subscribe|started)" path=(?:"([^"]+)"|(\S+))')


def norm(path) -> str:
    return os.path.normcase(os.path.normpath(str(path).replace("\\\\", "\\")))


@unittest.skipUnless(OPENCODE, "opencode is not on PATH: install OpenCode to check what it loads")
class OpencodeLoad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        home = cls.tmp / "home"
        cls.env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
                   "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state"),
                   "XDG_CACHE_HOME": str(home / ".cache")}
        cls.deploy("--global")
        cls.root, cls.repo = cls.tmp / "root", cls.tmp / "parts"
        cls.part = cls.repo / ".vibecode" / "hub"
        for top in (cls.root, cls.repo):
            top.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=top, check=True)
        cls.said = {t: cls.deploy(t, ANSWERS) for t in (cls.root, cls.part)}
        cls.seen = {d: cls.load(d) for d in (cls.root, cls.part, cls.repo)}

    @classmethod
    def deploy(cls, target, answers=None):
        args = [target]
        if answers is not None:
            (cls.tmp / "a.json").write_text(json.dumps(answers), encoding="utf-8")
            args.append(cls.tmp / "a.json")
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", *args], env=cls.env,
                              cwd=cls.tmp, capture_output=True, text=True, encoding="utf-8", timeout=180)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    @classmethod
    def load(cls, folder):
        """{"agents": {id: agent}, "plugins": {path}, "watched": {path}, "config": {(type, path)}} of a session started
        in `folder`."""
        def run(*args):
            done = subprocess.run([OPENCODE, "debug", *args, "--standalone"], cwd=folder, env=cls.env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
            assert done.returncode == 0, f"opencode debug {args[0]} in {folder}: {done.stderr[-600:]}"
            return json.loads(done.stdout), done.stderr
        agents, log = run("agents", "--print-logs", "--log-level", "info")
        config, _ = run("config")
        return {"agents": {a["id"]: a for a in agents}, "plugins": {norm("".join(p)) for p in LOADED.findall(log)},
                "watched": {norm("".join(p)) for p in WATCHED.findall(log)},
                "config": {(c.get("type"), norm(c.get("path", ""))) for c in config}}

    def shipped(self, tree):
        dot = tree / ".opencode"
        return ({f.stem for f in (dot / "agents").glob("*.md")}, {norm(f) for f in (dot / "plugins").glob("*.js")})

    def test_started_in_the_tree_opencode_loads_every_agent_plugin_and_instruction_the_kit_ships(self):
        for tree in (self.root, self.part):
            with self.subTest(started_in=tree.relative_to(self.tmp).as_posix()):
                seen, (agents, plugins) = self.seen[tree], self.shipped(tree)
                self.assertGreaterEqual(len(agents), 10)
                self.assertEqual(agents - set(seen["agents"]), set())
                self.assertEqual(plugins - seen["plugins"], set())
                self.assertIn(("directory", norm(tree / ".opencode")), seen["config"])  # its commands/ too
                self.assertIn(("document", norm(tree / ".opencode/opencode.json")), seen["config"])
                self.assertIn(norm(tree / "AGENTS.md"), seen["watched"])
                self.assertTrue((tree / "AGENTS.md").is_file())
                coord = seen["agents"]["coordinator"]  # the project's, in the Tab list, over the global one
                self.assertEqual((coord["mode"], coord.get("color")), ("primary", "#d7a657"))
                self.assertIn("**The first message, whatever it says**", coord["system"])

    def test_started_at_the_top_of_a_parts_repository_the_global_coordinator_sends_the_owner_into_the_part(self):
        seen, (agents, plugins) = self.seen[self.repo], self.shipped(self.part)
        self.assertEqual(agents & set(seen["agents"]), {"coordinator"})  # only the global one, of that name
        self.assertEqual(plugins & seen["plugins"], set())
        self.assertNotIn(norm(self.part / "AGENTS.md"), seen["watched"])
        self.assertNotIn(("directory", norm(self.part / ".opencode")), seen["config"])
        start = seen["agents"]["coordinator"]["system"].split("## Start")[1].split("\n## ")[0]
        for line in ("`.vibecode/<part>/`", "only in a session started in", "`cd .vibecode/<part>`", "no spawn"):
            self.assertIn(line, start)
        self.assertIn("not the repository's top", self.said[self.part])  # the deploy says where to start
        self.assertNotIn("not the repository's top", self.said[self.root])

    def test_an_agent_with_a_placeholder_left_is_dropped_silently_and_the_deploy_says_so(self):
        tree = self.tmp / "unfilled"
        tree.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tree, check=True)
        said = self.deploy(tree, {k: v for k, v in ANSWERS.items() if k != "M_COORD"})
        self.assertRegex(said, r"\nUNFILLED placeholders: [^\n]*M_COORD[^\n]*; OpenCode skips these files without a"
                               r" word[^\n]*agents[\\/]coordinator\.md")  # one line names both (r2 review, nit 7)
        self.assertIn("{{M_COORD}}", (tree / ".opencode/agents/coordinator.md").read_text(encoding="utf-8"))
        agents = self.load(tree)["agents"]
        self.assertIn("builder", agents)
        self.assertEqual(agents["coordinator"]["description"][:23], "Coordinator in any fold")  # the global one stands in


if __name__ == "__main__":
    unittest.main()
