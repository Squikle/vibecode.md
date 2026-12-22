// claude-sub (pi): provider `claude-agent`, Claude through the owner's Claude Code login, as OpenCode's built-in
// `claude-agent` provider does. It drives the installed `claude` CLI over its stream-json wire, the wire the Claude
// Agent SDK speaks (the SDK is not installed and the kit installs nothing); no API key, no OAuth token handled here.
// What makes Claude Code good on Claude stays Claude Code's:
// - its own system prompt and cache breakpoints: pi's prompt is not sent; pi's `--append-system-prompt` text is
//   appended (`--append-system-prompt`), with what other extensions add to pi's prompt for it
//   (`globalThis.__piSystemAppend`, name -> text: role-model.ts's HOP_RULE; the kit-pi-all-green live run 2026-12-18:
//   a `before_agent_start` systemPrompt change alone never reached Claude), and the AGENTS.md files pi loaded go into
//   the session's first user message
//   as a <system-reminder>, where Claude Code puts CLAUDE.md;
// - its own Read/Edit/Write/Bash/PowerShell/Grep/Glob (the rest: OFF): pi's read/bash/edit/write/grep/find/ls are
//   not offered; pi's other tools
//   (subagent, ...) reach Claude as the in-process MCP server `pi` (control_request `mcp_message`), and a call ends
//   pi's turn with `toolUse` so pi runs it, its result answering the pending MCP call on the next turn;
// - its per-model thinking and effort: pi's `medium` (and `off`) leave Claude Code's default; other levels set
//   `--effort`.
// Each Claude Code tool call passes guards.ts's checks through a PreToolUse hook callback; a Read, Grep or Glob below a
// folder with its own AGENTS.md gets it back through a PostToolUse one (nested-rules.ts's `__piNestedRules`). pi's
// skills list goes into the first user message beside the AGENTS.md files. A message's usage is its turn's sum (each
// API call's), `totalTokens` and `usage.last` its last call's (pi's compaction count; OpenCode's step tokens).
// One live `claude` per pi
// session; its Claude session id comes from pi's, so a restart resumes it (`--resume`). pi's history no longer
// extending the last turn (a compaction, /tree) starts a fresh Claude session with pi's history replayed as text.
// A compacted history is its own Claude session (seedOf), so a restart or /reload resumes that one, never the full
// pre-compaction session (the kit-pi-all-green live run: pi compacted, /reload resumed the 183k Claude session, the
// context stayed past the builder's retire and the chat compacted in a loop). When pi's own history is too small to
// compact (the Claude session holds the size: Claude Code's tools ran inside it; the weather-dashboard try: 151k, 63
// pi entries, `Nothing to compact`, every tool refused), role-model.ts asks for a fresh one (globalThis.__piClaudeFresh):
// the next turn opens an unused `#n` of the seed with pi's history replayed. globalThis.__piClaudeContext is the
// Claude session's own newest API call, for guards.ts's retire check: pi's count is its last message's, stale
// until the fresh turn's reply lands.
// `PI_CLAUDE_BIN` (a path, or a JSON argv) replaces `claude` (the tests' stub).
import { spawn, spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { existsSync, readdirSync, readFileSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { calculateCost, createAssistantMessageEventStream, getCurrentSystemPrompt, getCurrentTools } from "@earendil-works/pi-ai"

const PROVIDER = "claude-agent"
const OWN = new Set(["read", "bash", "edit", "write", "grep", "find", "ls"])  // pi tools Claude Code has its own of
// Claude Code's tools left on: a guard covers them (Bash, PowerShell: guards.ts; every one: the retire check) or they
// only read; Edit and Write are pi's own edit and write. Every other tool of claude 2.1.317's init list is OFF:
// subagents are pi's (role models, spawn-gate), no one answers in -p, and the rest act outside the project (pushes,
// remote triggers, other projects, schedules, worktrees) with no guard; plan mode waits for an approval no one gives in
// -p. A tool a later claude adds is on until named here.
export const OFF = ["Task", "Agent", "AskUserQuestion", "CronCreate", "CronDelete", "CronList", "DesignSync",
  "EnterPlanMode", "ExitPlanMode", "EnterWorktree", "ExitWorktree", "ListAgents", "Monitor", "NotebookEdit", "PushNotification", "RemoteTrigger",
  "ReportFindings", "ScheduleWakeup", "SendMessage", "SendToProject", "SendToProjectContext", "Skill", "TaskStop",
  "Workflow"].join(",")
const SHELLS: Record<string, string> = { Bash: "bash", PowerShell: "shell" }  // the names the guard plugins read
const EFFORT: Record<string, string> = { minimal: "low", low: "low", high: "high", xhigh: "xhigh", max: "max" }
const ARG_MAX = 24000  // an append over this goes into the reminder: Windows' command line ends at 32767 chars
const BASE = ["opus", "sonnet", "haiku", "fable"]
// Claude Code reads its own alias `opus` as the model it shipped with: name the newest (role_envs.py `FAMILIES`).
const FULL: Record<string, string> = { opus: "claude-opus-5-6", sonnet: "claude-sonnet-5-6" }
const QUIET = Number(process.env.PI_CLAUDE_QUIET_MS) || 60000  // streamSimple: a result before any API call

let promptOpts: any = null  // the last before_agent_start's systemPromptOptions
const seats = new Map<string, any>()
const fresh = new Set<string>()  // pi sessions whose next turn opens a fresh Claude session
const live = new Map<string, number>()  // pi session -> its Claude session's newest API call's context
const seeded = new Map<string, number>()  // pi session -> its fresh Claude session's first API call (pi's history alone)

const bin = () => {
  const b = process.env.PI_CLAUDE_BIN || "claude"
  return b.startsWith("[") ? JSON.parse(b) as string[] : [b]
}
const configDir = () => process.env.CLAUDE_CONFIG_DIR || join(homedir(), ".claude")

function jsonc(path: string) {
  try {
    const t = readFileSync(path, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "")
    return JSON.parse(t.replace(/,(\s*[}\]])/g, "$1"))
  } catch { return null }
}

