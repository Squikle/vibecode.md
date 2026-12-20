// core-keep (pi): the coordinator's core rules (`docs/workflow/coordinator-core.md`) and where it stands survive every
// compaction, as `.opencode/plugins/core-keep.js` does for OpenCode. pi has no agents, so a session is the
// coordinator once `/coordinator` was typed in it (kept as a `core-keep` entry, so a resumed session stays one) or when
// its id is in `<main tree>/.work/watch/coordinator-id`. After its `session_compact` one message goes into its context,
// not through the summarizer: the core, the checkpoint `<main tree>/.work/coordinator-now.md` whole (or one
// `checkpoint not pushed:` line over BUDGET), the live state (`tools/work/core_state.py`) and the files to read again.
// A part that cannot be read becomes one `... not read: <why>` line; nothing here throws, so compaction never breaks.
// Each push logs its bytes to `<main tree>/.work/watch/core-keep.log`. Any other session: nothing.
import { execFile } from "node:child_process"
import { appendFileSync, readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"

const PYTHON = process.env.CORE_KEEP_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 12000
export const BUDGET = 51200
const END = "core-keep: checkpoint end"
const MARK = "core-keep"

// `<main tree>/.work`: a worktree's `.git` file points at its gitdir, whose `commondir` is the main tree's `.git`.
export function mainWork(root: string): string {
  const dotgit = join(root, ".git")
  let common = dotgit
  try {
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dotgit, "utf8"))
    if (m) {
      const gitdir = resolve(root, m[1])
      common = resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim())
    }
  } catch {
    // a folder `.git` (the main tree itself) or no git: this checkout's own `.work`
  }
  return join(dirname(common), ".work")
}
;(globalThis as any).__piMainWork = mainWork  // inbox.ts's (extensions share through globalThis, never an import)

const read = (p: string, what: string) => {
  try {
    return readFileSync(p, "utf8").replace(/\r\n/g, "\n").trim()
  } catch (e: any) {
    return `${what} not read: ${p}: ${e?.code ?? e?.message ?? e}`
  }
}

function state(root: string, session: string, work: string): Promise<string> {
  return new Promise((done) => {
    try {
      execFile(PYTHON, ["-I", "-X", "utf8", join(root, "tools", "work", "core_state.py"), "--session", session, "--work", work],
        { timeout: WAIT_MS, windowsHide: true, encoding: "utf8" }, (e: any, out: string) => {
          if (!e) return done(String(out).trim() || "state not read: no output")
          done(e.code === "ENOENT" ? "state not read: no python" : `state not read: exit ${e.code ?? e.signal}`)
        })
    } catch (e: any) {
      done(`state not read: ${e?.message ?? e}`)
    }
  })
}

// The message a compacted coordinator session gets: core, checkpoint (whole or a line), state, what to read again.
export async function keep(root: string, session: string, live = state): Promise<string> {
  const work = mainWork(root)
  const now = join(work, "coordinator-now.md")
  const again = [join(root, "docs", "workflow", "coordinator.md"), join(root, "docs", "workflow", "coordinator-mistakes.md")]
  const core = read(join(root, "docs", "workflow", "coordinator-core.md"), "core")
  let cp = read(now, "checkpoint")
  if (!cp.startsWith("checkpoint not read")) {
    const block = `## Checkpoint (\`${now}\`, whole)\n${cp}\n${END} (${now})`
    cp = Buffer.byteLength(core) + Buffer.byteLength(block) <= BUDGET ? block
      : `checkpoint not pushed: ${now} is ${Buffer.byteLength(cp)} B, over the ${BUDGET} B budget; read it again`
    if (cp.startsWith("checkpoint not pushed")) again.push(now)
  } else again.push(now)
  let st = await live(root, session, work)
  if (Buffer.byteLength(st) > BUDGET) st = `state not pushed: ${Buffer.byteLength(st)} B, over the ${BUDGET} B budget`
  const text = ["core-keep: this is the coordinator's session; a compaction just ran. Its standing rules, working " +
    "rules and where it stands:", "## Coordinator core", core, cp, "## Live state", st, "## First after this summary",
    "Before any other step, read these again (a compaction dropped them; the last one when it exists): " +
    again.map((p) => "`" + p + "`").join(", ") + "."].join("\n\n")
  try {
    appendFileSync(join(work, "watch", "core-keep.log"),
      JSON.stringify({ at: new Date().toISOString(), env: "pi", session, total: Buffer.byteLength(text) }) + "\n")
  } catch {
    // the log is a measurement only
  }
  return text
}

const idFile = (root: string) => read(join(mainWork(root), "watch", "coordinator-id"), "id")

export default function (pi: any) {
  let coordinator = false
  pi.on("session_start", async (_e: any, ctx: any) => {
    try {
      coordinator = ctx.sessionManager.getEntries().some((x: any) => x.type === "custom" && x.customType === MARK)
    } catch {
      coordinator = false
    }
  })
  pi.on("input", async (event: any) => {
    if (!coordinator && /^\/coordinator(\s|$)/.test(String(event.text ?? "").trim())) {
      coordinator = true
      pi.appendEntry(MARK, { role: "coordinator" })
    }
  })
  pi.on("session_compact", async (_e: any, ctx: any) => {
    try {
      const id = String(ctx.sessionManager.getSessionId() ?? "")
      if (!coordinator && (!id || id !== idFile(ctx.cwd))) return
      // pi's one owner chat runs every role: past `/coordinator` it may go on as product (role-model.ts sets the role
      // a compaction is for); that one gets no coordinator core (the weather-dashboard chat 2026-12-19)
      const g = globalThis as any, who = g.__piCompactFor || g.__piRole || ""
      g.__piCompactFor = ""
      if (who && who !== "coordinator") return
      pi.sendMessage({ customType: MARK, content: await keep(ctx.cwd, id), display: false }, { deliverAs: "steer" })
    } catch (e: any) {
      console.error(`[core-keep] ${e?.message ?? e}`)
    }
  })
}
