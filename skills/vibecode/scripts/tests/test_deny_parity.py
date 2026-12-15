"""Behaviour parity with the source project, the one the kit is cut from: every command or edit a source agent refuses,
the kit's agent of the same role refuses too, with the source's folders made generic (`GENERIC`), unless `SOURCE_ONLY`
lists it with a reason. The global coordinator (`templates/opencode-global/agents/coordinator.md`) answers for the
source's coordinator too. Why: the port copied files, not behaviour; the source coordinator's denies named `web/*` and
`api/*`, were dropped instead of made generic, and a live run's coordinator wrote the app and deleted the kit
(2026-12-09). The source's denies are a snapshot (`source-denies.json`): one instance per deny rule that the source's
own agent refuses. Refresh it from a source checkout:
`python3 -I -X utf8 scripts/tests/test_deny_parity.py --refresh <source folder>`; with `VIBECODE_SOURCE=<source folder>`
set, the test also fails when the snapshot is behind that checkout.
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
SNAPSHOT = Path(__file__).resolve().parent / "source-denies.json"
# the source project's own folders, in the order applied, and the kit's counterpart (the kit's roles.json uses these)
GENERIC = (("tools/coordinate/", "tools/work/"), ("web/src/", "src/"), ("api/src/", "py/app/"), ("web/", "src/"),
           ("api/", "py/"))
# (roles, action, a regex on the source rule's resource, why the kit has none)
SOURCE_ONLY = (
    (("builder", "reviewer"), "shell", r"tools\?up\.py",
     "tools/up.py starts the source product's own app on the owner's machine; the kit has no app to start"),
)


def head(path: Path) -> str:
    return path.read_text(encoding="utf-8").split("\n---\n", 1)[0]


def instance(text: str) -> str:
    return text.replace("*", "x")


def snapshot_of(source: Path) -> dict:
    """Per source agent: each deny rule as (action, resource) whose instance the source's own agent refuses."""
    got = {}
    for f in sorted((source / ".opencode/agents").glob("*.md")):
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
    return any(role in roles and action == act and re.search(rx, res) for roles, act, rx, _ in SOURCE_ONLY)


class DenyParity(unittest.TestCase):
    def test_every_source_deny_holds_in_the_kit_or_is_listed(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"]
        self.assertGreater(len(snap), 5)
        for role, denies in snap.items():
            files = kit_agents(role)
            with self.subTest(role=role):
                self.assertTrue(files, f"the source's {role} has no kit agent: port it, or list it here with a reason")
            for f in files:
                h = head(f)
                missing = sorted({r for a, r in denies if not excused(role, a, r)
                                  and decide(h, instance(a), generic(instance(r)), chain=False) != "deny"})
                with self.subTest(role=role, kit=str(f.relative_to(SKILL))):
                    self.assertEqual(missing, [], "a source deny the kit's agent lets through")

    def test_each_source_only_line_still_names_a_deny_and_says_why(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"]
        for roles, act, rx, why in SOURCE_ONLY:
            with self.subTest(rx=rx):
                self.assertGreater(len(why), 40)
                for role in roles:
                    self.assertTrue(any(a == act and re.search(rx, r) for a, r in snap.get(role, [])), role)

    @unittest.skipUnless(os.environ.get("VIBECODE_SOURCE"),
                         "VIBECODE_SOURCE=<source folder> compares the snapshot with that checkout")
    def test_the_snapshot_matches_the_source_checkout(self):
        self.assertEqual(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["roles"],
                         snapshot_of(Path(os.environ["VIBECODE_SOURCE"])), "refresh: --refresh <source folder>")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"]:
        src = Path(sys.argv[2])
        roles = snapshot_of(src)
        lines = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in roles.items()]
        SNAPSHOT.write_bytes(("{\n  \"_doc\": \"The source project's agents' denies (test_deny_parity.py --refresh)\",\n"
                              "  \"roles\": {\n  " + ",\n  ".join(lines) + "\n  }\n}\n").encode())
        print(f"{SNAPSHOT.name}: {sum(map(len, roles.values()))} denies of {len(roles)} roles")
    else:
        unittest.main()
