// relpath-guard: a `shell` (or `bash`) call that hands `[IO.File]::*` or `[IO.Directory]::*` a non-rooted literal path
// is refused with its fix (`relpath.mjs`): on Windows, .NET reads it against the shell's start folder, the main
// checkout, so a lane's write lands there. Every agent but `coordinator`. A crash of the matcher lets the call through
// and says so on stderr.
import { refused } from "./refused.mjs"
import { refusal, relative } from "./relpath.mjs"
import { root } from "./root.mjs"

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

export default {
  id: "relpath-guard",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      let hits = []
      try {
        hits = relative(e.input?.command)
      } catch (x) {
        console.error(`[relpath-guard] ${x?.message ?? x}`)
      }
      if (!hits.length || agentName(e.agent) === "coordinator") return
      throw new Error(refused(root(), "relpath-guard", { tool: e.tool, role: agentName(e.agent), session: e.sessionID, input: e.input }, refusal(hits)))
    })
  },
}
