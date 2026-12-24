// ctx: a chat over the owner's `context` takes no new work, and going on with a cold one shows its price before it is paid.
// The tick's rule `chats` tells a long chat once; from then on each tool that brings new work (TAKE) is refused here with that
// sentence. Whether it still holds says `kit warm --check` at that moment: a compaction or the owner's quoted word ends it.
// A chat that nobody told costs one look into state.json and no process. No number, no answer, a crash: nothing is refused.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { run } from "./program.mjs"
import { refused } from "./refused.mjs"
import { mainTree, root as rootOf } from "./root.mjs"

const KIT = fileURLToPath(new URL("../kit.py", import.meta.url)), WAIT_MS = 15000
const PYTHON = process.platform === "win32" ? "python" : "python3"
export const TAKE = new Set(["subagent", "task", "grep", "glob", "list", "webfetch", "websearch", "codesearch"])

export const plugin = ({ root = rootOf(), kit = KIT, python = PYTHON } = {}) => ({
  id: "ctx",
  async setup(ctx) {
    const freed = new Map(), shown = new Set() // chat: when it was told; chats whose price was shown
    const ask = (flag, sid) => new Promise((done) => run(python, ["-I", "-X", "utf8", kit, "warm", flag, sid],
      { cwd: root, timeout: WAIT_MS, encoding: "utf8" }, (_, out) => done(String(out ?? "").trim())))
    const told = (sid) => {
      try {
        const act = JSON.parse(readFileSync(join(mainTree(root), ".work", "kit", "state.json"), "utf8")).acts?.[`chats:${sid}:long:page`]
        return act?.done ? act.at : ""
      } catch {
        return ""
      }
    }
    const full = async (sid) => {
      const at = told(sid)
      if (!at || freed.get(sid) === at) return ""
      const said = await ask("--check", sid)
      if (said.startsWith("FREE")) freed.set(sid, at)
      return said.startsWith("FULL: ") ? said : ""
    }
    const cold = async (to) => { // the same call again goes through
      if (!to || shown.delete(to)) return ""
      const said = await ask("--resume", to)
      if (!said.startsWith("COLD: ")) return ""
      shown.add(to)
      return said
    }
    await ctx.tool.hook("execute.before", async (e) => {
      if (!TAKE.has(e?.tool) || !e.sessionID) return
      const call = { tool: e.tool, role: String(e.agent?.id ?? e.agent?.name ?? e.agent ?? ""), session: e.sessionID, input: e.input }
      const why = await full(String(e.sessionID)) || await cold(e.input?.sessionID ?? e.input?.task_id)
      if (why) throw new Error(refused(root, "ctx", call, why))
    })
  },
})

export default plugin()
