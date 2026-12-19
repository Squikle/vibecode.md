// vibecode-setup (pi): the `vibecode` CLI's setup chat in a folder with no kit yet. `deploy.py --install <folder>
// --env pi` writes it to `.pi/extensions/vibecode-setup/` with a copy of the kit's claude-sub.ts (the subscription
// models before the deploy writes the kit's own) and `.pi/prompts/vibecode.md` (the setup: the skill, in pi).
// - The editor opens on `/vibecode`: Enter starts the interview; the session's first typed line becomes
//   `/vibecode <line>`, a line starting with `/` stays as typed.
// - Once the deploy wrote the kit (`tools/work/kit.json` or `roles.json`) and the turn settled: the setup's files go,
//   pi reloads (the kit's extensions, prompts and model load) and the same chat goes on as `/coordinator`, solo or
//   team (vibecode_cli.hop): the owner's chat with the coordinator; a first product pass goes through role-model.ts's
//   `hop` tool and comes back.
// - A deploy into another folder (deploy.py names it in `.pi/vibecode-target`; review3 N6): the setup's files go from
//   here, the target gets the hop's command, and pi exits with {target, session} in `$VIBECODE_HANDOFF`: the `vibecode`
//   CLI forks this session there (`pi --approve --fork <session>`): the same chat, as `/coordinator`. With no CLI:
//   the line to run there is shown.
import { existsSync, mkdirSync, readFileSync, rmdirSync, rmSync, writeFileSync } from "node:fs"
import { join, resolve } from "node:path"
import claudeSub from "./claude-sub.ts"

const SETUP = join(".pi", "prompts", "vibecode.md")
const SELF = join(".pi", "extensions", "vibecode-setup")
const HOP = join(".pi", "vibecode-hop")  // the hop's command, across the reload: the new runtime sends it
const CMD = "vibecode-hop"
const MOVE = join(".pi", "vibecode-target")  // deploy.py's: the target, when the deploy went to another folder

export const deployed = (cwd: string) =>
  existsSync(join(cwd, "tools", "work", "kit.json")) || existsSync(join(cwd, "tools", "work", "roles.json"))
export const hopOf = (_cwd: string) => "/coordinator"
export const setup = (cwd: string) => existsSync(join(cwd, SETUP)) && !deployed(cwd)

// What the session's first typed line becomes during the setup.
export function routed(text: string) {
  const t = String(text ?? "").trim()
  return t.startsWith("/") ? t : `/vibecode ${t}`.trim()
}

// The folder the deploy went to when it is not `cwd` (and the kit is there), else "".
export function target(cwd: string) {
  let to = ""
  try { to = readFileSync(join(cwd, MOVE), "utf8").trim() } catch { return "" }
  return to && resolve(to) !== resolve(cwd) && deployed(to) ? to : ""
}

// The setup's own files out of `cwd`, and `.pi/prompts`, `.pi/extensions`, `.pi` when that leaves them empty.
export function clean(cwd: string) {
  for (const p of [SETUP, MOVE]) rmSync(join(cwd, p), { force: true })
  rmSync(join(cwd, SELF), { recursive: true, force: true })
  for (const d of [join(".pi", "prompts"), join(".pi", "extensions"), ".pi"]) try { rmdirSync(join(cwd, d)) } catch {}
}

const said = (ctx: any) => (ctx.sessionManager?.getEntries?.() ?? []).some((e: any) => e.type === "message")

function move(ctx: any, to: string) {
  const session = String(ctx.sessionManager?.getSessionFile?.() ?? "")
  mkdirSync(join(to, ".pi"), { recursive: true })
  writeFileSync(join(to, HOP), hopOf(to) + "\n")  // role-model.ts there sends it once the fork starts
  clean(ctx.cwd)
  const out = process.env.VIBECODE_HANDOFF
  if (out && session) {
    writeFileSync(out, JSON.stringify({ target: to, session }))
    return ctx.shutdown()
  }
  ctx.ui?.notify?.(`The kit is in ${to}: quit pi, then run there: pi --approve --fork "${session}"`, "info")
}

export default function (pi: any) {
  process.env.VIBECODE_SETUP = process.cwd()  // deploy.py's shell child reads it (a `cd` there moves its cwd)
  if (!existsSync(join(process.cwd(), ".pi", "extensions", "claude-sub.ts"))) claudeSub(pi)  // the kit's, once deployed
  pi.registerCommand(CMD, {
    description: "vibecode setup: the kit is deployed; reload and go on as the coordinator",
    handler: async (_args: string, ctx: any) => {
      writeFileSync(join(ctx.cwd, HOP), hopOf(ctx.cwd) + "\n")
      clean(ctx.cwd)
      await ctx.reload()
    },
  })
  pi.on("session_start", async (_e: any, ctx: any) => {
    if (setup(ctx.cwd) && !said(ctx) && ctx.hasUI) ctx.ui.setEditorText("/vibecode")
  })
  pi.on("input", async (event: any, ctx: any) => {
    if (event.source === "extension" || !setup(ctx.cwd) || said(ctx)) return { action: "continue" }
    const text = routed(event.text)
    return text === event.text ? { action: "continue" } : { action: "transform", text }
  })
  pi.on("agent_settled", async (_e: any, ctx: any) => {
    const to = target(ctx.cwd)
    if (to) return move(ctx, to)
    if (existsSync(join(ctx.cwd, SETUP)) && deployed(ctx.cwd)) pi.sendUserMessage("/" + CMD, { expandPromptTemplates: true })
  })
}
// The hop's second half is the kit's role-model.ts (this folder is gone after the reload): its session_start reads
// `.pi/vibecode-hop`, deletes it and sends the command.
