// inbox (pi): the watchdog's way into a live pi chat (OpenCode's is its server API, which pi has not). While this
// session is the coordinator's (role-model.ts / `$PI_ROLE`), it touches `<main tree>/.work/pi-inbox/.seat` every
// BEAT_MS, which tells tools/work/watchdog.py to drop its message as `pi-inbox/<ms>.md` instead of OpenCode's
// send; every POLL_MS each such file is read, removed and sent into this chat (a follow-up while a turn runs, else a
// new turn). Shaped like pi's examples/extensions/file-trigger.ts, polled (fs.watch misses events on some disks).
// `PI_INBOX_MS` sets POLL_MS (the tests').
import { mkdirSync, readdirSync, readFileSync, unlinkSync, writeFileSync } from "node:fs"
import { join } from "node:path"

const BEAT_MS = 30000
const g = globalThis as any

// `<main tree>/.work` by core-keep.ts's mainWork (shared through globalThis); without it, this checkout's.
const mainWork = (cwd: string): string => g.__piMainWork?.(cwd) ?? join(cwd, ".work")

export default function (pi: any) {
  let timer: any = null

  pi.on("session_start", async (_e: any, ctx: any) => {
    clearInterval(timer)
    const dir = join(mainWork(ctx.cwd), "pi-inbox")
    let beat = 0
    timer = setInterval(() => {
      if ((process.env.PI_ROLE || g.__piRole) !== "coordinator") return
      try {
        mkdirSync(dir, { recursive: true })
        if (Date.now() - beat >= BEAT_MS) {
          writeFileSync(join(dir, ".seat"), String(ctx.sessionManager?.getSessionId?.() ?? ""), "utf8")
          beat = Date.now()
        }
        for (const f of readdirSync(dir).filter((n) => n.endsWith(".md")).sort()) {
          const text = readFileSync(join(dir, f), "utf8")
          unlinkSync(join(dir, f))
          if (text.trim()) pi.sendUserMessage(text, ctx.isIdle?.() === false ? { deliverAs: "followUp" } : undefined)
        }
      } catch (e: any) { console.error(`[inbox] ${e?.message ?? e}`) }
    }, Number(process.env.PI_INBOX_MS) || 3000)
    timer.unref?.()
  })
  pi.on("session_shutdown", async () => clearInterval(timer))
}
