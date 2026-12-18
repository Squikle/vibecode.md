// core-keep: the coordinator's core rules (`docs/workflow/coordinator-core.md`) and where it stands survive every
// compaction. On `compaction` of a coordinator session (agent `coordinator`, or the id in
// `<main tree>/.work/watch/coordinator-id`, which the beat writes, whatever agent it runs as) it pushes one user message
// to the summarizer: copy the core, the checkpoint `<main tree>/.work/coordinator-now.md` whole (its `## Rules` are
// the lessons) and the live state (`tools/work/core_state.py`: the beat, the log's tail, open pins) into the summary
// verbatim. A closing `core-keep: checkpoint end` line shows a copy cut short. Any other session: nothing.
// The output cap: a summary that ends on its output-token limit fails the whole compaction (opencode, measured on a
// 32000-token cap at ~2.07 B a token), so the message stays within BUDGET (50 KB) and the summarizer writes the rest in
// ~4 KB. To fit, the live state goes first (one `state not pushed:` line naming its command), then the checkpoint,
// whole or not at all (one `checkpoint not pushed:` line; then it is on the re-read list).
// Each push logs its bytes to `<main tree>/.work/watch/core-keep.log`; `tools/work/compaction_proof.py` checks the copy.
// A message, not a system part: with some providers a plugin's system parts never reach the model; a message does.
// A part that cannot be read becomes one `... not read: <why>` line beside what was read; nothing here throws, so
// compaction never breaks.
import { execFile } from "node:child_process"
import { appendFileSync, readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const CORE = join(ROOT, "docs", "workflow", "coordinator-core.md")
const STATE = join(ROOT, "tools", "work", "core_state.py")
const PYTHON = process.env.CORE_KEEP_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 12000
export const BUDGET = 51200
const RESERVE = 400
const END = "core-keep: checkpoint end"
const KEEP = "core-keep: this is the coordinator's session. Begin the summary with the three blocks below, copied " +
  "verbatim and whole, every line, under `## Coordinator core`, `## Checkpoint` and `## Live state`: they are its " +
  `standing rules, its working rules and lessons, and where it stands. Keep the \`${END}\` line. Then write the ` +
  "rest of the summary in at most 4 KB (about 600 words): the checkpoint already holds the plan, so name only what " +
  "happened since and what is next. End it with the block under `## First after this summary`, copied verbatim."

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
// The checkpoint goes on the list only when it was not pushed whole.
const AGAIN = [join(ROOT, "docs", "workflow", "coordinator.md"), join(ROOT, "docs", "workflow", "coordinator-mistakes.md")]
const first = (again) => "## First after this summary\n\nBefore any other step, read these again (a " +
  "compaction dropped them; the last one when it exists): " + again.map((p) => "`" + p + "`").join(", ") + "."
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

function checkpoint(now, room) {
  try {
    const text = readFileSync(now, "utf8").replace(/\r\n/g, "\n").trim()
    const block = [`## Checkpoint (\`${now}\`, ${Buffer.byteLength(text)} B, whole)`, text, `${END} (${now})`].join("\n")
    if (Buffer.byteLength(block) <= room) return block
    return `checkpoint not pushed: ${now} is ${Buffer.byteLength(text)} B, over the ${room} B left of the ${BUDGET} B ` +
      "budget (a longer summary fails the compaction); re-read it with the read tool"
  } catch (e) {
    return `checkpoint not read: ${now}: ${e?.code ?? e?.message ?? e}`
  }
}

function log(work, entry) {
  try {
    appendFileSync(join(work, "watch", "core-keep.log"), JSON.stringify({ at: new Date().toISOString(), ...entry }) + "\n")
  } catch {
    // the log is a measurement only; a compaction never waits on it
  }
}

function state(sessionID, work) {
  return new Promise((done) => {
    const timer = setTimeout(() => done(`state not read: timeout ${WAIT_MS / 1000} s`), WAIT_MS)
    try {
      execFile(PYTHON, ["-I", "-X", "utf8", STATE, "--session", sessionID, "--work", work],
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

export async function onCompaction(d, id = coordinatorId, work = WORK) {
  try {
    if (agentName(d.agent) !== "coordinator" && (!d.sessionID || d.sessionID !== id())) return
    // Order of right: the core, the checkpoint, the state; RESERVE keeps room for the one-line fallbacks.
    const now = join(work, "coordinator-now.md")
    const B = (s) => Buffer.byteLength(s) + 2
    const left = (...parts) => BUDGET - parts.reduce((n, s) => n + B(s), 0)
    const head = [KEEP, "## Coordinator core", core()]
    const whole = (s) => s.includes(`${END} (`)
    const plain = first([...AGAIN, now])
    const cp = checkpoint(now, left(...head, plain) - RESERVE)
    const tail = whole(cp) ? first(AGAIN) : plain
    let st = await state(String(d.sessionID), work)
    if (B(st) > left(...head, cp, tail)) {
      st = `state not pushed: ${B(st) - 2} B, over the ${BUDGET} B budget; run ` +
        `\`python3 -I -X utf8 ${STATE} --session ${d.sessionID} --work ${work}\``
    }
    const text = [...head, cp, st, tail].join("\n\n")
    d.messages.push({ role: "user", content: [{ type: "text", text }] })
    log(work, { session: String(d.sessionID), total: Buffer.byteLength(text), checkpoint: B(cp) - 2, state: B(st) - 2,
      whole: whole(cp) })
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
