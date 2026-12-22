// relpath-guard: a `shell` (or `bash`) call that hands `[IO.File]::*` or `[IO.Directory]::*` a non-rooted literal path
// is refused with its fix (`tools/work/relpath.mjs`): on Windows, .NET reads it against the shell's start folder, the
// main tree, so a lane's write lands there (the source project lost five so). Every agent but the coordinator (agent
// `coordinator`, or the id in `<main tree>/.work/watch/coordinator-id`, as `tools/work/core_keep.py` reads it). In process, no
// file read unless a call matches. A crash of the matcher lets the call through and says so on stderr.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { mainWork } from "../../tools/work/main_work.mjs"
import { refusal, relative } from "../../tools/work/relpath.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function coordinatorId() {
  try {
    return readFileSync(join(mainWork(ROOT), "watch", "coordinator-id"), "utf8").trim()
  } catch {
    return ""
  }
}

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
      if (e.sessionID && e.sessionID === coordinatorId()) return
      throw new Error(refusal(hits))
    })
  },
}
