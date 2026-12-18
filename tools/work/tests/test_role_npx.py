"""`npx-guard` (`roles.npx_rules`): a bare `npx biome` fetched an unrelated npm package, and `--no` alone still runs
what npx cached; so a role with `agent.npx` runs only `npx --no <tool>` of roles.json `npx_tools` (each a package a
`package.json` of the project lists), and no `uvx` or `pipx`. Out of `test_role_registry.py`, whose harness it reads.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import copy
import json
import re
import unittest

import test_role_registry as reg_t
from test_role_registry import RULE, roles, wild

SAMPLE = {"vitest": "vitest", "playwright": "@playwright/test"}  # the kit ships none: a project lists its own
NPX = [("npx biome", "deny"), ("npx --no biome --version", "deny"), ("npx vitest run", "deny"), ("npx", "deny"),
       ("npx --yes vitest run", "deny"), ("cd web; npx biome", "deny"), ("npx.cmd --no biome", "deny"),
       ("npx --no vitestx run", "deny"), ("npx --no vitest run; npx biome", "deny"), ("uvx ruff", "deny"),
       ("pipx run cowsay", "deny"), ("npx --no vitest run src/a.test.ts", "allow"),
       ("cd web; npx --no playwright test --list", "allow"),
       # a listed `npx --no` after text (a wrapper's `--cmd "..."`, `VAR=1 `), and one npx a subcommand
       ('sh e2e.sh --cmd "node e2e/up.mjs; npx --no playwright test a.ts"', "allow"),
       ("E2E_REUSE=1 npx --no playwright test a.ts", "allow"), ('sh e2e.sh --cmd "npx biome"', "deny"),
       ('sh e2e.sh --cmd "npx --no playwright test; npx biome"', "deny"), ("x npx --no biome", "deny"),
       ('sh e2e.sh --cmd "npx --no vitest run; npx.cmd biome"', "deny"), ("x npx.cmd --no vitest", "deny"),
       *[(f'sh e2e.sh --cmd "npx --no vitest run{g}npx biome"', "deny") for g in (";", "\n", "; & '", "; /n/")]]
SPAN = re.compile(r"`([^`]*\bnpx --no [\w@][^`]*)`")  # any tool a brief names, listed or not


def setUpModule():
    reg_t.setUpModule()


def tearDownModule():
    reg_t.tearDownModule()


def listed(reg):
    return {t: p for t, p in reg["npx_tools"].items() if not t.startswith("_")}


def rules_with(tools, name):
    """`name`'s rules from the registry with `tools` as its `npx_tools`, as its agent file would hold them."""
    reg = copy.deepcopy(reg_t.REG)
    reg["npx_tools"] = {**tools}
    text = "\n".join(roles.agent_rules(reg, name, reg["roles"][name]["agent"]))
    return [(json.loads(act), json.loads(res), eff) for act, res, eff in RULE.findall(text)]


def verdict(rules, cmd):
    """opencode's reading (`test_role_registry.decide`) of each subcommand: one refused refuses the chain."""
    def one(part):
        effect = "allow"
        for act, res, eff in rules:
            effect = eff if wild(act).fullmatch("shell") and wild(res).fullmatch(part) else effect
        return effect
    return "deny" if any(one(p) == "deny" for p in reg_t.parts(cmd)) else "allow"


class Npx(unittest.TestCase):
    def roles_on(self):
        on = [r for r in reg_t.FILES if reg_t.REG["roles"][r]["agent"].get("npx")]
        self.assertTrue(on, "no role with agent.npx")
        return on

    def test_npx_runs_only_a_listed_tool_with_no(self):
        for role in self.roles_on():
            rules = rules_with(SAMPLE, role)
            for cmd, want in NPX:
                with self.subTest(role=role, cmd=cmd):
                    self.assertEqual(verdict(rules, cmd), want)

    def test_the_shipped_files_refuse_a_bare_npx_uvx_and_pipx(self):
        for role in self.roles_on():
            for cmd in ("npx vitest run", "npx --yes biome", "uvx ruff", "pipx run cowsay"):
                with self.subTest(role=role, cmd=cmd):
                    self.assertEqual(reg_t.shell(role, cmd, reg_t.RUNS), {"deny"})

    def test_only_an_npx_role_gets_npx_allows(self):
        names = "|".join(map(re.escape, SAMPLE))
        for name in reg_t.FILES:
            allows = [res for act, res, eff in rules_with(SAMPLE, name) if eff == "allow" and "npx" in res]
            with self.subTest(name):
                self.assertEqual(bool(allows), bool(reg_t.REG["roles"][name]["agent"].get("npx")), allows)
                self.assertTrue(all(re.fullmatch(rf"(\*[ '\"])?npx --no ({names})( \*)?", a) for a in allows), allows)

    def test_lane_mistakes_names_the_list_each_tool_a_package_and_each_recipe_runs(self):
        tools = listed(reg_t.REG)
        text = (reg_t.TREE / "docs" / "workflow" / "lane-mistakes.md").read_text(encoding="utf-8")
        line = next((ln for ln in text.splitlines() if "`npx_tools`" in ln), "")
        self.assertEqual(set(re.findall(r"`npx --no ([\w@][\w@/.-]*)`", line)), set(tools), line or "no line")
        deps = {}
        for pkg in [*reg_t.TREE.glob("package.json"), *reg_t.TREE.glob("*/package.json")]:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            deps.update({**data.get("dependencies", {}), **data.get("devDependencies", {})})
        self.assertEqual({t: p for t, p in tools.items() if p not in deps}, {}, "npx_tools: a package no file lists")
        docs = (reg_t.TREE / "docs" / "workflow").glob("*.md")
        recipes = {m for d in docs for m in SPAN.findall(d.read_text(encoding="utf-8"))}
        bad = [(r, m, p) for m in recipes for r in self.roles_on() for p in reg_t.parts(m)
               if "npx" in p and reg_t.decide(r, "shell", p) != "allow"]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
