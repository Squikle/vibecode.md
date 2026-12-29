"""`model-there.js`: a table of chats, and what OpenCode would send them to. The coding tool here is a stand-in; that the real
one asks the hook at every turn, and sends nothing when it throws, is in `core/engine/tests/by_hand.py`."""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE, TABLE

RUN = r"""import { join } from "node:path"
const { plugin } = await import(process.argv[2])
const [root, text] = process.argv.slice(3), c = JSON.parse(text)
const model = (id) => (id ? { providerID: id.split("/")[0], id: id.split("/")[1] } : undefined)
const need = (x) => { if (x === null) throw new Error("away"); return x }
let hook
const told = []
await plugin({ root, kit: join(root, "kit/") }).setup({
  session: { hook: async (name, f) => { if (name === "experimental.model.resolve") hook = f },
    get: async () => ({ id: "ses_1", agent: c.agent, model: model(c.chosen) }), synthetic: async (m) => { told.push(m) } },
  agent: { list: async () => ({ data: Object.entries(c.files ?? {}).map(([id, m]) => ({ id, model: model(m),
    description: c.says ?? (["poet", "build"].includes(id) ? "x" : `The ${id} of the kit`) })) }) },
  model: { list: async () => need(c.has).map((x) => ({ ...model(x), settings: { baseURL: c.at } })) } })
try {
  for (const _ of [1, 2]) await hook({ sessionID: c.sid ?? "ses_1", agent: c.kind ? c.kind : c.agent, kind: c.kind ?? "primary", model: model(c.got) })
  console.log(["sent", ...told.map((m) => `${m.resume} ${/^msg_kit\w{24}$/.test(m.id)} ${m.text}`)].join("\n"))
} catch (e) { console.log(e.message) }"""
OPUS, SONNET, FREE, MINE = "claude-agent/claude-opus-5-6", "claude-agent/claude-sonnet-5-6", "opencode/free", "openai/gpt-x"
OTHER = "claude-agent/x"
FILES = {"coordinator": OPUS}  # the kit names a model in the file of the first agent alone
GONE, HERE, TORN = f"does not have `{OPUS}`", "names the provider `opencode`", "cannot be read"
MAPPED = {"models": {"opus-5.6": {"id": MINE}}}
OWN = {"roles": {"painter": {"model": "sonnet-5.6", "effort": "high"}}}
AS_PAINTER = {"files": {"painter": SONNET, **FILES}}  # the default agent stands first in OpenCode's list
# `told`: the chat hears once that it runs on `got` instead of that one. `at`: the address of the providers. `way`: the way on that a refusal
# names, and whether it says that the text leaves this computer.
WAY = "opus-5.6 opencode/free"
CASES = [  # name, the chat, .kit/kit.json, what the refusal says, or None: it is sent
    ("the model is there", {"agent": "coordinator", "got": OPUS, "has": [OPUS, FREE]}, {}, None),
    ("it is not", {"agent": "coordinator", "got": FREE, "has": [FREE]}, {}, GONE),
    ("the window chose the other one by itself", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [FREE]}, {}, GONE),
    ("another model of its own provider", {"agent": "coordinator", "got": SONNET, "has": [SONNET]}, {}, GONE),
    ("one of a named provider, chosen for this chat or by the window itself", {"agent": "coordinator", "got": SONNET, "chosen": SONNET, "has": [SONNET], "told": OPUS}, {}, None),
    ("the chat's own model is gone, another of a named provider", {"agent": "builder", "got": OTHER, "chosen": SONNET, "has": [OPUS, OTHER], "told": SONNET}, {}, None),
    ("the same in a chat of `kit spawn`", {"agent": "builder", "sid": "ses_kit1", "got": OTHER, "chosen": SONNET, "has": [OTHER], "told": SONNET}, {}, None),
    ("gone, and back to the role's own", {"agent": "builder", "got": OPUS, "chosen": SONNET, "has": [OPUS], "told": SONNET}, {}, None),
    ("another for one turn, and the chat's own is there", {"agent": "builder", "got": OTHER, "chosen": SONNET, "has": [SONNET, OTHER]}, {}, None),
    ("another for one turn, and no list to be had", {"agent": "builder", "got": OTHER, "chosen": SONNET, "has": None}, {}, None),
    ("the title of such a chat goes, and tells nobody", {"agent": "builder", "kind": "title", "got": OTHER, "chosen": SONNET, "has": [OTHER]}, {}, None),
    ("chosen, and no list to be had", {"agent": "coordinator", "got": SONNET, "chosen": SONNET, "has": None}, {}, None),
    ("the kit does not name that one, but its provider", {"agent": "coordinator", "got": OTHER, "chosen": OTHER, "has": [OPUS, OTHER]}, {}, None),
    *[(f"{who}: {how}, while its own is there", {"agent": who, "got": FREE, "has": [OPUS, FREE], "way": [WAY, True], **more}, {}, HERE)
      for who in ("coordinator", "builder") for how, more in (("an unnamed provider", {}), ("one chosen", {"chosen": FREE}))],
    *[(f"an unnamed provider at {at}", {"agent": "coordinator", "got": FREE, "has": [OPUS, FREE], "at": at, "way": [WAY, away]}, {}, HERE)
      for at, away in (("http://127.0.0.1:9931/v1", False), ("http://localhost:1/v1", False), ("http://[::1]:1/v1", False), ("https://x.example/v1", True),
                       ("http://127.0.0.1.x.example/v1", True), ("https://x.example/?at=localhost", True), ("no address", True))],
    ("a role of the project on that name too", {"agent": "coordinator", "got": FREE, "has": [OPUS, FREE], "way": [WAY, True]}, {"roles": {"painter": {"model": "opus-5.6"}}}, HERE),
    ("named by the project, chosen", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [OPUS, FREE]},
     {"models": {"free": {"id": FREE, "rank": 1}}}, None),
    ("mended, and the chat keeps its old model", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [MINE, FREE],
                                                  "files": {"coordinator": MINE}, "way": [WAY, True]}, MAPPED, f"Pick `{MINE}`"),
    ("the title of such a chat", {"agent": "coordinator", "kind": "title", "got": FREE, "has": [FREE]}, {}, GONE),
    ("a title by a small model", {"agent": "coordinator", "kind": "title", "got": "claude-agent/haiku", "has": [OPUS]}, {}, None),
    ("a title by a small model of an unnamed provider", {"agent": "coordinator", "kind": "title", "got": FREE, "chosen": SONNET, "has": [OPUS, FREE]}, {}, HERE),
    ("the title of a chat without an agent yet", {"kind": "title", "got": FREE, "has": [FREE]}, {}, GONE),
    ("the same, where another role is the default", {"kind": "title", "got": FREE, "has": [OPUS, FREE], **AS_PAINTER}, OWN, f"does not have `{SONNET}`"),
    ("the same, where the default is the owner's", {"kind": "title", "got": FREE, "has": [FREE], "files": {"build": None, **FILES}}, {}, None),
    ("a role whose file names none", {"agent": "builder", "got": FREE, "has": [FREE]}, {}, GONE),
    ("a builder on a weaker one, by `top_model`", {"agent": "builder", "sid": "ses_kit1", "got": SONNET, "chosen": SONNET, "has": [SONNET]}, {}, None),
    ("a role of the project", {"agent": "painter", "got": FREE, "has": [OPUS, FREE]}, OWN, f"does not have `{SONNET}`"),
    ("the project names another", {"agent": "builder", "got": MINE, "chosen": MINE, "has": [MINE]}, MAPPED, None),
    ("named, and the agent file not written again", {"agent": "coordinator", "got": FREE, "has": [MINE, FREE]}, MAPPED, GONE),
    ("the list cannot be had", {"agent": "coordinator", "got": FREE, "has": None}, {}, GONE),
    ("a torn kit.json", {"agent": "coordinator", "got": OPUS, "has": [OPUS]}, "{", TORN),
    *[(f"the same, and the agent's line is {says!r}", {"agent": "judge", "got": OPUS, "has": [OPUS], "files": {"judge": OPUS}, "says": says}, "{", want)
      for says, want in (("The judge of the kit: a verdict is asked", TORN), ("The judge of the kitchen", None), ("The judges of the kit: x", None), ("", None))],
    ("a role of the project beside it", {"agent": "painter", "got": FREE, "has": [FREE], **AS_PAINTER}, "{", TORN),
    ("a torn table of the kit", {"agent": "builder", "got": FREE, "has": [FREE], "files": {"builder": OPUS}, "torn": "roles"}, {}, TORN),
    ("torn models of the kit", {"agent": "coordinator", "got": FREE, "has": [FREE], "torn": "models"}, {}, TORN),
    ("a plain chat", {"agent": "build", "got": FREE, "has": [FREE]}, {}, None),
    ("an agent of the owner's", {"agent": "poet", "got": FREE, "has": [FREE], "files": {"poet": "gone/x"}}, {}, None),
    *[(f"{who} beside torn files", {"agent": who, "got": FREE, "has": [FREE], "files": {"poet": None, "build": None}, "torn": "roles"}, "{", None)
      for who in ("build", "poet")],
]


