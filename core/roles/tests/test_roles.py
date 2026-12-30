"""roles.py: the table with a project's own part over it, and the agent files made from it."""
import contextlib
import fnmatch
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import common
from engine import fake, opencode
from roles import roles
from world import CORE, Project, git

NEW = {"model": "sonnet-5.6", "effort": "high", "edit": [".work/**"]}
READ = {**NEW, "edit": []}
BAN = {"shell": "npm ci", "why": "all lanes share node_modules; name the package in report.md"}
MADE = {name for name, role in common.read(CORE / "roles/roles.json")["roles"].items() if "model" in role}  # they get an agent file
WROTE = f"ROLES {len(MADE)} written"
UNSEEN = "models not checked: the coding tool gives no list of them"
FINE = [  # (what a project adds, the role, the key, what holds then)
    ({"builder": {"deny": [BAN, "webfetch", "browser", "question"]}}, "builder", "deny", ["question", BAN, "webfetch", "browser"]),
    *[({"builder": {"deny": [{"shell": shell, "why": "x"}]}}, "builder", "deny", ["question", {"shell": shell, "why": "x"}]) for shell in (
        "git clean -*x*", "python*tools?up.py", "bash * -c", "curl *a=1&b=2*", "python -c *os.system(*", "docker compose down *-v*", "chat *--confirm")],
    ({"builder": {"deny": [{**BAN, "but": ["npm ci --prefix .work/*"]}]}}, "builder", "deny", ["question", {**BAN, "but": ["npm ci --prefix .work/*"]}]),
    ({"builder": {"model": "sonnet-5.6", "effort": "low"}}, "builder", "model", "sonnet-5.6"),
    ({"reader": READ, "reviewer": {"may_spawn": ["reader"]}}, "reviewer", "may_spawn", ["security", "helper", "reader"]),
    ({"judge": NEW}, "judge", "edit", [".work/**"]),
    ({"judge": {**NEW, "color": "#A07cff"}}, "judge", "color", "#A07cff"),
    ({"builder": {"color": "#a07cff"}}, "builder", "color", "#a07cff"),
    ({"judge": NEW, "reviewer": {"may_spawn": ["judge"]}}, "reviewer", "may_spawn", ["security", "helper", "judge"]),
    ({"judge": {**NEW, "when": "a verdict is asked", "gives": "yes or no"}}, "judge", "when", "a verdict is asked"),
    ({"auditor": {"model": "opus-5.6", "his": "2026-01-10"}}, "auditor", "model", "opus-5.6"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "his": "2026-01-10"}}}}, "designer-visuals", "model", "sonnet-5.6"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "effort": "low"}}}}, "designer-visuals", "effort", "low"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "when": "a picture is asked"}}}}, "designer-visuals", "when", "a picture is asked"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6"}}}}, "designer-visuals", "when", None),  # not the line of its plain one
    ({"hand": {"kinds": {"lists": {"model": "haiku-5.5"}}}}, "designer", "may_spawn", ["hand", "hand-lists", "helper"]),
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
    ({"judge": {**NEW, "chat": True}}, "cannot set chat"),
    ({"vibecode-expert": {"kit": ["move"]}}, "cannot set kit"),
    ({"builder": {"reviews": True}}, "cannot set reviews"),
    ({"builder": {"brief_tokens": 9000}}, "cannot set brief_tokens"),
    ({"reviewer": {"unless_level": ["full"]}}, "cannot set unless_level"),
    ({"builder": {"edit": ["src/**"]}}, 'take a tool from it with "deny"'),
    *[({"security": {**NEW, **more}}, "give yours another name") for more in ({}, {"when": "a login is touched", "gives": "a list"})],  # a role of its own from before the kit had one of that name
    ({"judge": {**NEW, "edit": [".work/**", "src/**"]}}, 'is a list, of ".work/**"'),
    ({"judge": {"model": "sonnet-5.6", "effort": "high"}}, 'is a list, of ".work/**"'),
    ({"judge": {"edit": []}}, "judge: "),
    ({"judge": {"model": "sonnet-5.6", "edit": []}}, "needs 'effort'"),
    ({"builder": {"denny": [BAN]}}, "no key 'denny'"),
    ({"builder": {"deny": BAN}}, "'deny' holds a wrong value"),
    ({"builder": {"deny": [{"shell": "npm ci"}]}}, 'a "why"'),
    ({"builder": {"deny": [{"shell": "npm ci", "why": " "}]}}, 'a "why"'),
    *[({"builder": {"deny": [{"shell": shell, "why": "x"}]}}, says) for shell, says in (
        ("*", "names no program"), ("?* -c", "names no program"), ("-c", "can never fit"), ("*-c x", "can never fit"), ("npm ci; ls", "can never fit, for 'ci;'"),
        ("bash|sh -c", "can never fit"), ("git commit -m 'x' *", "can never fit"))],
    *[({"builder": {"deny": [{**BAN, "but": but}]}}, says) for but, says in (([], 'a "why"'), ("npm ci x", 'a "why"'), ([" "], 'a "why"'), (["* x"], "names no program"), (["npm ci; ls"], "can never fit"))],
    ({"builder": {"deny": ["npm ci"]}}, "a ban on 'npm ci' does nothing"),
    ({"builder": {"deny": ["websarch"]}}, "websearch"),
    ({"builder": {"deny": ["write"]}}, '"edit" is its name'),
    ({"builder": {"deny": [["edit"]]}}, "does nothing"),
    ({"builder": {"model": "gpt"}}, "no model gpt"),
    ({"builder": {"model": "fable-5.2"}}, "stronger than the kit's opus-5.6"),
    ({"builder": {"effort": True}}, "'effort' holds a wrong value"),
    ({"builder": {"color": "red"}}, "builder: \"color\" is #rrggbb, not 'red'"),
    ({"judge": {**NEW, "color": "#a07cff\n"}}, 'judge: "color" is #rrggbb'),
    ({"judge": {**NEW, "color": 5}}, "judge: 'color' holds a wrong value"),
    ({"build": {"color": "#a07cff"}}, "the owner's own chat"),
    ({"judge": {**NEW, "starts": "asked"}}, "cannot set starts"),
    ({"judge": {**NEW, "with": ["x.md"]}}, "cannot set with"),
    ({"judge": {**NEW, "skills": ["x"]}}, "cannot set skills"),
    ({"judge": {**NEW, "when": 5}}, "judge: 'when' holds a wrong value"),
    ({"judge": {**NEW, "gives": " "}}, "judge: 'gives' holds a wrong value"),
    ({"designer": {"when": "always"}}, "cannot set when"),
    ({"product": {"gives": "nothing"}}, "cannot set gives"),
    ({"auditor": {"model": "opus-5.6"}}, "stronger than the kit's sonnet-5.6: only the owner's word allows it, and on it the coordinator runs `kit owner role auditor opus-5.6 --words"),
    ({"auditor": {"kinds": {"deep": {"model": "opus-5.6"}}}}, "`kit owner role auditor opus-5.6 --kind deep --words"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "edit": []}}}}, "kind visuals: no key 'edit'"),
    ({"designer": {"kinds": {"visuals": {"effort": "low"}}}}, "kind visuals: needs a 'model'"),
    ({"designer": {"kinds": {"visuals": 5}}}, "kind visuals: is no object"),
    ({"designer": {"kinds": {"other": {"model": "sonnet-5.6"}}}}, "a kind is small letters"),
    ({"designer": {"kinds": {"a-b": {"model": "sonnet-5.6"}}}}, "a kind is small letters"),
    ({"designer": {"kinds": {"visuals": {"model": "gpt"}}}}, "designer: no model gpt"),
    ({"designer": {"kinds": {"visuals": {"model": "sonnet-5.6"}}}, "designer-visuals": NEW}, "a role has this name already"),
    ({"coordinator": {"kinds": {"fast": {"model": "sonnet-5.6"}}}}, "a kind of the owner's first session"),
    ({"reviewer": {"may_spawn": ["coordinator"]}}, "names coordinator"),
    ({"builder": {"may_spawn": ["reviewer"]}}, "names reviewer"),
    ({"builder": {"may_spawn": ["ghost"]}}, "names ghost"),
    ({"builder": {"may_spawn": ["builder"]}}, "names builder"),
    ({"reviewer": {"may_spawn": ["builder"]}}, "names builder"),
    ({"builder": 5}, "builder: is no object"),
    (5, '"roles" in .kit/kit.json is no object'),
    ({"../x": NEW}, "a role's name"),
    ({"constructor": NEW}, "a role's name"),
    ({"explore": NEW}, "a role's name"),
]
MODELS = [  # (what a project says of the models, what the refusal says)
    ({"x": 5}, "is no object"), ({"x": {"id": "a/b"}}, 'needs a "rank"'), ({"x": {"id": "b", "rank": 1}}, 'needs an "id"'),
    ({"x": {"rank": 1}}, 'needs an "id"'), ({"x": {"id": "a/b", "rank": "3"}}, "'rank' holds"), ({"x": {"id": "a/b", "rnk": 3}}, "no key 'rnk'"),
    ({"fable-5.2": {"rank": 0}}, "cannot set the rank"), ({"mine": {"id": "claude-agent/haiku", "rank": 3}}, "cannot set the rank"), ([1], '"models" in .kit/kit.json is no object')]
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
    ("roles.json", lambda r: r["vibecode-expert"].update(edit=[".work/**", "src/**"]), '"chat" needs an "edit"'),
    ("roles.json", lambda r: r["helper"].pop("edit"), 'helper: needs "edit"'),
    ("roles.json", lambda r: r["hand"].update(edit=[".work/**", "src/**"]), "names hand"),
    ("roles.json", lambda r: r["product"].update(starts="never"), '"starts" is "asked" or not there'),
    ("roles.json", lambda r: r["designer"].update({"with": "design/how.md"}), "'with' holds a wrong value"),
    ("roles.json", lambda r: r["designer"].update(skills="x"), "'skills' holds a wrong value"),
    ("roles.json", lambda r: r["designer"].update({"with": ["design/gone.md"]}), "no design/gone.md, which the prompt of designer takes in"),
    ("briefs/helper-use.md", None, "no brief helper-use.md"),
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
                self.assertEqual(roles.table(self.main)[name].get(key), want)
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
        shutil.copytree(CORE / "design", folder.parent / "design", dirs_exist_ok=True)
        with mock.patch.object(roles, "HERE", folder):
            yield
        shutil.rmtree(folder)

    def guards(self, want=0):
        """The table as the guards read it, or with `want` 1 why they cannot."""
        code = (f"import {{ guarded }} from {json.dumps((CORE / 'guard/git_guard.mjs').as_uri())}\n"
                "const t = guarded(...process.argv.slice(1))\nif (t.broken) throw new Error(t.broken)\n"
                "console.log(JSON.stringify(t.roles))")
        done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", code, "--",
                               str(CORE / "roles/roles.json"), str(self.main / ".kit/kit.json")], capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, want, done.stderr)
        return done.stderr if want else done.stdout

    def test_the_docs_stand_where_the_project_says(self):
        for said, edit, commits in (("site/notes", [".work/**", "site/notes/**"], ["site/notes/"]), (".work/docs/", [".work/**", ".work/docs/**"], [])):
            with self.subTest(said=said):
                self.kit_json(docs_folder=said, roles={"scribe": {**NEW, "edit": ["docs/**"]}})
                table = roles.table(self.main)
                self.assertEqual([(table[name]["edit"], table[name]["agent"]["main_commit"]) for name in ("product", "coordinator")], [(edit, commits)] * 2)
                self.assertEqual((table["scribe"]["edit"], table["scribe"]["agent"]["main_commit"]), (edit[1:], []))
        for said in (".", "../x", "./.git/docs", "a/.GIT./x", ".kit", ".opencode/agents", "tools/kit", "tools", ".work/kit/x", 5):
            with self.subTest(said=said):
                self.kit_json(docs_folder=said)
                self.refused("no folder inside the project", "docs_folder")
                self.assertIn("docs_folder", self.guards(want=1))

    def test_the_guards_read_the_same_table(self):
        for add, *more in [(add,) for add, *_ in FINE] + [({},)] + [({}, at) for at in ("site/notes/", "./docs", ".work/docs/", ".\\.WORK\\docs", "a\\b")]:
            with self.subTest(add=add, docs=more):
                self.kit_json(roles=add, **({"docs_folder": more[0]} if more else {}))
                said, table = json.loads(self.guards()), roles.table(self.main)
                self.assertEqual(set(said), set(table))
                for name, role in table.items():
                    seen, agent = said[name], role["agent"]
                    same = lambda bans: {json.dumps(x, sort_keys=True) for x in bans if isinstance(x, dict)}
                    self.assertEqual((same(seen["deny"]), seen.get("kit")), (same(role.get("deny", [])), role.get("kit")))
                    self.assertEqual((sorted(seen["sets"]), seen["main"], seen["deletes"], seen["reviews"]), (
                        sorted(agent["git_argv"]), agent.get("main_commit"), agent["delete_guard"], role.get("reviews", False)))


