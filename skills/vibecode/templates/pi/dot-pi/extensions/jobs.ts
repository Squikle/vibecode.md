// jobs (pi): tools/jobs/jobs.json's jobs on a pi seat, where no OpenCode automation runs them (the owner's pi try
// 2026-12-18: `jobs.py sync --apply` made 4 machine-wide `demo:*` automations that outlived the project; on a seat with
// this file, `sync` deletes this project's and makes none). While this session is the coordinator's (role-model.ts /
// `$PI_ROLE`), every TICK_MS the first due job runs as `python -I -X utf8 tools/jobs/jobs.py run <name>`, one at a
// time: due when its stamp `<main tree>/.work/pi-jobs/<name>` is missing or older than its `every`, for this platform,
// its script present. The stamp is written as the run starts, so a crashing job waits its interval. An ALERT reaches
// this chat through `.work/pi-inbox/` (jobs.py's pi_push, inbox.ts). A running job dies with this session.
// `PI_JOBS_MS` sets TICK_MS and `PI_JOBS_PYTHON` the python (the tests').
import { spawn } from "node:child_process"
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs"
import { join } from "node:path"

const g = globalThis as any
const PYTHON = process.env.PI_JOBS_PYTHON || (process.platform === "win32" ? "python" : "python3")
const UNIT: Record<string, number> = { second: 1e3, minute: 6e4, hour: 36e5, day: 864e5 }

const mainWork = (cwd: string): string => g.__piMainWork?.(cwd) ?? join(cwd, ".work")

// jobs.json's `every` ("5 minutes", "4 hours") in ms; 0 when unreadable (the job never runs: jobs.py list shows it).
export function everyMs(every: string) {
  const m = /^\s*(\d+)\s*(second|minute|hour|day)s?\s*$/i.exec(String(every ?? ""))
  return m ? Number(m[1]) * UNIT[m[2].toLowerCase()] : 0
}

// The name of the first job due now, or "".
export function due(root: string, work: string, now = Date.now(), platform = process.platform) {
  let man: any
  try { man = JSON.parse(readFileSync(join(root, "tools", "jobs", "jobs.json"), "utf8")) } catch { return "" }
  for (const j of man?.jobs ?? []) {
    const every = everyMs(j.every)
    if (!every || (j.os && !j.os.includes(platform)) || !j.run?.[0] || !existsSync(join(root, j.run[0]))) continue
    let last = 0
    try { last = statSync(join(work, "pi-jobs", j.name)).mtimeMs } catch {}
    if (now - last >= every) return String(j.name)
  }
  return ""
}

export default function (pi: any) {
  let timer: any = null, child: any = null

  pi.on("session_start", async (_e: any, ctx: any) => {
    clearInterval(timer)
    const root = ctx.cwd, work = mainWork(ctx.cwd)
    timer = setInterval(() => {
      if (child || (process.env.PI_ROLE || g.__piRole) !== "coordinator") return
      const name = due(root, work)
      if (!name) return
      try {
        mkdirSync(join(work, "pi-jobs"), { recursive: true })
        writeFileSync(join(work, "pi-jobs", name), String(Date.now()), "utf8")
        child = spawn(PYTHON, ["-I", "-X", "utf8", join(root, "tools", "jobs", "jobs.py"), "run", name],
          { cwd: root, stdio: "ignore", windowsHide: true })
        child.on("error", (e: any) => { console.error(`[jobs] ${name}: ${e?.message ?? e}`); child = null })
        child.on("exit", () => { child = null })
      } catch (e: any) { console.error(`[jobs] ${e?.message ?? e}`); child = null }
    }, Number(process.env.PI_JOBS_MS) || 60000)
    timer.unref?.()
  })
  pi.on("session_shutdown", async () => { clearInterval(timer); try { child?.kill() } catch {} })
}
