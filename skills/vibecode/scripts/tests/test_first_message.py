"""The owner's first message to a coordinator, in a folder with nothing set up or in a deployed part, is a real task:
the coordinator finds where it is, sets the kit up itself when nothing is there (the owner never runs init), does its
start reads unasked and then acts on that message, never "ready, what next?". These check the text that carries it
(the agents' bodies and the command); the live run is the manual check in `CHANGELOG.md`'s upgrade steps.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1].parent
FIRST = "Add a tip calculator page: bill, tip percent, split between people."


def body(agent: Path) -> tuple:
    head, rest = agent.read_text(encoding="utf-8").split("\n---\n", 1)
    return head, rest


class FirstMessage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_the_global_agent_in_an_empty_folder_finds_sets_up_reads_and_acts(self):
        (self.tmp / "empty").mkdir()
        env = {**os.environ, "XDG_CONFIG_HOME": str(self.tmp / "config")}
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", "--global"], env=env,
                              cwd=self.tmp / "empty", capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        head, text = body(self.tmp / "config/opencode/agents/coordinator.md")
        self.assertIn("\nmode: primary\n", head)  # in the agent list (Tab) of every folder
        self.assertEqual(list((self.tmp / "empty").iterdir()), [])  # the install wrote nothing into the folder
        start = text.split("## Start")[1].split("\n## ")[0]
        for step in ("1. **Where you are", "`.vibecode/<part>/`", "2. **Nothing set up: set it up yourself",
                     "the owner never runs init", "skill `vibecode`", "the first message as the idea",
                     "3. **Start reads, unasked", "4. **Act on the first message", 'never "ready'):
            self.assertIn(step, start)
        self.assertLess(start.index("1. **"), start.index("2. **"), start.index("3. **"))

    def test_a_deployed_part_reads_unasked_and_acts_on_the_first_message(self):
        for name, team in (("solo", False), ("team-2", True)):
            with self.subTest(setup=name):
                (self.tmp / "a.json").write_text(json.dumps(
                    {"PROJECT": "demo", "SETUP": name, "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top",
                     "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}),
                    encoding="utf-8")
                part = self.tmp / name
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", part,
                                       self.tmp / "a.json"], capture_output=True, text=True, encoding="utf-8",
                                      timeout=180)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                head, text = body(part / ".opencode/agents/coordinator.md")
                self.assertIn("\nmode: primary\n", head)  # still in the Tab list after setup
                self.assertIn("**The first message, whatever it says**", text)
                self.assertIn("then act on that message's ask in the same turn", text)
                self.assertIn('Never reply "ready" or "what next?"', text)
                self.assertEqual("**This core is all a compaction keeps.**" in text, team)
                cmd = (part / ".opencode/commands/coordinator.md").read_text(encoding="utf-8")
                prompt = cmd.split("\n---\n", 1)[1].replace("$ARGUMENTS", FIRST)  # what opencode sends
                self.assertLess(prompt.index("act on what I ask below"), prompt.index(FIRST))


if __name__ == "__main__":
    unittest.main()
