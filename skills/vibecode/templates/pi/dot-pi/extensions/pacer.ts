// pacer (pi): the machine-wide OpenCode pacer (`<opencode config>/plugins/pacer/`, pacer.md) in the owner's pi chat,
// as the Claude Code seat's hold.py does it: pacer's global hold, its mode notices and its `/pacer` toggles, on the same
// `$PACER_DATA` files (`toggles.json`, `state.json`; default `~/.local/share/pacer`).
// - Global hold (`toggles.json` `global` on, the mode HOLD or LIMITED, this session in no `pace` slot): the owner's
//   typed line is not sent (`now: ...` or `/now ...` sends it), the `subagent` tool is refused (no new lane), and any
//   other tool call is refused and ends the turn, unless the turn began with `now:` under NOW_MS ago. On claude-sub,
//   Claude Code's own tools get the same through `globalThis.__piPacerHold` (its PreToolUse hook: `continue` false).
// - A notice line `pacer: mode X, lanes ≤N (why)` rides on the owner's next line when the mode changed.
// - The mode: `state.json` (pacer.py `status` writes it) when under FRESH_S old, else none and nothing is held. While
//   pacing is on (`global`, or a `pace` slot), this chat runs `pacer.py status` when the file is over REFRESH_MS old,
//   so a pi seat with no OpenCode running keeps a fresh mode (pacer.py's usage read is its one outside call).
// - Never in a subagent child (`$PI_ROLE`): pacer never stops a running lane. Batching has no pi twin: a held wake-up
//   is a `subagent-result` message (subagent.ts) or an inbox file, and pi has no hook that holds one for later.
// Nothing here throws: a failure is one stderr line and nothing is held.
import { spawn } from "node:child_process"
import { existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, join } from "node:path"
import { pathToFileURL } from "node:url"

export const FRESH_S = 15 * 60
export const REFRESH_MS = 5 * 60e3
export const NOW_MS = 30 * 60e3
const HELD = new Set(["HOLD", "LIMITED"])
const BATCH = new Set(["batch", "period", "me", "from", "flush"])

export const dataDir = () => process.env.PACER_DATA || join(homedir(), ".local", "share", "pacer")
export function pluginDir() {
  if (process.env.PACER_PLUGIN) return process.env.PACER_PLUGIN
  const cfg = process.env.OPENCODE_CONFIG_DIR || join(process.env.XDG_CONFIG_HOME || join(homedir(), ".config"), "opencode")
  return join(cfg, "plugins", "pacer")
}
const load = (p: string) => { try { return JSON.parse(readFileSync(p, "utf8")) } catch { return null } }

// pacer.py's last mode when under FRESH_S old; an old number never holds.
export function mode(data = dataDir(), nowS = Date.now() / 1000) {
  const d = load(join(data, "state.json"))
  return d?.mode && nowS - (d.at ?? 0) <= FRESH_S ? d : null
}

// Why the global hold holds this session, or "".
export function heldWhy(sid: string, data = dataDir(), nowS = Date.now() / 1000) {
  const tg = load(join(data, "toggles.json")) ?? {}
  const paced = Object.values<any>(tg.slots ?? {}).some((s) => s?.pace && s.sid === sid)
  const d = mode(data, nowS)
  return tg.global && d && HELD.has(d.mode) && !paced ? `pacer: ${d.mode} (${d.why ?? ""}), global hold on` : ""
}

// A tool call's refusal under the hold, or "": a spawn always, any other tool unless the turn began `now:`.
export function toolHold(tool: string, sid: string, nowAt: number, data = dataDir(), nowMs = Date.now()) {
  const why = heldWhy(sid, data, nowMs / 1000)
  if (!why) return ""
  if (tool === "subagent") return `${why}: no new lane until the mode lifts (\`/pacer\` shows it)`
  return nowMs - nowAt < NOW_MS ? "" : `${why}: this turn stops here; say \`now: ...\` to go on (\`/pacer\` shows it)`
}

const pacing = (data = dataDir()) => {
  const tg = load(join(data, "toggles.json")) ?? {}
  return !!tg.global || Object.values<any>(tg.slots ?? {}).some((s) => s?.pace)
}

export async function status(sid: string, data = dataDir(), nowS = Date.now() / 1000) {
  const tg = load(join(data, "toggles.json")) ?? {}
  const d = mode(data, nowS)
  const slots = Object.entries<any>(tg.slots ?? {}).map(([n, s]) =>
    `  ${n}: ${s.title ?? s.sid}${s.sid === sid ? " (this session)" : ""}${s.pace ? " pace" : ""}${s.batch ? " batch" : ""}`)
  return [d ? `pacer: mode ${d.mode}, lanes ≤${d.lanes} (${d.why ?? ""})` : `pacer: no mode under ${FRESH_S / 60} min old: nothing is held`,
    `toggles: week ${tg.week ? "on" : "off"} | global ${tg.global ? "on" : "off"}`, ...(slots.length ? slots : ["  no slot"]),
    heldWhy(sid, data, nowS) ? "this session: held (start a line with `now:` to send it)" : "this session: not held",
    "batch has no pi twin"].join("\n")
}

