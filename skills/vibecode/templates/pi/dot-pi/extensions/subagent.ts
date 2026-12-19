// subagent (pi): OpenCode's subagent tool for pi, non-blocking (pi's own examples/extensions/subagent blocks). A call
// starts `pi --mode json -p --session-id <id>` in the background and returns at once with the id; when the child goes
// idle, its last answer is posted into this chat (`pi.sendMessage`, a follow-up that starts a turn). A call with
// `session_id` continues that child's session; one sent while it still runs waits for that run to end. The child runs
// on its role's `model:` (tools/work/roles.json, `#variant` → `:thinking`), as the role's `/<role>` template when
// `.pi/prompts/<role>.md` exists, with `PI_ROLE` set (guards.ts, role-model.ts). A brief over BRIEF_MAX chars goes
// through a file (Windows' command line). Children die with this session. Shaped like Claude Code's Task tool
// (description, prompt, subagent_type), the names spawn-gate reads mapped in guards.ts.
// Each child's state goes to `<main tree>/.work/pi-children/<id>.json` ({id, parent, role, title, started, updated, busy,
// outcome}, `record`): the watchdog's child alarms and the spend readers (`tools/work/pi_sessions.py`) read it.
// `PI_SUBAGENT_BIN` (a JSON argv) replaces pi's own command (the tests' stub).
// A builder's `DONE <id>` with no `GATE` line or no `.work/<id>/report.md` comes back marked NOT DONE (doneMiss; the owner's
// pi try 2026-12-18: a haiku builder answered DONE with neither). `/children [id]` shows each child's state and the
// tail of its session file (pi has no child view; same try).
import { spawn } from "node:child_process"
import { createHash, randomUUID } from "node:crypto"
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { Type } from "typebox"

const BRIEF_MAX = 6000
const ROTATE_GAP = 4
const LEVELS = new Set(["off", "minimal", "low", "medium", "high", "xhigh", "max"])

const registry = (cwd: string) => {
  try { return JSON.parse(readFileSync(join(cwd, "tools", "work", "roles.json"), "utf8")) } catch { return {} }
}

// pi's `--model` for a role (or an explicit override): `provider/id[:thinking]`, or "" (no role, or an unfilled model).
export function piModel(cwd: string, who: string, override = "") {
  const m = String(override || registry(cwd)?.roles?.[who]?.model || "").trim()
  if (!m.includes("/") || m.includes("{{")) return ""
  const [spec, variant = ""] = m.split("#", 2)
  return LEVELS.has(variant) ? `${spec}:${variant}` : spec
}

export function piCommand(): string[] {
  if (process.env.PI_SUBAGENT_BIN) return JSON.parse(process.env.PI_SUBAGENT_BIN)
  const script = process.argv[1] ?? ""
  return /\.(c|m)?js$/.test(script) ? [process.execPath, script] : ["pi"]
}

export function childArgs(cwd: string, who: string, id: string, task: string, work = join(cwd, ".work", "subagents"), modelOverride = "") {
  let text = task
  if (task.length > BRIEF_MAX) {
    mkdirSync(work, { recursive: true })
    const f = join(work, `${id}-${Date.now()}.md`)
    writeFileSync(f, task, "utf8")
    text = `Your brief is in ${f}: read it whole first.`
  }
  const model = piModel(cwd, who, modelOverride)
  const template = existsSync(join(cwd, ".pi", "prompts", `${who}.md`))
  // `--approve`: the parent already runs this project's extensions (by a saved trust or its own one-off `--approve`,
  // which is not saved); without them the child has no claude-agent provider and dies on its model.
  return ["--mode", "json", "-p", "--approve", "--session-id", id, ...(model ? ["--model", model] : []), template ? `/${who} ${text}` : text]
}

// Writes (merges into) a child's state file; a failed write never stops the child.
export function record(cwd: string, id: string, state: any) {
  try {
    const dir = join((globalThis as any).__piMainWork?.(cwd) ?? join(cwd, ".work"), "pi-children")
    mkdirSync(dir, { recursive: true })
    const f = join(dir, `${id}.json`)
    let old = {}
    try { old = JSON.parse(readFileSync(f, "utf8")) } catch {}
    writeFileSync(f, JSON.stringify({ ...old, id, ...state, updated: Date.now() }), "utf8")
  } catch {}
}

const mainWork = (cwd: string): string => (globalThis as any).__piMainWork?.(cwd) ?? join(cwd, ".work")

// The model a child was started on by a `model` override (the owner's word), kept in its record; "": its role's.
export function childModel(cwd: string, id: string) {
  try { return String(JSON.parse(readFileSync(join(mainWork(cwd), "pi-children", `${id}.json`), "utf8")).model ?? "") } catch { return "" }
}

