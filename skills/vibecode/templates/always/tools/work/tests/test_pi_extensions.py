"""pi's `.pi/extensions/*.ts` through node (docs/workflow/pi.md): `nested-rules.ts` brings each AGENTS.md between a
read, listed or searched path and its top, nearest first, once per session, the top's own excluded, from the session's
folder or another worktree of its repository and from no other; a failed call or another tool gets none.
`core-keep.ts` gives a coordinator session (typed `/coordinator`, or kept so in its entries) the core, the checkpoint
whole (over its budget: a line, and the file on the re-read list) and the live state after a compaction; another
session nothing. Skipped where pi is not deployed or node is missing.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_pi_extensions.py`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
KIT = WORK.parents[1] / "skills/vibecode"  # at the kit's root: no `.pi/` there, so setUpModule deploys one
EXT = WORK.parents[1] / ".pi" / "extensions"
if not EXT.is_dir():  # the kit keeps it in its pi group, un-dotted
    EXT = WORK.parents[2] / "pi" / "dot-pi" / "extensions"
GUARD, GUARD_TOOLS = WORK.parents[1] / ".opencode/plugins/relpath-guard.js", WORK  # a team project's
if not GUARD.is_file():  # the kit's team group
    GUARD, GUARD_TOOLS = WORK.parents[2] / "team/dot-opencode/plugins/relpath-guard.js", WORK.parents[2] / "team/tools/work"
NODE = shutil.which("node")
DEPLOY_ANSWERS = {"PROJECT": "demo", "SCALE": "team", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
                  "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model", "M_COORD": "top/model",
                  "M_EXEC": "mid/model", "M_EXEC_HARD": "top/model", "M_BUILDER": "mid/model", "EXECUTORS": 1,
                  "LOCAL_MACHINE": "local", "NOTES": "-"}  # test_deploy.py's answers, the pi interview's all


def ts_node(node):
    """(this node runs a 1-line `.ts`, why not): pi loads its `.ts` extensions itself; a node without type stripping
    cannot run them here, so these tests skip with the node's version, never by OS name."""
    if not node:
        return False, "no node"
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d, "probe.ts")
        probe.write_text("const n: number = 1; console.log(n)\n", encoding="utf-8")
        run = lambda *a: subprocess.run([node, *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
        ok = run(str(probe)).stdout.strip() == "1"
        return ok, f"node {run('--version').stdout.strip()} cannot run .ts (pi loads its extensions itself)"


TS, TS_WHY = ts_node(NODE)


def setUpModule():
    """The kit's root holds no `.pi/`: its extensions are tested in a pi team project deployed into a scratch folder
    (review3 N5: 21 silent skips there proved nothing). A deploy that fails fails the module, never skips it."""
    global EXT, PACER_JS
    if EXT.is_dir() or not (NODE and TS):
        return
    if not (KIT / "scripts/deploy.py").is_file():
        raise unittest.SkipTest("pi not deployed here")
    tmp = Path(tempfile.mkdtemp()).resolve()
    unittest.addModuleCleanup(shutil.rmtree, tmp, True)
    (tmp / "a.json").write_text(json.dumps(DEPLOY_ANSWERS), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(KIT / "scripts/deploy.py"), str(tmp / "p"),
                           str(tmp / "a.json"), "--env", "pi"], capture_output=True, text=True, encoding="utf-8",
                          timeout=300)
    EXT, PACER_JS = tmp / "p/.pi/extensions", KIT / "templates/opencode-global/plugins/pacer"
    if done.returncode or not EXT.is_dir():
        raise RuntimeError(f"deploy.py --env pi left no {EXT} (rc {done.returncode}):\n"
                           f"{(done.stdout + done.stderr)[-2000:]}")
NESTED = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}; const pi = {on: (n, f) => { handlers[n] = f }}; m.default(pi)
const out = []
for (const [cwd, tool, isError, path] of JSON.parse(process.argv[2])) {
  if (cwd === "new") { await handlers.session_start({}, {}); continue }
  const r = await handlers.tool_result({toolName: tool, isError, input: {path}, content: [{type: "text", text: "x"}]}, {cwd})
  out.push(r ? r.content.slice(1).map((c) => c.text.split("\\n")[4]) : []) }
console.log(JSON.stringify(out))"""
KEEP = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, sent = [], kept = []
const pi = {on: (n, f) => { handlers[n] = f }, sendMessage: (x, o) => sent.push([x, o]), appendEntry: (t, d) => kept.push(t)}
m.default(pi)
const ctx = (entries) => ({cwd: process.argv[2], sessionManager: {getEntries: () => entries, getSessionId: () => "s1"}})
const out = []
for (const [step, arg] of JSON.parse(process.argv[3])) {
  const n = sent.length
  if (step === "start") await handlers.session_start({}, ctx(arg))
  if (step === "input") await handlers.input({text: arg})
  if (step === "for") globalThis.__piCompactFor = arg  // role-model.ts: the role a compaction goes on as
  if (step === "role") globalThis.__piRole = arg
  if (step === "compact") await handlers.session_compact({}, ctx([]))
  out.push([sent.slice(n).map(([x, o]) => [x.customType, x.content, o.deliverAs]), kept.length]) }
console.log(JSON.stringify(out))"""


def node(script, *args):
    done = subprocess.run([NODE, "--input-type=module", "-e", script, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(NODE, "no node")
@unittest.skipUnless(TS, TS_WHY)
class NestedRules(unittest.TestCase):
    def test_each_nested_rules_file_comes_once_from_its_top_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp).resolve()
            for rel in ("main/AGENTS.md", "main/tools/AGENTS.md", "main/tools/work/AGENTS.md", "main/docs/AGENTS.md",
                        "other/tools/AGENTS.md", "loose/tools/AGENTS.md"):
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_text(f"# rules\n\n{rel}\n", encoding="utf-8")
            (t / "main/tools/work/x.py").write_text("", encoding="utf-8")
            for repo in ("main", "other"):
                git("init", "-q", cwd=t / repo)
                git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "seed", "--allow-empty", cwd=t / repo)
            git("add", "-A", cwd=t / "main")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "rules", cwd=t / "main")
            git("worktree", "add", "-q", str(t / "lane"), cwd=t / "main")
            main = str(t / "main")
            cases = [  # (session folder, tool, failed, path, the files it brings, nearest first)
                (main, "read", False, "tools/work/x.py", ["main/tools/work/AGENTS.md", "main/tools/AGENTS.md"]),
                (main, "read", False, "tools/work/x.py", []),  # once per session
                (main, "grep", False, "docs", ["main/docs/AGENTS.md"]),
                (main, "ls", True, str(t / "lane/tools"), []),  # a failed call
                (main, "edit", False, str(t / "lane/tools"), []),  # another tool
                (main, "find", False, str(t / "lane/tools"), ["main/tools/AGENTS.md"]),  # the lane's twin of it
                (main, "read", False, "AGENTS.md", []),  # the top's own: pi loaded it
                (main, "read", False, str(t / "other/tools/AGENTS.md"), []),  # another repository
                (main, "read", False, str(t / "loose/tools/AGENTS.md"), []),  # no repository
                ("new", "", False, "", None),
                (main, "ls", False, "tools", ["main/tools/AGENTS.md"]),  # a new session gets it again
            ]
            got = node(NESTED, EXT / "nested-rules.ts", json.dumps([c[:4] for c in cases]))
            want = [c[4] for c in cases if c[0] != "new"]
            self.assertEqual(got, want)


@unittest.skipUnless(NODE, "no node")
@unittest.skipUnless(TS, TS_WHY)
class CoreKeep(unittest.TestCase):
    def test_a_coordinator_session_gets_its_core_back_after_a_compaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "docs/workflow").mkdir(parents=True)
            (t / "docs/workflow/coordinator-core.md").write_text("CORE-RULES\n", encoding="utf-8")
            (t / ".work/watch").mkdir(parents=True)
            now = t / ".work/coordinator-now.md"
            now.write_text("CHECKPOINT-TEXT\n", encoding="utf-8")
            steps = [("compact", None), ("input", "/coordinatorx"), ("compact", None), ("input", "/coordinator go"),
                     ("compact", None), ("start", []), ("compact", None),
                     ("start", [{"type": "custom", "customType": "core-keep"}]), ("compact", None),
                     # the owner's one chat goes on as product: no coordinator core (weather-dashboard 2026-12-19)
                     ("for", "product"), ("compact", None), ("role", "product"), ("compact", None),
                     ("for", "coordinator"), ("compact", None)]
            got = node(KEEP, EXT / "core-keep.ts", t, json.dumps(steps))
            self.assertEqual([len(s) for s, _ in got], [0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1])
            self.assertEqual([k for _, k in got], [0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1])
            (kind, text, how), = got[4][0]
            self.assertEqual((kind, how), ("core-keep", "steer"))
            for part in ("CORE-RULES", "CHECKPOINT-TEXT", "core-keep: checkpoint end", "## Live state"):
                self.assertIn(part, text)
            self.assertNotIn(str(now), text.rpartition("## First after this summary")[2])
            now.write_text("x" * 60000, encoding="utf-8")
            (_, text, _), = node(KEEP, EXT / "core-keep.ts", t, json.dumps([("input", "/coordinator"),
                                                                              ("compact", None)]))[1][0]
            self.assertIn("checkpoint not pushed", text)
            self.assertIn(str(now), text.rpartition("## First after this summary")[2])
            self.assertTrue((t / ".work/watch/core-keep.log").is_file())