// `/pacer <args>`: pacer's own parseArgs and applyOp (index.js) on toggles.json; the reply line.
export async function command(args: string, sid: string, title: string, data = dataDir(), plugin = pluginDir()) {
  const raw = String(args ?? "").trim()
  if (!raw || raw.toLowerCase() === "status") return status(sid, data)
  const file = join(plugin, "index.js")
  if (!existsSync(file)) return `pacer: not installed (${file} missing)`
  const core = await import(pathToFileURL(file).href)
  const op = core.parseArgs(raw)
  if (op.op === "status") return status(sid, data)
  if (op.op === "usage") return core.USAGE
  if (BATCH.has(op.op)) return "pacer: batching has no pi twin (pi has no hook that holds a wake-up for later); start a line with `now:` to pass the global hold"
  if (op.op === "now") return "pacer: in pi, start the line with `now:` or use `/now <line>`"
  const p = join(data, "toggles.json")
  const { tg, reply, changed } = core.applyOp(load(p) ?? core.emptyToggles(), sid, title, op)
  if (changed) {
    mkdirSync(dirname(p), { recursive: true })
    writeFileSync(`${p}.tmp-${process.pid}`, JSON.stringify(tg, null, 1))
    renameSync(`${p}.tmp-${process.pid}`, p)
  }
  return reply
}

export default function (pi: any) {
  if (process.env.PI_ROLE) return
  let nowAt = 0, told = "", sid = "pi", running = false, timer: any = null
  const g = globalThis as any
  g.__piPacerHold = (tool: string) => { try { return toolHold(tool, sid, nowAt) } catch { return "" } }

  const refresh = (cwd: string) => {
    try {
      const data = dataDir(), py = join(pluginDir(), "pacer.py")
      let age = Infinity
      try { age = Date.now() - statSync(join(data, "state.json")).mtimeMs } catch {}
      if (running || age < REFRESH_MS || !pacing(data) || !existsSync(py)) return
      running = true
      const exe = process.env.PACER_PYTHON || (process.platform === "win32" ? "python" : "python3")
      const child = spawn(exe, ["-I", "-X", "utf8", py, "status"], { cwd, stdio: "ignore", windowsHide: true })
      child.on("error", () => { running = false })
      child.on("exit", () => { running = false })
    } catch (e: any) { running = false; console.error(`[pacer] ${e?.message ?? e}`) }
  }

  pi.on("session_start", async (_e: any, ctx: any) => {
    sid = String(ctx?.sessionManager?.getSessionId?.() ?? "pi")
    const cwd = ctx.cwd  // read once: after /reload or /new the captured ctx throws on every read (review4 F4)
    refresh(cwd)
    if (timer) clearInterval(timer)
    timer = setInterval(() => refresh(cwd), 60e3)
    timer.unref?.()
  })

  pi.on("session_shutdown", async () => { if (timer) clearInterval(timer); timer = null })

  pi.on("input", async (e: any, ctx: any) => {
    try {
      if (typeof e?.text !== "string" || e.source === "extension") return { action: "continue" }
      sid = String(ctx?.sessionManager?.getSessionId?.() ?? sid)
      const trimmed = e.text.trimStart()
      if (/^\/pacer(?:\s|$)/i.test(trimmed)) return { action: "continue" }
      if (/^\/now(?:\s|$)/i.test(trimmed)) { nowAt = Date.now(); return { action: "continue" } }
      if (/^now:/i.test(trimmed)) nowAt = Date.now()
      else {
        const why = heldWhy(sid)
        if (why) {
          ctx.ui?.notify?.(`${why}: this line was not sent. Start it with \`now:\` to send it anyway.`, "warning")
          return { action: "handled" }
        }
      }
      if (trimmed.startsWith("/")) return { action: "continue" }
      const d = mode()
      if (d && d.mode !== told) {
        told = d.mode
        return { action: "transform", text: `${e.text}\n\npacer: mode ${d.mode}, lanes ≤${d.lanes} (${d.why ?? ""})`, images: e.images }
      }
    } catch (err: any) { console.error(`[pacer] ${err?.message ?? err}`) }
    return { action: "continue" }
  })

  pi.on("tool_call", async (e: any, ctx: any) => {
    sid = String(ctx?.sessionManager?.getSessionId?.() ?? sid)
    const why = g.__piPacerHold(String(e?.toolName ?? ""))
    return why ? { block: true, reason: why, terminate: e?.toolName !== "subagent" } : undefined
  })

  pi.registerCommand?.("pacer", {
    description: "pacer: status, `on`/`off` (a paced slot here), `global on|off`, `week on|off`",
    handler: async (args: string, ctx: any) => {
      sid = String(ctx?.sessionManager?.getSessionId?.() ?? sid)
      try {
        ctx.ui.notify(await command(args, sid, `pi ${basename(ctx.cwd)} ${g.__piRole ?? ""}`.trim()), "info")
        refresh(ctx.cwd)
      }
      catch (e: any) { ctx.ui.notify(`pacer: ${e?.message ?? e}`, "error") }
    },
  })
  pi.registerCommand?.("now", {
    description: "send a line past pacer's global hold (pacer's /now)",
    handler: async (args: string) => { nowAt = Date.now(); if (args.trim()) pi.sendUserMessage(args.trim()) },
  })
}