class Files(Project):
    kits_own = Table.kits_own

    def setUp(self):
        super().setUp()
        live = {m["id"]: {"input": m["input"], "efforts": ["high", "low", "medium"]} for m in common.read(CORE / "roles/models.json")["models"].values()}
        self.world(models=live)

    def files(self, at=None):
        return {p.name: p.read_bytes() for p in ((at or self.main) / ".fake/agents").glob("*")}

    def test_the_same_table_makes_the_same_bytes(self):
        self.assertEqual(self.kit("roles", "gen"), (0, WROTE, ""))
        first = self.files()
        self.assertEqual(set(first), {f"{name}.json" for name in MADE})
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
                                 {f"{name}.json" for name in MADE})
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
        self.assertEqual(self.kit("roles", "gen")[1], WROTE)  # what is committed is not lost
        self.assertFalse(kept.exists())
        for add, copy in (("Привет", "builder.json"), ("Привет", "builder.json"), ("zwei-2", "builder-2.json")):
            with self.subTest(add=add):
                path.write_bytes(made.replace('"text": "', f'"text": "{add} ').encode())
                self.assertEqual(self.kit("roles", "gen")[1].splitlines(), [
                    f"KEPT a text that `kit roles gen` did not write: {(kept / copy).as_posix()}", WROTE])
                self.assertIn(add, (kept / copy).read_text(encoding="utf-8"))
                self.assertNotIn(add, path.read_text(encoding="utf-8"))
        self.assertEqual(len(list(kept.iterdir())), 2)

    def test_a_projects_briefs(self):
        kits = common.read(CORE / "roles/roles.json")["roles"]
        self.kit_json(roles={"reader": READ})
        self.assertIn("no brief reader.md", self.kit("roles", "gen")[2])
        self.put(".kit/briefs/reader.md", "You read. Привет\r\n")
        self.put(".kit/briefs/builder.md", "Run the tests with make.\n")
        self.assertEqual(self.kit("roles", "gen")[1], f"ROLES {len(MADE) + 1} written")
        self.kit_json(roles={"reader": READ}, let_in=["news", "a*"])
        self.assertIn("'a*' in `let_in` is no name", self.kit("roles", "gen")[2])
        self.kit_json(roles={"reader": READ}, let_in=["https://cdn.example/blue-otter/p.js"])
        said = self.kit("roles", "gen")[2]
        self.assertIn("a web address at cdn.example in `let_in` is no name", said)
        self.assertNotIn("blue-otter", said, "a part of an address may be a key, and this goes into a chat")
        self.kit_json(roles={"reader": READ})
        text = {name: json.loads(data)["text"] for name, data in self.files().items()}
        self.assertTrue(text["reader.json"].startswith("You read. Привет\n\nYou edit no file.\n\n"))
        self.assertIn("\n\n## In this project\n\nRun the tests with make.\n\n## Your cheap reader", text["builder.json"])
        self.assertNotIn("## Your cheap reader", text["reader.json"] + text["helper.json"])  # they may start none
        self.assertEqual([name for name in text if "# The mistakes" in text[name] or (CORE / "design/mistakes.md").read_text(encoding="utf-8")[:60] in text[name]], ["designer.json"])
        shared = text["reader.json"].split("You edit no file.\n\n")[1]
        parts = re.findall(r"(?m)^### (.+)$", shared)
        self.assertEqual(sorted({part for x in kits.values() for part in x.get("shared", [])} - set(parts)), [])
        for name, x in text.items():
            took = kits.get(name[:-5], {}).get("shared", parts)  # all of them where the table names none, as for a project's own role
            self.assertEqual({part: len(re.findall(rf"(?m)^### {re.escape(part)}$", x)) for part in parts}, {part: int(part in took) for part in parts}, name)
        self.assertEqual([name for name, x in text.items() if not x.endswith(shared)], ["helper.json"])
        self.assertNotIn("{kit}", shared)
        self.kit_json()
        (self.main / ".kit/briefs/reader.md").unlink()
        long = ".kit/briefs/builder.md has 2000 tokens, more than 1500"
        for size, want in ((8000, long), (6000, "")):  # the project's own part: said, never refused, and not counted as the kit's
            with self.subTest(size=size):
                self.put(".kit/briefs/builder.md", "x" * size)
                self.kit("roles", "gen")
                code, _, err = self.kit("roles", "check")
                self.assertEqual((code, long in err), (0, bool(want)), err)
        with self.kits_own("briefs/shared.md", (CORE / "roles/briefs/shared.md").read_text(encoding="utf-8").replace("### The shell\n", "### The shells\n")):
            self.assertRegex(self.kit("roles", "gen")[2], r'shared\.md has no part "The shell", which the prompt of [a-z-]+ takes in')
        for file in ("briefs/reviewer.md", "briefs/helper-use.md"):  # the kit's own part
            with self.subTest(file=file), self.kits_own(file, "x" * 24000):
                self.kit("roles", "gen")
                code, _, err = self.kit("roles", "check")
                self.assertEqual(code, 0)  # said, never refused
                self.assertRegex(err, r"the brief of \w+ has \d+ tokens, more than \d+\. A warning, no wall: `brief_tokens` in \S+ moves only on the owner's word; never shorten a sentence for it")

    def test_the_coordinator_reads_who_is_there(self):
        self.put(".kit/briefs/judge.md", "You judge.")
        self.put(".kit/briefs/scout.md", "You look.")
        says = {**NEW, "when": "a verdict | is asked", "gives": "yes or no"}
        self.kit_json(roles={"judge": says, "scout": {**says, "kinds": {"far": {"model": "sonnet-5.6"}}}, "coordinator": {"may_spawn": ["judge"]},
                             "designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "his": "2026-01-10"}}}})
        self.assertEqual(self.kit("roles", "gen")[0], 0)
        text = {name: json.loads(data)["text"] for name, data in self.files().items()}
        rows = {line.split("`")[1]: line for line in text["coordinator.json"].partition("## The roles you may start")[2].splitlines() if line.startswith("| `")}
        self.assertEqual(set(rows), MADE - {"coordinator", "builder", "reviewer"} | {"judge", "scout", "scout-far", "designer-visuals"})
        for name, want in (("judge", "| a verdict / is asked | yes or no | `subagent` |"), ("scout", "| `kit spawn`, with a line `Kind: other`"), ("scout-far", "the part of `scout`'s work that is `far`, on sonnet-5.6 | yes or no | `kit spawn` |"), ("product", "`Asked:`"),
                           ("designer", "`Kind: other`"), ("designer-visuals", "the part of `designer`'s work that is `visuals`, on sonnet-5.6"),
                           ("helper", "| a big read with a small answer |")):
            with self.subTest(name=name):
                self.assertIn(want, rows[name])
        self.assertEqual([name for name in text if "## The roles you may start" in text[name]], ["coordinator.json"])
        self.assertEqual(text["designer-visuals.json"], text["designer.json"])  # the same role, but for its model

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
        name, rest = opus.split("/")[1], {key: one for key, one in live.items() if key != opus}
        for models, own, code, want in (
                ({**live, opus: {"input": 5}}, {}, 1, "input limit 5, models.json says"),
                ({**rest, f"other/{name}": {"input": None}}, {}, 1, f"no {opus}, but other/{name}"),
                ({**rest, f"other/{name}": {"input": None}}, {"opus-5.6": {"id": f"other/{name}", "input": None}}, 0, "")):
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

    def test_a_job_may_change_the_size_of_a_chat(self):
        live = self.world()["models"]
        opus = common.read(CORE / "roles/models.json")["models"]["opus-5.6"]["id"]
        size, less = live[opus]["input"], {key: one for key, one in live.items() if key != opus}
        for own, models, in_job, in_main, want in (
                ({"models": {"opus-5.6": {"input": size + 1}}}, live, 0, 1, f"model opus-5.6: input limit {size}, models.json says {size + 1}"),
                ({"models": {"opus-5.6": {"input": size - 1}}}, live, 0, 1, f"model opus-5.6: input limit {size}, models.json says {size - 1}"),
                ({"models": {"opus-5.6": {"input": None}}}, live, 0, 1, f"model opus-5.6: input limit {size}, models.json says None"),
                ({"models": {"opus-5.6": {"input": size + 1}}}, less, 1, 1, f"the coding tool has no {opus}"),
                ({"models": {"opus-5.6": {"input": size + 1}}, "roles": {"coordinator": {"effort": "hihg"}}}, live, 1, 1, "opus-5.6 has no effort 'hihg'"),
                ({}, live, 0, 0, "")):
            for top, code in ((self.lane, in_job), (self.main, in_main)):
                with self.subTest(want=want, top=top.name):
                    self.world(models=models)
                    self.kit_json(top, **own)
                    os.chdir(top)
                    made = self.kit("roles", "gen")
                    self.assertEqual(made[0], 0, made)
                    self.assertIn(want, made[2])
                    got = self.kit("roles", "check")
                    self.assertEqual(got[0], code, got)
                    self.assertIn(want, got[1] + got[2])
                    self.assertEqual("correct the number" in made[2], f"input limit {size}" in made[2] and top == self.main, made)

    def test_an_effort_the_model_has_not(self):
        live = self.world()["models"]
        opus, haiku = (common.read(CORE / "roles/models.json")["models"][x]["id"] for x in ("opus-5.6", "haiku-5.5"))
        plain = {**live, haiku: {**live[haiku], "efforts": ["default", "low"]}}
        typo = ("coordinator: opus-5.6 has no effort 'hihg', only high, low, medium",
                'in .kit/kit.json: "roles": {"coordinator": {"effort": "<one of them>"}}, then kit roles gen')
        for own, models, wrong, unseen in (
                ({"coordinator": {"effort": "hihg"}}, live, typo, None),
                ({"builder": {"model": "haiku-5.5"}}, plain, (
                    "builder: haiku-5.5 has no effort 'high', only default, low", typo[1].replace("coordinator", "builder")), None),
                ({"builder": {"model": "haiku-5.5", "effort": "default"}}, plain, None, None),
                ({"coordinator": {"effort": "hihg"}}, None, None, UNSEEN),
                ({"coordinator": {"effort": "hihg"}}, {**live, opus: {"input": live[opus]["input"]}}, None,
                 "efforts of opus-5.6 not checked: the coding tool does not list them")):
            with self.subTest(own=own, models=models and len(models)):
                self.world(models=models)
                self.kit_json(roles=own)
                said = f"{wrong[0]}; fix: {wrong[1]}" if wrong else unseen
                code, out, err = self.kit("roles", "gen")
                self.assertEqual((code, out.splitlines()[-1], err), (0, WROTE, f"kit: {said}" if said else ""))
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

    def test_each_role_names_its_model(self):
        kits = common.read(CORE / "roles/roles.json")["roles"]
        ids = {name: one["id"] for name, one in common.read(CORE / "roles/models.json")["models"].items()}
        own = {"coordinator": {"model": "sonnet-5.6", "effort": "low"}, "builder": {"model": "haiku-5.5", "may_spawn": ["judge"]}, "judge": {**NEW, "edit": []}}
        self.put(".kit/briefs/judge.md", "You judge.")
        for engine, line in (("opencode", 'model: "%s#%s"'), ("fake", '"model": "%s#%s"')):
            for more, want, builder in (({}, (ids["opus-5.6"], "high"), None), ({"roles": own}, (ids["sonnet-5.6"], "low"), (ids["haiku-5.5"], "high")),
                                        ({"models": {"opus-5.6": {"id": "other/opus"}}}, ("other/opus", "high"), None)):
                with self.subTest(engine=engine, own=list(more)), mock.patch.multiple(opencode, models=lambda: None, depth=lambda: None, refuse_from_temp=lambda: None):
                    self.kit_json(engine=engine, **more)
                    self.put(".work/kit/owner.json", {})
                    self.assertEqual(self.kit("roles", "gen")[0], 0)
                    files = lambda: {x.stem: x.read_bytes() for x in (self.main / f".{engine}/agents").iterdir()}
                    made = files()
                    said = {name: [x.strip(" ,") for x in text.decode("utf-8").splitlines() if x.lstrip(' "').startswith(("model:", 'model"', "effort:", 'effort"'))]
                            for name, text in made.items()}
                    now = {**ids, **{name: one["id"] for name, one in more.get("models", {}).items()}}
                    self.assertEqual(said, {**{name: [line % (now[kits[name]["model"]], kits[name]["effort"])] for name in MADE},
                                            **({"judge": [line % (ids["sonnet-5.6"], "high")]} if builder else {}),
                                            "coordinator": [line % want], "builder": [line % (builder or want)]})
                    self.put(".work/kit/owner.json", {"set": {"top_model": {"value": "haiku-5.5", "words": "x", "at": "x"}}})
                    self.kit("roles", "gen")
                    self.assertEqual(files(), made)

    def test_with_opencode_itself(self):
        """The real `write_agents`, which needs no server."""
        self.kit_json(engine="opencode", roles={"builder": {"deny": [BAN, "websearch"]}, "judge": {**NEW, "when": "a verdict is asked", "gives": "yes or no"}})
        self.put(".kit/briefs/judge.md", "You judge.")
        asks = mock.patch.multiple(opencode, models=lambda: None, depth=lambda: None, refuse_from_temp=lambda: None)
        asks.start()
        self.addCleanup(asks.stop)
        self.assertEqual(self.kit("roles", "gen"), (0, f"ROLES {len(MADE) + 1} written", f"kit: {UNSEEN}"))
        made = {path.stem: [json.loads(x[4:]) for x in path.read_text(encoding="utf-8").splitlines() if x.startswith("  - {")] for path in (self.main / ".opencode/agents").iterdir()}
        self.assertEqual(set(made), {*MADE, "judge"})
        for name, rules in made.items():  # nobody may be there to answer, and a pop-up holds the turn until somebody does
            with self.subTest(name):
                self.assertEqual([x["effect"] for x in rules if fnmatch.fnmatchcase("question", x["action"])][-1], "deny")
                self.assertNotIn("ask", [x["effect"] for x in rules])
        for name, color in (("coordinator", "#d7a657"), ("builder", "#3ddc84"), ("reviewer", "#ff6b6b")):
            text = (self.main / f".opencode/agents/{name}.md").read_text(encoding="utf-8")
            self.assertIn(f'\ncolor: "{color}"\n', text.partition("\n---\n")[0])
        text = (self.main / ".opencode/agents/builder.md").read_text(encoding="utf-8")
        rules = [json.loads(line[4:]) for line in text.splitlines() if line.startswith('  - {')]
        denied = {rule["action"] for rule in rules if (rule["resource"], rule["effect"]) == ("*", "deny")}
        self.assertLessEqual({"question", "websearch", "subagent", "skill"}, denied)
        self.assertNotIn("npm ci", text)  # the guard reads a shell ban from the table, with its reason
        self.assertIn("\n## This role, every turn\n", text)
        text = (self.main / ".opencode/agents/helper.md").read_text(encoding="utf-8")
        rules = [json.loads(line[4:]) for line in text.splitlines() if line.startswith("  - {")]
        last = lambda tool: [(x["resource"], x["effect"]) for x in rules if fnmatch.fnmatchcase(tool, x["action"])][-1]
        self.assertEqual({tool: last(tool) for tool in ("webfetch", "websearch", "browser", "artifact_publish", "grep")}, {
            **dict.fromkeys(("webfetch", "websearch", "browser", "artifact_publish"), ("*", "deny")), "grep": ("*", "allow")})  # what fools it goes nowhere
        self.assertEqual(self.kit("roles", "check")[:2], (0, f"ROLES ok, but {UNSEEN}"))
        path = self.main / ".opencode/agents/reviewer.md"
        path.write_bytes(path.read_bytes().replace(b"deny", b"allow", 1))
        self.assertIn("agents/reviewer.md", self.kit("roles", "check")[2])
        torn = path.read_bytes() + b"\xff"
        path.write_bytes(torn)
        self.assertIn("is no UTF-8 text", self.kit("roles", "gen")[2])
        self.assertEqual(path.read_bytes(), torn)

    def test_the_owner_opens_a_chat_with_each_role(self):
        """A `subagent` stands in no list of agents. The word opens nothing else: without it the file differs in that line alone."""
        table = {name: role for name, role in roles.table(self.main).items() if "model" in role}
        made = lambda roles_: {path: (self.main / path).read_text(encoding="utf-8").splitlines() for path in opencode.write_agents(roles_) if path.endswith(".md")}
        word, none = made(table), made({name: {**role, "chat": False} for name, role in table.items()})
        self.assertEqual({path: lines[2] for path, lines in word.items() if lines[2] not in ("mode: primary", "mode: all")}, {})
        for path, lines in word.items():
            with self.subTest(path):
                self.assertEqual([x for x in zip(lines, none[path], strict=True) if x[0] != x[1]], [("mode: all", "mode: subagent")] * (lines[2] == "mode: all"))
        self.assertIn('  - {"action": "edit", "resource": "*", "effect": "deny"}', word[".opencode/agents/helper.md"])

    def test_three_levels_of_children(self):
        self.kit("roles", "gen")
        self.commit()
        for deep, want in ((3, ""), (2, "2 deep, and the pregroomer's helper is the 3rd; fix: the coordinator runs kit roles depth"), (None, "")):
            self.world(depth=deep)
            for what in ("gen", "check"):
                with self.subTest(deep=deep, what=what):
                    code, _, err = self.kit("roles", what)
                    self.assertEqual((code, bool(err)), (0, bool(want)))
                    self.assertIn(want, err)
        self.world(depth=2)
        self.assertEqual([self.kit("roles", "depth")[1] for _ in range(2)], ["DEPTH 3, written into .fake/settings.json", "DEPTH 3 held already"])
        self.assertEqual((git(self.main, "status", "--porcelain"), git(self.main, "log", "-1", "--format=%s")), ("", "Let a child start a child, three levels deep."))
        os.chdir(self.lane)
        self.assertIn("is not on main", self.kit("roles", "depth")[2])


class Near(Project):
    A, B, H = "claude-agent/claude-", "anthropic/claude-", "hub/"
    LIVE = {  # {id: (the model behind it, its price where it is paid by use)}, as a real OpenCode lists them; its own prices in `hub`
        "claude-agent/opus-350k": ("claude-opus-5-6",), "claude-agent/opus": ("claude-opus-5-6",), A + "opus-4-8": (), A + "opus-5": (), A + "opus-5-fast": (),
        A + "sonnet-5": (), A + "sonnet-4-6": (), A + "fable-5": (), A + "haiku-4-5-20251001": (),
        B + "opus-5": ("", 5, 25), B + "opus-5-5": ("", 4, 20), B + "opus-5-5-fast": ("claude-opus-5-5", 4, 20), B + "opus-6": ("", 4, 20), B + "opus-5-7-fast": ("claude-opus-5-7", 4, 20),
        B + "sonnet-5-6": ("", 2, 10),
        H + "Qwen/Qwen3-30B-A3B": ("", 0.01, 0.1), H + "deep/Deep-V4-Flash-1214": ("", 0.02, 0.1), H + "deep/Deep-V4.1-Flash": ("", 0.02, 0.1),
        H + "deep/Off": ("deep/Deep-V4.1-Flash-1015", 0.02, 0.1),  # the very model, switched off
        H + "ink/Inkling-2-Small": ("", 0.01, 0.1), H + "ink/Secret-1": (), H + "ink/Tier-1": ("", 1, 5, 9), "local/running": ()}

    def test_what_is_nearest(self):
        A, B, H, cheap = self.A, self.B, self.H, {"in": 0.02, "out": 0.15}
        for want, spare, top, gone, got in (
                ("opus-5.6", None, None, "", ("claude-agent/opus", 0)),                      # itself, with its own input limit
                ("opus-5.6", None, None, "/opus", (A + "opus-5", 25)),                       # not `-fast`, which costs the double
                ("sonnet-5.6", None, None, "", (A + "sonnet-5", 0)),
                ("fable-5.2", "opus-5.6", None, "", (A + "fable-5", 25)),                    # nearer than the role's own
                ("fable-5.2", "sonnet-5.6", None, "fable", None),                            # Sonnet is gone too
                ("haiku-5.5", "opus-5.6", None, "", None),                                   # ten times as much; Opus is stronger
                (B + "opus-5-6", None, None, "opus-6", (B + "opus-5-5", 0)),                       # not `5-7-fast`, though newer
                (B + "opus-5-6", None, None, "", (B + "opus-5-5", 0)),                       # `opus-6` is there and may be stronger
                (B + "opus-5-6", None, None, "opus-5-5", None),                              # only a newer one is left
                (B + "opus-5-6", None, "mine", "", (B + "opus-5-5", 0)),                     # a newer one may be over his `top_model`
                (B + "opus-5-6", None, "mine", "opus-5-5", None),                            # paid by use: not even 25 % more
                (B + "opus-5-6", "cheap", None, "claude-opus", (B + "sonnet-5-6", 0)),       # the role's own, when it is weaker
                (B + "old-opus-1", "strong", None, "", None),                                # not one stronger than what was asked for
                (H + "Qwen/Qwen4-35B-A3B", None, None, "", None),                            # another size
                (H + "deep/Deep-V4.1-Flash-1015", None, None, "", (H + "deep/Deep-V4.1-Flash", 0)),  # a date is no version
                (H + "ink/Inkling-2-Mini", None, None, "", None),
                (H + "ink/Secret-2", None, None, "", None),                                  # nobody knows its price
                (H + "ink/Tier-2", None, None, "", None),                                    # dearer from some length on
                ("local/other", None, None, "", None)):
            with self.subTest(want=want, gone=gone, top=top):
                known = {**roles.models(self.main), "cheap": {"id": B + "sonnet-5-6", "rank": 2}, "strong": {"id": B + "opus-6", "rank": 4}}
                price = {"in": 4, "out": 20} if "opus" in want else {"in": 1, "out": 5} if "Tier" in want else cheap
                known["mine"] = {"id": want, "rank": 3, "input": None, "price": price}
                live = {k: {"input": 357143 if k == "claude-agent/opus" else 1, "efforts": ["high"], "on": "4-6" not in k and k[-3:] != "Off", "real": x[0] if x and x[0] else k.partition("/")[2],
                            "price": [{"input": x[1], "output": x[2]}, *({"input": y, "output": y} for y in x[3:])] if x[1:] else None}
                        for k, x in self.LIVE.items() if not gone or gone not in k}
                self.put(".work/kit/owner.json", {"set": {"top_model": {"value": top, "words": "x", "at": "x"}} if top else {}})
                self.assertEqual(roles.near(want if want in known else "mine", spare, "high", known, live), got)
                self.assertIsNone(roles.near(want if want in known else "mine", spare, "low", known, live))
