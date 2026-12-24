// outside: hands a tool call to `outside.mjs` (what leaves this machine, secrets, the guards' own files, the kit's
// commands) and refuses with its answer. A call it cannot judge is refused.
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { ownerChat, sessionDir } from "./git-guard.js"
import { guarded } from "./git_guard.mjs"
import { judge } from "./outside.mjs"
import { passed, refused } from "./refused.mjs"
import { root as rootOf } from "./root.mjs"
import { shown } from "./starts.mjs"

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

export const plugin = ({ root = rootOf(), roles = fileURLToPath(new URL("../roles/roles.json", import.meta.url)),
  kit = join(root, ".kit", "kit.json"), starts } = {}) => ({
  id: "outside",
  async setup(ctx) {
    const table = guarded(roles, kit)
    await ctx.tool.hook("execute.before", async (e) => {
      const call = { tool: String(e?.tool ?? ""), agent: agentName(e?.agent), input: e?.input ?? {}, session: e?.sessionID }
      const why = await judge(table, { root, kit, starts }, { ...call, dir: () => sessionDir(ctx, e.sessionID, root), chat: () => ownerChat(ctx, e.sessionID) })
      if (why) throw new Error(refused(root, "outside", { ...call, role: call.agent }, why))
    })
    await ctx.tool.hook("execute.after", async (e) => {  // past every guard, and done
      if (e?.status !== "completed") return
      passed({ tool: String(e.tool ?? ""), session: e.sessionID, input: e.input ?? {} })
      const text = /^(subagent|task)$/.test(e.tool) && shown(e.input)  // whoever started it reads it too
      if (text) e.result?.content?.push?.({ type: "text", text })
    })
  },
})

export default plugin()
