// role-model (pi): pi has no model per command, so a typed `/<template>` whose role is known switches the session
// to that role's model, as OpenCode's agent files do. The role: a roles.json role of that name, else the `agent:` of
// `.opencode/commands/<template>.md`. Its `model:` (`provider/id#variant`) is found in pi's model registry; a
// variant that is one of pi's thinking levels sets the level. The role is kept as a `role-seat` entry (a resumed
// session keeps it) and in globalThis.__piRole for guards.ts; `$PI_ROLE` (a subagent child) wins.
// The vibecode setup's hop (skills/vibecode/pi-setup/index.ts): a `.pi/vibecode-hop` left by its reload holds the
// role's command; the new runtime deletes it and sends it, so the setup chat goes on as that role.
// The owner has one chat (the owner 2026-12-18: the setup chat "becomes my chat with coordinator where i continue to
// work"): the `hop` tool goes on in this same chat as another role once the turn settles, where a brief says "open a
// new session and type /<role>"; a role the coordinator hopped to hops back when its pass ends (HOP_RULE, in the
// owner's chat's system prompt). A subagent child ($PI_ROLE) gets neither. A model may forget that hop back (the
// kit-pi-all-green live run 2026-12-18: the product pass ended `PLANNED ...` and the owner's chat stayed /product), so
// a role's last reply holding its command's end line (`End with PLANNED ...`: passEnd), or a builder's clean run
// (roundEnd), sends `/coordinator` itself. A role that ends any other way and gets no line for IDLE_MS (10 min,
// `PI_IDLE_MS`) goes back too (the weather-dashboard chat 2026-12-19: product ended without its line and sat 14.5 h;
// inbox.ts and jobs.ts run only in the coordinator).
// One chat for every role grows past a role's `budget.retire` (the same live run: the builder hopped in at the chat's
// size, hit its 175k retire mid-merge, every tool was refused and it told the owner to start a fresh session): once a
// turn settles past the next role's retire, or past half of it on a hop, the chat compacts and goes on as that role
// (compactDue); guards.ts tells a turn that hits the retire to end, not to hand over, and marks it
// (`__piCompactRefused`): such a turn is due even where pi's count is under the retire. Another compaction runs only
// once the last one freed tokens (`packedAt`, freed), and a failed one sends only a hop's line: a compaction that frees
// nothing never loops, and a refused turn it blocks tells the owner (the weather-dashboard chat 2026-12-19: a one-shot
// flag, reset only by a typed line, let a hop bring product in at 161k; every tool was refused, then silence). On a claude-sub
// model pi's history can be too small to compact while the Claude session is past the retire (the weather-dashboard
// try: `Nothing to compact (session too small)` at 151k, every tool refused): the chat goes on in a fresh Claude
// session seeded from pi's history (claude-sub.ts __piClaudeFresh) with its line; still past the retire after that
// turn, the owner gets one plain line and nothing retries.
import { existsSync, readFileSync, rmSync } from "node:fs"
import { join } from "node:path"
import { Type } from "typebox"

const MARK = "role-seat"
const HOP = join(".pi", "vibecode-hop")
const IDLE_MS = Number(process.env.PI_IDLE_MS) || 600000
const LEVELS = new Set(["off", "minimal", "low", "medium", "high", "xhigh", "max"])
const g = globalThis as any
export const HOP_RULE = "\n\nThis chat is the owner's only chat with the project (pi). Never tell them to open a new " +
  "session or to type a role's command (`/product`, `/coordinator`, ...): call the `hop` tool instead, and this chat " +
  "goes on as that role once your turn ends. A role other than the coordinator, when its pass ends (its brief's last " +
  "step, or the owner's word), calls `hop` with to=coordinator and one line of what it did; the owner never switches " +
  "roles by hand."

export const KEEP = "Keep what the role in this chat needs to go on as if fresh: its task and batch id, its branch, " +
  "what is done (commits, gate lines), what is left, the owner's open words and choices, and the files to re-read."
export const GO_ON = "Go on from the summary above: this chat compacted past your context retire. Re-read your " +
  "brief's start files, then go on where you stopped."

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

// Whether the owner's chat compacts before the next role's turn: past its `budget.retire` (roles.json), or past
// half of it when the role comes in by a hop (it starts about as lean as a fresh session of it would).
export function compactDue(cwd: string, next: string, tokens: number | null | undefined, hop: boolean) {
  const cap = Number(registry(cwd)?.roles?.[next]?.budget?.retire) || 0
  return !!(tokens && cap && tokens > (hop ? cap / 2 : cap))
}

// Whether a compaction at `before` tokens freed some (1k): pi's count may sit under the retire the guard refused at.
const freed = (before: number, now: number | undefined) => !!now && before - now >= 1000

