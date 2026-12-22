// alarm: the one watcher that is not the tick itself. On a prompt in a chat of the owner's, when the last good tick is over
// 15 minutes old and a batch is open, it adds one line, at most once an hour. It never throws: the prompt goes as it is.
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { mainTree, root as rootOf } from "./root.mjs"

const OLD = 15 * 60e3, HOUR = 60 * 60e3
const age = (file) => (existsSync(file) ? statSync(file).mtimeMs : 0)

export function dead(work, now = Date.now()) {  // the line, or ""; saying it is noted in `.work/kit/alarm`
  const open = existsSync(work) ? readdirSync(work).map((id) => join(work, id)).filter((d) =>
    existsSync(join(d, "batch.json")) && !existsSync(join(d, "closed.json"))) : []
  const said = join(work, "kit", "alarm")
  if (!open.length || now - age(said) < HOUR) return ""
  let state = {}, error = "it never ran"
  try { state = JSON.parse(readFileSync(join(work, "kit", "state.json"), "utf8")) } catch (x) { if (x.code !== "ENOENT") error = "state.json cannot be read" }
  // no good tick on record: counted from the oldest open batch
  const since = Date.parse(state.last_ok ?? "") || Math.min(...open.map((d) => age(join(d, "batch.json"))))
  if (now - since <= OLD) return ""
  mkdirSync(join(work, "kit"), { recursive: true })
  writeFileSync(said, "")
  const at = new Date(since - new Date(since).getTimezoneOffset() * 60e3).toISOString().slice(0, 16).replace("T", " ")
  return `TICK DEAD since ${at}: ${state.last_error ?? (state.last_ok ? "no error noted" : error)}. Run: kit tick once`
}

export const plugin = ({ root = rootOf() } = {}) => ({
  id: "alarm",
  async setup(ctx) {
    await ctx.session.hook("prompt", async (e) => {
      try {
        if (typeof e.prompt?.text !== "string" || String(e.sessionID).startsWith("ses_kit")) return
        const s = await ctx.session.get({ sessionID: e.sessionID }).catch(() => null)
        if ((s?.data ?? s)?.parentID) return
        const line = dead(join(mainTree(root), ".work"))
        if (line) e.prompt.text += `\n\n${line}`
      } catch (x) {
        console.error(`[alarm] ${x?.message ?? x}`)
      }
    })
  },
})

export default plugin()