// Why a builder's DONE answer is not done by the lane brief (docs/workflow/lane-brief.md steps 4 and 5), or "".
export function doneMiss(work: string, who: string, text: string) {
  const id = who === "builder" ? /^\W*DONE\W+([\w.-]+)/m.exec(text)?.[1] : ""
  if (!id) return ""
  const miss = [...(/\bGATE [0-9a-f]{7,}/.test(text) ? [] : ["no `GATE` line (step 5: `tools/ci/gate.py run <head> --base <sha>`)"]),
    ...(existsSync(join(work, id, "report.md")) ? [] : [`no \`${join(work, id, "report.md")}\` (step 4)`])]
  return miss.length ? `NOT DONE by the lane brief: ${miss.join("; ")}. Send it back to the builder (subagent with its ` +
    "session_id) to finish them; never merge it as it is." : ""
}

// A child's pi session file (`<agent dir>/sessions/<cwd>/<stamp>_<id>.jsonl`, pi_sessions.session_file), or "".
export function sessionFile(id: string, root = process.env.PI_CODING_AGENT_DIR || join(homedir(), ".pi", "agent")) {
  const dir = join(root, "sessions")
  try {
    for (const d of readdirSync(dir)) {
      const f = (() => { try { return readdirSync(join(dir, d)).find((x) => x.endsWith(`_${id}.jsonl`)) } catch { return "" } })()
      if (f) return join(dir, d, f)
    }
  } catch {}
  return ""
}

const one = (s: string, n = 160) => { const x = s.replace(/\s+/g, " ").trim(); return x.length > n ? x.slice(0, n - 1) + "…" : x }

// pi renders custom messages as Markdown, where `\` before ASCII punctuation (e.g. `\.work`) is stripped; doubling
// `\` outside inline code spans keeps Windows paths intact.
export function escapePaths(text: string) {
  return text.replace(/`[^`]*`|\\/g, (m) => (m === "\\" ? "\\\\" : m))
}

function uuidOf(sid: string) {
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(sid)) return sid.toLowerCase()
  const h = createHash("sha256").update(sid).digest("hex")
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20, 32)}`
}

// The last `n` steps of a running child's `pi --mode json` stdout lines (`job.lines`).
export function tailLines(lines: string[], n: number) {
  const done: string[] = [], turn: string[] = []
  for (const line of lines) {
    let e: any
    try { e = JSON.parse(line) } catch { continue }
    if (e?.type === "message_update") {
      const ev = e.assistantMessageEvent
      if (ev?.type === "text_end" && ev.content?.trim()) turn.push(`says: ${one(ev.content)}`)
      else if (ev?.type === "toolcall_end" && ev.toolCall)
        turn.push(`runs ${ev.toolCall.name} ${one(JSON.stringify(ev.toolCall.arguments ?? {}), 120)}`)
    } else if (e?.type === "message_end" && e.message?.role === "assistant") {
      turn.length = 0
      for (const c of e.message.content ?? []) {
        if (c?.type === "text" && c.text?.trim()) done.push(`says: ${one(c.text)}`)
        else if (c?.type === "toolCall") done.push(`runs ${c.name} ${one(JSON.stringify(c.arguments ?? {}), 120)}`)
      }
      if (e.message.errorMessage) done.push(`error: ${one(e.message.errorMessage)}`)
    }
  }
  return [...done, ...turn].slice(-n)
}

// Fallback for a running `claude-agent` child not in `live` (e.g. after reload): Claude Code's own flushed transcript.
export function claudeTail(id: string, n: number, claude = process.env.CLAUDE_CONFIG_DIR || join(homedir(), ".claude")) {
  const base = join(claude, "projects")
  let dirs: string[] = []
  try { dirs = readdirSync(base) } catch { return [] }
  const out: string[] = []
  for (let rot = 0, miss = 0; miss < ROTATE_GAP; rot++) {
    const name = `${uuidOf(rot ? `${id}#${rot}` : id)}.jsonl`
    let hit = false
    for (const d of dirs) {
      const p = join(base, d, name)
      if (!existsSync(p)) continue
      hit = true
      let text = ""
      try { text = readFileSync(p, "utf8") } catch { continue }
      for (const line of text.split("\n")) {
        let e: any
        try { e = JSON.parse(line) } catch { continue }
        if (e?.type !== "assistant") continue
        for (const c of e.message?.content ?? []) {
          if (c?.type === "text" && c.text?.trim()) out.push(`says: ${one(c.text)}`)
          else if (c?.type === "tool_use") out.push(`runs ${c.name} ${one(JSON.stringify(c.input ?? {}), 120)}`)
        }
      }
    }
    miss = hit ? 0 : (rot ? miss + 1 : 0)
  }
  return out.slice(-n)
}

