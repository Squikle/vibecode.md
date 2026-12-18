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
import { spawn } from "node:child_process"
import { randomUUID } from "node:crypto"
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { Type } from "typebox"

const BRIEF_MAX = 6000
const LEVELS = new Set(["off", "minimal", "low", "medium", "high", "xhigh", "max"])

const registry = (cwd: string) => {
  try { return JSON.parse(readFileSync(join(cwd, "tools", "work", "roles.json"), "utf8")) } catch { return {} }
}

// pi's `--model` for a role: `provider/id[:thinking]`, or "" (no role, or an unfilled model).
export function piModel(cwd: string, who: string) {
  const m = String(registry(cwd)?.roles?.[who]?.model ?? "")
  if (!m.includes("/") || m.includes("{{")) return ""
  const [spec, variant = ""] = m.split("#", 2)
  return LEVELS.has(variant) ? `${spec}:${variant}` : spec
}

export function piCommand(): string[] {
  if (process.env.PI_SUBAGENT_BIN) return JSON.parse(process.env.PI_SUBAGENT_BIN)
  const script = process.argv[1] ?? ""
  return /\.(c|m)?js$/.test(script) ? [process.execPath, script] : ["pi"]
}

export function childArgs(cwd: string, who: string, id: string, task: string, work = join(cwd, ".work", "subagents")) {
  let text = task
  if (task.length > BRIEF_MAX) {
    mkdirSync(work, { recursive: true })
    const f = join(work, `${id}-${Date.now()}.md`)
    writeFileSync(f, task, "utf8")
    text = `Your brief is in ${f}: read it whole first.`
  }
  const model = piModel(cwd, who)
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

  const run = (cwd: string, who: string, id: string, task: string) => {
    record(cwd, id, { role: who, busy: true, outcome: null })
    let seen = Date.now()
    const [cmd, ...pre] = piCommand()
    const child = spawn(cmd, [...pre, ...childArgs(cwd, who, id, task)], { cwd, windowsHide: true,
      shell: process.platform === "win32" && cmd === "pi", env: { ...process.env, PI_ROLE: who },
      stdio: ["ignore", "pipe", "pipe"] })
    const job = { child, cwd, queue: [] as string[], lines: [] as string[], buf: "", err: "" }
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
      record(cwd, id, { busy: false, outcome: code === 0 ? "succeeded" : status })
      pi.sendMessage({ customType: "subagent-result", display: true, details: { agent: who, sessionId: id, code },
        content: `<subagent-result agent="${who}" session_id="${id}" status="${status}">\n${text}\n</subagent-result>\n` +
          `A follow-up: the subagent tool with session_id "${id}".` }, { triggerTurn: true, deliverAs: "followUp" })
      if (job.queue.length) run(cwd, who, id, job.queue.join("\n\n"))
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
    }),
    async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
      const cwd = ctx?.cwd ?? process.cwd()
      const who = String(params.subagent_type ?? "")
      const id = String(params.session_id || randomUUID())
      if (!/^[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?$/.test(id))  // a file under .work/pi-children/; pi's own assertValidSessionId
        return { content: [{ type: "text", text: `No session_id ${id}: letters, digits, _ . - only, a letter or digit at each end`}], details: {} }
      const job = live.get(id)
      if (!job) record(cwd, id, { parent: String(ctx?.sessionManager?.getSessionId?.() ?? ""), role: who,
        title: String(params.description ?? ""), started: Date.now() })
      if (job) job.queue.push(String(params.prompt ?? ""))
      else run(cwd, who, id, String(params.prompt ?? ""))
      const text = job ? `Queued for ${who} session ${id}: it starts when the running one ends.`
        : `Started ${who} in the background: session_id ${id} (model ${piModel(cwd, who) || "pi's default"}). Its ` +
          "answer arrives as a subagent-result message when it goes idle."
      return { content: [{ type: "text", text }], details: { sessionId: id, agent: who } }
    },
  })

  pi.on("session_shutdown", async () => {
    for (const [id, job] of live) {
      record(job.cwd, id, { busy: false, outcome: "stopped: its parent session ended" })
      try { job.child.kill() } catch {}
    }
    live.clear()
  })
}
