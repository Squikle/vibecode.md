// role-model (pi): pi has no model per command, so a typed `/<template>` whose role is known switches the session
// to that role's model, as OpenCode's agent files do. The role: a roles.json role of that name, else the `agent:` of
// `.opencode/commands/<template>.md`. Its `model:` (`provider/id#variant`) is found in pi's model registry; a
// variant that is one of pi's thinking levels sets the level. The role is kept as a `role-seat` entry (a resumed
// session keeps it) and in globalThis.__piRole for guards.ts; `$PI_ROLE` (a subagent child) wins.
import { readFileSync } from "node:fs"
import { join } from "node:path"

const MARK = "role-seat"
const LEVELS = new Set(["off", "minimal", "low", "medium", "high", "xhigh", "max"])
const g = globalThis as any

const read = (p: string) => { try { return readFileSync(p, "utf8") } catch { return "" } }
const registry = (cwd: string) => { try { return JSON.parse(read(join(cwd, "tools", "work", "roles.json"))) } catch { return {} } }

export function roleOf(cwd: string, name: string) {
  if (registry(cwd)?.roles?.[name]) return name
  const head = /^---\r?\n([\s\S]*?)\r?\n---/.exec(read(join(cwd, ".opencode", "commands", `${name}.md`)))?.[1] ?? ""
  const agent = /^agent:\s*["']?([\w-]+)/m.exec(head)?.[1] ?? ""
  return agent && registry(cwd)?.roles?.[agent] ? agent : ""
}

// {provider, id, thinking} of a role's `model:`, or null (none, or an unfilled `{{...}}`).
export function modelOf(cwd: string, who: string) {
  const m = String(registry(cwd)?.roles?.[who]?.model ?? "")
  if (!m.includes("/") || m.includes("{{")) return null
  const [spec, variant = ""] = m.split("#", 2)
  const [provider, id] = spec.split("/", 2)
  return { provider, id, thinking: LEVELS.has(variant) ? variant : "" }
}

export default function (pi: any) {
  pi.on("session_start", async (_e: any, ctx: any) => {
    const kept = (ctx.sessionManager?.getEntries?.() ?? []).filter((x: any) => x.type === "custom" && x.customType === MARK)
    g.__piRole = process.env.PI_ROLE || kept.at(-1)?.data?.role || g.__piRole || ""
  })
  pi.on("input", async (event: any, ctx: any) => {
    const name = /^\/([\w-]+)/.exec(String(event?.text ?? "").trim())?.[1]
    const who = name ? roleOf(ctx.cwd, name) : ""
    if (!who) return
    if (!process.env.PI_ROLE) g.__piRole = who
    pi.appendEntry(MARK, { role: who })
    const want = modelOf(ctx.cwd, who)
    const model = want && ctx.modelRegistry?.find?.(want.provider, want.id)
    if (model) await pi.setModel(model)
    if (want?.thinking) pi.setThinkingLevel(want.thinking)
  })
}
