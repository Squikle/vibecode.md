// guards (pi): OpenCode's guard plugins, run unchanged on pi's tool calls. Each `.opencode/plugins/<name>.js` of
// PLUGINS is loaded once and its `execute.before` hook called with an OpenCode-shaped event ({tool, input, sessionID,
// agent}); a throw refuses the call with its message, as in OpenCode. Two ways in, one check: `tool_call` (pi's own
// tools) and claude-sub.ts's PreToolUse hook (Claude Code's tools, through globalThis.__piGuards; `Bash` → `bash`, `PowerShell` → `shell`).
// pi's `subagent` takes `{subagent_type, prompt, description, session_id}`; spawn-gate reads OpenCode's names.
// ctx-guard reads OpenCode's database, which holds no pi session; its pi form is here: past the role's
// `budget.retire` (tools/work/roles.json) by pi's own context count, every call is refused with a `ctx: RETIRE:` line.
// The role: `$PI_ROLE` (subagent.ts sets it on a child), else role-model.ts's (the `/<role>` typed in the session).
// Its agent file's `permissions:` list (`.opencode/agents/<role>.md`) holds too: the last rule whose action and
// resource match the call decides, as in OpenCode; `deny` refuses it, `ask` too (no one is asked in pi); no rule: on.
// A shell command is checked whole and by each of its `&&`, `||`, `;`, `|` parts.
// A plugin that fails to load is said once on stderr and skipped (the session keeps working).
import { existsSync, readFileSync, statSync } from "node:fs"
import { isAbsolute, join, relative, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const PLUGINS = ["spawn-gate", "git-guard", "relpath-guard"]
const g = globalThis as any

export const role = () => process.env.PI_ROLE || g.__piRole || ""
// The OpenCode agent the plugins read: the owner's own builder chat is OpenCode's `build` (it commits a merge's
// ROADMAP on `main`, HANDOVER step 7); a builder child is a lane, `builder` (the kit-pi-all-green Owner try:
// `/builder` in the owner's chat got the lane's `main_commit: []` and its ROADMAP commit was refused).
export const agent = () => process.env.PI_ROLE || (g.__piRole === "builder" ? "build" : g.__piRole) || ""

// pi's (or Claude Code's) tool and input as OpenCode's plugins read them.
export function opencodeEvent(tool: string, input: any, sid: string) {
  const ev: any = { tool, input: input ?? {}, sessionID: sid, agent: agent() }
  if (tool === "subagent") ev.input = { agent: input?.subagent_type, prompt: input?.prompt,
    description: input?.description, ...(input?.session_id ? { sessionID: input.session_id } : {}),
    ...(input?.model ? { model: input.model } : {}) }
  if (tool === "grep") {  // no `include` here, the key is `glob`: the tool drops it, so no guard may take it for a filter
    const { include, ...known } = ev.input
    ev.input = known
  }
  return ev
}

// pi's and Claude Code's tool names as the `action` of a permission rule; the rest keep their own name.
const ACTION: Record<string, string> = { write: "edit", multiedit: "edit", ls: "list", find: "glob", bash: "shell" }
const rulesSeen = new Map<string, [number, [string, string, string][]]>()

// The `permissions:` rules of `who`'s agent file: [[action, resource, effect]], in the file's order.
export function permissions(cwd: string, who: string): [string, string, string][] {
  const file = join(cwd, ".opencode", "agents", `${who}.md`)
  try {
    const at = statSync(file).mtimeMs
    const had = rulesSeen.get(file)
    if (had && had[0] === at) return had[1]
    const head = readFileSync(file, "utf8").split(/^---\s*$/m)[1] ?? ""
    const q = String.raw`"((?:[^"\\]|\\.)*)"`
    const re = new RegExp(String.raw`^\s*-\s*\{action:\s*${q},\s*resource:\s*${q},\s*effect:\s*(\w+)\s*\}`, "gm")
    const out = [...head.matchAll(re)].map((m) => [JSON.parse(`"${m[1]}"`), JSON.parse(`"${m[2]}"`), m[3]] as [string, string, string])
    rulesSeen.set(file, [at, out])
    return out
  } catch { return [] }
}

const wild = (pat: string) => new RegExp("^" + pat.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[\\s\\S]*")
  .replace(/\?/g, "[\\s\\S]") + "$")

function shellParts(cmd: string): string[] {
  const parts: string[] = []
  let cur = "", quote = ""
  for (let i = 0; i < cmd.length; i++) {  // split outside quotes only: `grep 'a|b'` is one command
    const c = cmd[i]
    if (quote) { if (c === quote) quote = ""; cur += c; continue }
    if (c === "'" || c === '"') { quote = c; cur += c; continue }
    if (c === ";" || c === "|" || c === "\n" || c === "&" && cmd[i + 1] === "&") {
      parts.push(cur); cur = ""
      if (c !== "\n" && cmd[i + 1] === c) i++
      continue
    }
    cur += c
  }
  parts.push(cur)
  return parts.map((s) => s.trim()).filter(Boolean)
}

// The call's action and the resources its rules match: a path relative to the session's folder (`/` separators), a
// shell command whole and by its parts, a subagent's type.
export function asked(tool: string, input: any, cwd: string): [string, string[]] {
  const action = ACTION[tool] ?? tool
  if (action === "shell") {
    const cmd = String(input?.command ?? "").trim()
    return [action, [cmd, ...shellParts(cmd).filter((s) => s !== cmd)]]
  }
  if (tool === "subagent") return [action, [String(input?.subagent_type ?? "")]]
  const p = input?.file_path ?? input?.filePath ?? input?.path
  if (p === undefined) return [action, ["*"]]
  const abs = resolve(cwd, String(p)), rel = relative(cwd, abs)
  return [action, [(rel && !rel.startsWith("..") && !isAbsolute(rel) ? rel : abs).replace(/\\/g, "/")]]
}

// `who`'s agent file on this call: its refusal, or "".
export function permitted(cwd: string, who: string, tool: string, input: any) {
  const rules = who ? permissions(cwd, who) : []
  if (!rules.length) return ""
  const [action, things] = asked(tool, input, cwd)
  for (const thing of things) {
    let effect = "allow", hit = ""
    for (const [a, r, e] of rules) if (wild(a).test(action) && wild(r).test(thing)) { effect = e; hit = `${a} ${r}` }
    if (effect !== "allow") return `permission: ${who} may not ${action} \`${thing.slice(0, 120)}\` (` +
      `.opencode/agents/${who}.md: {action: "${hit.split(" ")[0]}", resource: "${hit.slice(hit.indexOf(" ") + 1)}", effect: ${effect}})`
  }
  return ""
}

// Refuse killing a PID (or process name) this role did not start (`own`: PIDs this session started, default empty;
// `kill -0` liveness probes and shell-variable PIDs like `kill $pid` or `Stop-Process -Id $p.Id` pass).
const SHELL_WRAP = new Set(["sh", "bash", "pwsh", "pwsh.exe", "powershell", "powershell.exe", "cmd", "cmd.exe"])
const unq = (s: string) => s.replace(/^["']|["']$/g, "")
const words = (s: string) => (s.match(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g) ?? []).map(unq)

export function killRefusal(tool: string, input: any, own?: ReadonlySet<number>, depth = 0): string {
  if ((ACTION[tool] ?? tool) !== "shell" || depth > 2) return ""
  const kept: ReadonlySet<number> = own ?? (g.__piOwnPids instanceof Set ? g.__piOwnPids : new Set())
  const pids: number[] = []
  for (const seg of shellParts(String(input?.command ?? ""))) {
    const clean = seg.replace(/^[(\s]+/, "").replace(/^(?:[A-Za-z_]\w*=\S*\s+)+/, "")
    const toks = words(clean)
    if (!toks.length) continue
    const verb = toks[0].replace(/^.*[\\/]/, "").toLowerCase(), rest = toks.slice(1)
    if (SHELL_WRAP.has(verb)) {
      const k = rest.findIndex((t) => /^(?:-c|-command|\/c)$/i.test(t))
      if (k >= 0 && rest[k + 1]) {
        const inner = killRefusal(tool, { command: rest.slice(k + 1).join(" ") }, kept, depth + 1)
        if (inner) return inner
      }
      continue
    }
    if (verb === "pkill" || verb === "killall")
      return `kill-guard: ${role() || "role"} may not kill processes by name (\`${seg.slice(0, 120)}\`); kill only processes you started`
    if (verb === "stop-process" || verb === "spps") {
      if (rest.some((t) => /^-(?:name|processname|inputobject)(?::|$)/i.test(t)))
        return `kill-guard: ${role() || "role"} may not kill processes by name (\`${seg.slice(0, 120)}\`); kill only processes you started`
      for (const t of rest) {
        if (t.includes("$")) continue
        const body = /^-id:/i.test(t) ? t.slice(4) : t.startsWith("-") ? "" : t
        for (const m of body.match(/\b\d+\b/g) ?? []) if (+m > 0) pids.push(+m)
      }
    } else if (verb === "taskkill" || verb === "taskkill.exe") {
      if (rest.some((t) => /^[/-]im(?::|$)/i.test(t)))
        return `kill-guard: ${role() || "role"} may not kill processes by name (\`${seg.slice(0, 120)}\`); kill only processes you started`
      for (let i = 0; i < rest.length; i++) {
        const m = /^[/-]pid(?::(\d+))?$/i.exec(rest[i])
        const v = m ? (m[1] ?? rest[++i] ?? "") : ""
        if (/^\d+$/.test(v) && +v > 0) pids.push(+v)
      }
    } else if (verb === "kill" || verb === "kill.exe") {
      if (rest.some((t) => t === "-l" || t === "--list")) continue
      let sig = "", end = false
      const found: number[] = []
      for (let i = 0; i < rest.length; i++) {
        const t = rest[i]
        if (!end && t === "--") { end = true; continue }
        if (!end && (t === "-s" || t === "-n" || t === "--signal")) { sig = rest[++i] ?? ""; continue }
        if (!end && t.startsWith("--signal=")) { sig = t.slice(9); continue }
        if (!end && /^-[A-Za-z0-9]+$/.test(t)) { sig = t.slice(1); continue }
        if (!t.includes("$") && /^-?\d+$/.test(t) && Math.abs(+t) > 0) found.push(Math.abs(+t))
      }
      if (sig !== "0") pids.push(...found)
    }
  }
  const bad = [...new Set(pids)].filter((p) => !kept.has(p))
  return bad.length ? `kill-guard: ${role() || "role"} may not kill PID ${bad.join(", ")} (this role did not start it; kill only processes you started)` : ""
}

// Past the role's retire: a child hands over; the owner's one chat ($PI_ROLE unset) ends the turn and compacts
// (role-model.ts compactDue), since there is no fresh session to hand to. Its `hop` still runs: it hands the chat
// over, and the chat compacts before the next role (the weather-dashboard chat 2026-12-19: product's hop back refused).
export function retire(cwd: string, who: string, tokens: number | null | undefined, sid: string, owner = false, tool = "") {
  if (!who || !tokens || owner && tool === "hop") return ""
  try {
    const reg = JSON.parse(readFileSync(join(cwd, "tools", "work", "roles.json"), "utf8"))
    const cap = Number(reg?.roles?.[who]?.budget?.retire) || 0
    const k = (n: number) => `${Math.round(n / 1000)}k`
    if (!cap || tokens <= cap) return ""
    return owner ? `ctx: COMPACT: ${who} is at ${k(tokens)} context, past its ${k(cap)} retire (\`budget.retire\`): end ` +
      `this turn now with one line of where you stopped; this chat then compacts and goes on as ${who} by itself. ` +
      "Never tell the owner to start a fresh session" :
      `ctx: RETIRE: ${who} session ${sid} is at ${k(tokens)} context, past its ${k(cap)} ` +
      "retire (`budget.retire`): hand over to a fresh session with a pointer brief; no tool runs here any more"
  } catch { return "" }
}

export default function (pi: any) {
  let hooks: Promise<any[]> | null = null
  let ctxRef: any = null

  const load = (cwd: string) => hooks ??= (async () => {
    const out: any[] = []
    for (const name of PLUGINS) {
      const file = join(cwd, ".opencode", "plugins", `${name}.js`)
      if (!existsSync(file)) continue
      try {
        const m = await import(pathToFileURL(file).href)
        const fake = { directory: cwd, worktree: cwd,
          tool: { hook: async (n: string, f: any) => { if (n === "execute.before") out.push({ name, f }) } },
          session: { get: async ({ sessionID }: any) => ({ data: { id: sessionID, agent: agent(), directory: cwd } }) } }
        await (m.default?.setup ?? m.default)?.(fake)
      } catch (e: any) { console.error(`[guards] ${name}: not loaded: ${e?.message ?? e}`) }
    }
    return out
  })()

  const check = async (tool: string, input: any, cwd = ctxRef?.cwd ?? process.cwd()) => {
    const sid = ctxRef?.sessionManager?.getSessionId?.() ?? ""
    // claude-sub.ts's own count of its Claude session (a fresh one: pi's last message still holds the old size)
    const live = g.__piClaudeContext?.(sid, ctxRef?.model)
    const ctx = retire(cwd, role(), live ?? ctxRef?.getContextUsage?.()?.tokens, sid, !process.env.PI_ROLE, tool)
    if (ctx && !process.env.PI_ROLE) g.__piCompactRefused = true  // role-model.ts compacts once the turn settles
    if (ctx) return ctx
    const no = permitted(cwd, role(), tool, input)
    if (no) return no
    const killed = killRefusal(tool, input)
    if (killed) return killed
    const ev = opencodeEvent(tool, input, sid)
    for (const h of await load(cwd)) {
      try { await h.f(ev) } catch (e: any) { return String(e?.message ?? e) }
    }
    return ""
  }
  g.__piGuards = check

  pi.on("session_start", async (_e: any, ctx: any) => { ctxRef = ctx; await load(ctx.cwd) })
  pi.on("tool_call", async (e: any, ctx: any) => {
    ctxRef = ctx
    const why = await check(e.toolName, e.input, ctx.cwd)
    return why ? { block: true, reason: why } : undefined
  })
}
