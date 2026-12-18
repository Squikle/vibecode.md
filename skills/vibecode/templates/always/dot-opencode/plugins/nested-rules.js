// nested-rules: a folder's own AGENTS.md reaches a session that works in another worktree of the same repository. After
// a `read`, `list` or `glob`, what `tools/work/nested_rules.mjs` returns for its path (which files and why: its head)
// is put once into the session's instructions, nearest first. A crash adds nothing and says so on stderr.
import { keyOf, norm, rulesFor, targetOf } from "../../tools/work/nested_rules.mjs"

export const TOOLS = new Set(["read", "list", "glob"])

// The folder a session started in: its own, as git-guard reads it (one server serves sessions of several folders).
async function startOf(ctx, sessionID) {
  try {
    const s = await ctx.session.get({ sessionID })
    const info = s?.data ?? s
    return info?.location?.directory ?? info?.directory ?? ctx.location?.directory ?? process.cwd()
  } catch {
    return ctx.location?.directory ?? process.cwd()
  }
}

export default {
  id: "nested-rules",
  async setup(ctx) {
    const put = new Map() // sessionID -> {start, done: Set of files already put}
    await ctx.tool.hook("execute.after", async (e) => {
      try {
        if (e?.status !== "completed" || !TOOLS.has(e?.tool) || !e.sessionID) return
        if (!put.has(e.sessionID)) put.set(e.sessionID, { start: await startOf(ctx, e.sessionID), done: new Set() })
        const { start, done } = put.get(e.sessionID)
        for (const [file, text] of rulesFor(targetOf(e.input), start, done)) {
          await ctx.session.instructions.entry.put({ sessionID: e.sessionID, key: keyOf(file), value: `Instructions from: ${file}\n${text}` })
          done.add(norm(file))
        }
      } catch (x) {
        console.error(`[nested-rules] ${x?.message ?? x}`)
      }
    })
  },
}
