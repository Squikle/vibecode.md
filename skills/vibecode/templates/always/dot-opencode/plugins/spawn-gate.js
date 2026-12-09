// spawn-gate: every `subagent` call, fresh or resumed, passes `roles.py gate` first. The rules and the log live there
// (tools/work/role_gate.py); this file carries the call. Only exit 1 with a `gate: ` line refuses it. Anything else
// lets it through: python's own crash is logged by python (`ERROR`); what python could not log (no python, no
// roles.py, a timeout, a crash before its log) this file logs to the same `.work/telemetry/spawn-gate.log`.
import { execFile } from "node:child_process"
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const ROLES = join(ROOT, "tools", "work", "roles.py")
const PYTHON = process.env.SPAWN_GATE_PYTHON || (process.platform === "win32" ? "python" : "python3")
const WAIT_MS = 3000

function mainTree() {  // a worktree's `.git` file names its gitdir; that gitdir's `commondir`, the main `.git`
  const dotgit = join(ROOT, ".git")
  try {
    if (!existsSync(dotgit) || statSync(dotgit).isDirectory()) return ROOT
    const gitdir = resolve(ROOT, readFileSync(dotgit, "utf8").replace(/^gitdir:\s*/, "").trim())
    return dirname(resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim()))
  } catch {
    return ROOT
  }
}

function log(e, decision) {
  try {
    const p = join(mainTree(), ".work", "telemetry")
    mkdirSync(p, { recursive: true })
    const d = new Date(), two = (n) => String(n).padStart(2, "0")
    const t = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`
    const kind = e.input?.sessionID ? "resume" : "fresh"
    appendFileSync(join(p, "spawn-gate.log"), `${t} ${e.sessionID || "-"} ${e.input?.agent || "-"} ${kind} ${decision}\n`)
  } catch {}  // a broken log never stops the work
}

function gate(args) {
  return new Promise((done) => {
    execFile(PYTHON, ["-I", "-X", "utf8", ROLES, "gate", ...args], { timeout: WAIT_MS, windowsHide: true },
      (e, out, err) => done({ code: !e ? 0 : e.killed ? "timeout" : (e.code ?? -1), out: String(out), err: String(err) }))
  })
}

export default {
  id: "spawn-gate",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "subagent") return
      if (!existsSync(ROLES)) return log(e, "skip (no roles.py)")
      let said = { code: 0, out: "", err: "" }
      try {
        const dir = mkdtempSync(join(tmpdir(), "spawn-gate-"))
        const file = join(dir, "prompt.txt")
        writeFileSync(file, String(e.input?.prompt ?? ""), "utf8")
        const args = ["--agent", String(e.input?.agent ?? ""), "--caller", String(e.sessionID ?? ""), "--prompt-file", file]
        if (e.input?.sessionID) args.push("--session", String(e.input.sessionID))
        if (e.input?.model) args.push("--model", String(e.input.model))
        said = await gate(args).finally(() => rmSync(dir, { recursive: true, force: true }))
      } catch (x) {
        said = { code: "shim", out: "", err: String(x?.message ?? x) }
      }
      if (said.code === 1 && said.out.startsWith("gate: ")) throw new Error(said.out.trim())
      if (said.code === 0) return
      const last = said.err.trim().split(/\r?\n/).pop()?.trim().slice(0, 160) || "no output"
      if (said.code === "ENOENT") log(e, "skip (no python)")
      else if (said.code === "timeout") log(e, `skip (timeout ${WAIT_MS / 1000} s)`)
      else log(e, `ERROR (exit ${said.code}: ${last})`)
    })
  },
}
