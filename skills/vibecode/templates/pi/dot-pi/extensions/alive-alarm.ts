// alive-alarm (pi): `.opencode/plugins/alive-alarm.js` in pi. On the owner's typed line (not a `/command`, not in a
// subagent child: `$PI_ROLE`), the `ALERT critical off` and `SCRIPT?` lines of `tools/work/alive.mjs` that `due` says
// this session has not seen are appended to it; state `<main tree>/.work/watch/alive-shown.json`, as the plugin's.
// A checkout without alive.mjs (a solo deploy): nothing. Nothing here throws: a failure is one stderr line, the
// line goes as typed.
import { existsSync } from "node:fs"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

// The line with what is due appended; the line itself when nothing is.
export async function withAlarm(cwd: string, sessionID: string, text: string, nowMs = Date.now()) {
  const mod = join(cwd, "tools", "work", "alive.mjs")
  if (text.startsWith("/") || !existsSync(mod)) return text
  const { alerts, due, mainWork, scripts } = await import(pathToFileURL(mod).href)
  const work = mainWork(cwd)
  const say = due(work, sessionID, [...alerts(work, nowMs, cwd), ...scripts(work)], nowMs)
  return say.length ? `${text}\n\n${say.join("\n")}` : text
}

export default function (pi: any) {
  if (process.env.PI_ROLE) return
  pi.on("input", async (e: any, ctx: any) => {
    try {
      if (typeof e?.text !== "string") return { action: "continue" }
      const text = await withAlarm(ctx.cwd, String(ctx.sessionManager?.getSessionId?.() ?? "pi"), e.text)
      return text === e.text ? { action: "continue" } : { action: "transform", text, images: e.images }
    } catch (err: any) {
      console.error(`[alive-alarm] ${err?.message ?? err}`)
      return { action: "continue" }
    }
  })
}
