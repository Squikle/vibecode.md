// first-agent: a new chat in this project opens on the kit's coordinator, also where the settings in the owner's home name
// another agent. `"default_agent"` in `.kit/kit.json` names another one, `null` turns this off. A `default_agent` in the
// project's own OpenCode settings stays. No settings file is written.
import { existsSync, readFileSync } from "node:fs"
import { dirname, join, relative } from "node:path"
import { root as rootOf } from "./root.mjs"

const FIRST = "coordinator", EVERY = 100, LOOKS = 300 // ms, for half a minute
const FILES = ["opencode.json", "opencode.jsonc", ".opencode/opencode.json", ".opencode/opencode.jsonc"]
const read = (file) => (existsSync(file) ? readFileSync(file, "utf8") : "")
const bare = (text) => text.replace(/("(?:\\.|[^"\\])*")|\/\/.*|\/\*[^]*?\*\//g, "$1") // without comments

function named(root, dir) { // does the project name one itself, from the chat's folder up to its top?
  for (let d = dir; ; d = dirname(d)) {
    if (FILES.some((file) => /"default_agent"\s*:/.test(bare(read(join(d, file)))))) return true
    if (!relative(root, d) || dirname(d) === d) return false
  }
}

export const plugin = ({ root = rootOf() } = {}) => ({
  id: "first-agent",
  setup(ctx) {
    let timer
    const lay = (all) => { // OpenCode calls it again at each change of its settings, so both are read here
      try {
        const own = JSON.parse(read(join(root, ".kit", "kit.json")) || "{}")
        const name = "default_agent" in own ? own.default_agent : FIRST
        if (name && all.get(name) && !named(root, ctx.location.directory)) all.default(name)
      } catch (x) {
        console.error(`[first-agent] ${x?.message ?? x}`)
      }
    }
    // OpenCode lays its settings over the agents after the plugins are set up, and the last word holds. So this one is
    // said once the agent files are in the list. Nothing here waits for it: the list may wait for this setup.
    const look = async (left) => {
      try { // in here: nobody holds the promise of a look the timer starts
        const said = await ctx.agent.list().catch(() => [])
        if ((said?.data ?? said).some((a) => a.id === FIRST)) await ctx.agent.transform(lay)
        else if (left) timer = setTimeout(look, EVERY, left - 1)
      } catch (x) {
        console.error(`[first-agent] ${x?.message ?? x}`)
      }
    }
    look(LOOKS)
    return () => clearTimeout(timer)
  },
})

export default plugin()
