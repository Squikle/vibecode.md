// alarm: the one watcher that is not the tick itself. On a prompt in a chat of the owner's it says: when the last good tick is over 15
// minutes old while a batch is open, a program is watched or a thing is set aside, at most once an hour; for each program of the
// owner's that stopped, once, and again after two hours if it still stands; and once a day when the tick runs, but nobody looks at
// those programs and things. It says so in a message of the kit's own, just before theirs: what stands in theirs counts as their yes,
// and an agent can choose the words of an alarm (`kit watch add`). It never throws: the prompt goes as it is.
import { existsSync, mkdirSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs"
import { basename, dirname, join } from "node:path"
import { runSync } from "./program.mjs"
import { HIDDEN, mainTree, root as rootOf } from "./root.mjs"

const OLD = 15 * 60e3, HOUR = 60 * 60e3, KEEP = 5e3  // `KEEP`: for OpenCode to take the message
const json = (file) => { try { return JSON.parse(readFileSync(file, "utf8")) } catch { return null } }
const past = (t, now) => (t <= now + 60e3 ? t : 0)  // a time after now is none: the clock was ahead, and all would be silent until then
const age = (file, now = Date.now()) => (existsSync(file) ? past(statSync(file).mtimeMs, now) : 0)

const asked = (work) => {  // `kit watch add` and `later`: only a tick looks at them
  const file = join(work, "kit", "watched.json"), all = json(file)
  if (!all && existsSync(file)) return [age(file) || Date.now()]  // it cannot be read: something may be watched
  return [all?.programs, all?.later].flatMap((x) => (Array.isArray(x) ? x : [])).map((x) => Date.parse(x?.at) || Date.now())
}
const clock = (t) => new Date(t - new Date(t).getTimezoneOffset() * 60e3).toISOString().slice(0, 16).replace("T", " ")

export function changed(top) {  // the kit's files that are not as they were committed: with one the timer starts nothing (`LOOK` in engine/opencode.py)
  if (basename(top) !== HIDDEN) return []
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^GIT_/i.test(k)))
  try {
    const at = join(top, "tools", "kit"), moved = existsSync(at) && realpathSync.native(at) !== join(realpathSync.native(top), "tools", "kit")  // a link, or `Tools`
    const said = runSync("git", ["--icase-pathspecs", `--git-dir=${join(top, ".git")}`, `--work-tree=${top}`, "ls-files", "-m", "-o", "-x", "__pycache__", "-x", ".DS_Store", "--",
      "tools/kit", ".gita*", "tools/.gita*", ".kit/ci.json", ".kit/profile.py"], { env, encoding: "utf8", timeout: KEEP, stdio: ["ignore", "pipe", "ignore"] })
    return [...new Set([...(moved ? ["tools/kit"] : []), ...said.split("\n").filter(Boolean)])].map((x) => x.replace(/[^\w./-]/g, "?").slice(0, 80))  // a stranger may have chosen the name
  } catch { return [] }
}

export function dead(work, now = Date.now()) {  // the line, or ""; saying it is noted in `.work/kit/alarm`
  const open = existsSync(work) ? readdirSync(work).map((id) => join(work, id)).filter((d) =>
    existsSync(join(d, "batch.json")) && !existsSync(join(d, "closed.json"))) : []
  const watched = asked(work)
  const said = join(work, "kit", "alarm")
  if (now - age(said, now) < HOUR) return ""
  let state = {}, error = "it never ran"
  try { state = JSON.parse(readFileSync(join(work, "kit", "state.json"), "utf8")) } catch (x) { if (x.code !== "ENOENT") error = "state.json cannot be read" }
  // no good tick on record: counted from the oldest open batch or thing to watch
  const since = past(Date.parse(state.last_ok ?? ""), now) || Math.min(now, ...open.map((d) => age(join(d, "batch.json"), now) || now), ...watched)
  if (now - since <= OLD && state.last_ok) return ""
  const files = changed(dirname(work))
  if (!files.length && (!open.length && !watched.length || now - since <= OLD)) return ""
  mkdirSync(join(work, "kit"), { recursive: true })
  writeFileSync(said, "")
  if (files.length) return `TICK DEAD since ${clock(since)}: the kit in ${HIDDEN} differs from its last commit, so the timer does not start it: ` +
    `${files.slice(0, 5).join(", ")}${files.length > 5 ? ` and ${files.length - 5} more` : ""}. A pull may have brought that. Tell the owner and change nothing there before they answer. ` +
    `They say it is theirs: they commit it there themselves, with VIBECODE_MAIN=1 for that one command. They say it is not: take it back there (git -C ${HIDDEN} status shows it); then kit tick once says what is left`
  return `TICK DEAD since ${clock(since)}: ${state.last_error ?? (state.last_ok ? "no error noted" : error)}. Run: kit tick once`
}