class ModelThere(unittest.TestCase):
    def test_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, kit = Path(tmp, "run.mjs"), Path(tmp, ".kit/kit.json")
            run.write_text(RUN, encoding="utf-8")
            kit.parent.mkdir()
            Path(tmp, "kit").mkdir()
            for name, chat, own, gone in CASES:
                for part in ("roles", "models"):
                    text = "{" if chat.get("torn") == part else TABLE.with_name(f"{part}.json").read_text(encoding="utf-8")
                    Path(tmp, f"kit/{part}.json").write_text(text, encoding="utf-8")
                kit.write_text(own if isinstance(own, str) else json.dumps(own), encoding="utf-8")
                done = subprocess.run([NODE, str(run), (GUARD / "model-there.js").as_uri(), tmp, json.dumps({"files": FILES, **chat})],
                                      capture_output=True, text=True, encoding="utf-8", timeout=60)
                with self.subTest(name):
                    said = done.stdout.strip()
                    if gone is None:
                        one = [f"false true This chat runs on `{chat['got']}`: `{chat.get('told')}` is not there in this OpenCode. Say so in your next answer or report, in one line with both names."]
                        self.assertEqual(said.splitlines(), ["sent", *(one if "told" in chat else [])], done.stderr)
                        continue
                    self.assertRegex(said, r"\ANothing was sent: ")
                    self.assertIn(gone, said)
                    self.assertIn("then send again", said)
                    way = re.search(r" Or, if you want it, in a terminal in .+ owner model (\S+ \S+)\. (It runs on a server outside, and your project text goes there\. )?"
                                    r"This moves every role that runs on `opus-5\.6`, not this chat alone: (.+)\. Back: the same line with `(.+)`\. Then send again\.\Z", said)
                    self.assertEqual([way[1], bool(way[2])] if way else None, chat.get("way"), said)
                    if way:
                        table = {**json.loads(Path(tmp, "kit/roles.json").read_text(encoding="utf-8"))["roles"], **own.get("roles", {})}
                        on = sorted(x for x, one in table.items() if one.get("model") == "opus-5.6")
                        self.assertGreater(len(on), 1)  # else this proves nothing
                        self.assertEqual((sorted(way[3].split(", ")), way[4]), (on, MINE if own == MAPPED else OPUS), said)

    def test_a_torn_file_stops_every_role_but_the_one_that_brings_it_back(self):
        """For the coordinator's chats alone the last commit's settings hold meanwhile, and they open no provider that it does not name."""
        with tempfile.TemporaryDirectory() as folder:
            project, other = Path(folder).resolve() / "project", Path(folder).resolve() / "other"
            tmp = project / "inner"  # no name that the guard could know
            run, kit = Path(tmp, "run.mjs"), Path(tmp, ".kit/kit.json")
            kit.parent.mkdir(parents=True)
            run.write_text(RUN, encoding="utf-8")
            Path(tmp, "kit").mkdir()
            for part in ("roles", "models"):
                Path(tmp, f"kit/{part}.json").write_bytes(TABLE.with_name(f"{part}.json").read_bytes())
            git = lambda *args, at=tmp: subprocess.run(["git", "-C", at, *args], check=True, capture_output=True)
            git("init", "-q", "-b", "main")

            def said(text, who, got, **env):
                kit.write_text(text, encoding="utf-8")
                chat = {"agent": who, "got": got, "chosen": got, "has": [OPUS, MINE, FREE], "files": dict.fromkeys(("coordinator", "builder", "reviewer"), MINE)}
                done = subprocess.run([NODE, str(run), (GUARD / "model-there.js").as_uri(), tmp, json.dumps(chat)], capture_output=True, text=True, encoding="utf-8", timeout=60,
                                      env={**os.environ, **env})
                return done.stdout.strip()
            self.assertIn(TORN, said("{", "coordinator", MINE))  # nothing is committed yet
            kit.write_text(json.dumps(MAPPED), encoding="utf-8")
            git("add", ".kit"), git("commit", "-q", "-m", "a")
            for text in ("{", ""):
                for who, got, want in (("coordinator", MINE, "sent"), ("coordinator", FREE, HERE), ("builder", MINE, TORN), ("reviewer", MINE, TORN)):
                    with self.subTest(text=text, who=who, got=got):
                        self.assertIn(want, said(text, who, got))
            self.assertIn("names the provider `openai`", said("{}", "coordinator", MINE))  # a file that can be read counts, whoever wrote it
            for top, file in ((other, ".kit/kit.json"), (project, "inner/.kit/kit.json")):  # two other repositories, whose settings name one more provider
                (top / file).parent.mkdir(parents=True, exist_ok=True)
                (top / file).write_text(json.dumps({"models": {"free": {"id": FREE, "rank": 1}}}), encoding="utf-8")
                git("init", "-q", "-b", "main", at=top)
                if top == project:
                    (tmp / ".git").rename(tmp / "git-away")  # else git takes no file from below another repository; broken from here on
                git("add", "-f", file, at=top), git("commit", "-q", "-m", "b", at=top)
                with self.subTest(top=top.name):
                    env, want = ({"GIT_DIR": str(other / ".git")}, HERE) if top == other else ({}, TORN)
                    self.assertIn(want, said("{", "coordinator", FREE, **env))

    def test_the_names_here_are_the_kits(self):
        known = json.loads(TABLE.with_name("models.json").read_text(encoding="utf-8"))["models"]
        self.assertEqual([known[name]["id"] for name in ("opus-5.6", "sonnet-5.6")], [OPUS, SONNET])


if __name__ == "__main__":
    unittest.main()
