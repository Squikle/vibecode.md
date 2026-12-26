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
        """A fake home (a config folder with skills, plugins and opencode.jsonc; the rules files read-only, so a write
        fails) and a project holding the tool, the tracked profile and the config; returns them and the environment
        `where` needs. `where` puts `text` in the global AGENTS.md (`opencode`), ~/.claude/CLAUDE.md (`claude`), the
        AGENTS.md of an OPENCODE_CONFIG_DIR (`config-dir`) or a file an `instructions` entry names (OpenCode 2.4.5
        loads each one, measured): the config folder's opencode.jsonc (`jsonc`: `~/`, a comment, a trailing comma),
        its opencode.json (`json`: absolute), a glob (`glob`), a project-relative entry (`relative`), OPENCODE_CONFIG
        (`env-file`) or OPENCODE_CONFIG_CONTENT (`env-content`); `config.json` (never loaded) and `missing` (an entry
        with no file) count for nothing. `split`: the global and an instructions file hold one marker each."""
        home, proj = self.tmp / "home", self.tmp / "proj"
        cfg, rules, env = home / ".config/opencode", home / "rules/owner.md", {}
        entry = {"jsonc": "~/rules/owner.md", "json": str(rules), "glob": str(home / "rules/*.md"),
                 "relative": "owner-rules.md", "config.json": str(rules), "missing": str(home / "rules/gone.md"),
                 "split": "~/rules/owner.md"}.get(where)
        jsonc = ('{\n  // the owner\'s setup\n  "model": "x/y", "plugin": [],\n'
                 + (f'  "instructions": [{json.dumps(entry)},],\n' if where in ("jsonc", "glob", "relative", "missing", "split")
                    else "") + "}\n")
        for rel, body in (("skills/demo/SKILL.md", "a skill\n"), ("plugins/p.js", "export default {}\n"),
                          ("opencode.jsonc", jsonc)):
            (cfg / rel).parent.mkdir(parents=True, exist_ok=True)
            (cfg / rel).write_text(body, encoding="utf-8")
        (home / "tool-config").mkdir()  # an OPENCODE_CONFIG_DIR, used where a row sets it
        if where in ("json", "config.json"):
            (cfg / f"{'opencode' if where == 'json' else 'config'}.json").write_text(
                json.dumps({"instructions": [entry]}), encoding="utf-8")
        if where == "env-file":
            (home / "env.json").write_text(json.dumps({"instructions": ["~/rules/owner.md"]}), encoding="utf-8")
            env["OPENCODE_CONFIG"] = str(home / "env.json")
        if where == "env-content":
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"instructions": [str(rules)]})
        if where == "config-dir":
            env["OPENCODE_CONFIG_DIR"] = str(home / "tool-config")
        for rel, body in (("tools/work/owner_profile.py", TOOL.read_bytes()), (SOURCE.relative_to(ROOT).as_posix(),
                          SOURCE.read_bytes()), (".opencode/opencode.json", CONFIG.read_bytes())):
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            (proj / rel).write_bytes(body)
        if text is not None:
            g = {"opencode": cfg / "AGENTS.md", "claude": home / ".claude/CLAUDE.md", "relative": proj / "owner-rules.md",
                 "config-dir": home / "tool-config/AGENTS.md"}.get(where, rules)
            for path, body in (((cfg / "AGENTS.md", f"- {MARKERS[0]} a rule\n"), (rules, f"- {MARKERS[1]} a rule\n"))
                               if where == "split" else ((g, text),)):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
                os.chmod(path, stat.S_IREAD)
        if old_copy:
            (proj / COPY).write_text("an older profile\n", encoding="utf-8")
        return home, proj, env

    def sync(self, home, proj, extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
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
                 {"OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1"}, True),
                # the measured case: a global AGENTS.md without the rules, the rules in a config's `instructions`
                ("opencode.jsonc instructions, with a comment", rules, "jsonc", True, {}, False),
                ("opencode.json instructions, an absolute path", rules, "json", False, {}, False),
                ("an instructions glob", rules, "glob", False, {}, False),
                ("a relative entry: the project's file", rules, "relative", False, {}, False),
                ("OPENCODE_CONFIG's instructions", rules, "env-file", True, {}, False),
                ("OPENCODE_CONFIG_CONTENT's instructions", rules, "env-content", False, {}, False),
                ("OPENCODE_CONFIG_DIR's AGENTS.md", rules, "config-dir", False, {}, False),
                ("one marker in the global, one in instructions", rules, "split", True, {}, False),
                ("config.json: OpenCode never loads it", rules, "config.json", False, {}, True),
                ("an instructions entry with no file", None, "missing", False, {}, True),
                ("OPENCODE_CONFIG_DIR replaces ~/.config/opencode", rules, "opencode", False,
                 {"OPENCODE_CONFIG_DIR": "tool-config"}, True)):
            with self.subTest(name):
                shutil.rmtree(self.tmp, onerror=writable)
                home, proj, env = self.world(text, where, old)
                extra = {**env, **{k: str(home / v) if k == "OPENCODE_CONFIG_DIR" else v for k, v in extra.items()}}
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
        home, proj, _ = self.world(None, "", False)
        (proj / ".opencode/opencode.json").write_text("{}\n", encoding="utf-8")
        self.assertIn("WARN .opencode/opencode.json has no", self.sync(home, proj, {})[1])


