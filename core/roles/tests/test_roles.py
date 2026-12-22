"""roles.py: the table with a project's own part over it, and the agent files made from it."""
import contextlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import common
from engine import fake, opencode
from roles import roles
from world import CORE, Project

NEW = {"model": "sonnet-5.6", "effort": "high", "edit": [".work/**"]}
READ = {**NEW, "edit": []}
BAN = {"shell": "npm ci", "why": "all lanes share node_modules; name the package in report.md"}
UNSEEN = "models not checked: the coding tool gives no list of them"
FINE = [  # (what a project adds, the role, the key, what holds then)
    ({"builder": {"deny": [BAN, "webfetch", "question"]}}, "builder", "deny", ["question", BAN, "webfetch"]),
    ({"builder": {"model": "sonnet-5.6", "effort": "low"}}, "builder", "model", "sonnet-5.6"),
    ({"reader": READ, "reviewer": {"may_spawn": ["reader"]}}, "reviewer", "may_spawn", ["reader"]),
    ({"judge": NEW}, "judge", "edit", [".work/**"]),
]
WRONG = [  # (what a project adds, what the refusal says)
    ({"builder": {"agent": {"delete_guard": False}}}, "cannot set agent.delete_guard"),
    ({"builder": {"agent": {"outward_allow": ["git push"], "main_commit": ["src/"]}}}, "cannot set agent.outward_allow, agent.main_commit"),
    ({"judge": {**NEW, "agent": {"owner_chat": True}}}, "cannot set agent.owner_chat"),
    ({"general": {"agent": {"git_argv": ["push"]}}}, "cannot set agent.git_argv"),
    ({"judge": {**NEW, "agent": {}}}, "cannot set agent:"),
    ({"build": {"deny": [BAN]}}, "the owner's own chat"),
    ({"judge": {**NEW, "on": "checking"}}, "cannot set on"),
    ({"judge": {**NEW, "default": True}}, "cannot set default"),
    ({"builder": {"reviews": True}}, "cannot set reviews"),
    ({"builder": {"brief_tokens": 9000}}, "cannot set brief_tokens"),
    ({"reviewer": {"unless_level": ["full"]}}, "cannot set unless_level"),
    ({"builder": {"edit": ["src/**"]}}, 'take a tool from it with "deny"'),
    ({"judge": {**NEW, "edit": [".work/**", "src/**"]}}, 'both or none'),
    ({"judge": {"model": "sonnet-5.6", "effort": "high"}}, 'both or none'),
    ({"judge": {"edit": []}}, "judge: "),
    ({"judge": {"model": "sonnet-5.6", "edit": []}}, "needs 'effort'"),
    ({"builder": {"denny": [BAN]}}, "no key 'denny'"),
    ({"builder": {"deny": BAN}}, "'deny' holds a wrong value"),
    ({"builder": {"deny": [{"shell": "npm ci"}]}}, 'a "why"'),
    ({"builder": {"deny": [{"shell": "npm ci", "why": " "}]}}, 'a "why"'),
    ({"builder": {"deny": ["npm ci"]}}, "a ban on 'npm ci' does nothing"),
    ({"builder": {"deny": ["websarch"]}}, "websearch"),
    ({"builder": {"deny": ["write"]}}, '"edit" is its name'),
    ({"builder": {"deny": [["edit"]]}}, "does nothing"),
    ({"builder": {"model": "gpt"}}, "no model gpt"),
    ({"builder": {"model": "fable-5.2"}}, "stronger than the kit's opus-5.6"),
    ({"builder": {"effort": True}}, "'effort' holds a wrong value"),
    ({"builder": {"may_spawn": ["ghost"]}}, "names ghost"),
    ({"builder": {"may_spawn": ["builder"]}}, "names builder"),
    ({"reviewer": {"may_spawn": ["builder"]}}, "names builder"),
    ({"reviewer": {"may_spawn": ["judge"]}, "judge": NEW}, "names judge"),
    ({"builder": 5}, "builder: is no object"),
    (5, '"roles" in .kit/kit.json is no object'),
    ({"../x": NEW}, "a role's name"),
    ({"constructor": NEW}, "a role's name"),
    ({"explore": NEW}, "a role's name"),
]
MODELS = [  # (what a project says of the models, what the refusal says)
    ({"x": 5}, "is no object"), ({"x": {"id": "a/b"}}, 'needs a "rank"'), ({"x": {"id": "b", "rank": 1}}, 'needs an "id"'),
    ({"x": {"rank": 1}}, 'needs an "id"'), ({"x": {"id": "a/b", "rank": "3"}}, "'rank' holds"), ({"x": {"id": "a/b", "rnk": 3}}, "no key 'rnk'"),
    ({"fable-5.2": {"rank": 0}}, "cannot set the rank"), ([1], '"models" in .kit/kit.json is no object')]