// OpenCode's aliases (`opus-lane` → `opus`, context limits), where the owner's config has them: role models name them.
function aliases(): Record<string, any> {
  const dir = process.env.XDG_CONFIG_HOME || join(homedir(), ".config")
  for (const f of ["opencode.jsonc", "opencode.json"]) {
    const c = jsonc(join(dir, "opencode", f))
    if (c) return c?.provider?.[PROVIDER]?.models ?? {}
  }
  return {}
}

export function cliModel(id: string, known = aliases()) {
  const own = id.endsWith("-lane") ? id.slice(0, -5) : id
  return known[id]?.modelID ?? FULL[own] ?? own
}

// The models pi lists: the role registry's `claude-agent/*` ids, OpenCode's aliases and Claude Code's own aliases.
export function models(cwd: string, known = aliases()) {
  const reg = jsonc(join(cwd, "tools", "work", "roles.json"))
  const ids = new Set(BASE)
  for (const id of Object.keys(known)) ids.add(id)
  for (const r of Object.values<any>(reg?.roles ?? {})) {
    const m = String(r?.model ?? "")
    if (m.startsWith(PROVIDER + "/")) ids.add(m.slice(PROVIDER.length + 1).split("#")[0])
  }
  return [...ids].map((id) => ({
    id, name: `${id} (Claude Code login)`, reasoning: true, input: ["text", "image"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: Number(process.env.PI_CLAUDE_CONTEXT) || known[id]?.limit?.context || 200000, maxTokens: 64000,
  }))
}

export function uuidOf(sid: string) {
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(sid)) return sid.toLowerCase()
  const h = createHash("sha256").update(sid).digest("hex")
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20, 32)}`
}

// pi's summary text a compacted history opens with (pi's messages.js COMPACTION_SUMMARY_PREFIX)
const COMPACTED = "The conversation history before this point was compacted into the following summary:"

// The id a pi history's Claude sessions are made from: pi's session id, or, once its history opens with a compaction
// summary, that id and the summary's time.
export function seedOf(sid: string, msgs: any[]) {
  const first = msgs?.[0]
  const text = typeof first?.content === "string" ? first.content : first?.content?.[0]?.text ?? ""
  return first?.role === "user" && text.startsWith(COMPACTED) ? `${sid}@${first.timestamp}` : sid
}

// The first `#n` of a seed past `n` with no Claude transcript: a fresh session, never a resume.
function unused(seed: string, n: number) {
  do n++; while (hasTranscript(uuidOf(`${seed}#${n}`)))
  return n
}