PI_AI = """const streams = []
export function createAssistantMessageEventStream() {
  const events = []; let done; const result = new Promise((r) => { done = r })
  return { push: (e) => events.push(e), end: () => done(events), result } }
export function calculateCost() {}
export function getCurrentTools(messages) { const tools = new Map()  // pi-ai 1.10's utils/transcript.js
  for (const m of messages) if (m.role === "system") { for (const t of m.toolsRemoved ?? []) tools.delete(t.name)
    for (const t of m.toolsAdded ?? []) tools.set(t.name, t) }
  return [...tools.values()] }
export function getCurrentSystemPrompt(messages) { return messages.find((m) => m.role === "system")?.content ?? "" }"""
STUB_CLAUDE = """import { spawn } from "node:child_process"; import fs from "node:fs"; import readline from "node:readline"
const log = (o) => fs.appendFileSync(process.env.STUB_LOG, JSON.stringify(o) + "\\n")
const kid = spawn(process.execPath, ["-e", "setTimeout(() => {}, 60000)"], { stdio: "ignore", detached: process.platform === "win32", windowsHide: true })
log({ argv: process.argv.slice(2), grandchild: kid.pid })
const out = (o) => process.stdout.write(JSON.stringify(o) + "\\n")
const ev = (event) => out({ type: "stream_event", event, parent_tool_use_id: null })
const pending = new Map()
const ask = (id, request) => new Promise((r) => { pending.set(id, r); out({ type: "control_request", request_id: id, request }) })
const text = (i, t) => { ev({ type: "content_block_start", index: i, content_block: { type: "text", text: "" } })
  ev({ type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }); ev({ type: "content_block_stop", index: i }) }
readline.createInterface({ input: process.stdin }).on("line", async (line) => {
  const m = JSON.parse(line); log({ got: m })
  if (m.type === "control_request" && m.request.subtype === "initialize")
    return out({ type: "control_response", response: { subtype: "success", request_id: m.request_id, response: {} } })
  if (m.type === "control_response") return pending.get(m.response.request_id)?.(m.response.response)
  if (m.type !== "user") return
  // a --resume answers a left-over <task-notification> first, with no API call (the Owner try's empty hop)
  if (!globalThis.stale) { globalThis.stale = 1; out({ type: "result", subtype: "success", is_error: false, result: "" }) }
  ev({ type: "message_start", message: { usage: { input_tokens: 10, cache_read_input_tokens: 90, cache_creation_input_tokens: 5 } } })
  text(0, "Hello")
  ev({ type: "content_block_start", index: 1, content_block: { type: "tool_use", name: "Bash" } })
  ev({ type: "content_block_delta", index: 1, delta: { type: "input_json_delta", partial_json: '{"command":"rm x"}' } })
  ev({ type: "content_block_stop", index: 1 })
  log({ hook: await ask("h1", { subtype: "hook_callback", callback_id: "pi_guard",
    input: { tool_name: "Bash", tool_input: { command: "rm x" } } }) })
  out({ type: "user", message: { content: [{ type: "tool_result", is_error: true, content: "denied by the hook" }] },
    parent_tool_use_id: null })
  log({ rules: await ask("h2", { subtype: "hook_callback", callback_id: "pi_rules",
    input: { hook_event_name: "PostToolUse", tool_name: "Read", tool_input: { file_path: "docs/a.md" } } }) })
  log({ list: await ask("m0", { subtype: "mcp_message", server_name: "pi", message: { jsonrpc: "2.0", id: 6,
    method: "tools/list" } }) })
  log({ mcp: await ask("m1", { subtype: "mcp_message", server_name: "pi", message: { jsonrpc: "2.0", id: 7,
    method: "tools/call", params: { name: "subagent", arguments: { prompt: "p" } } } }) })
  ev({ type: "message_start", message: { usage: { input_tokens: 3, cache_read_input_tokens: 200, cache_creation_input_tokens: 0 } } })
  text(0, "Done")
  ev({ type: "message_delta", usage: { output_tokens: 4 } })
  ev({ type: "message_start", message: { usage: { input_tokens: 1, output_tokens: 1, cache_read_input_tokens: 300,
    cache_creation_input_tokens: 2 } } })  // a second API call in the same turn
  ev({ type: "message_delta", usage: { output_tokens: 6 } })
  out({ type: "result", subtype: "success", is_error: false, result: "Done", total_cost_usd: 0,
    modelUsage: { "claude-opus-5-5": { contextWindow: 1000000 } } }) })"""
SUB = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}; let provider
const pi = { on: (n, f) => { handlers[n] = f }, registerProvider: (name, p) => { provider = [name, p] } }
m.default(pi)
globalThis.__piGuards = async (tool, input) => tool === "bash" && /^rm /.test(input.command) ? "git-guard: no rm" : ""
globalThis.__piNestedRules = (path, cwd) => path === "docs/a.md" && cwd === process.argv[2] ? "DOCS-RULES" : ""
globalThis.__piSystemAppend = { hop: "+HOP", off: "" }  // role-model.ts's HOP_RULE rides here
handlers.before_agent_start({ systemPromptOptions: { appendSystemPrompt: "ROLE-ADDENDUM", cwd: process.argv[2],
  contextFiles: [{ path: "/p/AGENTS.md", content: "PROJECT-RULES" }],
  skills: [{ name: "tdd", description: "test first", filePath: "/s/tdd/SKILL.md" }] } })
const model = { id: "opus-lane", api: "claude-agent-cli", provider: "claude-agent" }
const tools = [{ name: "read" }, { name: "bash" }, { name: "subagent", description: "d", parameters: { type: "object" } }]
const sum = (evs) => { const last = evs.at(-1), msg = last.message ?? last.error
  return { end: last.type, stop: msg.stopReason, text: msg.content.filter((c) => c.type === "text").map((c) => c.text),
    calls: msg.content.filter((c) => c.type === "toolCall").map((c) => [c.name, c.id]), usage: msg.usage, msg } }
const user = { role: "user", content: "hi", timestamp: 1 }
// pi 1.10's normalizeContext: the prompt and the tools ride in a leading system message
const sys = { role: "system", content: "PI-PROMPT", toolsAdded: tools, timestamp: 0 }
const t1 = sum(await provider[1].streamSimple(model, { messages: [sys, user] }, { sessionId: "s-1", reasoning: "high" }).result)
const result = { role: "toolResult", toolCallId: t1.calls[0]?.[1], toolName: "subagent", content: [{ type: "text", text: "STARTED" }], isError: false }
const t2 = sum(await provider[1].streamSimple(model, { messages: [sys, user, t1.msg, result] }, { sessionId: "s-1", reasoning: "high" }).result)
await handlers.session_shutdown()
delete t1.msg; delete t2.msg
const packed = { role: "user", timestamp: 77, content: [{ type: "text", text: "The conversation history before this point " +
  "was compacted into the following summary:\\n\\n<summary>S</summary>" }] }
const seeds = [m.seedOf("s-1", [user]), m.seedOf("s-1", [packed, user]), m.seedOf("s-1", [])]
console.log(JSON.stringify({ name: provider[0], models: provider[1].models.map((x) => x.id), t1, t2, replay: m.replay([sys, user]),
  window: model.contextWindow, seeds }))"""
FRESH = """const url = (p) => new URL("file:///" + p.replace(/\\\\/g, "/")).href
const [dir, root] = [process.argv[1], process.argv[2]]
const sub = await import(url(dir + "/claude-sub.ts")), guards = await import(url(dir + "/guards.ts"))
const rm = await import(url(dir + "/role-model.ts"))
const handlers = {}, tools = {}, sent = [], notes = []; let provider, packed = 0
const fire = async (n, e, c) => { for (const f of handlers[n] ?? []) await f(e, c) }
const pi = { on: (n, f) => { (handlers[n] ??= []).push(f) }, registerProvider: (n, p) => { provider = p },
  registerTool: (t) => { tools[t.name] = t }, sendUserMessage: (x) => sent.push(x), appendEntry: () => {},
  setModel: async () => {}, setThinkingLevel: () => {} }
sub.default(pi); guards.default(pi); rm.default(pi)
let tokens = 151000  // pi's count: its last message's usage, the Claude session's size; pi's own history is small
const model = { id: "haiku", api: "claude-agent-cli", provider: "claude-agent" }
const ctx = { cwd: root, model, getContextUsage: () => ({ tokens }), ui: { notify: (x) => notes.push(x) },
  sessionManager: { getSessionId: () => "s-1", getEntries: () => [] },
  compact: (o) => { packed++; o.onError?.(new Error("Nothing to compact (session too small)")) } }
fs.mkdirSync(root + "/cfg/projects/p", { recursive: true })  // the 151k Claude session a plain restart resumes
fs.writeFileSync(root + "/cfg/projects/p/" + sub.uuidOf("s-1") + ".jsonl", "{}\\n")
await fire("session_start", {}, ctx)
await fire("input", { text: "/product go", source: "interactive" }, ctx)
const before = await globalThis.__piGuards("bash", { command: "ls" })
await fire("agent_settled", { aborted: false }, ctx)
const sys = { role: "system", content: "P", toolsAdded: [{ name: "subagent", description: "d", parameters: { type: "object" } }], timestamp: 0 }
const hist = [sys, { role: "user", content: "/product go", timestamp: 1 },
  { role: "assistant", content: [{ type: "text", text: "EARLIER-REPLY" }], timestamp: 2 }, { role: "user", content: sent[0] ?? "", timestamp: 3 }]
const evs = await provider.streamSimple(model, { messages: hist }, { sessionId: "s-1" }).result
const last = evs.at(-1), msg = last.message ?? last.error
tokens = msg.usage.totalTokens  // pi's count once the fresh session's reply is in
const after = await globalThis.__piGuards("bash", { command: "ls" })
const seed = globalThis.__piClaudeSeed?.("s-1")  // the fresh session's first API call: its start size
await fire("agent_settled", { aborted: false }, ctx)
const fresh = [packed, sent.length, notes.length]
// never a loop: the owner's next line, the fresh session still past the retire: one plain line, no second try
await fire("input", { text: "go", source: "interactive" }, ctx)
tokens = 151000
globalThis.__piClaudeSeed = () => 145000  // review4 F5: pi's history alone seeds the fresh session past the retire
await fire("agent_settled", { aborted: false }, ctx)
await fire("agent_settled", { aborted: false }, ctx)
await fire("agent_settled", { aborted: false }, ctx)
await fire("session_shutdown", {}, ctx)
console.log(JSON.stringify({ before, after, seed, fresh, packed, sent, notes, tokens: msg.usage.totalTokens, stale: sub.uuidOf("s-1"),
  go: rm.GO_ON }))"""
TIMERS = """const url = (p) => new URL("file:///" + p.replace(/\\\\/g, "/")).href
const ivs = [], cleared = new Set(), real = globalThis.setInterval, realClear = globalThis.clearInterval
globalThis.setInterval = (f, ms) => { const h = real(f, ms); ivs.push([h, f]); return h }
globalThis.clearInterval = (h) => { cleared.add(h); realClear(h) }
const out = {}
for (const name of process.argv.slice(3)) {
  const m = await import(url(process.argv[1] + "/" + name)), handlers = {}
  m.default({ on: (n, f) => { (handlers[n] ??= []).push(f) }, registerCommand: () => {}, registerTool: () => {},
    sendUserMessage: () => {}, sendMessage: () => {} })
  let stale = false  // pi's ctx after /reload: every read throws (pi 1.10's "This extension ctx is stale ...")
  const base = { cwd: process.argv[2], sessionManager: { getSessionId: () => "s" }, isIdle: () => true }
  const ctx = new Proxy(base, { get: (t, k) => { if (stale) throw new Error("This extension ctx is stale"); return t[k] } })
  const from = ivs.length
  for (const f of handlers.session_start ?? []) await f({}, ctx)
  for (const f of handlers.session_shutdown ?? []) await f({ type: "session_shutdown", reason: "reload" }, ctx)
  stale = true
  const mine = ivs.slice(from), errs = []
  for (const [, f] of mine) { try { f() } catch (e) { errs.push(String(e?.message ?? e)) } }
  out[name] = { armed: mine.length, left: mine.filter(([h]) => !cleared.has(h)).length, errs }
}
for (const [h] of ivs) realClear(h)
console.log(JSON.stringify(out))"""
GUARDS = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}; m.default({ on: (n, f) => { handlers[n] = f } })
const out = []
for (const [role, tokens, tool, input] of JSON.parse(process.argv[3])) {
  if (role.startsWith("=")) { delete process.env.PI_ROLE; globalThis.__piRole = role.slice(1) }  // the owner's chat
  else process.env.PI_ROLE = role
  const ctx = { cwd: process.argv[2], getContextUsage: () => ({ tokens }), sessionManager: { getSessionId: () => "s9" } }
  if (!out.length) await handlers.session_start({}, ctx)
  const r = await handlers.tool_call({ toolName: tool, input }, ctx)
  out.push(r ? r.reason : "") }
out.push(await globalThis.__piGuards("bash", { command: "git push" }, process.argv[2]), globalThis.__piCompactRefused ?? null)
console.log(JSON.stringify(out))"""
SHELLS = """const url = (f) => new URL("file:///" + f.replace(/\\\\/g, "/")).href
const g = await import(url(process.argv[1] + "/guards.ts")), handlers = {}
g.default({ on: (n, f) => { handlers[n] = f } })
await handlers.session_start({}, { cwd: process.argv[2], getContextUsage: () => ({ tokens: 0 }),
  sessionManager: { getSessionId: () => "s9" } })
const s = await import(url(process.argv[1] + "/claude-sub.ts"))
const out = []
for (const [name, command] of JSON.parse(process.argv[3])) out.push(await s.guard({ tool_name: name, tool_input: { command } }, process.argv[2]))
console.log(JSON.stringify(out))"""
SPAWN = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const sent = [], tools = {}, handlers = {}
m.default({ registerTool: (t) => { tools[t.name] = t }, registerCommand: (n) => { tools["/" + n] = 1 }, on: (n, f) => { handlers[n] = f },
  sendMessage: (x, o) => sent.push([x, o]) })
