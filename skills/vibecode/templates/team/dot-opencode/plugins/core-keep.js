// core-keep: at each `compaction`, the text of `tools/work/core_keep.py push --env opencode` (who gets it, what, its
// 50 KB cap: its docstring) as one user message to the summarizer; a message, since with some providers a plugin's
// system parts never reach the model. Nothing here throws, so compaction never breaks; a core that did not run tells
// the coordinator what to read again.
import { execFile } from "node:child_process"
import { fileURLToPath } from "node:url"

const CORE = fileURLToPath(new URL("../../tools/work/core_keep.py", import.meta.url))
const PYTHON = process.env.CORE_KEEP_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 20000 // the core waits 12 s on the live state
const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))
const push = (d, text) => text && d.messages.push({ role: "user", content: [{ type: "text", text }] })
export function onCompaction(d, work) {
  const agent = agentName(d.agent)
  const args = ["-I", "-X", "utf8", CORE, "push", "--env", "opencode", "--session", String(d.sessionID ?? ""),
    "--agent", agent, ...(work ? ["--work", work] : [])]
  return new Promise((done) => {
    try {
      execFile(PYTHON, args, { timeout: WAIT_MS, windowsHide: true, encoding: "utf8" }, (e, out, err) => {
        const why = e && `${e.code === "ENOENT" ? "no python" : e.killed ? "timeout" : `exit ${e.code}`}: ` +
          String(err ?? "").trim().split(/\r?\n/).pop().slice(0, 160)
        push(d, e ? agent === "coordinator" && `core-keep: not run (${why}); before any other step read again ` +
          "`docs/workflow/coordinator-core.md` and `.work/coordinator-now.md`" : String(out).trim())
        done()
      })
    } catch (e) { console.error(`[core-keep] ${e?.message ?? e}`); done() }
  })
}

export default { id: "core-keep", async setup(ctx) { await ctx.session.hook("compaction", (d) => onCompaction(d)) } }