KIT = [  # a fault in the kit's own files: (file, what is changed there, what the refusal says)
    ("roles.json", lambda r: r["builder"].update(denny=["question"]), "builder: no key 'denny'"),
    ("roles.json", lambda r: r["builder"].update(deny="question"), "builder: 'deny' holds a wrong value"),
    ("roles.json", lambda r: r["builder"].update(deny=[{"shell": "npm ci"}]), 'a "why"'),
    ("roles.json", lambda r: r["reviewer"].pop("deny"), "reviewer: needs 'deny'"),
    ("roles.json", lambda r: r["reviewer"].pop("edit"), 'reviewer: needs "edit"'),
    ("roles.json", lambda r: r["reviewer"].pop("effort"), "reviewer: needs 'effort'"),
    ("roles.json", lambda r: r["builder"]["agent"].update(git_argv=["push", "discrd"]), "no set discrd"),
    ("roles.json", lambda r: r["builder"]["agent"].update(git_argv=["discard"]), "lacks push"),
    ("roles.json", lambda r: r["builder"]["agent"].update(own_lne=True), "no key 'own_lne'"),
    ("roles.json", lambda r: r["builder"]["agent"].update(owner_chat=True), '"agent.owner_chat" is not false'),
    ("roles.json", lambda r: r["builder"]["agent"].pop("main_merge_ff_only"), '"agent.main_merge_ff_only" is not true'),
    ("roles.json", lambda r: r["builder"]["agent"].pop("delete_guard"), '"agent.delete_guard" is not true'),
    ("roles.json", lambda r: r["builder"]["agent"].pop("main_commit"), 'needs "agent.main_commit"'),
    ("roles.json", lambda r: r["builder"].pop("model"), 'builder: "agent.owner_chat" is not true'),
    ("roles.json", lambda r: r["builder"].update(default=True), "one role has"),
    ("roles.json", lambda r: r["builder"].update(may_spawn=["reviewer"]), "names reviewer"),
    ("roles.json", lambda r: r.clear(), "holds no roles"),
    ("roles.json", None, "holds no roles"),
    ("models.json", lambda m: m.update({"opus-5.6": {}}), 'model opus-5.6: needs an "id"'),
    ("models.json", lambda m: m["opus-5.6"].update(rank="1"), "'rank' holds a wrong value"),
    ("models.json", None, "holds no models"),
    ("briefs/shared.md", " \n", "no brief shared.md"),
    ("briefs/shared.md", None, "no brief shared.md"),
    ("briefs/builder.md", None, "no brief builder.md"),
]