const ctx = { cwd: process.argv[2] }
const a = await tools.subagent.execute("c1", { description: "d", prompt: "FIRST", subagent_type: "builder" }, null, null, ctx)
const id = a.details.sessionId
const b = await tools.subagent.execute("c2", { description: "d", prompt: "SECOND", subagent_type: "builder", session_id: id }, null, null, ctx)
const c = await tools.subagent.execute("c3", { description: "d", prompt: "THIRD", subagent_type: "builder", session_id: "../../x" }, null, null, ctx)
const d = await tools.subagent.execute("c4", { description: "d", prompt: "FOURTH", subagent_type: "builder", session_id: ".." }, null, null, ctx)
for (let i = 0; i < 200 && sent.length < 2; i++) await new Promise((r) => setTimeout(r, 50))
console.log(JSON.stringify({ id, a: a.content[0].text, b: b.content[0].text, c: c.content[0].text, d: d.content[0].text,
  sent: sent.map(([x, o]) => [x.customType, x.content, o.triggerTurn, o.deliverAs]) }))"""
STUB_PI = """import fs from "node:fs"
fs.appendFileSync(process.env.STUB_LOG, JSON.stringify({ argv: process.argv.slice(2), role: process.env.PI_ROLE }) + "\\n")
setTimeout(() => { const t = "ANSWER " + process.argv.at(-1)
  console.log(JSON.stringify({ type: "message_end", message: { role: "assistant", content: [{ type: "text", text: t }] } })) }, 300)"""
INBOX = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, sent = []
m.default({ on: (n, f) => { handlers[n] = f }, sendUserMessage: (t, o) => sent.push([t, o ?? null]) })
const fs = await import("node:fs"), dir = process.argv[2] + "/.work/pi-inbox"
let idle = true
await handlers.session_start({}, { cwd: process.argv[2], isIdle: () => idle, sessionManager: { getSessionId: () => "s7" } })
const wait = () => new Promise((r) => setTimeout(r, 300))
const out = []
for (const [role, busy] of [["builder", false], ["coordinator", false], ["coordinator", true]]) {
  globalThis.__piRole = role; idle = !busy
  fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(dir + "/1.md", "WATCH " + role + busy)
  await wait()
  out.push([sent.splice(0), fs.existsSync(dir + "/1.md"), fs.existsSync(dir + "/.seat")]); fs.rmSync(dir + "/1.md", { force: true }) }
await handlers.session_shutdown()
console.log(JSON.stringify(out))"""
ROLE = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, did = []
m.default({ on: (n, f) => { handlers[n] = f }, registerTool: () => {}, appendEntry: (t, d) => did.push(["entry", d.role]),
  setModel: async (x) => did.push(["model", x]), setThinkingLevel: (l) => did.push(["thinking", l]) })
const ctx = { cwd: process.argv[2], modelRegistry: { find: (p, id) => p + "/" + id } }
const out = []
for (const text of JSON.parse(process.argv[3])) { await handlers.input({ text }, ctx); out.push([did.splice(0), globalThis.__piRole ?? ""]) }
console.log(JSON.stringify(out))"""
HOP = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, tools = {}, sent = []
m.default({ on: (n, f) => { handlers[n] = f }, registerTool: (t) => { tools[t.name] = t },
  sendUserMessage: (x, o) => sent.push([x, o]), appendEntry: () => {}, setModel: async () => {}, setThinkingLevel: () => {} })
const ctx = { cwd: process.argv[2] }
const said = async (p) => tools.hop ? (await tools.hop.execute("c", p, null, null, ctx)).content[0].text : null
const bad = await said({ to: "nope" }), good = await said({ to: "/product", words: " plan it " })
const early = sent.length
const sp = handlers.before_agent_start ? (await handlers.before_agent_start({ systemPrompt: "S" }, ctx))?.systemPrompt : null
for (const i of [1, 2]) await handlers.agent_settled?.({}, ctx)
const reply = (text, stop = "stop", tool = "ok") => ({ messages: [
  { role: "assistant", stopReason: "stop", content: [{ type: "text", text: "old\\nPLANNED 9 `x`" }] },
  { role: "user", content: "u" }, { role: "toolResult", content: [{ type: "text", text: tool }] },
  { role: "assistant", stopReason: stop, content: [{ type: "text", text }] }] })
const back = []
for (const [role, text, aborted, stop, tool, typed] of [["product", "Done.\\n\\n**PLANNED 2 `a`, 3 `b` review=PLAN OK**\\nWhere it differs: x", false],
    ["product", "Two calls are yours: 1a or 1b?", false], ["coordinator", "PLANNED 2 `a`", false],
    ["product", "PLANNED 2 `a`", true], ["builder", "Merged b9d4d77.\\n\\n**Next:** convert-core.\\n", false],
    ["builder", "Stopped at the merge.", false, "stop", "ctx: COMPACT: builder is at 183k"],
    ["builder", "x", false, "error"], ["builder", "x", true], ["product", "Two calls are yours.", false, "stop", "ok", "1a"]]) {
  globalThis.__piRole = role
  await handlers.agent_end?.(reply(text, stop, tool), ctx); await handlers.agent_settled?.({ aborted }, ctx)
  if (typed) await handlers.input?.({ text: typed, source: "interactive" }, ctx)
  await new Promise((r) => setTimeout(r, 150))  // past PI_IDLE_MS
  back.push(sent.splice(1).map((s) => s[0]))
}
const app = globalThis.__piSystemAppend?.hop ?? null
console.log(JSON.stringify({ tools: Object.keys(tools), bad, good, early, sent, sp, back, app }))"""
COMPACT = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, tools = {}, sent = [], packed = [], errs = [], notes = []
console.error = (...a) => errs.push(a.join(" "))
m.default({ on: (n, f) => { handlers[n] = f }, registerTool: (t) => { tools[t.name] = t },
  sendUserMessage: (x) => sent.push(x), appendEntry: () => {}, setModel: async () => {}, setThinkingLevel: () => {} })
let tokens = 0, fail = ""
const ctx = { cwd: process.argv[2], getContextUsage: () => ({ tokens }), ui: { notify: (x) => notes.push(x) },
  compact: (o) => { packed.push(o.customInstructions === `${m.KEEP} The chat goes on as ${globalThis.__piCompactFor}.`); fail ? o.onError?.(new Error(fail)) : o.onComplete?.({}) } }