function hasTranscript(uuid: string) {
  try {
    const p = join(configDir(), "projects")
    return readdirSync(p).some((d) => existsSync(join(p, d, `${uuid}.jsonl`)))
  } catch { return false }
}

// (append, reminder): what Claude Code's prompt gets after it, and the first user message's context.
export function prompts(opts: any, systemPrompt = "", extra = "") {
  let append = String(opts?.appendSystemPrompt ?? "") + extra
  const files: any[] = opts?.contextFiles ?? []
  const parts = files.map((f) => `Contents of ${f.path}:\n\n${f.content}`)
  const skills = (opts?.skills ?? []).filter((s: any) => s?.name && !s.disableModelInvocation)
  if (skills.length) parts.push(["The following skills provide specialized instructions for specific tasks. Use the " +
    "Read tool to load a skill's file when the task matches its description; resolve relative paths against the " +
    "skill's directory.", "<available_skills>", ...skills.map((s: any) => `  <skill>\n    <name>${s.name}</name>\n` +
      `    <description>${s.description ?? ""}</description>\n    <location>${s.filePath}</location>\n  </skill>`),
    "</available_skills>"].join("\n"))
  if (!opts) {  // no before_agent_start yet: pi's own rendering of the same files
    const i = systemPrompt.indexOf("Project-specific instructions and guidelines:")
    if (i >= 0) parts.push(systemPrompt.slice(i))
  }
  if (append.length > ARG_MAX) { parts.push(append); append = "" }
  const reminder = parts.length ? ["<system-reminder>", "As you answer the user's questions, you can use the " +
    "following context (the project's instructions pi loaded):", ...parts, "</system-reminder>"].join("\n\n") : ""
  return { append, reminder }
}

const textOf = (content: any) => typeof content === "string" ? content
  : (content ?? []).filter((c: any) => c.type === "text").map((c: any) => c.text).join("\n")

// pi's history as text, for a fresh Claude session that has to go on from it (pi's system messages: its prompt and
// tools, not the conversation).
export function replay(msgs: any[]) {
  return msgs.filter((m) => m.role !== "system").map((m) => {
    if (m.role === "user") return `[user]\n${textOf(m.content)}`
    if (m.role === "toolResult") return `[${m.toolName} result${m.isError ? ", an error" : ""}]\n${textOf(m.content)}`
    const calls = (m.content ?? []).filter((c: any) => c.type === "toolCall")
      .map((c: any) => `[called ${c.name} ${JSON.stringify(c.arguments)}]`)
    return `[assistant]\n${[textOf(m.content), ...calls].filter(Boolean).join("\n")}`
  }).join("\n\n")
}

const brief = (name: string, input: any) => {
  const v = input?.command ?? input?.file_path ?? input?.pattern ?? input?.path ?? input?.url ?? input?.query
  return `⏺ ${name}(${String(v ?? JSON.stringify(input ?? {})).slice(0, 160)})`
}

function write(seat: any, o: any) {
  if (!seat.dead) seat.child.stdin.write(JSON.stringify(o) + "\n")
}

