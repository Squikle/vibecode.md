"""`model-there.js`: a table of chats, and what OpenCode would send them to. The coding tool here is a stand-in; that the real
one asks the hook at every turn, and sends nothing when it throws, is in `core/engine/tests/by_hand.py`."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE, TABLE

RUN = """import { join } from "node:path"
const { plugin } = await import(process.argv[2])
const [root, text] = process.argv.slice(3), c = JSON.parse(text)
const model = (id) => (id ? { providerID: id.split("/")[0], id: id.split("/")[1] } : undefined)
const need = (x) => { if (x === null) throw new Error("away"); return x }
let hook
await plugin({ root, kit: join(root, "kit/") }).setup({
  session: { hook: async (name, f) => { if (name === "experimental.model.resolve") hook = f },
    get: async () => ({ id: "ses_1", agent: c.agent, model: model(c.chosen) }) },
  agent: { list: async () => ({ data: Object.entries(c.files ?? {}).map(([id, m]) => ({ id, model: model(m),
    description: ["poet", "build"].includes(id) ? "x" : `The ${id} of the kit` })) }) },
  model: { list: async () => need(c.has).map(model) } })
try {
  await hook({ sessionID: "ses_1", agent: c.kind ? c.kind : c.agent, kind: c.kind ?? "primary", model: model(c.got) })
  console.log("sent")
} catch (e) { console.log(e.message) }"""
OPUS, SONNET, FREE, MINE = "claude-agent/claude-opus-5-6", "claude-agent/claude-sonnet-5-6", "opencode/free", "openai/gpt-x"
OTHER = "claude-agent/x"
FILES = {"coordinator": OPUS}  # the kit names a model in the file of the first agent alone
GONE, HERE, TORN = f"does not have `{OPUS}`", "names the provider `opencode`", "cannot be read"
MAPPED = {"models": {"opus-5.6": {"id": MINE}}}
OWN = {"roles": {"painter": {"model": "sonnet-5.6", "effort": "high"}}}
AS_PAINTER = {"files": {"painter": SONNET, **FILES}}  # the default agent stands first in OpenCode's list
CASES = [  # name, the chat, .kit/kit.json, what the refusal says, or None: it is sent
    ("the model is there", {"agent": "coordinator", "got": OPUS, "has": [OPUS, FREE]}, {}, None),
    ("it is not", {"agent": "coordinator", "got": FREE, "has": [FREE]}, {}, GONE),
    ("the window chose the other one by itself", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [FREE]}, {}, GONE),
    ("another model of its own provider", {"agent": "coordinator", "got": SONNET, "has": [SONNET]}, {}, GONE),
    ("one of a named provider, chosen for this chat", {"agent": "coordinator", "got": SONNET, "chosen": SONNET, "has": [SONNET]}, {}, None),
    ("the kit does not name that one, but its provider", {"agent": "coordinator", "got": OTHER, "chosen": OTHER, "has": [OPUS, OTHER]}, {}, None),
    *[(f"{who}: {how}, while its own is there", {"agent": who, "got": FREE, "has": [OPUS, FREE], **more}, {}, HERE)
      for who in ("coordinator", "builder") for how, more in (("an unnamed provider", {}), ("one chosen", {"chosen": FREE}))],
    ("named by the project, chosen", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [OPUS, FREE]},
     {"models": {"free": {"id": FREE, "rank": 1}}}, None),
    ("mended, and the chat keeps its old model", {"agent": "coordinator", "got": FREE, "chosen": FREE, "has": [MINE, FREE],
                                                  "files": {"coordinator": MINE}}, MAPPED, f"Pick `{MINE}`"),
    ("the title of such a chat", {"agent": "coordinator", "kind": "title", "got": FREE, "has": [FREE]}, {}, GONE),
    ("a title by a small model", {"agent": "coordinator", "kind": "title", "got": "claude-agent/haiku", "has": [OPUS]}, {}, None),
    ("a title by a small model of an unnamed provider", {"agent": "coordinator", "kind": "title", "got": FREE, "chosen": SONNET, "has": [OPUS, FREE]}, {}, HERE),
    ("the title of a chat without an agent yet", {"kind": "title", "got": FREE, "has": [FREE]}, {}, GONE),
    ("the same, where another role is the default", {"kind": "title", "got": FREE, "has": [OPUS, FREE], **AS_PAINTER}, OWN, f"does not have `{SONNET}`"),
    ("the same, where the default is the owner's", {"kind": "title", "got": FREE, "has": [FREE], "files": {"build": None, **FILES}}, {}, None),
    ("a role whose file names none", {"agent": "builder", "got": FREE, "has": [FREE]}, {}, GONE),
    ("a builder on a weaker one, by `top_model`", {"agent": "builder", "got": SONNET, "chosen": SONNET, "has": [SONNET]}, {}, None),
    ("a role of the project", {"agent": "painter", "got": FREE, "has": [OPUS, FREE]}, OWN, f"does not have `{SONNET}`"),
    ("the project names another", {"agent": "builder", "got": MINE, "chosen": MINE, "has": [MINE]}, MAPPED, None),
    ("named, and the agent file not written again", {"agent": "coordinator", "got": FREE, "has": [MINE, FREE]}, MAPPED, GONE),
    ("the list cannot be had", {"agent": "coordinator", "got": FREE, "has": None}, {}, GONE),
    ("a torn kit.json", {"agent": "coordinator", "got": OPUS, "has": [OPUS]}, "{", TORN),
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
                        self.assertEqual(said, "sent", done.stderr)
                        continue
                    self.assertRegex(said, r"\ANothing was sent: ")
                    self.assertIn(gone, said)
                    self.assertIn("then send again", said)

    def test_the_names_here_are_the_kits(self):
        known = json.loads(TABLE.with_name("models.json").read_text(encoding="utf-8"))["models"]
        self.assertEqual([known[name]["id"] for name in ("opus-5.6", "sonnet-5.6")], [OPUS, SONNET])


if __name__ == "__main__":
    unittest.main()
