// ctx-guard: a session past its role's retire takes no new work. `roles.py ctx --session <id>` says so (exit 1, a
// `ctx: RETIRE: ` line: its context over `budget.retire` in tools/work/roles.json, tools/work/role_ctx.py). Then each
// tool that brings in new work or new input (TAKE: a spawn, a search, a web read) is refused with that line, and a
// top-level session's next prompt carries it, so the session finishes: it commits what it wrote, writes where it
// stopped, answers and ends (reads, edits and shells stay for that). A retire written only in a doc was never kept:
// a session cannot see its own context. The owner's quoted yes in a prompt to the session (a line
// `Owner yes: "<their words>"`, the one the spawn gate's ctx-cap takes past a retire) frees that session until
// OpenCode restarts. A session under its retire is checked at most once per RECHECK_MS; a retired one on each call
// it makes, so a `/compact` that brings it under frees the next call (a cached refusal held it for RECHECK_MS). No
// python, no database, a timeout or a crash lets everything through.
import { execFile } from "node:child_process"
import { existsSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const ROLES = join(ROOT, "tools", "work", "roles.py")
const PYTHON = process.env.CTX_GUARD_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 3000
const RECHECK_MS = 120000 // a context grows by turns: a session is checked again after 2 minutes, not on each call
export const TAKE = new Set(["subagent", "task", "grep", "glob", "list", "webfetch", "websearch", "codesearch"])
const YES = /^[ \t]*Owner yes:[ \t]*"[^"\r\n]*\S[^"\r\n]*"[ \t]*\r?$/m
const seen = new Map() // sessionID -> { at }: the last check that found it under its retire
const freed = new Set() // sessionIDs the owner's quoted yes keeps going

function check(sid) {
  return new Promise((done) => {
    execFile(PYTHON, ["-I", "-X", "utf8", ROLES, "ctx", "--session", sid], { timeout: WAIT_MS, windowsHide: true },
      (e, out) => done(e?.code === 1 && String(out).startsWith("ctx: RETIRE: ") ? String(out).trim() : ""))
  })
}

export async function retire(sid, now = Date.now()) {
  if (!sid || freed.has(sid) || !existsSync(ROLES)) return ""
  const last = seen.get(sid)
  if (last && now - last.at < RECHECK_MS) return ""
  const line = await check(String(sid)).catch(() => "")
  if (line) seen.delete(sid)
  else seen.set(sid, { at: now })
  return line
}

export default {
  id: "ctx-guard",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", async (e) => {
      if (!TAKE.has(e?.tool)) return
      const line = await retire(e.sessionID)
      if (line) throw new Error(line)
    })
    await ctx.session?.hook?.("prompt", async (event) => {
      try {
        if (typeof event.prompt?.text !== "string") return
        if (YES.test(event.prompt.text)) return void freed.add(event.sessionID)
        const line = await retire(event.sessionID)
        if (line) event.prompt.text += "\n\n" + line
      } catch (e) {
        console.error(`[ctx-guard] ${e?.message ?? e}`)
      }
    })
  },
}