// The last `n` steps of a session file: what the child said and which tools it called.
export function tail(file: string, n: number) {
  const out: string[] = []
  let text = ""
  try { text = readFileSync(file, "utf8") } catch { return out }
  for (const line of text.split("\n")) {
    let e: any
    try { e = JSON.parse(line) } catch { continue }
    if (e?.type !== "message" || e.message?.role !== "assistant") continue
    for (const c of e.message.content ?? []) {
      if (c?.type === "text" && c.text?.trim()) out.push(`says: ${one(c.text)}`)
      else if (c?.type === "toolCall") out.push(`runs ${c.name} ${one(JSON.stringify(c.arguments ?? {}), 120)}`)
    }
    if (e.message.errorMessage) out.push(`error: ${one(e.message.errorMessage)}`)
  }
  return out.slice(-n)
}

// `/children [id]`: the newest children first (8), each with its last 3 steps; an id: that one, its last 15.
export function childrenView(work: string, id = "", root?: string, now = Date.now(), live?: Map<string, any>) {
  const dir = join(work, "pi-children")
  let recs: any[] = []
  try {
    recs = readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => {
      try { return JSON.parse(readFileSync(join(dir, f), "utf8")) } catch { return null } }).filter(Boolean)
  } catch {}
  recs = recs.filter((r) => !id || String(r.id).startsWith(id)).sort((a, b) => (b.updated ?? 0) - (a.updated ?? 0)).slice(0, 8)
  if (!recs.length) return id ? `No child ${id} in ${dir}.` : `No children yet (${dir}).`
  const ago = (ms: number) => { const s = Math.max(0, Math.round((now - (ms ?? now)) / 1000)); return s < 120 ? `${s}s` : `${Math.round(s / 60)}m` }
  const limit = id ? 15 : 3
  return recs.map((r) => {
    const rid = String(r.id)
    const job = live?.get(rid)
    const f = sessionFile(rid, root)
    let steps = job?.lines?.length ? tailLines(job.lines, limit) : []
    if (!steps.length && r.busy) steps = claudeTail(rid, limit)
    if (!steps.length && f) steps = tail(f, limit)
    if (!steps.length && !r.busy) steps = claudeTail(rid, limit)
    if (!steps.length && !f) steps = ["(no session file yet)"]
    return [`${r.role ?? "?"} "${r.title ?? ""}" ${r.id}: ${r.busy ? "RUNNING" : r.outcome ?? "?"}, updated ${ago(r.updated)} ago`,
      ...steps.map((s) => `  ${s}`)].join("\n")
  }).join("\n\n")
}

// The child's last assistant text in pi's json event stream.
export function lastAnswer(lines: string[]) {
  let out = ""
  for (const line of lines) {
    let e: any
    try { e = JSON.parse(line) } catch { continue }
    const m = e?.message
    if (e?.type === "message_end" && m?.role === "assistant") {
      const t = (m.content ?? []).filter((c: any) => c.type === "text").map((c: any) => c.text).join("\n").trim()
      if (t) out = t
      else if (m.errorMessage) out = `(error) ${m.errorMessage}`
    }
  }
  return out
}