// The command a hop sends, or why it cannot: `to` is a role's prompt (`.pi/prompts/<to>.md`, roles_pi.py).
export function hopLine(cwd: string, to: string, words = "") {
  const name = String(to ?? "").trim().replace(/^\//, "")
  if (!/^[\w-]+$/.test(name) || !existsSync(join(cwd, ".pi", "prompts", `${name}.md`)))
    return { error: `No role ${JSON.stringify(to)}: one of .pi/prompts/*.md (coordinator, product, ...)` }
  return { line: `/${name} ${String(words ?? "").trim()}`.trim() }
}

// The line a role's pass ends on, when `text` (its last reply) holds it: the `End with <WORD>` of its
// `.opencode/commands/<role>.md` (product: PLANNED) at a line's start; "" for the coordinator or no such line.
export function passEnd(cwd: string, role: string, text: string) {
  if (!role || role === "coordinator") return ""
  const word = /End with ([A-Z][A-Z_]{2,})\b/.exec(read(join(cwd, ".opencode", "commands", `${role}.md`)))?.[1]
  if (!word) return ""
  const re = new RegExp(`^[\\s*>_\`-]*(${word}\\b.*)$`)
  for (const line of String(text ?? "").split(/\r?\n/).reverse()) {
    const m = re.exec(line)
    if (m) return m[1].replace(/[*_]+\s*$/, "").trim().slice(0, 300)
  }
  return ""
}

// A builder's round in the owner's chat ends on the coordinator too (the owner 2026-12-18: the coordinator's prompt is the
// last one he sees; the kit-pi-all-green Owner try: an opus builder merged, ended "the coordinator should decide" and
// never hopped): its last reply's last line, when the run ended cleanly (`stop`) and no `ctx: COMPACT:` stopped it
// (that one goes on as the builder after the compaction); "" for any other role or run.
export const roundEnd = (role: string, messages: any[]) => role === "builder" ? cleanEnd(messages) : ""

// A run's last reply's last line when it ended cleanly (`stop`) and no `ctx: COMPACT:` stopped it, else "".
function cleanEnd(messages: any[]) {
  const all = [...(messages ?? [])]
  const run = all.slice(all.map((x: any) => x?.role).lastIndexOf("user") + 1)
  const last = [...run].reverse().find((x: any) => x?.role === "assistant")
  if (last?.stopReason !== "stop" || JSON.stringify(run).includes("ctx: COMPACT:")) return ""
  const lines = lastText(run).split(/\r?\n/).map((s) => s.replace(/\*\*|__/g, "").replace(/^[\s>`-]+|\s+$/g, "")).filter(Boolean)
  return (lines.at(-1) ?? "").slice(0, 300)
}

const lastText = (messages: any[]) => {
  const m = [...(messages ?? [])].reverse().find((x: any) => x?.role === "assistant")
  const c = m?.content
  return typeof c === "string" ? c : (c ?? []).filter((p: any) => p?.type === "text").map((p: any) => p.text).join("\n")
}

export default function (pi: any) {
  let pending = ""  // the hop's command, sent once the turn settles
  let ended = ""  // a hopped role's pass-end line from the last run (passEnd)
  let seat = ""  // the command the chat's role came in by (`/builder`), for the line after a compaction
  let packedAt = 0  // the tokens before this owner's line's last compaction, until a later turn shows it freed some
  let freshed = false  // pi could not compact: the last turn ran in a fresh Claude session
  let idle = ""  // the line back to the coordinator once a hopped role sits idle
  let idler: any = null
  if (!process.env.PI_ROLE) {
    pi.registerTool({
      name: "hop",
      label: "Hop",
      description: "Go on in this same chat as another role once your turn ends (pi has one chat for the owner): " +
        "use it where your brief says to open a new session and type /<role>. to: the role's command without the " +
        "slash (coordinator, product, ...); words: what the role gets (the owner's words, or one line of what you did).",
      promptSnippet: "Go on in this chat as another role (instead of asking the owner to switch)",
      parameters: Type.Object({
        to: Type.String({ description: "The role's command, e.g. coordinator or product" }),
        words: Type.Optional(Type.String({ description: "What the role gets, after its command" })),
      }),
      async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
        const got = hopLine(ctx?.cwd ?? process.cwd(), params.to, params.words)
        if (got.error) return { content: [{ type: "text", text: got.error }], details: {} }
        pending = got.line!
        return { content: [{ type: "text", text: `Hop set: ${pending} goes into this chat once this turn ends. ` +
          "End your turn now with one line saying so." }], details: {} }
      },
    })
    pi.on("before_agent_start", async (e: any, ctx: any) => {
      const on = existsSync(join(ctx.cwd, "tools", "work", "roles.json"))
      // claude-sub.ts sends Claude Code no pi system prompt, only its appends: it reads this one from here
      g.__piSystemAppend = { ...(g.__piSystemAppend ?? {}), hop: on ? HOP_RULE : "" }
      return on ? { systemPrompt: e.systemPrompt + HOP_RULE } : undefined
    })
    pi.on("agent_end", async (e: any, ctx: any) => {
      const role = g.__piRole || ""
      const end = existsSync(join(ctx.cwd, ".pi", "prompts", "coordinator.md"))
        ? passEnd(ctx.cwd, role, lastText(e?.messages)) || roundEnd(role, e?.messages) : ""
      ended = end ? `/coordinator The ${role} pass ended: ${end}` : ""
      const last = end || !role || role === "coordinator" ? "" : cleanEnd(e?.messages)
      idle = last && existsSync(join(ctx.cwd, ".pi", "prompts", "coordinator.md")) ? `/coordinator The ${role} chat went idle: ${last}` : ""
    })
    pi.on("agent_settled", async (e: any, ctx: any) => {
      clearTimeout(idler)
      const refused = !!g.__piCompactRefused
      g.__piCompactRefused = false
      if (!pending && ended && !e?.aborted) pending = ended
      ended = ""
      const cmd = /^\/([\w-]+)/.exec(pending)?.[1] ?? ""
      const next = cmd ? roleOf(ctx.cwd, cmd) : g.__piRole || ""
      const tokens = ctx.getContextUsage?.()?.tokens
      if (freshed && !e?.aborted) {
        freshed = false
        if (compactDue(ctx.cwd, next, tokens, false)) {
          const cap = Number(registry(ctx.cwd)?.roles?.[next]?.budget?.retire) || 0
          pending = ""
          const seed = Number(g.__piClaudeSeed?.(ctx.sessionManager?.getSessionId?.() ?? "")) || 0
          if (cap && seed >= cap) ctx.ui?.notify?.(`This chat is at ${Math.round(tokens / 1000)}k: a fresh Claude session from pi's history alone starts at ` +
            `${Math.round(seed / 1000)}k, past ${next}'s ${Math.round(cap / 1000)}k retire (budget.retire): no tool ` +
            `runs as ${next} in this chat; /new, then /${seat || next}, goes on fresh.`, "warning")
          else ctx.ui?.notify?.(`This chat is still at ${Math.round(tokens / 1000)}k context after a fresh Claude session ` +
            `from pi's history, past ${next}'s ${Math.round(cap / 1000)}k retire (budget.retire): no tool runs as ` +
            `${next} here; /new, then /${seat || next}, goes on fresh.`, "warning")
          return
        }
      }
      if (packedAt && freed(packedAt, tokens)) packedAt = 0
      const due = !e?.aborted && ctx?.compact && (compactDue(ctx.cwd, next, tokens, !!pending) || refused)
      if (due && packedAt && !pending) {
        if (refused) ctx.ui?.notify?.(`This chat is still at ${Math.round((tokens || 0) / 1000)}k context and its ` +
          `last compaction freed nothing: no tool runs as ${next} here; /new, then /${seat || next}, goes on fresh.`, "warning")
        return
      }
      if (due && !packedAt) {
        const hop = pending, line = hop || (seat ? `/${seat} ${GO_ON}` : "")
        pending = ""
        packedAt = tokens || 1
        const go = (say: string) => { if (say) pi.sendUserMessage(say, { expandPromptTemplates: true }) }
        g.__piCompactFor = next  // core-keep.ts: the coordinator core only into a chat that goes on as coordinator
        ctx.compact({ customInstructions: next ? `${KEEP} The chat goes on as ${next}.` : KEEP, onComplete: () => go(line),
          onError: (err: any) => {
            g.__piCompactFor = ""
            const msg = String(err?.message ?? err ?? "")
            const nothing = /nothing to compact/i.test(msg)
            if (nothing && g.__piClaudeFresh?.(ctx.sessionManager?.getSessionId?.() ?? "", ctx.model)) {
              freshed = true
              return go(line)
            }
            if (!nothing) console.error(`[role-model] compaction failed: ${msg}`)
            go(hop)
          } })
        return
      }
      if (!pending) {
        const back = idle
        if (back && !e?.aborted) (idler = setTimeout(() => pi.sendUserMessage(back, { expandPromptTemplates: true }), IDLE_MS)).unref?.()
        return
      }
      const line = pending
      pending = ""
      pi.sendUserMessage(line, { expandPromptTemplates: true })
    })
  }
  pi.on("session_start", async (_e: any, ctx: any) => {
    const kept = (ctx.sessionManager?.getEntries?.() ?? []).filter((x: any) => x.type === "custom" && x.customType === MARK)
    g.__piRole = process.env.PI_ROLE || kept.at(-1)?.data?.role || g.__piRole || ""
    seat = kept.at(-1)?.data?.command || kept.at(-1)?.data?.role || seat
    const hop = read(join(ctx.cwd, HOP)).trim()
    if (!hop) return
    rmSync(join(ctx.cwd, HOP), { force: true })
    setTimeout(() => pi.sendUserMessage(hop, { expandPromptTemplates: true }), 0)  // after the reload settles
  })
  pi.on("input", async (event: any, ctx: any) => {
    clearTimeout(idler)
    if (event?.source !== "extension") { packedAt = 0; freshed = false }
    const name = /^\/([\w-]+)/.exec(String(event?.text ?? "").trim())?.[1]
    const who = name ? roleOf(ctx.cwd, name) : ""
    if (!who) return
    if (!process.env.PI_ROLE) g.__piRole = who
    seat = name!
    pi.appendEntry(MARK, { role: who, command: name })
    const want = modelOf(ctx.cwd, who)
    const model = want && ctx.modelRegistry?.find?.(want.provider, want.id)
    if (model) await pi.setModel(model)
    if (want?.thinking) pi.setThinkingLevel(want.thinking)
  })
}