class Table(Project):
    def refused(self, want, where):
        for word in ("gen", "check"):
            code, out, err = self.kit("roles", word)
            self.assertEqual((code, out), (1, ""), err)
            self.assertIn(want, err)
            self.assertIn(where, err)
        self.assertFalse((self.main / ".fake").exists())

    def test_a_project_adds_and_opens_nothing(self):
        for add, name, key, want in FINE:
            with self.subTest(add=add):
                self.kit_json(roles=add)
                self.assertEqual(roles.table(self.main)[name][key], want)
        for add, want in WRONG:
            with self.subTest(add=add):
                self.kit_json(roles=add)
                self.refused(want, ".kit/kit.json")
        for add, want in MODELS:
            with self.subTest(add=add):
                self.kit_json(models=add)
                self.refused(want, ".kit/kit.json")

    def test_the_kits_own_files_are_checked_too(self):
        self.put(".kit/briefs/builder.md", "Of the project.\n")
        for file, change, want in KIT:
            with self.subTest(file=file, want=want), self.kits_own(file, change):
                self.refused(want, "the kit")

    @contextlib.contextmanager
    def kits_own(self, file, change):
        """The kit's folder with one file changed: by a function on its rows, to a text, or gone."""
        folder = self.main.parent / "kit's"
        shutil.copytree(CORE / "roles", folder, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        if change is None:
            (folder / file).unlink()
        elif isinstance(change, str):
            self.put(file, change, folder)
        else:
            whole = json.loads((folder / file).read_text(encoding="utf-8"))
            change(whole[Path(file).stem])
            self.put(file, whole, folder)
        with mock.patch.object(roles, "HERE", folder):
            yield
        shutil.rmtree(folder)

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
                    same = lambda bans: {json.dumps(x, sort_keys=True) for x in bans if isinstance(x, dict)}
                    self.assertEqual(same(seen["deny"]), same(role.get("deny", [])))
                    self.assertEqual((sorted(seen["sets"]), seen["main"], seen["deletes"], seen["reviews"]), (
                        sorted(agent["git_argv"]), agent.get("main_commit"), agent["delete_guard"], role.get("reviews", False)))


class Files(Project):
    def setUp(self):
        super().setUp()
        live = {m["id"]: {"input": m["input"], "efforts": ["high", "low"]} for m in common.read(CORE / "roles/models.json")["models"].values()}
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
        text = json.loads(first["coordinator.json"])["text"]
        self.assertIn("\n\nYou may edit only `.work/**`, `docs/**`.\n\n", text)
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
        self.kit_json(roles={"reader": READ})
        self.put(".kit/briefs/reader.md", "You read.\n")
        self.kit("roles", "gen")
        self.commit()
        folder, kept = self.main / ".fake/agents", self.main / ".work/kit/kept"
        made = (folder / "reader.json").read_bytes()
        theirs = ("theirs.json", "notes.txt", "README", "builder.json.bak", ".DS_Store")  # not the kit's
        for name in theirs:
            self.put(f".fake/agents/{name}", "{}")
        self.kit_json()
        for text, copies in ((made, []), (made.replace(b"You read.", b"Mine."), ["reader.json"])):
            with self.subTest(copies=copies):
                (folder / "reader.json").write_bytes(text)
                self.assertEqual(self.kit("roles", "check")[::2], (
                    1, "gate: the agent files of roles that are gone: reader.json; fix: kit roles gen"))
                code, out, _ = self.kit("roles", "gen")
                self.assertEqual((code, "GONE .fake/agents/reader.json" in out.splitlines()), (0, True), out)
                self.assertFalse((folder / "reader.json").exists())
                self.assertEqual([x.name for x in kept.glob("reader*")], copies)
                self.assertEqual({x.name for x in folder.iterdir()} - set(theirs),
                                 {"builder.json", "coordinator.json", "reviewer.json"})
                self.assertEqual(self.kit("roles", "check")[1], "ROLES ok")
        self.assertEqual((kept / "reader.json").read_bytes(), made.replace(b"You read.", b"Mine."))
        with mock.patch.object(common, "write", lambda *_: None), mock.patch.object(fake, "foreign_agents", lambda names: []):
            self.assertEqual(self.kit("roles", "gen")[0], 0)  # `kit status` asks so what gen would write
        self.assertEqual((folder / "theirs.json").read_text(encoding="utf-8"), "{}")

    def test_gen_loses_no_text(self):
        kept, path = self.main / ".work/kit/kept", self.main / ".fake/agents/builder.json"
        self.kit("roles", "gen")
        self.commit()
        made = path.read_text(encoding="utf-8")
        self.kit_json(roles={"builder": {"deny": [BAN]}})
        self.assertEqual(self.kit("roles", "gen")[1], "ROLES 3 written")  # what is committed is not lost
        self.assertFalse(kept.exists())
        for add, copy in (("Привет", "builder.json"), ("Привет", "builder.json"), ("two", "builder-2.json")):
            with self.subTest(add=add):
                path.write_bytes(made.replace('"text": "', f'"text": "{add} ').encode())
                self.assertEqual(self.kit("roles", "gen")[1].splitlines(), [
                    f"KEPT a text that `kit roles gen` did not write: {(kept / copy).as_posix()}", "ROLES 3 written"])
                self.assertIn(add, (kept / copy).read_text(encoding="utf-8"))
                self.assertNotIn(add, path.read_text(encoding="utf-8"))
        self.assertEqual(len(list(kept.iterdir())), 2)

    def test_a_projects_briefs(self):
        self.kit_json(roles={"reader": READ})
        self.assertIn("no brief reader.md", self.kit("roles", "gen")[2])
        self.put(".kit/briefs/reader.md", "You read. Привет\r\n")
        self.put(".kit/briefs/builder.md", "Run the tests with make.\n")
        self.assertEqual(self.kit("roles", "gen")[1], "ROLES 4 written")
        text = {name: json.loads(data)["text"] for name, data in self.files().items()}
        self.assertTrue(text["reader.json"].startswith("You read. Привет\n\nYou edit no file.\n\n"))
        self.assertIn("\n\nRun the tests with make.\n\n", text["builder.json"])
        shared = text["reader.json"].split("You edit no file.\n\n")[1]
        self.assertTrue(all(x.endswith(shared) for x in text.values()))
        self.assertNotIn("{kit}", shared)
        for name, size, fits in (("builder", 9000, False), ("reviewer", 3500, False), ("coordinator", 3500, True)):
            with self.subTest(name=name):  # 1500 tokens for the reviewer, 2500 for the coordinator
                self.kit_json()
                shutil.rmtree(self.main / ".kit/briefs", ignore_errors=True)
                self.put(f".kit/briefs/{name}.md", "x" * size)
                (self.main / ".fake/agents/reader.json").unlink(missing_ok=True)
                self.kit("roles", "gen")
                code, _, err = self.kit("roles", "check")
                self.assertEqual((code, f"the brief of {name} has" in err), (0, False) if fits else (1, True), err)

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
                ({**live, opus: {"input": 5}}, {}, 1, "input limit 5, models.json says"),
                ({f"other/{name}": {"input": None}}, {}, 1, f"no {opus}, but other/{name}"),
                ({f"other/{name}": {"input": None}}, {"opus-5.6": {"id": f"other/{name}", "input": None}}, 0, "")):
            with self.subTest(want=want):
                self.world(models=models)
                self.kit_json(models=own)
                self.kit("roles", "gen")  # the coordinator's file holds the id
                got = self.kit("roles", "check")
                self.assertEqual(got[0], code, got)
                self.assertIn(want, got[2])
        self.kit_json()
        self.kit("roles", "gen")
        for top, models, code, want in (("fable-5.2", live, 0, ""), ("gone", live, 1, "top_model is gone"), (
                "fable-5.2", {k: v for k, v in live.items() if "fable" not in k}, 1, "model fable-5.2: the coding tool has no")):
            with self.subTest(top=top, code=code):
                self.world(models=models)
                self.put(".work/kit/owner.json", {"set": {"top_model": {"value": top, "words": "x", "at": "x"}}})
                got = self.kit("roles", "check")
                self.assertEqual(got[0], code, got)
                self.assertIn(want, got[2])

    def test_an_effort_the_model_has_not(self):
        live = self.world()["models"]
        opus, haiku = (common.read(CORE / "roles/models.json")["models"][x]["id"] for x in ("opus-5.6", "haiku-5.5"))
        plain = {**live, haiku: {**live[haiku], "efforts": ["default"]}}
        typo = ("coordinator: opus-5.6 has no effort 'hihg', only high, low",
                'in .kit/kit.json: "roles": {"coordinator": {"effort": "<one of them>"}}, then kit roles gen')
        for own, models, wrong, unseen in (
                ({"coordinator": {"effort": "hihg"}}, live, typo, None),
                ({"builder": {"model": "haiku-5.5"}}, plain, (
                    "builder: haiku-5.5 has no effort 'high', only default", typo[1].replace("coordinator", "builder")), None),
                ({"builder": {"model": "haiku-5.5", "effort": "default"}}, plain, None, None),
                ({"coordinator": {"effort": "hihg"}}, None, None, UNSEEN),
                ({"coordinator": {"effort": "hihg"}}, {**live, opus: {"input": live[opus]["input"]}}, None,
                 "efforts of opus-5.6 not checked: the coding tool does not list them")):
            with self.subTest(own=own, models=models and len(models)):
                self.world(models=models)
                self.kit_json(roles=own)
                said = f"{wrong[0]}; fix: {wrong[1]}" if wrong else unseen
                code, out, err = self.kit("roles", "gen")
                self.assertEqual((code, out.splitlines()[-1], err), (0, "ROLES 3 written", f"kit: {said}" if said else ""))
                self.assertEqual(self.kit("roles", "check"), (1, "", f"gate: {said}") if wrong else (
                    0, f"ROLES ok, but {unseen}" if unseen else "ROLES ok", ""))

    def test_a_list_that_still_fills_up_is_no_fault(self):
        self.kit("roles", "gen")
        full = self.world()["models"]
        half = {name: {"input": None, "efforts": []} for name in list(full)[:1]}
        for name, lists, want, ends in (  # {from this second on: the list}, and when the check has its answer
                ("full at once", {0: full}, (0, "ROLES ok"), 0),
                ("full after a while", {0: half, 9: full}, (0, "ROLES ok"), 9),
                ("a change starts the wait anew", {0: half, 8: {**half, "x": {}}, 16: full}, (0, "ROLES ok"), 16),
                ("it stands still", {0: half}, (1, ""), 10),
                ("new at each look", {n: {**half, "x": n} for n in range(100)}, (1, ""), 30),
                ("the server goes", {0: half, 3: None}, (0, f"ROLES ok, but {UNSEEN}"), 3)):
            self.clock.now = 0
            with self.subTest(name=name), mock.patch.object(
                    fake, "models", lambda: lists[max(n for n in lists if n <= self.clock.now)]):
                self.assertEqual((self.kit("roles", "check")[:2], self.clock.now), (want, ends))

    def test_only_the_role_nobody_spawns_names_its_model(self):
        ids = {name: one["id"] for name, one in common.read(CORE / "roles/models.json")["models"].items()}
        own = {"coordinator": {"model": "sonnet-5.6", "effort": "low"}, "builder": {"model": "haiku-5.5"}, "judge": NEW}
        self.put(".kit/briefs/judge.md", "You judge.")
        for engine, line in (("opencode", 'model: "%s#%s"'), ("fake", '"model": "%s#%s"')):
            for more, want in (({}, (ids["opus-5.6"], "high")), ({"roles": own}, (ids["sonnet-5.6"], "low")),
                               ({"models": {"opus-5.6": {"id": "other/opus"}}}, ("other/opus", "high"))):
                with self.subTest(engine=engine, own=list(more)), mock.patch.object(opencode, "models", lambda: None):
                    self.kit_json(engine=engine, **more)
                    self.put(".work/kit/owner.json", {})
                    self.assertEqual(self.kit("roles", "gen")[0], 0)
                    files = lambda: {x.stem: x.read_bytes() for x in (self.main / f".{engine}/agents").iterdir()}
                    made = files()
                    said = {name: [x.strip(" ,") for x in text.decode("utf-8").splitlines() if x.lstrip(' "').startswith(("model", "effort"))]
                            for name, text in made.items()}
                    self.assertEqual(said, {**dict.fromkeys(made, []), "coordinator": [line % want]})
                    self.put(".work/kit/owner.json", {"set": {"top_model": {"value": "haiku-5.5", "words": "x", "at": "x"}}})
                    self.kit("roles", "gen")
                    self.assertEqual(files(), made)

    def test_with_opencode_itself(self):
        """The real `write_agents`, which needs no server."""
        self.kit_json(engine="opencode", roles={"builder": {"deny": [BAN, "websearch"]}})
        asks = mock.patch.object(opencode, "models", lambda: None)
        asks.start()
        self.addCleanup(asks.stop)
        self.assertEqual(self.kit("roles", "gen"), (0, "ROLES 3 written", f"kit: {UNSEEN}"))
        text = (self.main / ".opencode/agents/builder.md").read_text(encoding="utf-8")
        rules = [json.loads(line[4:]) for line in text.splitlines() if line.startswith('  - {')]
        denied = {rule["action"] for rule in rules if (rule["resource"], rule["effect"]) == ("*", "deny")}
        self.assertLessEqual({"question", "websearch", "subagent", "skill"}, denied)
        self.assertNotIn("npm ci", text)  # the guard reads a shell ban from the table, with its reason
        self.assertIn("\n## This role, every turn\n", text)
        self.assertEqual(self.kit("roles", "check")[:2], (0, f"ROLES ok, but {UNSEEN}"))
        path = self.main / ".opencode/agents/reviewer.md"
        path.write_bytes(path.read_bytes().replace(b"deny", b"allow", 1))
        self.assertIn("agents/reviewer.md", self.kit("roles", "check")[2])
        torn = path.read_bytes() + b"\xff"
        path.write_bytes(torn)
        self.assertIn("is no UTF-8 text", self.kit("roles", "gen")[2])
        self.assertEqual(path.read_bytes(), torn)