// A PreToolUse hook's input (`tool_name`, `tool_input`) through guards.ts: its refusal, or "".
export async function guard(input: any, cwd: string) {
  const name = String(input?.tool_name ?? "")
  const check = (globalThis as any).__piGuards
  if (name.startsWith("mcp__pi__") || typeof check !== "function") return ""  // pi's own tool_call guards those
  try {
    return String(await check(SHELLS[name] ?? name.toLowerCase(), input?.tool_input ?? {}, cwd) || "")
  } catch (e: any) { return `guard: ${e?.message ?? e}` }
}

// A PreToolUse hook's input through pacer.ts's global hold (`mcp__pi__subagent` → `subagent`): its refusal, or "".
export function pacerHold(input: any) {
  const hold = (globalThis as any).__piPacerHold
  try { return typeof hold === "function" ? String(hold(String(input?.tool_name ?? "").replace(/^mcp__pi__/, "")) || "") : "" }
  catch { return "" }
}

// The PreToolUse hook response for pacer.ts's global hold: a spawn is denied alone; any other tool ends the turn.
export function pacerReply(input: any) {
  const held = pacerHold(input)
  if (!held) return null
  const stop = String(input?.tool_name ?? "").replace(/^mcp__pi__/, "") !== "subagent"
  return { ...(stop ? { continue: false, stopReason: held } : {}),
    hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: held } }
}

// A PostToolUse hook's input after Claude Code's Read, Grep or Glob: the nested AGENTS.md files it brings, as
// nested-rules.ts appends them to pi's own read; "" when none or that extension is not loaded.
export function rules(input: any, cwd: string) {
  const find = (globalThis as any).__piNestedRules
  const i = input?.tool_input ?? {}
  if (typeof find !== "function") return ""
  try { return String(find(String(i.file_path ?? i.path ?? "."), cwd) || "") } catch { return "" }
}

async function control(seat: any, o: any) {
  const r = o.request ?? {}
  const reply = (response: any) =>
    write(seat, { type: "control_response", response: { subtype: "success", request_id: o.request_id, response } })
  if (r.subtype === "mcp_message") {
    const m = r.message ?? {}
    const rpc = (x: any) => reply({ mcp_response: { jsonrpc: "2.0", id: m.id ?? 0, ...x } })
    if (m.id === undefined) return rpc({ result: {} })  // a notification
    if (m.method === "initialize") return rpc({ result: { protocolVersion: m.params?.protocolVersion ?? "2025-06-18",
      capabilities: { tools: {} }, serverInfo: { name: "pi", version: "1" } } })
    if (m.method === "tools/list") return rpc({ result: { tools: seat.tools.map((t: any) =>
      ({ name: t.name, description: t.description ?? "", inputSchema: t.parameters ?? { type: "object" } })) } })
    if (m.method === "tools/call") {
      const call = { type: "toolCall", id: `mcp_${seat.n}_${m.id}`, name: m.params?.name, arguments: m.params?.arguments ?? {} }
      seat.calls.set(call.id, (result: any) => rpc({ result }))
      return seat.sink ? seat.sink({ type: "pi_call", call }) : seat.queue.push({ type: "pi_call", call })
    }
    return rpc({ error: { code: -32601, message: `pi: no ${m.method}` } })
  }
  if (r.subtype === "can_use_tool") return reply({ behavior: "allow", updatedInput: r.input ?? {} })
  if (r.subtype === "hook_callback" && r.callback_id === "pi_rules")
    return reply((t => t ? { hookSpecificOutput: { hookEventName: "PostToolUse", additionalContext: t } } : {})(rules(r.input, seat.cwd)))
  if (r.subtype === "hook_callback") {
    const held = pacerReply(r.input)  // pacer.ts's global hold: spawn denied, any other tool ends Claude Code's turn
    if (held) return reply(held)
    const why = await guard(r.input, seat.cwd)
    return reply(why ? { hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny",
      permissionDecisionReason: why } } : {})
  }
  write(seat, { type: "control_response", response: { subtype: "error", request_id: o.request_id, error: `pi: no ${r.subtype}` } })
}

