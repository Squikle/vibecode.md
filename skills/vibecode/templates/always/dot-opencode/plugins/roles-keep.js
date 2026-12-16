// roles-keep: only the owner changes what sets the coordinator's own policy (docs/workflow/tools.md, "The
// coordinator"). The agent file refuses the edit tool there (`protect.edit`) and any shell call that names one of
// these files (`coord_denies.py` SELF); a script that names none of them (`python3 .work/w.py`) is this plugin's.
// Around each `shell` (or `bash`) call of the coordinator it keeps a copy of `WATCHED`; a file the call changed is
// put back and the call's output says so, unless git brought it: HEAD moved, the file is HEAD's, and no commit the
// call made touched it (a merge, a pull; a branch's commit is the reviewer's). A line per put-back goes to
// `.work/telemetry/roles-keep.log`. The owner's own edit made while a coordinator call runs is put back too: redo it.
import { execFileSync } from "node:child_process"
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { coordinatorId } from "../../tools/work/coord_id.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const FILES = ["tools/work/roles.json", "opencode.json", "opencode.jsonc", "tools/work/role_gate.py",
  "tools/work/gate_coord.py", "tools/work/coord_denies.py", "tools/work/git_argv.mjs", "tools/work/coord_id.mjs"]
const FOLDERS = [".opencode/agents", ".opencode/plugins", ".opencode/commands"]
const SLACK_S = 2  // a commit stamped this long before the call began is still the call's (git's whole seconds)
const WHY = "only the owner changes what sets the coordinator's own policy " +
  "(docs/workflow/tools.md, \"The coordinator\")"

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function watched() {  // [relative path, ...]: the files and every file in the folders now
  const out = [...FILES]
  for (const d of FOLDERS) {
    try {
      const files = readdirSync(join(ROOT, d), { withFileTypes: true }).filter((f) => f.isFile())
      out.push(...files.map((f) => `${d}/${f.name}`))
    } catch {}  // no such folder in this checkout
  }
  return out
}

function snapshot(paths) {  // Map path -> Buffer, or null for a file that is not there
  return new Map(paths.map((p) => [p, existsSync(join(ROOT, p)) ? readFileSync(join(ROOT, p)) : null]))
}

function git(...args) {
  try {
    return execFileSync("git", ["-C", ROOT, ...args], { stdio: ["ignore", "pipe", "ignore"] })
  } catch {
    return null
  }
}

function gitBrought(path, now, before) {  // the call's change is git's: HEAD moved to it, by no commit made in the call
  const head = git("rev-parse", "HEAD")?.toString().trim()
  if (!head || head === before.head || !now) return false
  const blob = git("show", `${head}:${path}`)
  if (!blob || !blob.equals(now)) return false
  const stamps = git("log", "--format=%ct", `${before.head}..${head}`, "--no-merges", "--", path)?.toString() ?? ""
  return stamps.split("\n").filter(Boolean).every((t) => Number(t) < before.at - SLACK_S)
}

function keep(before) {  // the paths put back after a call that began at `before`; [] when none changed
  const after = snapshot([...new Set([...before.files.keys(), ...watched()])])
  const back = []
  for (const [path, now] of after) {
    const was = before.files.get(path) ?? null
    if ((was === null && now === null) || (was && now && was.equals(now)) || gitBrought(path, now, before)) continue
    if (was === null) rmSync(join(ROOT, path), { force: true })
    else {
      mkdirSync(dirname(join(ROOT, path)), { recursive: true })
      writeFileSync(join(ROOT, path), was)
    }
    back.push(path)
  }
  return back
}

function begin() {
  return { files: snapshot(watched()), head: git("rev-parse", "HEAD")?.toString().trim() ?? "", at: Date.now() / 1000 }
}

function log(sid, back, command) {
  try {
    mkdirSync(join(ROOT, ".work", "telemetry"), { recursive: true })
    appendFileSync(join(ROOT, ".work", "telemetry", "roles-keep.log"),
      `${new Date().toISOString()} ${sid} put back ${back.join(" ")} :: ` +
      `${String(command).slice(0, 200).replace(/\s+/g, " ")}\n`)
  } catch {}  // the put-back stands without its line
}

export default {
  id: "roles-keep",
  async setup(ctx) {
    const open = new Map()  // call id -> begin()
    const mine = (e) => (e?.tool === "shell" || e?.tool === "bash")
      && (agentName(e.agent) === "coordinator" || (e.sessionID && e.sessionID === coordinatorId(ROOT)))
    await ctx.tool.hook("execute.before", async (e) => {
      if (mine(e)) open.set(e.id, begin())
    })
    await ctx.tool.hook("execute.after", async (e) => {
      const before = open.get(e?.id)
      if (!before) return
      open.delete(e.id)
      const back = keep(before)
      if (!back.length) return
      log(e.sessionID, back, e.input?.command)
      const note = `\nroles-keep: put back ${back.join(", ")}: ${WHY}. Ask the owner to make the change.`
      if (e.status === "completed" && e.result) {  // the model reads `content`; `output.output` is the shell's text
        e.result.content = [...(Array.isArray(e.result.content) ? e.result.content : []), { type: "text", text: note }]
        const shell = e.result.output
        if (typeof shell?.output === "string") e.result.output = { ...shell, output: shell.output + note }
      } else if (e.error) e.error = new Error(`${e.error?.message ?? e.error}${note}`)
    })
  },
}
