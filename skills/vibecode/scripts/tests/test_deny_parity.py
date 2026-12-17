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


# The kit's own coordinator denies beyond the source's (tools/work/coord_denies.py): no spawn from the shell, nothing
# outward. Every kit coordinator file refuses each, alone, in a chain and behind text; the owner runs a send himself.
COORD_DENIES = ("opencode run 'do x'", "opencode --model p/m run x", "git push", "git push origin main",
                "git -C ../x-wt/y push -u origin y",
                # its own policy (kit-spawn-guards r2 #4): a shell write to the registry, an agent file, the config
                "echo x > tools/work/roles.json", "sed -i s/a/b/ tools/work/roles.json", "tee -a tools/work/roles.json",
                "cp .work/r.json tools/work/roles.json", "mv .work/c.md .opencode/agents/coordinator.md",
                "python3 -c \"open('opencode.json', 'w')\"")
# kit-sync r2 #2: of `glab` and `gh` only their reads run, so a write no list names is refused too; r3 #1: only where
# a subcommand starts (alone or after `&&`, `||`, `;`, `|`), so quoted text naming them runs; a wrapper (`time gh`) is
# not refused (coord_denies.py)
CLIENT_DENIES = ("glab mr create --title x", "glab mr merge 12", "glab mr comment 12 --body x", "glab mr note 12",
                 "glab -R g/r mr comment 12", "gh issue create --title x", "gh issue comment 7 --body x",
                 "gh issue edit 7", "gh issue close 7", "gh -R o/r issue create --title x",
                 "glab mr update 12 --title x", "gh issue reopen 7", "gh pr create --title x", "gh pr merge 3",
                 "glab mr approve 12", "gh api -X POST repos/o/r/issues", "gh api repos/o/r/issues -f title=x",
                 "glab api --method PUT projects/1", "gh -R o/r pr view 3", "gh pr view 3 && gh pr close 3")
COORD_RUNS = ("opencode session list", "git log -3", "glab mr show 12", "glab mr list", "gh issue view 7",
              "gh issue list", "gh pr view 3", "glab mr diff 12", "glab ci status", "gh pr diff 3 --name-only",
              "gh pr status", "gh pr checks 3", "gh run list", 'git commit -m "fix gh x"',
              "git commit -m 'glab mr create stays with the owner'", 'rg -n "gh pr create" docs',
              "cd x && gh pr view 3")


class KitCoordinator(unittest.TestCase):
    def test_every_kit_coordinator_refuses_a_shell_spawn_and_every_outward_send(self):
        files = kit_agents("coordinator")
        self.assertEqual(len(files), 3, files)  # solo, team and the global one
        for f in files:
            h = head(f)
            for cmd, wraps in [*((c, ("time ",)) for c in COORD_DENIES), *((c, ()) for c in CLIENT_DENIES)]:
                for form in (cmd, f"cd x && {cmd}", f"cd x; {cmd}", f"true || {cmd}", f"ls | {cmd}",
                             *(w + cmd for w in wraps)):
                    with self.subTest(kit=str(f.relative_to(SKILL)), cmd=form):
                        self.assertEqual(decide(h, "shell", form), "deny")
            for cmd in COORD_RUNS:
                with self.subTest(kit=str(f.relative_to(SKILL)), runs=cmd):
                    self.assertEqual(decide(h, "shell", cmd), "allow")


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