export function stopped(work, now = Date.now()) {  // a line for each program that stands still; said ones are noted in `.work/kit/alarm-said.json`
  const file = join(work, "kit", "watch.json"), note = join(work, "kit", "alarm-said.json")
  const since = age(file, now) || Math.min(...asked(work))
  if (now - since > OLD) {  // nobody looked lately. With no good tick that is `dead`'s to say; else the rule is off, or it fails
    const ticks = now - (past(Date.parse(json(join(work, "kit", "state.json"))?.last_ok ?? ""), now) || 0) <= OLD, old = json(note) ?? {}
    if (!ticks || !asked(work).length || now - past(old.watch?.at ?? 0, now) < 24 * HOUR) return []
    writeFileSync(note, JSON.stringify({ ...old, watch: { at: now } }))
    return [`NOT WATCHED since ${clock(since)}: nobody looks at what you had watched or set aside, for the rule \`watch\` is off or fails. Run: kit watch`]
  }
  const found = (json(file) ?? []).filter((x) => x.key.startsWith("program-") && !x.quiet_until)
  const old = json(note) ?? {}, said = {}, lines = []
  for (const x of found) {
    const last = old[x.key]
    const due = last?.since !== x.since || now - past(last.at, now) >= 2 * HOUR
    said[x.key] = due ? { since: x.since, at: now } : last
    if (due) lines.push(`STOPPED: ${x.what}`)
  }
  if (lines.length) writeFileSync(note, JSON.stringify(said))
  return lines
}

async function tell(ctx, sessionID, work) {
  const file = join(work, "kit", "alarm-said.json"), was = existsSync(file) ? readFileSync(file) : null
  const tick = dead(work), text = [tick, ...stopped(work)].filter(Boolean).join("\n\n")
  if (!text) return
  let timer
  const kept = (async () => ctx.session.synthetic({ sessionID, text, resume: false, metadata: { source: "kit" } }))().catch((x) => {  // `resume`: the owner's own message starts the turn
    if (tick) rmSync(join(work, "kit", "alarm"), { force: true })  // it was not told: the next message tells it
    was ? writeFileSync(file, was) : rmSync(file, { force: true })
    throw x
  })
  const late = new Promise((_, fail) => { timer = setTimeout(() => fail(new Error(`the message was not taken within ${KEEP / 1000} s`)), KEEP) })
  await Promise.race([kept, late]).finally(() => clearTimeout(timer))
}

export const plugin = ({ root = rootOf() } = {}) => ({
  id: "alarm",
  async setup(ctx) {
    await ctx.session.hook("prompt", async (e) => {
      try {
        if (typeof e.prompt?.text !== "string" || String(e.sessionID).startsWith("ses_kit")) return
        const s = await ctx.session.get({ sessionID: e.sessionID }).catch(() => null), chat = s?.data ?? s
        // `revert`: they took a message back. This prompt makes that final, and OpenCode drops with it what came just before: the next one tells.
        if (chat?.parentID || chat?.revert) return
        await tell(ctx, e.sessionID, join(mainTree(root), ".work"))
      } catch (x) {
        console.error(`[alarm] ${x?.message ?? x}`)
      }
    })
  },
})

export default plugin()