const out = []
// [k tokens, a hop, aborted, the owner's line first (`~`: the inbox's), the compaction error, guards.ts refused a tool]
for (const [k, hop, aborted, typed, broke, refused] of [[50, "", false, "/builder build x"], [120, "", false, "go"],
    [120, "", false, ""], [60, "coordinator", false, "go"], [40, "coordinator", false, ""], [120, "", true, "go"],
    [120, "", false, "go", "Nothing to compact (session too small)"], [120, "", false, "", "Nothing to compact"],
    [190, "coordinator", false, "go", "Nothing to compact (session too small)"],
    [120, "", false, "go", "API 500"], [30, "", false, "~drop"], [80, "coordinator", false, "~drop"],
    [30, "", false, "~drop"], [90, "", false, "~drop", "", true], [90, "", false, "~drop", "", true]]) {
  tokens = k * 1000; fail = broke || ""
  if (typed) await handlers.input?.({ text: typed.replace(/^~/, ""), source: typed[0] === "~" ? "extension" : "interactive" }, ctx)
  if (hop) await tools.hop?.execute("c", { to: hop, words: "merged x" }, null, null, ctx)
  globalThis.__piCompactRefused = !!refused
  await handlers.agent_settled?.({ aborted }, ctx)
  out.push([packed.splice(0), sent.splice(0)])
}
console.log(JSON.stringify({ out, errs, notes, go: m.GO_ON }))"""


def typebox_stub(t):
    """pi's own `typebox` is not on this node's path: a stub beside the copied extension."""
    box = t / "node_modules/typebox"
    box.mkdir(parents=True, exist_ok=True)
    (box / "package.json").write_text('{"name":"typebox","type":"module","main":"index.js"}', encoding="utf-8")
    (box / "index.js").write_text("const id = (o = {}) => o\nexport const Type = { Object: (p) => ({ type: "
                                  "'object', properties: p }), String: id, Optional: id }\n", encoding="utf-8")


def roles_json(root, roles):
    (root / "tools/work").mkdir(parents=True, exist_ok=True)
    (root / "tools/work/roles.json").write_text(json.dumps({"roles": roles}), encoding="utf-8")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PI_", "CLAUDE_", "XDG_"))}
    return {**env, **extra}


def node_env(script, env, *args):
    done = subprocess.run([NODE, "--input-type=module", "-e", script, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", timeout=90, env=env)
    if done.returncode:
        raise AssertionError(done.stderr + done.stdout)
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, "no node")
@unittest.skipUnless(TS, TS_WHY)
class Greens(unittest.TestCase):
    """claude-sub.ts against a stub `claude` speaking stream-json; guards, subagent, inbox and role-model on stubs."""

    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.t, True)

    def test_claude_sub_drives_claude_code_and_hands_pi_its_own_tools(self):
        t = self.t
        (t / "ext").mkdir()
        shutil.copyfile(EXT / "claude-sub.ts", t / "ext/claude-sub.ts")
        ai = t / "node_modules/@earendil-works/pi-ai"
        ai.mkdir(parents=True)
        (ai / "package.json").write_text('{"name":"@earendil-works/pi-ai","type":"module","main":"index.js"}',
                                         encoding="utf-8")
        (ai / "index.js").write_text(PI_AI, encoding="utf-8")
        (t / "stub.mjs").write_text(STUB_CLAUDE, encoding="utf-8")
        (t / "cfg").mkdir()
        log = t / "log.jsonl"
        env = clean_env(PI_CLAUDE_BIN=json.dumps([NODE, str(t / "stub.mjs")]), STUB_LOG=str(log),
                        CLAUDE_CONFIG_DIR=str(t / "cfg"), XDG_CONFIG_HOME=str(t / "cfg"))
        got = node_env(SUB, env, t / "ext/claude-sub.ts", t)
        lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        gpid = lines[0]["grandchild"]
        self.addCleanup(subprocess.run, [NODE, "-e", "try { process.kill(+process.argv[1], 'SIGKILL') } catch {}", str(gpid)],
                        capture_output=True)
        alive = lambda p: subprocess.run([NODE, "-e", "try { process.kill(+process.argv[1], 0); console.log(1) } catch { console.log(0) }",
                                          str(p)], capture_output=True, text=True).stdout.strip() == "1"
        for _ in range(30):  # POSIX SIGKILL is async; wait briefly for exit
            if not alive(gpid):
                break
            __import__("time").sleep(0.05)
        self.assertFalse(alive(gpid), f"grandchild PID {gpid} survived session_shutdown")
        argv = lines[0]["argv"]
        self.assertEqual(got["name"], "claude-agent")
        self.assertIn("opus", got["models"])
        self.assertEqual(got["t1"]["stop"], "toolUse")
        self.assertEqual(got["t1"]["text"][0], "Hello")
        self.assertTrue(got["t1"]["text"][1].startswith("⏺ Bash(rm x)"), got["t1"]["text"])
        self.assertIn("error: denied by the hook", got["t1"]["text"][2])
        self.assertEqual([c[0] for c in got["t1"]["calls"]], ["subagent"])
        self.assertEqual((got["t2"]["stop"], got["t2"]["text"]), ("stop", ["Done"]))
        u = got["t2"]["usage"]  # the turn's two API calls summed; pi's context count: the last one's
        self.assertEqual((u["input"], u["output"], u["cacheRead"], u["cacheWrite"], u["totalTokens"]), (4, 10, 500, 2, 309))
        self.assertEqual(u["last"], {"input": 1, "output": 6, "cacheRead": 300, "cacheWrite": 2})
        self.assertEqual(got["window"], 1000000)  # Claude Code's reported window replaces the 200000 default
        for flag, value in (("--model", "claude-opus-5-6"), ("--effort", "high"), ("--append-system-prompt", "ROLE-ADDENDUM+HOP"),
                            ("--permission-prompt-tool", "stdio")):
            self.assertEqual(argv[argv.index(flag) + 1], value, flag)
        off = argv[argv.index("--disallowedTools") + 1].split(",")
        for name in ("Task", "Agent", "AskUserQuestion", "RemoteTrigger", "PushNotification", "SendToProject",
                     "Monitor", "Workflow", "CronCreate", "ExitPlanMode"):  # no guard covers them: off
            self.assertIn(name, off)
        for name in ("Bash", "PowerShell", "Read", "Edit", "Write"):  # guarded or read-only: on
            self.assertNotIn(name, off)
        self.assertNotIn("--system-prompt", argv)  # Claude Code keeps its own prompt and its cache breakpoints
        self.assertIn("--session-id", argv)
        self.assertIn("--mcp-config", argv)  # pi's tools, read from its system message (pi 1.10)
        listed = next(x["list"] for x in lines if "list" in x)["mcp_response"]["result"]["tools"]
        self.assertEqual([x["name"] for x in listed], ["subagent"])  # pi's own read and bash: Claude Code's
        self.assertIn("hi", got["replay"])
        self.assertNotIn("PI-PROMPT", got["replay"])  # pi's system message is no conversation turn
        # a compacted history gets its own Claude session: a /reload never resumes the full pre-compaction one
        self.assertEqual(got["seeds"], ["s-1", "s-1@77", "s-1"])
        users = [x["got"] for x in lines if x.get("got", {}).get("type") == "user"]
        self.assertEqual(len(users), 1)  # the second turn only answers the MCP call
        first = json.dumps(users[0])
        self.assertIn("PROJECT-RULES", first)
        self.assertIn("<system-reminder>", first)
        self.assertIn("<location>/s/tdd/SKILL.md</location>", first)  # pi's skills list rides beside the rules
        rules = next(x["rules"] for x in lines if "rules" in x)["hookSpecificOutput"]
        self.assertEqual((rules["hookEventName"], rules["additionalContext"]), ("PostToolUse", "DOCS-RULES"))
        hook = next(x["hook"] for x in lines if "hook" in x)
        self.assertEqual(hook["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("git-guard: no rm", hook["hookSpecificOutput"]["permissionDecisionReason"])
        mcp = next(x["mcp"] for x in lines if "mcp" in x)["mcp_response"]
        self.assertEqual((mcp["id"], mcp["result"]["content"][0]["text"], mcp["result"]["isError"]), (7, "STARTED", False))

    def test_a_claude_sub_chat_pi_cannot_compact_goes_on_in_a_fresh_claude_session(self):
        """review3 N9 (the owner's weather-dashboard try): 151k in the Claude session, 63 pi entries, pi's compaction
        `Nothing to compact`, every tool refused. The chat goes on in a fresh Claude session seeded from pi's history."""
        t = self.t
        (t / "ext").mkdir()
        for name in ("claude-sub.ts", "guards.ts", "role-model.ts"):
            shutil.copyfile(EXT / name, t / "ext" / name)
        typebox_stub(t)
        ai = t / "node_modules/@earendil-works/pi-ai"
        ai.mkdir(parents=True)
        (ai / "package.json").write_text('{"name":"@earendil-works/pi-ai","type":"module","main":"index.js"}',
                                         encoding="utf-8")
        (ai / "index.js").write_text(PI_AI, encoding="utf-8")
        (t / "stub.mjs").write_text(STUB_CLAUDE, encoding="utf-8")
        roles_json(t, {"product": {"model": "claude-agent/haiku", "budget": {"retire": 140000}}})
        log = t / "log.jsonl"
        env = clean_env(PI_CLAUDE_BIN=json.dumps([NODE, str(t / "stub.mjs")]), STUB_LOG=str(log),
                        CLAUDE_CONFIG_DIR=str(t / "cfg"), XDG_CONFIG_HOME=str(t / "cfg"))
        got = node_env('import fs from "node:fs"\n' + FRESH, env, t / "ext", t)
        lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        for gpid in [x["grandchild"] for x in lines if "grandchild" in x]:
            self.addCleanup(subprocess.run, [NODE, "-e", "try { process.kill(+process.argv[1], 'SIGKILL') } catch {}",
                                             str(gpid)], capture_output=True)
        self.assertTrue(got["before"].startswith("ctx: COMPACT: product is at 151k"), got["before"])
        go = "/product " + got["go"]
        argv = lines[0]["argv"]  # a fresh Claude session, not a resume of the 151k one
        self.assertNotIn("--resume", argv)
        self.assertNotEqual(argv[argv.index("--session-id") + 1], got["stale"])
        first = json.dumps(next(x["got"] for x in lines if x.get("got", {}).get("type") == "user"))
        self.assertIn("EARLIER-REPLY", first)  # seeded from pi's history
        self.assertIn(got["go"][:40], first)
        hook = next(x["hook"] for x in lines if "hook" in x)  # Claude Code's tool in the fresh turn: no retire
        self.assertNotIn("ctx: COMPACT", json.dumps(hook))
        self.assertLess(got["tokens"], 140000)
        self.assertEqual(got["after"], "")  # the next tool call is allowed
        self.assertEqual(got["fresh"], [1, 1, 0])  # under the retire: no second compaction, no line to the owner
        self.assertEqual((got["packed"], got["sent"]), (2, [go, go]))  # one try per owner's line
        self.assertEqual(len(got["notes"]), 1, got["notes"])
        self.assertIn("151k", got["notes"][0])
        self.assertTrue(0 < got["seed"] < 140000, got["seed"])
        self.assertIn("pi's history alone starts at 145k", got["notes"][0])  # review4 F5: says why /new is the way out

    def test_no_extension_timer_outlives_a_reload(self):
        """review4 F4: pacer.ts's 60 s interval outlived /reload and read the stale ctx: `pi exiting due to
        uncaughtException: Error: This extension ctx is stale ... pacer.ts:119:43`. Each extension that arms one."""
        names = ["pacer.ts", "inbox.ts", "jobs.ts"]  # every extension that arms an interval
        got = node_env(TIMERS, clean_env(PACER_DATA=str(self.t / "pacer")), EXT, self.t, *names)
        for name in names:
            with self.subTest(name):
                self.assertEqual(got[name], {"armed": 1, "left": 0, "errs": []})

    def test_guards_run_the_opencode_plugins_and_retire_a_full_session(self):
        t = self.t
        plugins = t / ".opencode/plugins"
        plugins.mkdir(parents=True)
        (plugins / "git-guard.js").write_text(
            "export default { setup: async (ctx) => ctx.tool.hook('execute.before', async (e) => {\n"
            "  if (e.tool === 'bash' && /git push/.test(e.input.command)) throw new Error(`git: ${e.agent} may not push`)\n"
            "  if (e.tool === 'subagent' && e.input.agent === 'nope') throw new Error(`gate: ${e.input.prompt}`)\n"
            "  if (e.tool === 'grep') throw new Error(`grep: ${JSON.stringify(e.input)}`) }) }\n",
            encoding="utf-8")
        roles_json(t, {"builder": {"budget": {"retire": 100000}}})
        steps = [("builder", 5000, "bash", {"command": "git status"}), ("builder", 5000, "bash", {"command": "git push"}),
                 ("builder", 5000, "subagent", {"subagent_type": "nope", "prompt": "P", "description": "d"}),
                 ("builder", 150000, "read", {"path": "x"}), ("reviewer", 150000, "read", {"path": "x"}),
                 ("=builder", 150000, "read", {"path": "x"}), ("builder", 150000, "hop", {"to": "coordinator"}),
                 ("=builder", 150000, "hop", {"to": "coordinator"}), ("builder", 5000, "grep", {"path": "x", "include": "*.md"}),
                 ("builder", 5000, "grep", {"path": "x", "glob": "*.md"}), ("=builder", 5000, "read", {"path": "x"})]
        got = node_env(GUARDS, clean_env(), EXT / "guards.ts", t, json.dumps(steps))
        self.assertIs(got.pop(), True)  # the owner's refused turn is marked: role-model.ts compacts once it settles
        self.assertEqual(got[0], "")
        self.assertEqual(got[1], "git: builder may not push")
        self.assertEqual(got[2], "gate: P")
        self.assertTrue(got[3].startswith("ctx: RETIRE: builder session s9 is at 150k"), got[3])
        self.assertEqual(got[4], "")  # no budget for that role
        self.assertTrue(got[5].startswith("ctx: COMPACT: builder is at 150k"), got[5])  # the owner's one chat
        self.assertIn("compacts and goes on as builder by itself", got[5])
        self.assertTrue(got[6].startswith("ctx: RETIRE: builder"), got[6])  # a child's hop: no way past its retire
        self.assertEqual(got[7], "")  # the owner's chat: `hop` hands over past the retire, the chat compacts first
        # compacted: tools run; claude-sub.ts's way in, where the owner's own builder chat is OpenCode's `build` agent
        # (its `main_commit`), a child (got[1]) the lane `builder`
        # `grep`: pi drops an `include`, its key is `glob`; the guard must not take it for a filter
        self.assertEqual(got[8:], ['grep: {"path":"x"}', 'grep: {"path":"x","glob":"*.md"}', "", "git: build may not push"])

    def test_guards_hold_each_role_to_its_agent_file_s_permissions(self):
        t = self.t
        (t / ".opencode/agents").mkdir(parents=True)
        for who in ("coordinator", "helper", "product"):  # the real files: a project's, else the kit's groups
            src = next(p for p in (WORK.parents[1] / f".opencode/agents/{who}.md",
                                   WORK.parents[2] / f"team/dot-opencode/agents/{who}.md",
                                   WORK.parents[2] / f"always/dot-opencode/agents/{who}.md") if p.is_file())
            shutil.copyfile(src, t / f".opencode/agents/{who}.md")
        steps = [("coordinator", 0, "edit", {"path": "src/a.ts"}), ("coordinator", 0, "write", {"path": str(t / "docs/x.md")}),
                 ("coordinator", 0, "bash", {"command": "opencode run hi"}),
                 ("helper", 0, "bash", {"command": "git log --grep 'a|b'"}), ("helper", 0, "bash", {"command": "git log && rm x"}),
                 ("helper", 0, "edit", {"path": "a.md"}),
                 ("product", 0, "subagent", {"subagent_type": "architect", "prompt": "P", "description": "d"}),
                 ("product", 0, "subagent", {"subagent_type": "builder", "prompt": "P", "description": "d"}),
                 ("nobody", 0, "edit", {"path": "src/a.ts"})]
        got = node_env(GUARDS, clean_env(), EXT / "guards.ts", t, json.dumps(steps))
        self.assertTrue(got[0].startswith("permission: coordinator may not edit `src/a.ts`"), got[0])
        self.assertEqual(got[1], "")  # docs/*: allowed after the deny-all, the last match wins
        self.assertIn("may not shell `opencode run hi`", got[2])
        self.assertEqual(got[3], "")  # a quoted `|` is no second command
        self.assertTrue(got[4].startswith("permission: helper may not shell"), got[4])  # a chain with an `rm`
        self.assertIn("helper may not edit", got[5])
        self.assertEqual(got[6], "")
        self.assertIn("product may not subagent `builder`", got[7])
        self.assertEqual(got[8], "")  # no agent file: no rule

    def test_guards_refuse_killing_a_pid_the_role_did_not_start(self):
        t = self.t
        steps = [
            ("product", 0, "shell", {"command": "Stop-Process -Id 47468,36736"}),
            ("product", 0, "bash", {"command": "Stop-Process -Force 47468"}),
            ("builder", 0, "bash", {"command": "taskkill /F /PID 47468"}),
            ("builder", 0, "bash", {"command": "kill -9 47468"}),
            ("product", 0, "shell", {"command": "Stop-Process -Name node"}),
            ("product", 0, "bash", {"command": "git status && kill 47468"}),
            ("builder", 0, "bash", {"command": "kill -0 47468"}),
            ("builder", 0, "bash", {"command": "kill $pid"}),
            ("builder", 0, "shell", {"command": "Stop-Process -Id $p.Id"}),
            ("builder", 0, "bash", {"command": "git log --grep 'Stop-Process -Id 47468'"}),
        ]
        got = node_env(GUARDS, clean_env(), EXT / "guards.ts", t, json.dumps(steps))
        for i in range(6):
            self.assertIn("kill", got[i].lower(), (i, steps[i], got[i]))
        self.assertIn("47468", got[0])
        self.assertIn("36736", got[0])
        self.assertEqual(got[6:10], ["", "", "", ""])
        # a PID this role explicitly started passes; a second unowned PID in the same call is still refused
        own_script = "globalThis.__piOwnPids = new Set([47468]);\n" + GUARDS
        own = node_env(own_script, clean_env(), EXT / "guards.ts", t, json.dumps([
            ("builder", 0, "shell", {"command": "Stop-Process -Id 47468"}),
            ("builder", 0, "shell", {"command": "Stop-Process -Id 47468,36736"}),
        ]))
        self.assertEqual(own[0], "")
        self.assertIn("36736", own[1])
        self.assertNotIn("47468", own[1])

    @unittest.skipUnless(GUARD.is_file(), "no relpath-guard (a solo project)")
    def test_claude_code_s_shells_meet_the_real_shell_guard(self):
        t = self.t
        plugins, work = t / ".opencode/plugins", t / "tools/work"
        plugins.mkdir(parents=True)
        work.mkdir(parents=True)
        shutil.copyfile(GUARD, plugins / "relpath-guard.js")
        for f in ("main_work.mjs", "relpath.mjs"):  # the guard's imports
            shutil.copyfile(GUARD_TOOLS / f, work / f)
        (t / "ext").mkdir()
        for f in ("claude-sub.ts", "guards.ts"):
            shutil.copyfile(EXT / f, t / "ext" / f)
        ai = t / "node_modules/@earendil-works/pi-ai"
        ai.mkdir(parents=True)
        (ai / "package.json").write_text('{"name":"@earendil-works/pi-ai","type":"module","main":"index.js"}',
                                         encoding="utf-8")
        (ai / "index.js").write_text(PI_AI, encoding="utf-8")
        cmd = "[IO.File]::WriteAllText('x.txt','a')"
        got = node_env(SHELLS, clean_env(PI_ROLE="helper"), t / "ext", t,
                       json.dumps([["Bash", cmd], ["PowerShell", cmd], ["Read", cmd]]))
        self.assertIn("relpath", got[0].lower())
        self.assertEqual(got[1], got[0])  # PowerShell reaches the plugins as `shell`, refused like Bash
        self.assertEqual(got[2], "")

    def test_subagent_returns_at_once_and_posts_each_answer_back(self):
        t = self.t
        roles_json(t, {"builder": {"model": "claude-agent/opus-lane#high"}})
        (t / ".pi/prompts").mkdir(parents=True)
        (t / ".pi/prompts/builder.md").write_text("brief\n", encoding="utf-8")
        (t / "stub.mjs").write_text(STUB_PI, encoding="utf-8")
        log = t / "log.jsonl"
        env = clean_env(PI_SUBAGENT_BIN=json.dumps([NODE, str(t / "stub.mjs")]), STUB_LOG=str(log))
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        got = node_env(SPAWN, env, t / "subagent.ts", t)
        self.assertIn(f"session_id {got['id']}", got["a"])
        self.assertIn("claude-agent/opus-lane:high", got["a"])
        self.assertTrue(got["b"].startswith("Queued"), got["b"])
        self.assertTrue(got["c"].startswith("No session_id ../../x"), got["c"])  # a path never reaches record()
        self.assertFalse((t / "x.json").exists())
        self.assertTrue(got["d"].startswith("No session_id .."), got["d"])  # pi itself refuses an id it would get
        runs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["argv"][-1] for r in runs], ["/builder FIRST", "/builder SECOND"])
        self.assertEqual({r["role"] for r in runs}, {"builder"})
        for r in runs:
            self.assertEqual(r["argv"][r["argv"].index("--session-id") + 1], got["id"])
            self.assertEqual(r["argv"][r["argv"].index("--model") + 1], "claude-agent/opus-lane:high")
            self.assertIn("--approve", r["argv"])  # the parent runs this project's extensions: so does its child
        self.assertEqual([s[0] for s in got["sent"]], ["subagent-result"] * 2)
        self.assertIn("ANSWER /builder FIRST", got["sent"][0][1])
        self.assertEqual(got["sent"][0][2:], [True, "followUp"])
        rec = json.loads((t / ".work/pi-children" / f"{got['id']}.json").read_text(encoding="utf-8"))  # the watchdog's
        self.assertEqual({k: rec[k] for k in ("id", "role", "title", "busy", "outcome")},
                         {"id": got["id"], "role": "builder", "title": "d", "busy": False, "outcome": "succeeded"})

    def test_jobs_run_in_the_coordinator_s_chat_each_on_its_interval(self):
        """The owner's pi try 2026-12-18: `jobs.py sync --apply` made machine-wide automations that outlived the project;
        a pi seat runs tools/jobs/jobs.json's jobs itself, due by each one's stamp in `.work/pi-jobs/`."""
        t = self.t
        (t / "tools/jobs").mkdir(parents=True)
        (t / "tools/a.py").write_text("", encoding="utf-8")
        (t / "tools/jobs/jobs.json").write_text(json.dumps({"prefix": "auto", "jobs": [
            {"name": "darwin-job", "every": "1 minute", "os": ["darwin"], "run": ["tools/a.py"]},
            {"name": "none", "every": "1 minute", "run": ["tools/missing.py"]},
            {"name": "a", "every": "5 minutes", "run": ["tools/a.py"]}]}), encoding="utf-8")
        work = t / ".work"
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const fs = await import("node:fs"), [root, work] = [process.argv[2], process.argv[3]]
const out = [m.everyMs("5 minutes"), m.everyMs("4 hours"), m.everyMs("soon"), m.due(root, work, Date.now(), "plan9")]
fs.mkdirSync(work + "/pi-jobs", { recursive: true }); fs.writeFileSync(work + "/pi-jobs/a", "")
out.push(m.due(root, work, Date.now(), "plan9"), m.due(root, work, Date.now() + 301000, "plan9"))
console.log(JSON.stringify(out))"""
        got = node_env(script, clean_env(), EXT / "jobs.ts", t, work)
        self.assertEqual(got, [300000, 14400000, 0, "a", "", "a"])

    @unittest.skipUnless((GUARD_TOOLS / "alive.mjs").is_file(), "a solo deploy: no alive.mjs, alive-alarm.ts says nothing")
    def test_alive_alarm_appends_an_unseen_alert_to_the_owner_s_line_once(self):
        """pi.md's "What pi cannot do" listed alive-alarm.js as not ported: alive-alarm.ts is its pi twin."""
        t = self.t
        (t / "tools/work").mkdir(parents=True)
        for f in ("alive.mjs", "main_work.mjs"):  # alive.mjs re-exports mainWork
            shutil.copyfile(GUARD_TOOLS / f, t / "tools/work" / f)
        (t / "tools/jobs").mkdir(parents=True)
        (t / "tools/a.py").write_text("", encoding="utf-8")
        (t / "tools/jobs/jobs.json").write_text(json.dumps({"jobs": [{"name": "a", "every": "5 minutes",
                                                                       "run": ["tools/a.py"]}]}), encoding="utf-8")
        (t / ".pi/extensions").mkdir(parents=True)
        (t / ".pi/extensions/jobs.ts").write_text("", encoding="utf-8")  # a pi seat: its restart line
        (t / ".work/watch").mkdir(parents=True, exist_ok=True)
        (t / ".work/watch/alive-since").write_text("1\n", encoding="utf-8")  # looked long ago: no first grace (N8)
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}; m.default({ on: (n, f) => { handlers[n] = f } })
const ctx = { cwd: process.argv[2], sessionManager: { getSessionId: () => "s1" } }
const out = []
for (const text of ["hi", "hi again", "/coordinator"]) out.push(handlers.input ? await handlers.input({ text }, ctx) : null)
console.log(JSON.stringify(out))"""
        got = node_env(script, clean_env(), EXT / "alive-alarm.ts", t)
        self.assertEqual(got[0]["action"], "transform")
        self.assertEqual(got[0]["text"].split("\n\n"), ["hi", "ALERT critical off: a, no beat yet; restart: open the "
                         "coordinator's pi chat (`pi \"/coordinator\"`): .pi/extensions/jobs.ts runs the jobs there"])
        self.assertEqual(got[1:], [{"action": "continue"}] * 2)  # seen once; a /command goes as typed
        self.assertEqual(node_env(script, clean_env(PI_ROLE="builder"), EXT / "alive-alarm.ts", t), [None] * 3)

    def test_a_builder_s_done_needs_its_gate_and_report_and_children_shows_each_child(self):
        """The owner's pi try 2026-12-18: a builder answered DONE with no gate run and no report; pi had no child view."""
        t = self.t
        work = t / ".work"
        (work / "b1").mkdir(parents=True)
        (work / "b1/report.md").write_text("# b1\n", encoding="utf-8")
        (work / "pi-children").mkdir()
        (work / "pi-children/kid-1.json").write_text(json.dumps(
            {"id": "kid-1", "role": "builder", "title": "build b1", "busy": True, "updated": 0}), encoding="utf-8")
        sess = t / "agent/sessions/--x--"
        sess.mkdir(parents=True)
        (sess / "2026_kid-1.jsonl").write_text("\n".join(json.dumps(x) for x in (
            {"type": "session"}, {"type": "message", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "Reading the brief"}, {"type": "toolCall", "name": "bash", "arguments": {"command": "git status"}}]}},
            {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "x"}]}})), encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const [w, a] = [process.argv[2], process.argv[3]]
