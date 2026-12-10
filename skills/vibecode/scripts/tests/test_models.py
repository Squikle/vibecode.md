"""Models and the refusals a deployed agent carries (kit-trial-fixes): a model sits only where `roles.py set` rewrites
it, and the coordinator and the reviewer refuse what their briefs forbid (run: python3 -X utf8 -m unittest discover
-s scripts/tests)."""
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from test_deploy import DEPLOY, run
from test_first_message import decide

KIT = Path(__file__).resolve().parents[2]
TEMPLATES = KIT / "templates"
PH = re.compile(r"\{\{(M_[A-Z_]+)\}\}")
KEYS = sorted({k for p in TEMPLATES.rglob("*") if p.is_file() and p.suffix in (".md", ".json", ".html", ".py")
               for k in PH.findall(p.read_text(encoding="utf-8", errors="ignore"))})


def deployed(scale, then):
    """Deploys `scale` with one distinct model per key (`old/<key>`); `then(target)` runs on the tree."""
    tmp = Path(tempfile.mkdtemp())
    try:
        answers = {"PROJECT": "demo", "SCALE": scale, "REVIEWERS": "all", "TESTS": "unit", "VAULT": False,
                   **{k: f"old/{k.lower()}" for k in KEYS}}
        (tmp / "a.json").write_text(json.dumps(answers), encoding="utf-8")
        rc, out = run(DEPLOY, tmp / "p", tmp / "a.json")
        assert rc == 0, out
        return then(tmp / "p")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class Placeholders(unittest.TestCase):
    """The kit-trial's product lead read `{{M_ARCH}}` from prose `roles.py set` never rewrites (gap 1), and solo's
    `/builder` kept `{{M_BUILDER}}`'s model through every `set` (gap 4)."""

    def test_a_model_sits_only_in_a_role_or_a_model_line(self):
        self.assertIn("M_BUILDER", KEYS)  # the scan read the templates: an empty one passes anything
        bad = []
        for p in sorted(TEMPLATES.rglob("*")):
            if not p.is_file() or "tests" in p.parts:
                continue
            rel = p.relative_to(TEMPLATES).as_posix()
            if rel == "always/tools/work/roles.json":
                reg = json.loads(p.read_text(encoding="utf-8"))
                rest = json.dumps({**reg, "roles": {n: {k: v for k, v in r.items() if k not in ("model", "alt")}
                                                    for n, r in reg["roles"].items()}})
                bad += [f"{rel}: {m} outside a role's model or alt" for m in PH.findall(rest)]
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            for i, line in enumerate(text.splitlines(), 1):
                if PH.search(line) and not ("dot-opencode" in p.parts and re.fullmatch(r"model: \{\{M_[A-Z_]+\}\}", line)):
                    bad.append(f"{rel}:{i}: {line.strip()[:90]}")
        self.assertEqual(bad, [], "docs name the role, never its model: `roles.py set` cannot reach prose")

    def test_set_rewrites_every_model_a_deploy_wrote(self):
        """Each role and each `alt` gets a new model: no deployed file keeps an old one."""
        def olds(p):
            return sorted(f"{f.relative_to(p).as_posix()}: {m}" for f in p.rglob("*")
                          if f.is_file() and ".git" not in f.relative_to(p).parts
                          for m in re.findall(r"old/m_[a-z_]+", f.read_text(encoding="utf-8", errors="ignore")))

        def walk(p):
            self.assertIn(".opencode/commands/builder.md: old/m_builder" if scale == "solo" else
                          ".opencode/agents/builder.md: old/m_exec", olds(p))
            reg = json.loads((p / "tools/work/roles.json").read_text(encoding="utf-8"))
            for name, r in reg["roles"].items():
                keys = [f"model=new/{name}", *(f"alt.{k}=new/{name}-{k}" for k in r.get("alt", {}))]
                rc, out = run(p / "tools/work/roles.py", "set", name, *keys, cwd=p)
                self.assertEqual(rc, 0, out)
            return olds(p)
        for scale in ("solo", "team"):
            with self.subTest(scale=scale):
                self.assertEqual(deployed(scale, walk), [])


class Refusals(unittest.TestCase):
    """The deployed agent refuses what its brief forbids: the kit-trial's coordinator ran `git checkout --` on 20
    uncommitted files (gap 2); its reviewer committed with `--no-verify` (gap 3)."""

    DISCARD = ["git checkout -- .opencode tools/work/roles.json", "git checkout HEAD -- x", "git checkout .",
               "git restore x", "git reset --hard", "git clean -fd", "git stash drop", "git stash clear",
               "git -C C:/w checkout -- x", "cd w && git restore x"]
    REVIEW = ["git commit --no-verify -m x", "git commit -n -m x", "git commit --amend", "git push",
              "git rebase -i main", "git stash", "git restore x", "cd w && git commit --no-verify -m x"]

    def test_the_brief_bans_hold_in_each_deployed_agent(self):
        def check(p):
            got = {}
            for name, cmds, fine in (("coordinator", self.DISCARD, ["git status --short", "git diff main"]),
                                     ("reviewer", self.REVIEW, ["git diff main", "git log --oneline -3"])):
                f = p / ".opencode/agents" / f"{name}.md"
                text = f.read_text(encoding="utf-8")
                got[name] = {c: decide(text, "shell", c) for c in cmds + fine}
                want = {c: "deny" for c in cmds} | {c: "allow" for c in fine}
                self.assertEqual(got[name], want, name)
        for scale in ("solo", "team"):
            with self.subTest(scale=scale):
                deployed(scale, check)


if __name__ == "__main__":
    unittest.main()