function stop(seat: any) {
  seat.dead = true
  for (const answer of seat.calls.values()) answer({ content: [{ type: "text", text: "pi: the session restarted" }], isError: true })
  const pid = seat.child?.pid
  try {
    if (pid && process.platform === "win32") spawnSync("taskkill", ["/T", "/F", "/PID", String(pid)], { windowsHide: true, stdio: "ignore", timeout: 5000 })
    else if (pid) process.kill(-pid, "SIGKILL")
    else seat.child.kill()
  } catch { try { seat.child.kill() } catch {} }
}

export function argv(o: { model: string, effort: string, uuid: string, resume: boolean, append: string, mcp: boolean }) {
  const a = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
    "--include-partial-messages", "--model", o.model, ...(o.effort ? ["--effort", o.effort] : []),
    ...(o.resume ? ["--resume", o.uuid] : ["--session-id", o.uuid]), "--permission-prompt-tool", "stdio",
    "--disallowedTools", OFF, "--setting-sources", "", "--strict-mcp-config"]
  if (o.mcp) a.push("--mcp-config", JSON.stringify({ mcpServers: { pi: { type: "sdk", name: "pi" } } }))
  if (o.append) a.push("--append-system-prompt", o.append)
  return a
}

function open(sid: string, n: number, key: string, o: any) {
  const uuid = uuidOf(n ? `${sid}#${n}` : sid)
  const resume = hasTranscript(uuid)
  const [cmd, ...pre] = bin()
  const child = spawn(cmd, [...pre, ...argv({ ...o, uuid, resume })], { cwd: o.cwd, stdio: ["pipe", "pipe", "pipe"], windowsHide: true, detached: process.platform !== "win32" })
  const seat: any = { sid, n, key, child, uuid, resume, cwd: o.cwd, tools: o.tools, buf: "", err: "", queue: [],
    sink: null, drain: false, calls: new Map(), seen: 0, lastTs: 0, dead: false, turns: 0 }
  child.stdout.setEncoding("utf8")
  child.stdout.on("data", (d: string) => {
    seat.buf += d
    for (let i; (i = seat.buf.indexOf("\n")) >= 0;) {
      const line = seat.buf.slice(0, i).trim()
      seat.buf = seat.buf.slice(i + 1)
      let m: any
      try { m = JSON.parse(line) } catch { continue }
      if (m.type === "control_request") { control(seat, m); continue }
      if (m.type === "control_response") continue  // the answer to our initialize
      if (seat.sink) seat.sink(m)
      else if (seat.drain) seat.drain = m.type !== "result"  // the rest of an interrupted turn
      else seat.queue.push(m)
    }
  })
  child.stderr.on("data", (d: any) => { seat.err = (seat.err + d).slice(-2000) })
  child.on("error", (e: any) => { seat.err += String(e?.message ?? e) })
  child.on("close", () => { seat.dead = true; seat.sink?.({ type: "exit" }) })
  write(seat, { type: "control_request", request_id: `init_${uuid}`, request: { subtype: "initialize",
    hooks: { PreToolUse: [{ matcher: null, hookCallbackIds: ["pi_guard"] }],
      PostToolUse: [{ matcher: "Read|Grep|Glob", hookCallbackIds: ["pi_rules"] }] } } })
  return seat
}

