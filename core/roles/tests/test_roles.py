"""roles.py: the table with a project's own part over it, and the agent files made from it."""
import json
import os
import shutil
import subprocess
from unittest import mock

import common
from engine import opencode
from roles import roles
from world import CORE, Project

GUARDED = {"git_argv": ["push"], "delete_guard": True, "main_commit": [], "main_merge_ff_only": True}
NEW = {"model": "sonnet-5.6", "effort": "high", "agent": GUARDED}
BAN = {"shell": "npm ci", "why": "all lanes share node_modules; name the package in report.md"}
FINE = [  # (what a project adds, the role, the key, what holds then)
    ({"builder": {"deny": [BAN, "webfetch"]}}, "builder", "deny", ["question", BAN, "webfetch"]),
    ({"builder": {"model": "sonnet-5.6"}}, "builder", "model", "sonnet-5.6"),
    ({"builder": {"edit": ["src/**"]}}, "builder", "edit", ["src/**"]),
    ({"reviewer": {"edit": []}}, "reviewer", "edit", []),
    ({"coordinator": {"agent": {"main_commit": ["known-reds.json"]}}}, "coordinator", "agent",
     {"git_argv": ["discard", "delete", "hooks", "push"], "delete_guard": True, "main_commit": ["docs/", "known-reds.json"],
      "main_merge_ff_only": True}),
    ({"reader": {**NEW, "edit": []}, "builder": {"may_spawn": ["reader"]}}, "builder", "may_spawn", ["reader"]),
    ({"general": {"agent": {"git_argv": ["push"]}}}, "general", "agent", {"git_argv": ["push"]}),
]
WRONG = [  # (what a project adds, what the refusal says)
    ({"builder": {"agent": {"delete_guard": False}}}, "cannot set agent.delete_guard"),
    ({"builder": {"agent": {"own_lane": False, "git_argv": []}}}, "cannot set agent.own_lane"),
    ({"builder": {"reviews": True}}, "cannot set reviews"),
    ({"reviewer": {"unless_level": ["full"]}}, "cannot set unless_level"),
    ({"reviewer": {"edit": [".work/**", "src/**"]}}, "cannot let it edit src/**"),
    ({"builder": {"denny": [BAN]}}, "no key 'denny'"),
    ({"builder": {"deny": BAN}}, "'deny' holds a wrong value"),
    ({"builder": {"deny": [{"shell": "npm ci"}]}}, 'a "why"'),
    ({"builder": {"deny": [{"tool": "x"}]}}, 'a "why"'),
    ({"builder": {"deny": ["npm ci"]}}, "holds 'npm ci'"),
    ({"builder": {"agent": {"git_argv": ["lost"]}}}, "no set lost"),
    ({"builder": {"model": "gpt"}}, "no model gpt"),
    ({"builder": {"brief_tokens": True}}, "'brief_tokens' holds a wrong value"),
    ({"builder": {"may_spawn": ["ghost"]}}, "ghost: in a \"may_spawn\", and in no table"),
    ({"builder": {"may_spawn": ["reviewer"]}}, "reviewer: it is in a \"may_spawn\""),
    ({"builder": 5}, "builder: is no object"),
    ([], "is no object"),
    ({"reader": {**NEW, "agent": {**GUARDED, "git_argv": ["hooks"]}}}, "lacks push"),
    ({"reader": {**NEW, "agent": {"git_argv": ["push"]}}}, "\"agent.delete_guard\" is not true"),
    ({"reader": {"model": "sonnet-5.6"}}, "lacks push"),
    ({"reader": {**NEW, "agent": {**GUARDED, "owner_chat": True}}}, "the owner's own chat"),
    ({"../x": NEW}, "a role's name"),
    ({"boss": {**NEW, "default": True}}, "one role has"),
]


class Table(Project):
    def test_a_project_adds_and_never_loosens(self):
        for add, name, key, want in FINE:
            with self.subTest(add=add):
                self.kit_json(roles=add)
                self.assertEqual(roles.table(self.main)[name][key], want)
        for add, want in WRONG:
            with self.subTest(add=add):
                self.kit_json(roles=add if add else 5)
                for word in ("gen", "check"):
                    code, out, err = self.kit("roles", word)
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn(want, err)
                    self.assertIn(".kit/kit.json", err)
        for add in ({"x": 5}, {"x": {"id": "a/b"}}, {"x": {"id": "b", "rank": 1}}, {"opus-5.6": {"rank": "3"}}):
            with self.subTest(add=add):
                self.kit_json(models=add)
                self.assertIn('needs an "id" and a "rank"', self.kit("roles", "gen")[2])
        self.assertFalse((self.main / ".fake").exists())

    def test_the_guards_read_the_same_table(self):
        for add in [add for add, *_ in FINE] + [{}]:
            with self.subTest(add=add):
                self.kit_json(roles=add)
                code = (f"import {{ guarded }} from {json.dumps((CORE / 'guard/git_guard.mjs').as_uri())}\n"
                        "const t = guarded(...process.argv.slice(1))\nif (t.broken) throw new Error(t.broken)\n"
                        "console.log(JSON.stringify(t.roles))")
                done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", code, "--",
                                       str(CORE / "roles/roles.json"), str(self.main / ".kit/kit.json")], capture_output=True, encoding="utf-8")
                self.assertEqual(done.returncode, 0, done.stderr)
                for name, role in roles.table(self.main).items():
                    seen, agent = json.loads(done.stdout)[name], role["agent"]
                    self.assertEqual((sorted(seen["sets"]), seen["main"], seen["deletes"], seen["reviews"], seen["deny"]), (
                        sorted(agent["git_argv"]), agent.get("main_commit"), agent.get("delete_guard", False),
                        role.get("reviews", False), [x for x in role.get("deny", []) if isinstance(x, dict)]))


