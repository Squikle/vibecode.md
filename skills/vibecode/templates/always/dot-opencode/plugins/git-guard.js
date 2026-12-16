// git-guard: a role whose roles.json `agent.git_argv` names rule sets (the coordinator: discard, delete, and `push`
// from the kit's code, `git_argv.mjs` kitSets; the reviewer: discard, hooks, history) has every `shell` (or `bash`)
// call read by `tools/work/git_argv.mjs` before it runs. The glob denies in its agent file stay the first line; this
// reads git's own words, which a glob cannot (`git.exe`, `git -c k=v`, `-nm`, `--no-verif`, `checkout <path>`). A
// session whose id is in `<main tree>/.work/watch/coordinator-id` is the coordinator whatever agent it runs as (as
// `core-keep.js` reads it). In process, no file read unless a call names git. A crash while reading a call that
// names git refuses it with the error: the check fails closed.
import { readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { kitSets, refusal } from "../../tools/work/git_argv.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function guarded() {  // {agent: {sets, pushAllow}} from roles.json and the kit; unreadable: the kit's alone, a stderr line
  try {
    return kitSets(JSON.parse(readFileSync(join(ROOT, "tools", "work", "roles.json"), "utf8")))
  } catch (x) {
    console.error(`[git-guard] roles.json not read, only the kit's sets guard: ${x?.message ?? x}`)
    return kitSets({})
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

const SPLIT_SELF = /roles\.json|roles\.py|gate_coord\.py/i  // the allow-list, the spawn gate's entry points

export default {
  id: "git-guard",
  async setup(ctx) {
    const roles = guarded()
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      const command = String(e.input?.command ?? "")
      // a TAB or a `\`-newline splits words where the agent file's space globs (coord_denies.py) see none
      if (/\t|\\\r?\n/.test(command) && SPLIT_SELF.test(command) && (agentName(e.agent) === "coordinator"
          || (e.sessionID && e.sessionID === coordinatorId())))
        throw new Error("git-guard: a TAB or a `\\`-newline beside the coordinator's own policy files: use spaces")
      if (!/git/i.test(command.replace(/[`^\\'"]/g, ""))) return
      let role = roles[agentName(e.agent)]
      if (!role && roles.coordinator && e.sessionID && e.sessionID === coordinatorId()) role = roles.coordinator
      if (!role) return
      let why
      try {
        const here = e.input?.workdir  // a shell run in another folder is outside this project's repository
        why = refusal(command, role.sets, { ...role, moved: Boolean(here) && resolve(ROOT, here) !== resolve(ROOT) })
      } catch (x) {
        why = `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
      }
      if (why) throw new Error(why)
    })
  },
}