console.log(JSON.stringify({ bare: m.doneMiss(w, "builder", "DONE b1"), gate: m.doneMiss(w, "builder", "DONE b1\\nGATE abc1234 pass"),
  noreport: m.doneMiss(w, "builder", "DONE b2 GATE abc1234"), other: m.doneMiss(w, "reviewer", "DONE b1"),
  all: m.childrenView(w, "", a, 120000), one: m.childrenView(w, "kid", a), none: m.childrenView(w, "zz", a) }))"""
        got = node_env(script, clean_env(), t / "subagent.ts", work, t / "agent")
        self.assertIn("NOT DONE by the lane brief: no `GATE` line", got["bare"])
        self.assertEqual(got["gate"], "")
        self.assertIn("report.md", got["noreport"])
        self.assertNotIn("GATE", got["noreport"])
        self.assertEqual(got["other"], "")  # only a builder's DONE is held to the lane brief
        self.assertEqual(got["all"].splitlines(), ['builder "build b1" kid-1: RUNNING, updated 2m ago',
                                                   "  says: Reading the brief", '  runs bash {"command":"git status"}'])
        self.assertTrue(got["one"].startswith('builder "build b1" kid-1'), got["one"])
        self.assertTrue(got["none"].startswith("No child zz"), got["none"])

    def test_subagent_accepts_model_override_and_guards_forwards_it_to_spawn_gate(self):
        """Finding 2: pi's subagent tool takes optional `model`, passes it to the child as `--model`, and guards.ts
        forwards it to spawn-gate as `input.model` so `pass model=...` works on pi."""
        t = self.t
        roles_json(t, {"architect": {"model": "claude-agent/opus#high"}})
        (t / ".pi/prompts").mkdir(parents=True)
        (t / ".pi/prompts/architect.md").write_text("brief\n", encoding="utf-8")
        (t / "stub.mjs").write_text(STUB_PI, encoding="utf-8")
        plugins = t / ".opencode/plugins"
        plugins.mkdir(parents=True)
        (plugins / "spawn-gate.js").write_text(
            "export default { setup: async (ctx) => ctx.tool.hook('execute.before', async (e) => {\n"
            "  if (e.tool === 'subagent' && e.input.model !== 'claude-agent/haiku')\n"
            "    throw new Error(`gate: architect on ${e.input.model || 'registry'}; fix: pass model=claude-agent/haiku`)\n"
            "}) }\n", encoding="utf-8")
        log = t / "log.jsonl"
        env = clean_env(PI_SUBAGENT_BIN=json.dumps([NODE, str(t / "stub.mjs")]), STUB_LOG=str(log))
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        shutil.copyfile(EXT / "guards.ts", t / "guards.ts")
        script = """const url = (p) => new URL("file:///" + p.replace(/\\\\/g, "/")).href
