// outside: hands a tool call to `outside.mjs` (what leaves this machine, secrets, the guards' own files, the kit's
// commands) and refuses with its answer. A call it cannot judge is refused.
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { ownerChat, sessionDir } from "./git-guard.js"
import { guarded } from "./git_guard.mjs"
import { judge } from "./outside.mjs"
import { root as rootOf } from "./root.mjs"

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

export const plugin = ({ root = rootOf(), roles = fileURLToPath(new URL("../roles/roles.json", import.meta.url)),
  kit = join(root, ".kit", "kit.json") } = {}) => ({
  id: "outside",
  async setup(ctx) {
    const table = guarded(roles, kit)
    await ctx.tool.hook("execute.before", async (e) => {
      const why = await judge(table, { root, kit }, { tool: String(e?.tool ?? ""), agent: agentName(e?.agent),
        input: e?.input ?? {}, dir: () => sessionDir(ctx, e.sessionID, root), chat: () => ownerChat(ctx, e.sessionID) })
      if (why) throw new Error(why)
    })
  },
})

export default plugin()
