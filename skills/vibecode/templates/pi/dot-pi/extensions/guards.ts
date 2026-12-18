// guards (pi): OpenCode's guard plugins, run unchanged on pi's tool calls. Each `.opencode/plugins/<name>.js` of
// PLUGINS is loaded once and its `execute.before` hook called with an OpenCode-shaped event ({tool, input, sessionID,
// agent}); a throw refuses the call with its message, as in OpenCode. Two ways in, one check: `tool_call` (pi's own
// tools) and claude-sub.ts's PreToolUse hook (Claude Code's tools, through globalThis.__piGuards; `Bash` → `bash`, `PowerShell` → `shell`).
// pi's `subagent` takes `{subagent_type, prompt, description, session_id}`; spawn-gate reads OpenCode's names.
// ctx-guard reads OpenCode's database, which holds no pi session; its pi form is here: past the role's
// `budget.retire` (tools/work/roles.json) by pi's own context count, every call is refused with a `ctx: RETIRE:` line.
// The role: `$PI_ROLE` (subagent.ts sets it on a child), else role-model.ts's (the `/<role>` typed in the session).
// A plugin that fails to load is said once on stderr and skipped (the session keeps working).
import { existsSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const PLUGINS = ["spawn-gate", "git-guard", "relpath-guard"]
const g = globalThis as any

export const role = () => process.env.PI_ROLE || g.__piRole || ""

// pi's (or Claude Code's) tool and input as OpenCode's plugins read them.
export function opencodeEvent(tool: string, input: any, sid: string) {
  const ev: any = { tool, input: input ?? {}, sessionID: sid, agent: role() }
  if (tool === "subagent") ev.input = { agent: input?.subagent_type, prompt: input?.prompt,
    description: input?.description, ...(input?.session_id ? { sessionID: input.session_id } : {}) }
  return ev
}

export function retire(cwd: string, who: string, tokens: number | null | undefined, sid: string) {
  if (!who || !tokens) return ""
  try {
    const reg = JSON.parse(readFileSync(join(cwd, "tools", "work", "roles.json"), "utf8"))
    const cap = Number(reg?.roles?.[who]?.budget?.retire) || 0
    const k = (n: number) => `${Math.round(n / 1000)}k`
    return cap && tokens > cap ? `ctx: RETIRE: ${who} session ${sid} is at ${k(tokens)} context, past its ${k(cap)} ` +
      "retire (`budget.retire`): hand over to a fresh session with a pointer brief; no tool runs here any more" : ""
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
          session: { get: async ({ sessionID }: any) => ({ data: { id: sessionID, agent: role(), directory: cwd } }) } }
        await (m.default?.setup ?? m.default)?.(fake)
      } catch (e: any) { console.error(`[guards] ${name}: not loaded: ${e?.message ?? e}`) }
    }
    return out
  })()

  const check = async (tool: string, input: any, cwd = ctxRef?.cwd ?? process.cwd()) => {
    const sid = ctxRef?.sessionManager?.getSessionId?.() ?? ""
    const ctx = retire(cwd, role(), ctxRef?.getContextUsage?.()?.tokens, sid)
    if (ctx) return ctx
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
