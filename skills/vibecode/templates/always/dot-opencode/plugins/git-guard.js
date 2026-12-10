// git-guard: a role whose roles.json `agent.git_argv` names rule sets (the coordinator: discard, delete; the reviewer:
// discard, hooks, history) has every `shell` (or `bash`) call read by `tools/work/git_argv.mjs` before it runs. The
// glob denies in its agent file stay the first line; this reads git's own words, which a glob cannot (`git.exe`,
// `git -c k=v`, `-nm`, `--no-verif`, `checkout <path>`). A session whose id is in `<main tree>/.work/watch/coordinator-id`
// is the coordinator whatever agent it runs as (as `core-keep.js` reads it). In process, no file read unless a call
// names git. A crash while reading a call that names git refuses it with the error: the check fails closed.
import { readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { refusal } from "../../tools/work/git_argv.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function guarded() {  // {agent: [set, ...]} from roles.json; unreadable: {} and a stderr line
  try {
    const reg = JSON.parse(readFileSync(join(ROOT, "tools", "work", "roles.json"), "utf8"))
    return Object.fromEntries(Object.entries(reg.roles ?? {}).filter(([, r]) => r.agent?.git_argv)
      .map(([name, r]) => [name, r.agent.git_argv]))
  } catch (x) {
    console.error(`[git-guard] roles.json not read, no role guarded: ${x?.message ?? x}`)
    return {}
  }
}

function coordinatorId() {  // a worktree's `.git` file names its gitdir, whose `commondir` is the main tree's `.git`
  try {
    let common = join(ROOT, ".git")
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(common, "utf8"))
    if (m) common = resolve(resolve(ROOT, m[1]), readFileSync(join(resolve(ROOT, m[1]), "commondir"), "utf8").trim())
    return readFileSync(join(dirname(common), ".work", "watch", "coordinator-id"), "utf8").trim()
  } catch {
    try {  // a folder `.git`: the main tree itself
      return readFileSync(join(ROOT, ".work", "watch", "coordinator-id"), "utf8").trim()
    } catch {
      return ""
    }
  }
}

export default {
  id: "git-guard",
  async setup(ctx) {
    const roles = guarded()
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      const command = String(e.input?.command ?? "")
      if (!/git/i.test(command.replace(/[`^\\'"]/g, ""))) return
      let sets = roles[agentName(e.agent)]
      if (!sets && roles.coordinator && e.sessionID && e.sessionID === coordinatorId()) sets = roles.coordinator
      if (!sets) return
      let why
      try {
        why = refusal(command, sets)
      } catch (x) {
        why = `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
      }
      if (why) throw new Error(why)
    })
  },
}