class Files(Project):
    def setUp(self):
        super().setUp()
        live = {m["id"]: {"input": m["input"]} for m in common.read(CORE / "roles/models.json")["models"].values()}
        self.world(models=live)

    def files(self, at=None):
        return {p.name: p.read_bytes() for p in ((at or self.main) / ".fake/agents").glob("*")}

    def test_the_same_table_makes_the_same_bytes(self):
        self.assertEqual(self.kit("roles", "gen"), (0, "ROLES 3 written", ""))
        first = self.files()
        self.assertEqual(sorted(first), ["builder.json", "coordinator.json", "reviewer.json"])
        self.assertEqual(self.kit("roles", "gen")[0], 0)
        self.assertEqual(self.files(), first)
        self.assertEqual(self.kit("roles", "check"), (0, "ROLES ok", ""))
        for name, data in first.items():  # as git may check it out on Windows
            (self.main / ".fake/agents" / name).write_bytes(data.replace(b"\n", b"\r\n"))
        self.assertEqual(self.kit("roles", "check")[0], 0)

    def test_check_names_what_is_not_as_made(self):
        self.kit("roles", "gen")
        path = self.main / ".fake/agents/builder.json"
        good = path.read_bytes()
        for data in (good.replace(b"push", b"pull"), good + b"\n", None):
            with self.subTest(data=data and data[-9:]):
                path.unlink() if data is None else path.write_bytes(data)
                code, out, err = self.kit("roles", "check")
                self.assertEqual((code, out), (1, ""))
                self.assertIn(".fake/agents/builder.json", err)
                self.kit("roles", "gen")
        self.kit_json(roles={"reader": NEW})
        self.put(".kit/briefs/reader.md", "You read.\n")
        self.kit("roles", "gen")
        self.kit_json()
        self.put(".fake/agents/theirs.json", "{}")  # the project's own agent
        code, _, err = self.kit("roles", "check")
        self.assertEqual((code, "reader.json" in err, "theirs" in err), (1, True, False))

    def test_a_projects_briefs(self):
        self.kit_json(roles={"reader": {**NEW, "edit": []}})
        self.assertIn("no brief for reader", self.kit("roles", "gen")[2])
        self.put(".kit/briefs/reader.md", "You read. Привет\r\n")
        self.put(".kit/briefs/builder.md", "Run the tests with make.\n")
        self.assertEqual(self.kit("roles", "gen")[1], "ROLES 4 written")
        text = {name: json.loads(data)["text"] for name, data in self.files().items()}
        self.assertTrue(text["reader.json"].startswith("You read. Привет\n\nYou edit no file.\n\n"))
        self.assertIn("\n\nRun the tests with make.\n\n", text["builder.json"])
        shared = text["reader.json"].split("You edit no file.\n\n")[1]
        self.assertTrue(all(x.endswith(shared) for x in text.values()))
        self.assertNotIn("{kit}", shared)
        self.put(".kit/briefs/builder.md", "x" * 9000)
        self.kit("roles", "gen")
        self.assertIn("the brief of builder has", self.kit("roles", "check")[2])

    def test_a_lane_makes_its_files_from_its_own_settings(self):
        self.kit_json(self.lane, roles={"builder": {"deny": [BAN]}})
        os.chdir(self.lane)
        self.assertEqual(self.kit("roles", "gen")[0], 0)
        self.assertIn(b"npm ci", self.files(self.lane)["builder.json"])
        self.assertEqual(self.files(), {})
        self.assertEqual(self.kit("roles", "check")[0], 0)

    def test_the_models_are_those_the_tool_has(self):
        self.kit("roles", "gen")
        live = self.world()["models"]
        opus = common.read(CORE / "roles/models.json")["models"]["opus-5.6"]["id"]
        name = opus.split("/")[1]
        for models, own, code, want in (
                (None, {}, 0, "models not checked"),
                ({**live, opus: {"input": 5}}, {}, 1, "input limit 5, models.json says"),
                ({f"other/{name}": {"input": None}}, {}, 1, f"no {opus}, but other/{name}"),
                ({f"other/{name}": {"input": None}}, {"opus-5.6": {"id": f"other/{name}", "input": None}}, 0, "")):
            with self.subTest(want=want):
                self.world(models=models)
                self.kit_json(models=own)
                got = self.kit("roles", "check")
                self.assertEqual(got[0], code, got)
                self.assertIn(want, got[2])

    def test_with_opencode_itself(self):
        """The real `write_agents`, which needs no server."""
        self.kit_json(engine="opencode", roles={"builder": {"deny": [BAN, "websearch"]}})
        self.assertEqual(self.kit("roles", "gen"), (0, "ROLES 3 written", ""))
        text = (self.main / ".opencode/agents/builder.md").read_text(encoding="utf-8")
        rules = [json.loads(line[4:]) for line in text.splitlines() if line.startswith('  - {')]
        denied = {rule["action"] for rule in rules if (rule["resource"], rule["effect"]) == ("*", "deny")}
        self.assertLessEqual({"question", "websearch", "subagent", "skill"}, denied)
        self.assertNotIn("npm ci", text)  # the guard reads a shell ban from the table, with its reason
        self.assertIn("\n## This role, every turn\n", text)
        with mock.patch.object(opencode, "models", lambda: None):
            self.assertEqual(self.kit("roles", "check")[:2], (0, "ROLES ok"))
            path = self.main / ".opencode/agents/reviewer.md"
            path.write_bytes(path.read_bytes().replace(b"deny", b"allow", 1))
            self.assertIn("agents/reviewer.md", self.kit("roles", "check")[2])