const s = await import(url(process.argv[1] + "/subagent.ts")), g = await import(url(process.argv[1] + "/guards.ts"))
const tools = {}, sent = [], gHandlers = {}
s.default({ registerTool: (t) => { tools[t.name] = t }, registerCommand: () => {}, on: () => {},
  sendMessage: (x, o) => sent.push([x, o]) })
g.default({ on: (n, f) => { gHandlers[n] = f } })
const ctx = { cwd: process.argv[2], getContextUsage: () => ({ tokens: 0 }), sessionManager: { getSessionId: () => "s1" } }
await gHandlers.session_start({}, ctx)
const refused = await gHandlers.tool_call({ toolName: "subagent", input: { description: "d", prompt: "P", subagent_type: "architect" } }, ctx)
const allowed = await gHandlers.tool_call({ toolName: "subagent", input: { description: "d", prompt: "P", subagent_type: "architect", model: "claude-agent/haiku" } }, ctx)
const res = await tools.subagent.execute("c1", { description: "d", prompt: "P", subagent_type: "architect", model: "claude-agent/haiku#low" }, null, null, ctx)
for (let i = 0; i < 100 && sent.length < 1; i++) await new Promise((r) => setTimeout(r, 50))
const sid = res.details.sessionId, again = { description: "d", subagent_type: "architect", session_id: sid }
await tools.subagent.execute("c2", { ...again, prompt: "F1" }, null, null, ctx)  // the child is idle: a new run
await tools.subagent.execute("c3", { ...again, prompt: "F2" }, null, null, ctx)  // it runs: queued behind F1
for (let i = 0; i < 100 && sent.length < 3; i++) await new Promise((r) => setTimeout(r, 50))
console.log(JSON.stringify({ hasParam: Boolean(tools.subagent.parameters?.properties?.model),
  refused: refused?.reason ?? "", allowed: allowed?.reason ?? "", text: res.content[0].text, sid }))"""
        got = node_env(script, env, t, t)
        self.assertTrue(got["hasParam"], got)
        self.assertIn("pass model=claude-agent/haiku", got["refused"])
        self.assertEqual(got["allowed"], "")
        self.assertIn("claude-agent/haiku:low", got["text"])
        runs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        # review3 N1: the owner's word holds for each follow-up (session_id, no model), idle or queued, not roles.json's
        self.assertEqual([r["argv"][-1] for r in runs], ["/architect P", "/architect F1", "/architect F2"])
        self.assertEqual([r["argv"][r["argv"].index("--model") + 1] for r in runs], ["claude-agent/haiku:low"] * 3)
        kept = json.loads((t / f".work/pi-children/{got['sid']}.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["model"], "claude-agent/haiku#low")  # the gate reads it (role_gate.Facts.child_model)

    def test_children_view_separates_multiple_children_with_a_blank_line(self):
        """Finding 6: `/children` prints a blank line between children so markdown never runs one child onto the last."""
        t = self.t
        work = t / ".work"
        (work / "pi-children").mkdir(parents=True)
        (work / "pi-children/kid-1.json").write_text(json.dumps(
            {"id": "kid-1", "role": "plan-review", "title": "review 1", "busy": False, "outcome": "succeeded", "updated": 2000}), encoding="utf-8")
        (work / "pi-children/kid-2.json").write_text(json.dumps(
            {"id": "kid-2", "role": "architect", "title": "arch 1", "busy": False, "outcome": "succeeded", "updated": 1000}), encoding="utf-8")
        sess = t / "agent/sessions/--x--"
        sess.mkdir(parents=True)
        for kid, text in (("kid-1", "PLAN OK"), ("kid-2", "Fit ok")):
            (sess / f"2026_{kid}.jsonl").write_text("\n".join(json.dumps(x) for x in (
                {"type": "session"}, {"type": "message", "message": {"role": "assistant", "content": [
                    {"type": "text", "text": text}]}})), encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
console.log(JSON.stringify(m.childrenView(process.argv[2], "", process.argv[3], 62000)))"""
        got = node_env(script, clean_env(), t / "subagent.ts", work, t / "agent")
        self.assertIn("says: PLAN OK\n\narchitect ", got)

    def test_children_shows_running_claude_agent_child_steps_from_live_lines_and_transcript(self):
        """Finding 7: `/children` shows steps for a running `claude-agent` child from live `job.lines`
        (`message_update` `text_end`/`toolcall_end`) and falls back to Claude Code's transcript when pi's session file
        has no completed `assistant` entry yet."""
        t = self.t
        work = t / ".work"
        roles_json(t, {"plan-review": {"model": "claude-agent/opus"}})
        stub = t / "stub_live.mjs"
        ready = t / "ready.flag"
        stub.write_text(
            "import fs from 'node:fs'\n"
            "const ev = (e) => process.stdout.write(JSON.stringify({ type: 'message_update', assistantMessageEvent: e }) + '\\n')\n"
            "ev({ type: 'text_end', content: 'Checking the plan' })\n"
            "ev({ type: 'text_end', content: '⏺ Read(docs/BACKLOG.md)' })\n"
            "fs.writeFileSync(process.env.READY_FLAG, '1')\n"
            "setTimeout(() => {}, 10000)\n", encoding="utf-8")
        # Also seed a second running child not in `live` (e.g. after reload) whose steps live in Claude's transcript
        (work / "pi-children").mkdir(parents=True)
        (work / "pi-children/kid-tr.json").write_text(json.dumps(
            {"id": "kid-tr", "role": "architect", "title": "arch check", "busy": True, "updated": 1000}), encoding="utf-8")
        sess = t / "agent/sessions/--x--"
        sess.mkdir(parents=True)
        (sess / "2026_kid-tr.jsonl").write_text("\n".join(json.dumps(x) for x in (
            {"type": "session", "id": "kid-tr"},
            {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "go"}]}})), encoding="utf-8")
        claude_dir = t / "claude/projects/-x"
        claude_dir.mkdir(parents=True)
        import hashlib
        h = hashlib.sha256(b"kid-tr").hexdigest()
        tr_uuid = f"{h[:8]}-{h[8:12]}-4{h[13:16]}-a{h[17:20]}-{h[20:32]}"
        (claude_dir / f"{tr_uuid}.jsonl").write_text("\n".join(json.dumps(x) for x in (
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "Inspecting spec"},
                {"type": "tool_use", "id": "tu1", "name": "Read", "input": {"file_path": "/p/docs/VISION.md"}}]}},
        )), encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        script = """import fs from "node:fs"
const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const tools = {}, cmds = {}, handlers = {}, sent = []
m.default({ registerTool: (t) => { tools[t.name] = t }, registerCommand: (n, c) => { cmds[n] = c },
  on: (n, f) => { handlers[n] = f }, sendMessage: (x, o) => sent.push([x, o]) })
const ctx = { cwd: process.argv[2] }
await tools.subagent.execute("c1", { description: "Plan review p2", prompt: "review", subagent_type: "plan-review" }, null, null, ctx)
for (let i = 0; i < 100 && !fs.existsSync(process.env.READY_FLAG); i++) await new Promise((r) => setTimeout(r, 30))
await new Promise((r) => setTimeout(r, 100))
await cmds.children.handler("", ctx)
await handlers.session_shutdown()
console.log(JSON.stringify({ liveView: sent.find(([x]) => x.customType === "children")?.[0]?.content ?? "",
  trView: m.childrenView(process.argv[3], "kid-tr", process.argv[4], 61000) }))"""
        env = clean_env(PI_SUBAGENT_BIN=json.dumps([NODE, str(stub)]), READY_FLAG=str(ready),
                        PI_CODING_AGENT_DIR=str(t / "agent"), CLAUDE_CONFIG_DIR=str(t / "claude"))
        got = node_env(script, env, t / "subagent.ts", t, work, t / "agent")
        self.assertIn("says: Checking the plan", got["liveView"])
        self.assertIn("says: ⏺ Read(docs/BACKLOG.md)", got["liveView"])
        self.assertIn("says: Inspecting spec", got["trView"])
        self.assertIn("runs Read", got["trView"])
        self.assertIn("VISION.md", got["trView"])

    def test_children_command_escapes_windows_backslashes_before_send_message(self):
        """Finding 10: `/children` escapes backslashes in Windows paths before `sendMessage` so Markdown does not strip
        `\\.` (e.g. `\\.work`), while keeping inline code spans intact. review3 N7, the owner's try 2026-12-18: the
        model answered `/children`'s message as his words ("No child a" taken for an interview answer): it starts no
        turn (`triggerTurn: false`: pi 1.10.0 steers it into a running turn else) and the `context` hook keeps it out."""
        t = self.t
        work = t / ".work"
        (work / "pi-children").mkdir(parents=True)
        (work / "pi-children/kid-w.json").write_text(json.dumps(
            {"id": "kid-w", "role": "plan-review", "title": "review", "busy": False, "outcome": "succeeded", "updated": 2000}),
            encoding="utf-8")
        sess = t / "agent/sessions/--x--"
        sess.mkdir(parents=True)
        raw = r"Wrote C:\scratch\rv2-pi-exist2\.work\plan\p1\plan-review.md and kept `C:\keep\.work\a.md`"
        (sess / "2026_kid-w.jsonl").write_text("\n".join(json.dumps(x) for x in (
            {"type": "session"}, {"type": "message", "message": {"role": "assistant", "content": [
                {"type": "text", "text": raw}]}})), encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "subagent.ts", t / "subagent.ts")
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const cmds = {}, sent = [], on = {}
m.default({ registerTool: () => {}, registerCommand: (n, c) => { cmds[n] = c }, on: (n, f) => { on[n] = f },
  sendMessage: (x, o) => sent.push([x, o]) })
