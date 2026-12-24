// model-there: a chat of one of the kit's roles goes only to a provider that a model of the kit or of `.kit/kit.json` names,
// and to no other model while this OpenCode does not have the role's own. Else it sends nothing, and says so. By itself
// OpenCode takes the project's default, the last chat's model or the newest one there is, of any provider, without a word;
// its window keeps that for the chat, so it looks like the owner's choice.
// Every turn asks this hook before it goes out: a chat opened by hand, the clock's message, a child, the chat's title.
// The owner's plain chats and own agents stay as OpenCode has them, also when a file here cannot be read.
import { existsSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { passed, refused } from "./refused.mjs"
import { root as rootOf } from "./root.mjs"

const id = (m) => (m?.providerID ? `${m.providerID}/${m.id}` : "")
const list = (said) => said?.data ?? said ?? []

function read(file) {
  try {
    return JSON.parse(readFileSync(file, "utf8")) ?? {}
  } catch (x) {
    throw new Error(`\`${file}\` cannot be read (${x?.message ?? x}). Put it right, then send again`)
  }
}

export const plugin = ({ root = rootOf(), kit = fileURLToPath(new URL("../roles/", import.meta.url)) } = {}) => ({
  id: "model-there",
  async setup(ctx) {
    const own = join(root, ".kit", "kit.json")
    const over = (part) => { // the kit's, and the project's over it
      const out = read(join(kit, `${part}.json`))[part] ?? {}
      for (const [name, one] of Object.entries((existsSync(own) ? read(own) : {})[part] ?? {})) out[name] = { ...out[name], ...one }
      return out
    }
    await ctx.session.hook("experimental.model.resolve", async (e) => {
      const said = await ctx.session.get({ sessionID: e.sessionID }).catch(() => null), chat = said?.data ?? said ?? {}
      const agents = list(await ctx.agent.list().catch(() => []))
      // The title is asked for before the turn. In a chat without an agent both take the default one: it stands first.
      const name = e.kind === "primary" ? e.agent : chat.agent ?? agents[0]?.id, agent = agents.find((a) => a.id === name)
      let roles = {}, known = {}, torn = ""
      try {
        roles = over("roles")
        known = over("models")
      } catch (x) {
        torn = x.message
      }
      if (!roles[name]?.model && agent?.description !== `The ${name} of the kit`) return // `kit roles gen` marks its files so
      const turn = { tool: "model", role: name, session: e.sessionID, input: { model: id(e.model) } }
      if (torn) throw new Error(refused(root, "model-there", turn, `Nothing was sent: ${torn}.`))
      // The model in the agent's file comes first, for that one OpenCode looks for: a new one in kit.json is not in it yet.
      const want = id(agent?.model) || known[roles[name]?.model]?.id, to = e.model?.providerID
      const named = Object.values(known).some((m) => m.id?.startsWith(`${to}/`))
      if (named && (id(e.model) === want || chat.model)) return // `chat.model`: by `kit spawn`, by hand or by the window
      const there = list(await ctx.model.list().catch(() => [])).some((m) => id(m) === want) // no list: nothing says that it is
      if (named && there) return passed(turn)
      const call = `${process.platform === "win32" ? "python" : "python3"} -I -X utf8 tools/kit/kit.py owner model`
      throw new Error(refused(root, "model-there", turn, "Nothing was sent: " + (there
        ? `this ${e.kind === "primary" ? "chat" : e.kind} would go to \`${id(e.model)}\`, and no model of the kit or of .kit/kit.json names the provider \`${to}\`. ` +
          `Pick \`${want}\` with /models, then send again.`
        : `this OpenCode does not have \`${want}\`, the model of \`${name}\`. 1. Sign in to its provider (/connect). Or name a model ` + // an open window keeps the old one, in a new chat too
          `you have, in a terminal in ${root}: ${call} ${roles[name]?.model ?? "<model>"} <provider>/<model>. 2. Pick that model here with /models, then send again.`)))
    })
  },
})

export default plugin()
