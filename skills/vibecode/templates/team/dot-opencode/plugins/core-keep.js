// core-keep: the coordinator's core rules (`docs/workflow/coordinator-core.md`) and where it stands survive every
// compaction. On `compaction` of a coordinator session (agent `coordinator`, or the id in
// `<main tree>/.work/watch/coordinator-id`, which the beat writes, whatever agent it runs as) it pushes one user message
// to the summarizer: copy the core and the live state (`tools/work/core_state.py`: the beat, the log's tail, open pins)
// into the summary verbatim. Any other session: nothing.
// A message, not a system part: with some providers a plugin's system parts never reach the model; a message does.
// A part that cannot be read becomes one `... not read: <why>` line beside what was read; nothing here throws, so
// compaction never breaks.
import { execFile } from "node:child_process"
import { readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const CORE = join(ROOT, "docs", "workflow", "coordinator-core.md")
const STATE = join(ROOT, "tools", "work", "core_state.py")
const PYTHON = process.env.CORE_KEEP_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 12000
const KEEP = "core-keep: this is the coordinator's session. Begin the summary with the two blocks below, copied " +
  "verbatim under `## Coordinator core` and `## Live state`: they are its standing rules and where it stands. " +
  "Then write the rest of the summary as usual, and end it with the block under `## First after this summary`, " +
  "copied verbatim."

// `<main tree>/.work`: a worktree's `.git` file points at its gitdir, whose `commondir` is the main tree's `.git`.
export function mainWork(root) {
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

const WORK = mainWork(ROOT)
// The core alone let a coordinator run on the summary and skip its briefs (a project, 2026-12-09): the summary ends
// with the files a compaction dropped, by full path, to read again before anything else.
const AGAIN = [join(ROOT, "docs", "workflow", "coordinator.md"), join(ROOT, "docs", "workflow", "coordinator-mistakes.md"),
  join(WORK, "coordinator-now.md")]
const FIRST = "## First after this summary\n\nBefore any spawn, post or reply to a child, read these again (a " +
  "compaction dropped them; the last one when it exists): " + AGAIN.map((p) => "`" + p + "`").join(", ") + "."
const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

export function coordinatorId(work = WORK) {
  try {
    return readFileSync(join(work, "watch", "coordinator-id"), "utf8").trim()
  } catch {
    return ""
  }
}

function core() {
  try {
    return readFileSync(CORE, "utf8").trim()
  } catch (e) {
    return `core not read: ${CORE}: ${e?.code ?? e?.message ?? e}`
  }
}

function state(sessionID) {
  return new Promise((done) => {
    const timer = setTimeout(() => done(`state not read: timeout ${WAIT_MS / 1000} s`), WAIT_MS)
    try {
      execFile(PYTHON, ["-I", "-X", "utf8", STATE, "--session", sessionID, "--work", WORK],
        { timeout: WAIT_MS, windowsHide: true, encoding: "utf8" }, (e, out, err) => {
          clearTimeout(timer)
          if (!e) return done(String(out).trim() || "state not read: no output")
          const last = String(err).trim().split(/\r?\n/).pop()?.trim().slice(0, 160) || "no output"
          done(e.code === "ENOENT" ? "state not read: no python"
            : e.killed ? `state not read: timeout ${WAIT_MS / 1000} s` : `state not read: exit ${e.code}: ${last}`)
        })
    } catch (e) {
      clearTimeout(timer)
      done(`state not read: ${e?.message ?? e}`)
    }
  })
}

export async function onCompaction(d, id = coordinatorId) {
  try {
    if (agentName(d.agent) !== "coordinator" && (!d.sessionID || d.sessionID !== id())) return
    const text = [KEEP, "## Coordinator core", core(), await state(String(d.sessionID)), FIRST].join("\n\n")
    d.messages.push({ role: "user", content: [{ type: "text", text }] })
  } catch (e) {
    console.error(`[core-keep] ${e?.message ?? e}`)
  }
}

export default {
  id: "core-keep",
  async setup(ctx) {
    await ctx.session.hook("compaction", (d) => onCompaction(d))
  },
}