function turnOf(seat: any, msgs: any[], reminder: string) {
  const extends_ = seat.seen > 0 && msgs.length >= seat.seen && msgs[seat.seen - 1]?.timestamp === seat.lastTs
  let from = extends_ ? seat.seen : msgs.length
  if (!extends_) while (from > 0 && msgs[from - 1].role !== "assistant") from--
  const parts: any[] = []
  if (!extends_ && from > 0 && !seat.resume) parts.push({ type: "text", text: "<system-reminder>\nThe conversation " +
    "so far, from pi's history (this Claude session started fresh from it):\n\n" + replay(msgs.slice(0, from)) +
    "\n</system-reminder>" })
  if (seat.turns === 0 && !seat.resume && reminder) parts.push({ type: "text", text: reminder })
  let answered = 0
  for (const m of msgs.slice(from)) {
    if (m.role === "toolResult") {
      const answer = seat.calls.get(m.toolCallId)
      const content = (m.content ?? []).map((c: any) => c.type === "image"
        ? { type: "image", data: c.data, mimeType: c.mimeType } : { type: "text", text: c.text ?? "" })
      if (answer) { seat.calls.delete(m.toolCallId); answer({ content, isError: !!m.isError }); answered++ }
      else parts.push({ type: "text", text: `[${m.toolName} result]\n${textOf(m.content)}` })
    } else if (m.role === "user") {
      if (typeof m.content === "string") parts.push({ type: "text", text: m.content })
      else for (const c of m.content ?? []) parts.push(c.type === "image"
        ? { type: "image", source: { type: "base64", media_type: c.mimeType, data: c.data } } : { type: "text", text: c.text ?? "" })
    }
  }
  return { parts, answered }
}