await cmds.children.handler("", { cwd: process.argv[2] })
const said = { role: "user", content: "go on" }, shown = { role: "custom", ...sent[0]?.[0] }
const ctx = await on.context?.({ type: "context", messages: [said, shown, { role: "assistant", content: [] }] }, {})
console.log(JSON.stringify([sent[0]?.[0]?.content ?? "", sent[0]?.[1] ?? null,
  (ctx?.messages ?? [said, shown]).map((x) => x.role)]))"""
        got, opts, kept = node_env(script, clean_env(PI_CODING_AGENT_DIR=str(t / "agent")), t / "subagent.ts", t)
        self.assertIn(r"C:\\scratch\\rv2-pi-exist2\\.work\\plan\\p1\\plan-review.md", got)
        self.assertIn(r"`C:\keep\.work\a.md`", got)
        self.assertEqual((opts or {}).get("triggerTurn"), False, opts)
        self.assertEqual(kept, ["user", "assistant"])  # the next prompt's context: no `/children` text

    def test_inbox_sends_the_watchdog_s_files_into_a_coordinator_chat(self):
        got = node_env(INBOX, clean_env(PI_INBOX_MS="50"), EXT / "inbox.ts", self.t)
        self.assertEqual(got[0], [[], True, False])  # not the coordinator: untouched, no heartbeat
        self.assertEqual(got[1], [[["WATCH coordinatorfalse", None]], False, True])
        self.assertEqual(got[2], [[["WATCH coordinatortrue", {"deliverAs": "followUp"}]], False, True])

    def test_a_typed_role_template_switches_to_its_model(self):
        t = self.t
        roles_json(t, {"coordinator": {"model": "claude-agent/opus#xhigh"}, "lane": {"model": "{{" + "M_LANE}}"}})  # split: a deploy fills a whole one
        (t / ".opencode/commands").mkdir(parents=True)
        (t / ".opencode/commands/review.md").write_text("---\nagent: coordinator\n---\nx\n", encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "role-model.ts", t / "role-model.ts")
        got = node_env(ROLE, clean_env(), t / "role-model.ts", t,
                       json.dumps(["/coordinator go", "/review", "/lane", "/nothing", "plain text"]))
        want_c = [["entry", "coordinator"], ["model", "claude-agent/opus"], ["thinking", "xhigh"]]
        self.assertEqual(got[0], [want_c, "coordinator"])
        self.assertEqual(got[1], [want_c, "coordinator"])
        self.assertEqual(got[2], [[["entry", "lane"]], "lane"])  # an unfilled model: the role only
        self.assertEqual(got[3], [[], "lane"])
        self.assertEqual(got[4], [[], "lane"])

    def test_hop_goes_on_in_the_same_chat_as_the_role_once_the_turn_settles(self):
        """The owner 2026-12-18: the setup chat "becomes my chat with coordinator"; the owner never switches roles."""
        t = self.t
        roles_json(t, {"coordinator": {"model": "claude-agent/opus"}, "product": {"model": "claude-agent/opus"}})
        (t / ".pi/prompts").mkdir(parents=True)
        for role in ("coordinator", "product"):
            (t / f".pi/prompts/{role}.md").write_text("brief\n", encoding="utf-8")
        (t / ".opencode/commands").mkdir(parents=True)
        (t / ".opencode/commands/product.md").write_text("---\nagent: product\n---\nPlan. End with PLANNED <ids>.\n",
                                                         encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "role-model.ts", t / "role-model.ts")
        got = node_env(HOP, clean_env(PI_IDLE_MS="50"), t / "role-model.ts", t)
        self.assertEqual(got["tools"], ["hop"])
        self.assertTrue(got["bad"].startswith('No role "nope"'), got["bad"])
        self.assertIn("/product plan it goes into this chat", got["good"])
        self.assertEqual(got["early"], 0)  # never mid-turn
        self.assertEqual(got["sent"], [["/product plan it", {"expandPromptTemplates": True}]])  # once
        self.assertTrue(got["sp"].startswith("S\n\nThis chat is the owner's only chat"), got["sp"])
        self.assertIn("calls `hop` with to=coordinator", got["sp"])
        self.assertEqual("S" + got["app"], got["sp"])  # what claude-sub.ts appends: Claude never sees pi's prompt
        # the kit-pi-all-green live run: the product pass ended `PLANNED ...` without its hop back; the extension sends it
        self.assertEqual(got["back"], [["/coordinator The product pass ended: PLANNED 2 `a`, 3 `b` review=PLAN OK"],
                                       # the weather-dashboard chat 2026-12-19: product ended with a question and
                                       # sat 14.5 h; no line for PI_IDLE_MS sends it back. The coordinator's own, an Esc: none
                                       ["/coordinator The product chat went idle: Two calls are yours: 1a or 1b?"], [], [],
                                       # the Owner try: a builder's round ended with no hop; its last line goes back
                                       ["/coordinator The builder pass ended: Next: convert-core."],
                                       [], [], [],  # a retire stop (goes on as builder), an error, an Esc: none
                                       []])  # the owner answered in time: stays product
        child = node_env(HOP, clean_env(PI_ROLE="builder", PI_IDLE_MS="50"), t / "role-model.ts", t)  # a subagent: neither
        self.assertEqual((child["tools"], child["sp"], child["sent"], child["back"]), ([], None, [], [[]] * 9))

    def test_the_owner_s_chat_compacts_past_a_role_s_retire_and_goes_on_as_that_role(self):
        """The kit-pi-all-green live run: the builder hopped into a 170k chat, hit its 175k retire mid-merge, every tool
        was refused and it told the owner to start a fresh session."""
        t = self.t
        roles_json(t, {r: {"model": "claude-agent/opus", "budget": {"retire": 100000}} for r in ("coordinator", "builder")})
        (t / ".pi/prompts").mkdir(parents=True)
        for role in ("coordinator", "builder"):
            (t / f".pi/prompts/{role}.md").write_text("brief\n", encoding="utf-8")
        typebox_stub(t)
        shutil.copyfile(EXT / "role-model.ts", t / "role-model.ts")
        got = node_env(COMPACT, clean_env(), t / "role-model.ts", t)
        self.assertEqual(got["out"], [[[], []],  # under the retire: nothing
                                      [[True], [f"/builder {got['go']}"]],  # past it: compacts, goes on as builder
                                      [[], []],  # still past it, no owner's line since: no second compaction
                                      [[True], ["/coordinator merged x"]],  # a hop past half the next role's retire
                                      [[], ["/coordinator merged x"]],  # a hop under half: as is
                                      [[], []],  # an Esc: nothing
                                      [[True], []],  # a failed compaction: no go-on line, so no loop
                                      [[], []],
                                      [[True], ["/coordinator merged x"]],  # a failed one still sends the hop
                                      [[True], []],  # a real compaction error still logs
                                      # the weather-dashboard chat 2026-12-19: only the inbox's lines since a
                                      # compaction; it freed tokens, so a hop at 161k compacts again
                                      [[], []], [[True], ["/coordinator merged x"]], [[], []],
                                      [[True], [f"/builder {got['go']}"]],  # refused under pi's count: compacts
                                      [[], []]])  # that one freed nothing: no loop, one line to the owner
        self.assertEqual(got["errs"], ["[role-model] compaction failed: API 500"])
        self.assertEqual(len(got["notes"]), 1, got["notes"])
        self.assertIn("/new, then /builder", got["notes"][0])
        child = node_env(COMPACT, clean_env(PI_ROLE="builder"), t / "role-model.ts", t)  # a subagent hands over instead
        self.assertEqual(child["out"], [[[], []]] * 15)


PACER_JS = WORK.parents[2] / "opencode-global" / "plugins" / "pacer"  # the kit's pacer plugin: its parseArgs, applyOp
PACE = """const url = (p) => new URL("file:///" + p.replace(/\\\\/g, "/")).href
const m = await import(url(process.argv[1] + "/pacer.ts")), s = await import(url(process.argv[1] + "/claude-sub.ts"))
const handlers = {}, cmds = {}, notes = []
m.default({ on: (n, f) => { handlers[n] = f }, registerCommand: (n, o) => { cmds[n] = o }, sendUserMessage: () => {} })
const ctx = { cwd: process.argv[2], sessionManager: { getSessionId: () => "s1" }, ui: { notify: (t) => notes.push(t) } }
const out = { loaded: Object.keys(handlers).sort(), cmds: Object.keys(cmds).sort() }
if (handlers.input) {
  await handlers.session_start({}, ctx)
  out.typed = await handlers.input({ text: "hi", source: "interactive" }, ctx)
  out.inbox = await handlers.input({ text: "a drop", source: "extension" }, ctx)
  out.bash = await handlers.tool_call({ toolName: "bash" }, ctx)
  out.claude = s.pacerHold({ tool_name: "Bash" })
  out.spawn = await handlers.tool_call({ toolName: "subagent" }, ctx)
  out.now = await handlers.input({ text: "now: go", source: "interactive" }, ctx)
  out.bashNow = (await handlers.tool_call({ toolName: "bash" }, ctx)) ?? null
  out.claudeSpawn = s.pacerHold({ tool_name: "mcp__pi__subagent" })
  if (process.argv[3]) {
    out.on = await m.command("on", "s1", "pi demo", process.env.PACER_DATA, process.argv[3])
    out.paced = m.heldWhy("s1")
    out.batch = await m.command("batch on", "s1", "pi demo", process.env.PACER_DATA, process.argv[3])
  }
  out.notes = notes
}
console.log(JSON.stringify(out))"""


@unittest.skipUnless(NODE, "no node")
@unittest.skipUnless(TS, TS_WHY)
class Pacer(unittest.TestCase):
    """pi.md's "What pi cannot do" listed the whole pacer: pacer.ts is its global hold, notices and `/pacer` in pi."""

    def test_the_global_hold_stops_the_owner_s_line_and_tools_until_now(self):
        import time
        t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, t, True)
        data = t / "pacer"
        data.mkdir()
        (data / "toggles.json").write_text(json.dumps({"week": False, "global": True, "slots": {}}), encoding="utf-8")
        state = {"mode": "HOLD", "lanes": 0, "why": "5 h at 95%", "at": time.time()}
        (data / "state.json").write_text(json.dumps(state), encoding="utf-8")
        plugin = PACER_JS if (PACER_JS / "index.js").is_file() else ""
        ext, ai = t / "ext", t / "node_modules/@earendil-works/pi-ai"  # claude-sub.ts's import, stubbed as Greens does
        ext.mkdir()
        for f in ("pacer.ts", "claude-sub.ts"):
            shutil.copyfile(EXT / f, ext / f)
        ai.mkdir(parents=True)
        (ai / "package.json").write_text('{"name":"@earendil-works/pi-ai","type":"module","main":"index.js"}',
                                         encoding="utf-8")
        (ai / "index.js").write_text(PI_AI, encoding="utf-8")
        got = node_env(PACE, clean_env(PACER_DATA=str(data), PACER_PLUGIN=str(t / "none")), ext, t, plugin)
        why = "pacer: HOLD (5 h at 95%), global hold on"
        self.assertEqual((got["loaded"], got["cmds"]), (["input", "session_shutdown", "session_start", "tool_call"], ["now", "pacer"]))
        self.assertEqual((got["typed"], got["inbox"]), ({"action": "handled"}, {"action": "continue"}))
        self.assertEqual(got["notes"][0], f"{why}: this line was not sent. Start it with `now:` to send it anyway.")
        self.assertEqual(got["bash"], {"block": True, "terminate": True,
                                       "reason": f"{why}: this turn stops here; say `now: ...` to go on (`/pacer` shows it)"})
        self.assertEqual(got["claude"], got["bash"]["reason"])  # claude-sub's PreToolUse hook: the same refusal
        spawn = f"{why}: no new lane until the mode lifts (`/pacer` shows it)"
        self.assertEqual((got["spawn"], got["claudeSpawn"]), ({"block": True, "terminate": False, "reason": spawn}, spawn))
        self.assertEqual(got["now"], {"action": "transform", "text": "now: go\n\npacer: mode HOLD, lanes ≤0 (5 h at 95%)"})
        self.assertIsNone(got["bashNow"])  # a turn begun `now:` goes on
        if plugin:
            self.assertEqual((got["on"], got["paced"]), ("[pacer] slot main (pi demo): pace on.", ""))  # a paced slot: not held
            self.assertTrue(got["batch"].startswith("pacer: batching has no pi twin"))
            self.assertTrue(json.loads((data / "toggles.json").read_text(encoding="utf-8"))["slots"]["main"]["pace"])
        state["at"] -= 16 * 60  # an old number never holds
        (data / "state.json").write_text(json.dumps(state), encoding="utf-8")
        stale = node_env(PACE, clean_env(PACER_DATA=str(data), PACER_PLUGIN=str(t / "none")), ext, t, "")
        self.assertEqual((stale["typed"], stale.get("bash")), ({"action": "continue"}, None))
        self.assertEqual(node_env(PACE, clean_env(PI_ROLE="builder", PACER_DATA=str(data)), ext, t, ""),
                         {"loaded": [], "cmds": []})  # never in a child: pacer never stops a running lane

    def test_pacer_commands_bypass_hold_and_subagent_denial_does_not_terminate_claude_turn(self):
        import time
        t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, t, True)
        data = t / "pacer"
        data.mkdir()
        (data / "toggles.json").write_text(json.dumps({"week": False, "global": True, "slots": {}}), encoding="utf-8")
        (data / "state.json").write_text(json.dumps({"mode": "HOLD", "lanes": 0, "why": "5 h at 95%",
                                                     "at": time.time()}), encoding="utf-8")
        ext, ai = t / "ext", t / "node_modules/@earendil-works/pi-ai"
        ext.mkdir()
        for f in ("pacer.ts", "claude-sub.ts"):
            shutil.copyfile(EXT / f, ext / f)
        ai.mkdir(parents=True)
        (ai / "package.json").write_text('{"name":"@earendil-works/pi-ai","type":"module","main":"index.js"}',
                                         encoding="utf-8")
        (ai / "index.js").write_text(PI_AI, encoding="utf-8")
        script = """const url = (p) => new URL("file:///" + p.replace(/\\\\/g, "/")).href
const m = await import(url(process.argv[1] + "/pacer.ts")), s = await import(url(process.argv[1] + "/claude-sub.ts"))
const handlers = {}; m.default({ on: (n, f) => { handlers[n] = f }, registerCommand: () => {}, sendUserMessage: () => {} })
const ctx = { cwd: process.argv[2], sessionManager: { getSessionId: () => "s1" }, ui: { notify: () => {} } }
await handlers.session_start({}, ctx)
const out = {
  pacerCmd: await handlers.input({ text: "/pacer global off", source: "interactive" }, ctx),
  pacerBare: await handlers.input({ text: "/pacer", source: "interactive" }, ctx),
  bashReply: s.pacerReply ? s.pacerReply({ tool_name: "Bash" }) : null,
  spawnReply: s.pacerReply ? s.pacerReply({ tool_name: "mcp__pi__subagent" }) : null,
  nowBare: await handlers.input({ text: "/now", source: "interactive" }, ctx),
  nowCmd: await handlers.input({ text: "/now go", source: "interactive" }, ctx),
  bashAfterNow: (await handlers.tool_call({ toolName: "bash" }, ctx)) ?? null,
  statusNoPlugin: await m.command("", "s1", "pi demo", process.env.PACER_DATA, process.argv[2] + "/missing"),
}
const fs = await import("node:fs")
fs.writeFileSync(process.env.PACER_DATA + "/toggles.json", JSON.stringify({ week: false, global: false, slots: {} }))
out.slashUnheld = await handlers.input({ text: "/children", source: "interactive" }, ctx)
out.plainUnheld = await handlers.input({ text: "hi", source: "interactive" }, ctx)
console.log(JSON.stringify(out))"""
        got = node_env(script, clean_env(PACER_DATA=str(data), PACER_PLUGIN=str(t / "none")), ext, t)
        self.assertEqual(got["pacerCmd"], {"action": "continue"})
        self.assertEqual(got["pacerBare"], {"action": "continue"})
        self.assertEqual(got["nowBare"], {"action": "continue"})
        self.assertEqual(got["nowCmd"], {"action": "continue"})
        self.assertIsNone(got["bashAfterNow"])
        self.assertIn("pacer: mode HOLD", got["statusNoPlugin"])
        self.assertEqual(got["slashUnheld"], {"action": "continue"})
        self.assertEqual(got["plainUnheld"]["action"], "transform")
        self.assertEqual(got["bashReply"]["continue"], False)
        self.assertEqual(got["bashReply"]["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("continue", got["spawnReply"])
        self.assertEqual(got["spawnReply"]["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
