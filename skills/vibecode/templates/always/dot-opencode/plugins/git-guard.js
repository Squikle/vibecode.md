// git-guard: a role whose roles.json `agent.git_argv` names rule sets (the coordinator: discard, delete, and `push`
// from the kit's code, `git_argv.mjs` kitSets; the reviewer: discard, hooks, history) has every `shell` (or `bash`)
// call read by `tools/work/git_argv.mjs` before it runs. The glob denies in its agent file stay the first line; this
// reads git's own words, which a glob cannot (`git.exe`, `git -c k=v`, `-nm`, `--no-verif`, `checkout <path>`). A
// session whose id is in `<main tree>/.work/watch/coordinator-id` (`coord_id.mjs`) is the coordinator whatever agent
// it runs as. In process, no file read unless a call names git. A crash while reading a call that names git refuses it with the error: the check fails closed.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { coordinatorId } from "../../tools/work/coord_id.mjs"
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

export default {
  id: "git-guard",
  async setup(ctx) {
    const roles = guarded()
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      const command = String(e.input?.command ?? "")
      if (!/git/i.test(command.replace(/[`^\\'"]/g, ""))) return
      let role = roles[agentName(e.agent)]
      if (!role && roles.coordinator && e.sessionID && e.sessionID === coordinatorId(ROOT)) role = roles.coordinator
      if (!role) return
      let why
      try {
        why = refusal(command, role.sets, role)
      } catch (x) {
        why = `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
      }
      if (why) throw new Error(why)
    })
  },
}
