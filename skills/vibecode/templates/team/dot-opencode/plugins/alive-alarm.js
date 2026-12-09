// alive-alarm: on a prompt of a top-level session in this project, the `ALERT critical off` lines and up to 3
// `SCRIPT?` lines (the routine miner's candidates not yet settled in `.work/flow/known.json`) of
// `tools/work/alive.mjs` are appended, but only what `due` says the session has not seen (an unchanged ALERT again
// after 2 h, the SCRIPT? set when it changed and at most once a day; state `<main tree>/.work/watch/alive-shown.json`).
// Nothing new: nothing appended. Child sessions (lanes, helpers) are skipped: the parent is asked only when a line is
// due, so a fresh turn costs the stats alone. Nothing here throws: a failure is one stderr line, the prompt goes as is.
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { alerts, due, mainWork, scripts } from "../../tools/work/alive.mjs"

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..")
const WORK = mainWork(ROOT)
const child = new Map() // sessionID -> has a parent

async function isChild(ctx, sessionID) {
  if (!child.has(sessionID)) {
    try {
      const s = await ctx.session.get({ sessionID })
      child.set(sessionID, Boolean((s?.data ?? s)?.parentID))
    } catch {
      return false // unknown: alarm rather than stay silent
    }
  }
  return child.get(sessionID)
}

export default {
  id: "alive-alarm",
  async setup(ctx) {
    await ctx.session.hook("prompt", async (event) => {
      try {
        if (typeof event.prompt?.text !== "string") return
        const lines = [...alerts(WORK, Date.now(), ROOT), ...scripts(WORK)]
        if (lines.length && (await isChild(ctx, event.sessionID))) return
        const say = due(WORK, event.sessionID, lines, Date.now()) // no lines: a cleared alert is forgotten
        if (say.length) event.prompt.text += "\n\n" + say.join("\n")
      } catch (e) {
        console.error(`[alive-alarm] ${e?.message ?? e}`)
      }
    })
  },
}
