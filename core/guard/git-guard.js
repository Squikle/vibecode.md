// git-guard: hands each `shell` (or `bash`) call of a role in `roles.json` to `git_guard.mjs` and refuses with its
// answer. The rules, and what happens when `roles.json` cannot be read, stand there.
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { guarded, judge, LEFT_OUT, start } from "./git_guard.mjs"
import { asked } from "./push.mjs"
import { refused } from "./refused.mjs"
import { root as rootOf } from "./root.mjs"

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

export async function sessionDir(ctx, sessionID, root) {  // where a call with no `workdir` runs
  try {
    const s = await ctx.session.get({ sessionID })
    const info = s?.data ?? s
    return info?.location?.directory ?? info?.directory ?? ctx.location?.directory ?? root
  } catch {
    return ctx.location?.directory ?? root
  }
}

export async function ownerChat(ctx, sessionID) {  // no parent, not started by the kit; a session it cannot read is none
  try {
    const s = await ctx.session.get({ sessionID })
    const info = s?.data ?? s
    return Boolean(sessionID) && info?.id === sessionID && !info.parentID && !info.parent_id && !String(sessionID).startsWith("ses_kit")
  } catch {
    return false
  }
}

export const plugin = ({ root = rootOf(), roles = fileURLToPath(new URL("../roles/roles.json", import.meta.url)),
  kit = join(root, ".kit", "kit.json"), begin = start, push = asked } = {}) => ({
  id: "git-guard",
  async setup(ctx) {
    const table = guarded(roles, kit)
    if (table.broken) console.error(`[git-guard] ${table.broken}`)
    let said = begin(root), next = 0
    if (said) console.error(`[git-guard] ${said}`)
    const again = () => {  // a start that left main's hooks out: at the next call, then once a minute (a hanging git costs 10 s)
      if (!said.startsWith(LEFT_OUT) || Date.now() < next) return
      const now = begin(root)
      if (now !== said) console.error(`[git-guard] ${now || "main hook: current"}`)
      said = now
      next = Date.now() + 60000
    }
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      again()
      const call = { agent: agentName(e.agent), command: String(e.input?.command ?? ""),
        workdir: e.input?.workdir, session: e.sessionID, dir: () => sessionDir(ctx, e.sessionID, root),
        chat: () => ownerChat(ctx, e.sessionID), push: (one) => push(root, one) }
      const why = await judge(table, root, call)
      if (why) throw new Error(refused(root, "git-guard", { tool: e.tool, role: agentName(e.agent), session: e.sessionID, input: e.input }, why))
      if (call.runs) e.input.command = call.runs
    })
  },
})

export default plugin()
