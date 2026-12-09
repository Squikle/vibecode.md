"""Behaviour parity with EnIde, the project the kit is cut from: every command or edit an EnIde agent refuses, the kit's
agent of the same role refuses too, with EnIde's folders made generic (`GENERIC`), unless `ENIDE_ONLY` lists it with a
reason. The global coordinator (`templates/opencode-global/agents/coordinator.md`) answers for EnIde's coordinator too.
Why: the port copied files, not behaviour; EnIde's coordinator denies named `web/*` and `api/*`, were dropped instead of
made generic, and a live run's coordinator wrote the app and deleted the kit (2026-12-09).
EnIde's denies are a snapshot (`enide-denies.json`): one instance per deny rule that EnIde's own agent refuses.
Refresh it from an EnIde checkout: `python3 -I -X utf8 scripts/tests/test_deny_parity.py --refresh <EnIde folder>`;
with `ENIDE=<EnIde folder>` set, the test also fails when the snapshot is behind that checkout.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_first_message import RULE, decide  # noqa: E402

SKILL = Path(__file__).resolve().parents[1].parent
SNAPSHOT = Path(__file__).resolve().parent / "enide-denies.json"
# EnIde's own folders, in the order applied, and the kit's counterpart (the kit's roles.json uses these)
GENERIC = (("tools/coordinate/", "tools/work/"), ("web/src/", "src/"), ("api/src/", "py/app/"), ("web/", "src/"),
           ("api/", "py/"))
# (roles, action, a regex on the EnIde rule's resource, why the kit has none)
ENIDE_ONLY = (
    (("builder", "integrator"), "shell", r"\bnpm (ci|install|i|uninstall)\b",
     "EnIde's lanes share one node_modules on its PC; a kit project links none by default, and its first lane installs"
     " its own (the kit's AGENTS.md rule on shared dependency folders covers a project that links one)"),
    (("builder", "reviewer"), "shell", r"tools\?up\.py",
     "tools/up.py starts EnIde's board on the owner's PC; the kit has no board"),
    (("builder",), "shell", r"\bfetch\b",
     "the kit's lane starts with `git fetch` (templates/always/docs/HANDOVER.md, step 1); EnIde's lane reads main"
     " from the shared object store"),
)


def head(path: Path) -> str:
    return path.read_text(encoding="utf-8").split("\n---\n", 1)[0]


def instance(text: str) -> str:
    return text.replace("*", "x")


def snapshot_of(enide: Path) -> dict:
    """Per EnIde agent: each deny rule as (action, resource) whose instance EnIde's own agent refuses."""
    got = {}
    for f in sorted((enide / ".opencode/agents").glob("*.md")):
        h = head(f)
        rules = [(json.loads(a), json.loads(r)) for a, r, e in RULE.findall(h) if e == "deny"]
        got[f.stem] = [[a, r] for a, r in rules if decide(h, instance(a), instance(r), chain=False) == "deny"]
    return got


def kit_agents(role: str) -> list:
    files = sorted((SKILL / "templates").glob(f"*/dot-opencode/agents/{role}.md"))
    if role == "coordinator":
        files.append(SKILL / "templates/opencode-global/agents/coordinator.md")
    return files


def generic(res: str) -> str:
    for a, b in GENERIC:
        res = res.replace(a, b)
    return res


def excused(role: str, action: str, res: str) -> bool:
    return any(role in roles and action == act and re.search(rx, res) for roles, act, rx, _ in ENIDE_ONLY)


class DenyParity(unittest.TestCase):
    def test_every_enide_deny_holds_in_the_kit_or_is_listed(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"]
        self.assertGreater(len(snap), 5)
        for role, denies in snap.items():
            files = kit_agents(role)
            with self.subTest(role=role):
                self.assertTrue(files, f"EnIde's {role} has no kit agent: port it, or list it here with a reason")
            for f in files:
                h = head(f)
                missing = sorted({r for a, r in denies if not excused(role, a, r)
                                  and decide(h, instance(a), generic(instance(r)), chain=False) != "deny"})
                with self.subTest(role=role, kit=str(f.relative_to(SKILL))):
                    self.assertEqual(missing, [], "an EnIde deny the kit's agent lets through")

    def test_each_enide_only_line_still_names_a_deny_and_says_why(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"]
        for roles, act, rx, why in ENIDE_ONLY:
            with self.subTest(rx=rx):
                self.assertGreater(len(why), 40)
                for role in roles:
                    self.assertTrue(any(a == act and re.search(rx, r) for a, r in snap.get(role, [])), role)

    @unittest.skipUnless(os.environ.get("ENIDE"), "ENIDE=<EnIde folder> compares the snapshot with that checkout")
    def test_the_snapshot_matches_the_enide_checkout(self):
        self.assertEqual(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"],
                         snapshot_of(Path(os.environ["ENIDE"])), "refresh: --refresh <EnIde folder>")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"]:
        src = Path(sys.argv[2])
        roles = snapshot_of(src)
        lines = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in roles.items()]
        SNAPSHOT.write_bytes(("{\n  \"_doc\": \"EnIde's agents' denies (test_deny_parity.py --refresh)\",\n"
                              "  \"roles\": {\n  " + ",\n  ".join(lines) + "\n  }\n}\n").encode())
        print(f"{SNAPSHOT.name}: {sum(map(len, roles.values()))} denies of {len(roles)} roles")
    else:
        unittest.main()