function streamSimple(model: any, context: any, options: any) {
  const stream = createAssistantMessageEventStream()
  const output: any = { role: "assistant", content: [], api: model.api, provider: model.provider, model: model.id,
    usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } }, stopReason: "stop", timestamp: Date.now() }
  ;(async () => {
    const sid = String(options?.sessionId || "pi")
    // pi 1.10 hands a provider normalizeContext's shape: the prompt and tools ride in `system` messages
    // (`toolsAdded`/`toolsRemoved`), read back by pi-ai's getCurrentTools/getCurrentSystemPrompt
    const all = context.messages ?? []
    const msgs = all.filter((m: any) => m.role !== "system")
    const tools = getCurrentTools(all).filter((t: any) => !OWN.has(t.name))
    const extra = Object.values((globalThis as any).__piSystemAppend ?? {}).join("")
    const { append, reminder } = prompts(promptOpts, getCurrentSystemPrompt(all), extra)
    const o = { model: cliModel(model.id), effort: EFFORT[options?.reasoning] ?? "", append, tools, mcp: tools.length > 0,
      cwd: promptOpts?.cwd || process.cwd() }
    const key = JSON.stringify([o.model, o.effort, o.append, tools.map((t: any) => t.name)])
    const seed = seedOf(sid, msgs)
    const renew = fresh.delete(sid)
    let seat = seats.get(sid)
    const diverged = seat && seat.seen > 0 && !(msgs.length >= seat.seen && msgs[seat.seen - 1]?.timestamp === seat.lastTs)
    if (seat && (renew || seat.dead || seat.key !== key || diverged)) {
      stop(seat)
      const n = seat.sid !== seed ? 0 : seat.n
      seat = open(seed, renew ? unused(seed, n) : seat.sid !== seed ? 0 : n + (diverged || seat.dead && !seat.turns ? 1 : 0), key, o)
      seats.set(sid, seat)
    }
    if (!seat) seats.set(sid, seat = open(seed, renew ? unused(seed, 0) : 0, key, o))
    if (renew) live.set(sid, 0)
    const { parts, answered } = turnOf(seat, msgs, reminder)
    if (parts.length) write(seat, { type: "user", message: { role: "user", content: parts }, parent_tool_use_id: null,
      session_id: seat.uuid })
    else if (!answered) throw new Error("pi: nothing new to send")
    seat.turns++
    stream.push({ type: "start", partial: output })
    const blocks = new Map<number, any>()
    const calls: any[] = []
    const last = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }  // this turn's newest API call
    let callTimer: any = null
    // A `--resume` finds a background shell the last Claude process left running and answers its <task-notification>
    // first, with no API call: that `result` is not this turn's (the kit-pi-all-green Owner try: the hop to
    // /coordinator ended empty in 0.7 s and the coordinator's reply went to the queue unseen). It is skipped; a turn
    // with no API call at all (a local slash command) ends on it after `QUIET` ms of silence.
    let began = false, quiet: any = null
    await new Promise<void>((resolve) => {
      const finish = (reason: string, error = "") => {
        if (!seat.sink) return
        seat.sink = null
        clearTimeout(callTimer)
        clearTimeout(quiet)
        options?.signal?.removeEventListener?.("abort", abort)
        output.stopReason = error ? (reason === "aborted" ? "aborted" : "error") : reason
        for (const c of reason === "toolUse" ? calls : []) {
          const i = output.content.push(c) - 1
          stream.push({ type: "toolcall_start", contentIndex: i, partial: output })
          stream.push({ type: "toolcall_end", contentIndex: i, toolCall: c, partial: output })
        }
        const u = output.usage
        u.last = last
        u.totalTokens = last.input + last.output + last.cacheRead + last.cacheWrite
        try { calculateCost(model, u) } catch {}
        seat.seen = msgs.length + 1
        seat.lastTs = output.timestamp
        if (error) { output.errorMessage = error; stream.push({ type: "error", reason: output.stopReason, error: output }) }
        else stream.push({ type: "done", reason: output.stopReason, message: output })
        stream.end()
        resolve()
      }
      const text = (t: string) => {
        const i = output.content.push({ type: "text", text: t }) - 1
        stream.push({ type: "text_start", contentIndex: i, partial: output })
        stream.push({ type: "text_delta", contentIndex: i, delta: t, partial: output })
        stream.push({ type: "text_end", contentIndex: i, content: t, partial: output })
      }
      const abort = () => {
        seat.drain = true
        write(seat, { type: "control_request", request_id: `int_${Date.now()}`, request: { subtype: "interrupt" } })
        for (const answer of seat.calls.values()) answer({ content: [{ type: "text", text: "aborted" }], isError: true })
        seat.calls.clear()
        finish("aborted", "aborted")
      }
      if (options?.signal?.aborted) return abort()
      options?.signal?.addEventListener?.("abort", abort)
      seat.sink = (m: any) => {
        if (m.type === "exit") return finish("error", `claude exited: ${seat.err.trim().slice(-500) || "no output"}`)
        if (m.type === "pi_call") {
          calls.push(m.call)
          callTimer ??= setTimeout(() => finish("toolUse"), 60)  // parallel calls arrive together
          return
        }
        if (m.type === "result") {
          const cw = Object.values<any>(m.modelUsage ?? {}).map((x) => Number(x?.contextWindow) || 0).find(Boolean)
          if (cw && !process.env.PI_CLAUDE_CONTEXT) model.contextWindow = cw  // the window Claude Code reports
          if (seat.calls.size) return
          if (!began && !m.is_error && m.subtype === "success") {
            clearTimeout(quiet)
            quiet = setTimeout(() => finish("stop"), QUIET)
            return
          }
          return m.is_error || m.subtype !== "success"
            ? finish("error", `claude: ${m.subtype}: ${String(m.result ?? (m.errors ?? []).join("; ")).slice(0, 500)}`)
            : finish("stop")
        }
        if (m.type === "user" && !m.parent_tool_use_id) {
          for (const c of Array.isArray(m.message?.content) ? m.message.content : [])
            if (c.type === "tool_result" && c.is_error) text(`  ⎿ error: ${textOf(c.content).split("\n")[0].slice(0, 200)}`)
          return
        }
        if (m.type !== "stream_event" || m.parent_tool_use_id) return
        const e = m.event ?? {}
        if (e.type === "message_start") {
          began = true
          clearTimeout(quiet)
          const u = e.message?.usage ?? {}
          Object.assign(last, { input: u.input_tokens ?? 0, output: u.output_tokens ?? 0,
            cacheRead: u.cache_read_input_tokens ?? 0, cacheWrite: u.cache_creation_input_tokens ?? 0 })
          output.usage.input += last.input
          output.usage.cacheRead += last.cacheRead
          output.usage.cacheWrite += last.cacheWrite
          output.usage.output += last.output
          if (live.get(sid) === 0) seeded.set(sid, last.input + last.cacheRead + last.cacheWrite + last.output)
          live.set(sid, last.input + last.cacheRead + last.cacheWrite + last.output)
          blocks.clear()
        } else if (e.type === "message_delta") {
          const n = e.usage?.output_tokens  // the call's output so far: replaces its count in the sum
          if (n != null) { output.usage.output += n - last.output; last.output = n }
          if (e.delta?.stop_reason === "max_tokens") output.stopReason = "length"
        } else if (e.type === "content_block_start") {
          const cb = e.content_block ?? {}
          if (cb.type === "text" || cb.type === "thinking") {
            const i = output.content.push(cb.type === "text" ? { type: "text", text: "" } : { type: "thinking", thinking: "" }) - 1
            blocks.set(e.index, { i, kind: cb.type })
            stream.push({ type: `${cb.type}_start`, contentIndex: i, partial: output })
          } else if (cb.type === "tool_use" && !String(cb.name).startsWith("mcp__pi__"))
            blocks.set(e.index, { kind: "tool", name: cb.name, json: "" })
        } else if (e.type === "content_block_delta") {
          const b = blocks.get(e.index), d = e.delta ?? {}
          if (!b) return
          if (d.type === "text_delta" && b.kind === "text") {
            output.content[b.i].text += d.text
            stream.push({ type: "text_delta", contentIndex: b.i, delta: d.text, partial: output })
          } else if (d.type === "thinking_delta" && b.kind === "thinking") {
            output.content[b.i].thinking += d.thinking
            stream.push({ type: "thinking_delta", contentIndex: b.i, delta: d.thinking, partial: output })
          } else if (d.type === "input_json_delta" && b.kind === "tool") b.json += d.partial_json ?? ""
        } else if (e.type === "content_block_stop") {
          const b = blocks.get(e.index)
          if (b?.kind === "text") stream.push({ type: "text_end", contentIndex: b.i, content: output.content[b.i].text, partial: output })
          else if (b?.kind === "thinking") stream.push({ type: "thinking_end", contentIndex: b.i, content: output.content[b.i].thinking, partial: output })
          else if (b?.kind === "tool") {
            let input: any = {}
            try { input = JSON.parse(b.json || "{}") } catch {}
            text(brief(b.name, input))
          }
        }
      }
      for (const m of seat.queue.splice(0)) seat.sink?.(m)
    })
  })().catch((e: any) => {
    output.stopReason = "error"
    output.errorMessage = String(e?.message ?? e)
    stream.push({ type: "error", reason: "error", error: output })
    stream.end()
  })
  return stream
}

export default function (pi: any) {
  pi.on("before_agent_start", (e: any) => { promptOpts = e?.systemPromptOptions ?? promptOpts })
  pi.on("session_shutdown", () => { for (const s of seats.values()) stop(s); seats.clear() })
  const g = globalThis as any
  g.__piClaudeFresh = (sid: string, model: any) => {
    if (model?.provider !== PROVIDER) return false
    fresh.add(sid)
    live.delete(sid)
    seeded.delete(sid)
    return true
  }
  g.__piClaudeContext = (sid: string, model: any) => model?.provider === PROVIDER ? live.get(sid) : undefined
  g.__piClaudeSeed = (sid: string) => seeded.get(sid)
  pi.registerProvider(PROVIDER, { baseUrl: "claude-code-cli", apiKey: "subscription", api: "claude-agent-cli",
    models: models(process.cwd()), streamSimple })
}