export default function (pi: any) {
  const live = new Map<string, any>()  // session id → {child, queue}

  const run = (cwd: string, who: string, id: string, task: string, modelOverride = "") => {
    record(cwd, id, { role: who, busy: true, outcome: null, ...(modelOverride ? { model: modelOverride } : {}) })
    let seen = Date.now()
    const [cmd, ...pre] = piCommand()
    const child = spawn(cmd, [...pre, ...childArgs(cwd, who, id, task, undefined, modelOverride)], { cwd, windowsHide: true,
      shell: process.platform === "win32" && cmd === "pi", env: { ...process.env, PI_ROLE: who },
      stdio: ["ignore", "pipe", "pipe"] })
    const job = { child, cwd, queue: [] as string[], lines: [] as string[], buf: "", err: "", model: modelOverride }
    live.set(id, job)
    child.stdout.setEncoding("utf8")
    child.stdout.on("data", (d: string) => {
      job.buf += d
      const parts = job.buf.split("\n")
      job.buf = parts.pop() ?? ""
      job.lines.push(...parts)
      if (Date.now() - seen > 10000) { seen = Date.now(); record(cwd, id, {}) }  // alive: the quiet alarm's clock
    })
    child.stderr.on("data", (d: any) => { job.err = (job.err + d).slice(-1500) })
    child.on("error", (e: any) => { job.err += String(e?.message ?? e) })
    child.on("close", (code: number | null) => {
      live.delete(id)
      const text = lastAnswer([...job.lines, job.buf]) || job.err.trim() || "(no answer)"
      const status = code === 0 ? "idle" : `failed, exit ${code}`
      const miss = doneMiss(mainWork(cwd), who, text)
      record(cwd, id, { busy: false, outcome: code !== 0 ? status : miss ? "not done by the brief" : "succeeded" })
      pi.sendMessage({ customType: "subagent-result", display: true, details: { agent: who, sessionId: id, code },
        content: `<subagent-result agent="${who}" session_id="${id}" status="${status}">\n${text}\n</subagent-result>\n` +
          (miss ? `${miss}\n` : "") + `A follow-up: the subagent tool with session_id "${id}".` },
        { triggerTurn: true, deliverAs: "followUp" })
      if (job.queue.length) run(cwd, who, id, job.queue.join("\n\n"), job.model || "")
    })
  }

  pi.registerTool({
    name: "subagent",
    label: "Subagent",
    description: "Launch a new agent to handle a task on its own. It runs in the background: this call returns at " +
      "once with its session_id, and the agent's final answer arrives later in this chat as a subagent-result " +
      "message when it goes idle; go on with other work meanwhile, never wait or poll. subagent_type picks the role " +
      "(it runs on that role's model and prompt). The agent sees none of this conversation: put everything it needs " +
      "in prompt. To send an agent a follow-up, pass its session_id; one sent while it still runs starts when that " +
      "run ends.",
    promptSnippet: "Start a background agent of a role; its answer arrives later as a message",
    parameters: Type.Object({
      description: Type.String({ description: "A short (3-5 word) label for the task" }),
      prompt: Type.String({ description: "The task for the agent, complete on its own" }),
      subagent_type: Type.String({ description: "The role to run (a role in tools/work/roles.json)" }),
      session_id: Type.Optional(Type.String({ description: "An earlier agent's session_id, for a follow-up" })),
      model: Type.Optional(Type.String({ description: "Optional model override as provider/id (or provider/id#effort)" })),
    }),
    async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
      const cwd = ctx?.cwd ?? process.cwd()
      const who = String(params.subagent_type ?? "")
      const id = String(params.session_id || randomUUID())
      // A follow-up keeps the model its child was started on (review3 N1: it fell back to roles.json's).
      const model = String(params.model ?? "").trim() || (params.session_id ? childModel(cwd, id) : "")
      if (!/^[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?$/.test(id))  // a file under .work/pi-children/; pi's own assertValidSessionId
        return { content: [{ type: "text", text: `No session_id ${id}: letters, digits, _ . - only, a letter or digit at each end`}], details: {} }
      const job = live.get(id)
      if (!job) record(cwd, id, { parent: String(ctx?.sessionManager?.getSessionId?.() ?? ""), role: who,
        title: String(params.description ?? ""), started: Date.now() })
      if (job) { job.queue.push(String(params.prompt ?? "")); if (model) job.model = model }
      else run(cwd, who, id, String(params.prompt ?? ""), model)
      const text = job ? `Queued for ${who} session ${id}: it starts when the running one ends.`
        : `Started ${who} in the background: session_id ${id} (model ${piModel(cwd, who, model) || "pi's default"}). Its ` +
          "answer arrives as a subagent-result message when it goes idle."
      return { content: [{ type: "text", text }], details: { sessionId: id, agent: who } }
    },
  })

  pi.registerCommand("children", {
    description: "The subagents this project started: state and last steps (an id: that one's last 15)",
    handler: async (args: string, ctx: any) => {
      const text = childrenView(mainWork(ctx?.cwd ?? process.cwd()), String(args ?? "").trim(), undefined, Date.now(), live)
      // For the owner's eyes only (review3 N7): no turn (pi 1.10.0 steers a message into a running turn unless
      // `triggerTurn: false`) and out of the model's context (the `context` hook below).
      pi.sendMessage({ customType: "children", display: true, details: {}, content: escapePaths(text) }, { triggerTurn: false })
    },
  })
  pi.on("context", async (e: any) => {
    const messages = (e?.messages ?? []).filter((x: any) => !(x?.role === "custom" && x?.customType === "children"))
    return messages.length === (e?.messages ?? []).length ? undefined : { messages }
  })

  pi.on("session_shutdown", async () => {
    for (const [id, job] of live) {
      record(job.cwd, id, { busy: false, outcome: "stopped: its parent session ended" })
      try { job.child.kill() } catch {}
    }
    live.clear()
  })
}
