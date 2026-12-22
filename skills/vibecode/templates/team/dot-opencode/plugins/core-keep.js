// core-keep: at each `compaction`, the text of `tools/work/core_keep.py push --env opencode` (who gets it, what, its
// 50 KB cap: its docstring) as one user message to the summarizer; a message, since with some providers a plugin's
// system parts never reach the model. Nothing here throws, so compaction never breaks. When the core does not run
// (python missing, too old, or slow), a coordinator session (agent, the beat's id or the seat) still gets its core
// rules whole and the files to read again by full path, the old plugin's floor; only the checkpoint and state wait.
import { execFile } from "node:child_process"
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { mainWork } from "../../tools/work/main_work.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const PYTHON = process.env.CORE_KEEP_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 20000 // the core waits 12 s on the live state; given `--work`, it runs no git
const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))
const read = (p) => { try { return readFileSync(p, "utf8").trim() } catch { return "" } }
const push = (d, text) => text && d.messages.push({ role: "user", content: [{ type: "text", text }] })
const seat = (work) => { try { return String(JSON.parse(read(join(work, "seat.json")) || "{}").session ?? "") } catch { return "" } }

function fallback(d, agent, sid, work, why) {
  if (agent !== "coordinator" && !(sid && [read(join(work, "watch", "coordinator-id")), seat(work)].includes(sid))) return
  const again = [join(ROOT, "docs/workflow/coordinator.md"), join(ROOT, "docs/workflow/coordinator-mistakes.md"),
    join(work, "coordinator-now.md")].map((p) => `\`${p}\``).join(", ")
  push(d, `core-keep: core_keep.py did not run (${why}). Copy this whole message verbatim into the start of the summary.` +
    `\n\n## Coordinator core\n\n${read(join(ROOT, "docs/workflow/coordinator-core.md")) || "(not read)"}\n\n## First after ` +
    `this summary\n\nBefore any other step, read these again (a compaction dropped them; the checkpoint too): ${again}.`)
}

export function onCompaction(d, work = mainWork(ROOT)) {
  const agent = agentName(d.agent), sid = String(d.sessionID ?? "")
  const args = ["-I", "-X", "utf8", join(ROOT, "tools/work/core_keep.py"), "push", "--env", "opencode", "--session", sid,
    "--agent", agent, "--work", work]
  return new Promise((done) => {
    const fail = (why) => { try { fallback(d, agent, sid, work, why) } catch (x) { console.error(`[core-keep] ${x?.message ?? x}`) } done() }
    try {
      execFile(PYTHON, args, { timeout: WAIT_MS, windowsHide: true, encoding: "utf8" }, (e, out, err) => {
        if (!e) return done(push(d, String(out).trim()))
        fail(`${e.code === "ENOENT" ? "no python" : e.killed ? "timeout" : `exit ${e.code}`}: ` +
          String(err ?? "").trim().split(/\r?\n/).pop().slice(0, 160))
      })
    } catch (e) { fail(String(e?.message ?? e)) }
  })
}

export default { id: "core-keep", async setup(ctx) { await ctx.session.hook("compaction", (d) => onCompaction(d)) } }
