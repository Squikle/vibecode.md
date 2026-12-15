"""tools/work/owner_profile.py sync: the owner's reply rules (docs/workflow/owner-profile.md) copied where this
machine's global rules lack them, removed where they hold them; the global and its config folder are only read."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
ROOT = WORK.parents[1]  # the project (in the kit: templates/always)
TOOL = WORK / "owner_profile.py"
SOURCE = ROOT / "docs/workflow/owner-profile.md"
CONFIG = next(p for p in (ROOT / ".opencode/opencode.json", ROOT / "dot-opencode/opencode.json") if p.is_file())
IGNORE = next(p for p in (ROOT / ".gitignore", ROOT / "gitignore") if p.is_file())
REPLY_STYLE = ROOT.parent / "opencode-global/reply-style.md"  # the kit's text for a global AGENTS.md; not in a project
COPY = ".opencode/owner-profile.md"
MAX_BYTES = 4800  # about 1,200 tokens in every session of a machine without the rules
MARKERS = ("Off your words:", "Line 1 = the answer", "📌 [tag]")
NEVER_KEYS = {"provider", "model", "plugin", "mcp", "skills"}  # the owner's setup: the project config never sets them
NEVER_TEXT = re.compile(r"api[_ ]?key|_token|\bsk-|[a-z]:[\\/]|/users/|/home/|\bllm\b|llama|localhost|127\.0\.0\.1"
                        r"|:\d{4}\b", re.I)  # keys, the owner's paths, local model servers


def files(top: Path) -> dict:
    return {p.relative_to(top).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) for p in top.rglob("*") if p.is_file()}


def keys(node) -> set:
    if isinstance(node, dict):
        return set(node) | set().union(*(keys(v) for v in node.values()))
    return set().union(*(keys(v) for v in node)) if isinstance(node, list) else set()


def writable(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, onerror=writable)

    def world(self, text, where, old_copy):
        """A fake home (a config folder with skills, plugins and opencode.jsonc; the global rules read-only, so a
        write fails) and a project holding the tool, the tracked profile and the config."""
        home, proj = self.tmp / "home", self.tmp / "proj"
        cfg = home / ".config/opencode"
        for rel, body in (("skills/demo/SKILL.md", "a skill\n"), ("plugins/p.js", "export default {}\n"),
                          ("opencode.jsonc", '{ "model": "x/y", "plugin": [] }\n')):
            (cfg / rel).parent.mkdir(parents=True, exist_ok=True)
            (cfg / rel).write_text(body, encoding="utf-8")
        if text is not None:
            g = cfg / "AGENTS.md" if where == "opencode" else home / ".claude/CLAUDE.md"
            g.parent.mkdir(parents=True, exist_ok=True)
            g.write_text(text, encoding="utf-8")
            os.chmod(g, stat.S_IREAD)
        for src, rel in ((TOOL, "tools/work/owner_profile.py"), (SOURCE, "docs/workflow/owner-profile.md"),
                         (CONFIG, ".opencode/opencode.json")):
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, proj / rel)
        if old_copy:
            (proj / COPY).write_text("an older profile\n", encoding="utf-8")
        return home, proj

    def sync(self, home, proj, extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE_DISABLE_CLAUDE_CODE")}
        env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"))
        for k, v in extra.items():
            env.pop(k, None) if v is None else env.update({k: v})
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(proj / "tools/work/owner_profile.py"), "sync"],
                              env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, done.stdout + done.stderr

    def test_the_copy_follows_the_global(self):
        rules = "\n".join(f"- {m} a rule" for m in MARKERS) + "\n"
        two = "\n".join(f"- {m} a rule" for m in MARKERS[1:]) + "\n"
        for name, text, where, old, extra, on in (
                ("3 markers: an old copy removed", rules, "opencode", True, {}, False),
                ("2 of 3 markers: no file", two, "opencode", False, {}, False),
                ("~/.config with no XDG_CONFIG_HOME", rules, "opencode", True, {"XDG_CONFIG_HOME": None}, False),
                ("1 marker: written over an old copy", f"- {MARKERS[0]} only\n", "opencode", True, {}, True),
                ("no global at all: written", None, "", False, {}, True),
                ("~/.claude/CLAUDE.md with the rules", rules, "claude", False, {}, False),
                ("CLAUDE.md when OpenCode skips it", rules, "claude", False,
                 {"OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1"}, True)):
            with self.subTest(name):
                shutil.rmtree(self.tmp, onerror=writable)
                home, proj = self.world(text, where, old)
                if extra.get("XDG_CONFIG_HOME", "") is None:
                    extra = {**extra, "USERPROFILE": str(home), "HOME": str(home)}
                before, project = files(home), {k: v for k, v in files(proj).items() if k != COPY}
                rc, out = self.sync(home, proj, extra)
                self.assertEqual(rc, 0, out)
                self.assertEqual(files(home), before, "the config folder changed")
                self.assertEqual({k: v for k, v in files(proj).items() if k != COPY}, project, out)
                if on:
                    self.assertEqual((proj / COPY).read_bytes(), SOURCE.read_bytes())
                    self.assertRegex(out, r"^owner profile on .*written \(\d+ B\)$")
                    self.assertEqual(self.sync(home, proj, extra)[1].rsplit(" ", 1)[-1], "current\n")
                else:
                    self.assertFalse((proj / COPY).exists(), out)
                    self.assertRegex(out, r"^owner profile off .*(removed|absent)$")

    def test_a_config_without_the_entry_warns(self):
        home, proj = self.world(None, "", False)
        (proj / ".opencode/opencode.json").write_text("{}\n", encoding="utf-8")
        self.assertIn("WARN .opencode/opencode.json has no", self.sync(home, proj, {})[1])


class Profile(unittest.TestCase):
    def test_the_text_fits_and_carries_nothing_of_a_pc(self):
        text = SOURCE.read_text(encoding="utf-8")
        self.assertLessEqual(len(SOURCE.read_bytes()), MAX_BYTES)
        self.assertEqual([m for m in MARKERS if m not in text], [])  # as a machine's global, it turns the copy off
        self.assertEqual(NEVER_TEXT.findall(text), [])
        self.assertTrue(text.startswith("Fallback defaults, loaded because this machine's global rules lack them.\n"))

    def test_the_config_loads_it_and_sets_nothing_of_the_owner(self):
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        self.assertEqual((keys(data) & NEVER_KEYS, data.get("instructions")), (set(), [COPY]))
        self.assertIn(COPY, IGNORE.read_text(encoding="utf-8").splitlines())  # machine-local, never committed

    @unittest.skipUnless(REPLY_STYLE.is_file(), "the kit's own tree only")
    def test_reply_style_is_the_profile_without_its_fallback_lines(self):
        text = SOURCE.read_text(encoding="utf-8")
        self.assertEqual(REPLY_STYLE.read_text(encoding="utf-8"), text[text.index("# How to talk to me"):])


if __name__ == "__main__":
    unittest.main()