class Profile(unittest.TestCase):
    def test_the_text_fits_and_carries_nothing_of_a_pc(self):
        text = SOURCE.read_text(encoding="utf-8")
        self.assertLessEqual(len(SOURCE.read_bytes()), MAX_BYTES,
                             "a warning, no wall: move the number and say why in the commit; never shorten a sentence for it")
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


class SyncPi(unittest.TestCase):
    """A pi seat (`.pi/extensions/nested-rules.ts`, roles_pi's mark) gets the rules as `.pi/APPEND_SYSTEM.md`, which
    pi appends to its system prompt, unless pi's agent folder (`$PI_CODING_AGENT_DIR`, else ~/.pi/agent) holds them;
    a scratch home stands in for the owner's, and it is only read."""
    PI_COPY = ".pi/APPEND_SYSTEM.md"

    def run_in(self, agent_text=None, mark=True, env_dir=False, old=None):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, onerror=writable)
        home, proj = tmp / "home", tmp / "proj"
        agent = tmp / "pi-agent" if env_dir else home / ".pi/agent"
        agent.mkdir(parents=True)
        (home / ".config/opencode").mkdir(parents=True)
        if agent_text is not None:
            (agent / "AGENTS.md").write_text(agent_text, encoding="utf-8")
        for src, rel in ((TOOL, "tools/work/owner_profile.py"), (SOURCE, "docs/workflow/owner-profile.md"),
                         (CONFIG, ".opencode/opencode.json")):
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, proj / rel)
        if mark:
            (proj / ".pi/extensions").mkdir(parents=True)
            (proj / ".pi/extensions/nested-rules.ts").write_text("export default () => {}\n", encoding="utf-8")
        if old is not None:
            (proj / self.PI_COPY).write_text(old, encoding="utf-8")
        before = files(tmp / "home") | (files(agent) if env_dir else {})
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENCODE", "PI_", "XDG_"))}
        env.update(HOME=str(home), USERPROFILE=str(home), **({"PI_CODING_AGENT_DIR": str(agent)} if env_dir else {}))
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(proj / "tools/work/owner_profile.py"), "sync"],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertEqual(before, files(tmp / "home") | (files(agent) if env_dir else {}), "the owner's side was written")
        return r, proj / self.PI_COPY

    def test_a_pi_seat_gets_the_rules_unless_pi_s_agent_folder_holds_them(self):
        held = "Off your words: x\nLine 1 = the answer\n"
        for name, kw, copied in (("no pi seat", {"mark": False}, False), ("pi lacks them", {}, True),
                                 ("pi's AGENTS.md lacks them", {"agent_text": "be terse\n"}, True),
                                 ("~/.pi/agent holds them", {"agent_text": held}, False),
                                 ("PI_CODING_AGENT_DIR holds them", {"agent_text": held, "env_dir": True}, False),
                                 ("an old copy, held", {"agent_text": held, "old": SOURCE.read_text(encoding="utf-8")}, False)):
            with self.subTest(name):
                r, copy = self.run_in(**kw)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(copy.is_file(), copied, r.stdout)
                if copied:
                    self.assertEqual(copy.read_bytes(), SOURCE.read_bytes())
                self.assertEqual("(pi)" in r.stdout, kw.get("mark", True), r.stdout)

    def test_a_foreign_append_system_file_is_kept_with_a_warning(self):
        r, copy = self.run_in(old="the owner's own project prompt\n")
        self.assertEqual(copy.read_text(encoding="utf-8"), "the owner's own project prompt\n")
        self.assertIn("WARN", r.stdout)


if __name__ == "__main__":
    unittest.main()
