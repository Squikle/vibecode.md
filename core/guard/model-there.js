// model-there: a chat of one of the kit's roles goes only to a provider that a model of the kit or of `.kit/kit.json` names,
// and to no other model while this OpenCode does not have the role's own. Else it sends nothing, and says so. By itself
// OpenCode takes the project's default, the last chat's model or the newest one there is, of any provider, without a word;
// its window keeps that for the chat, so it looks like the owner's choice.
// Every turn asks this hook before it goes out: a chat opened by hand, the clock's message, a child, the chat's title.
// The owner's plain chats and own agents stay as OpenCode has them, also when a file here cannot be read.
// A chat that stands on another model of a named provider while its role's own is gone goes on: its next request has one line
// with both names, once. So does one whose own is gone, for a turn that names another; without that OpenCode itself refuses it. `kit spawn` says it itself of a chat that it begins on a stand-in.
import { createHash } from "node:crypto"
import { existsSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { run } from "./program.mjs"
import { passed, refused } from "./refused.mjs"
import { root as rootOf } from "./root.mjs"

const id = (m) => (m?.providerID ? `${m.providerID}/${m.id}` : "")
const HERE = /^(localhost|.+\.localhost|127\.[\d.]+|\[::1\]|0\.0\.0\.0)$/ // this machine
const GIT_MS = 10000
const list = (said) => said?.data ?? said ?? []

function read(file) {
  try {
    return JSON.parse(readFileSync(file, "utf8")) ?? {}
  } catch (x) {
    throw new Error(`\`${file}\` cannot be read (${x?.message ?? x}). Put it right, then send again`)
  }
}

const saved = (root) => new Promise((done) => { // the project's settings as the last commit has them, or null
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^GIT_/i.test(name))) // no other repository's
  // `--git-dir`: where this `.git` is broken, git would look for another one further up
  run("git", [`--git-dir=${join(root, ".git")}`, "cat-file", "blob", "HEAD:.kit/kit.json"], { encoding: "utf8", timeout: GIT_MS, env }, (x, out) => {
    try { done(x ? null : JSON.parse(out)) } catch { done(null) }
  })
})

export const plugin = ({ root = rootOf(), kit = fileURLToPath(new URL("../roles/", import.meta.url)) } = {}) => ({
  id: "model-there",
  async setup(ctx) {
    const told = new Set()
    const tell = (sessionID, was, now) => { // not waited for: this turn holds the chat
      const mid = "msg_kit" + createHash("sha256").update(`${sessionID}|${was}|${now}`).digest("hex").slice(0, 24) // one id, one message
      if (told.has(mid)) return
      told.add(mid)
      const text = `This chat runs on \`${now}\`: \`${was}\` is not there in this OpenCode. Say so in your next answer or report, in one line with both names.`
      Promise.resolve(ctx.session.synthetic({ sessionID, id: mid, text, resume: false, metadata: { source: "kit" } })).catch((x) => {
        told.delete(mid)
        console.error(`[model-there] ${x?.message ?? x}`)
      })
    }
    const own = join(root, ".kit", "kit.json")
    const over = (part, project) => { // the kit's, and the project's over it
      const out = read(join(kit, `${part}.json`))[part] ?? {}
      for (const [name, one] of Object.entries(project[part] ?? {})) out[name] = { ...out[name], ...one }
      return out
    }
    // A torn file names no provider. The coordinator brings it back (`kit settings back`), so for its chats alone the last commit's holds meanwhile.
    const settings = async (name) => {
      try {
        return existsSync(own) ? read(own) : {}
      } catch (x) {
        const last = name === "coordinator" ? await saved(root) : null
        if (!last) throw x
        return last
      }
    }
    await ctx.session.hook("experimental.model.resolve", async (e) => {
      const said = await ctx.session.get({ sessionID: e.sessionID }).catch(() => null), chat = said?.data ?? said ?? {}
      const agents = list(await ctx.agent.list().catch(() => []))
      // The title is asked for before the turn. In a chat without an agent both take the default one: it stands first.
      const name = e.kind === "primary" ? e.agent : chat.agent ?? agents[0]?.id, agent = agents.find((a) => a.id === name)
      let roles = {}, known = {}, torn = ""
      try {
        const project = await settings(name)
        roles = over("roles", project)
        known = over("models", project)
      } catch (x) {
        torn = x.message
      }
      if (!roles[name]?.model && !`${agent?.description}: `.startsWith(`The ${name} of the kit: `)) return // `kit roles gen` marks its files so, and may say behind it when the role is called
      const turn = { tool: "model", role: name, session: e.sessionID, input: { model: id(e.model) } }
      if (torn) throw new Error(refused(root, "model-there", turn, `Nothing was sent: ${torn}.`))
      // The model in the agent's file comes first, for that one OpenCode looks for: a new one in kit.json is not in it yet.
      const want = id(agent?.model) || known[roles[name]?.model]?.id, to = e.model?.providerID
      const named = Object.values(known).some((m) => m.id?.startsWith(`${to}/`))
      const has = chat.model && id(chat.model)
      const gone = async (m) => { // no list: nothing says that it is gone
        const now = list(await ctx.model.list().catch(() => []))
        return now.length > 0 && !now.some((x) => id(x) === m)
      }
      if (named && id(e.model) === (has || want)) {
        // The window writes a model down for the chat also when it fell back by itself.
        if (!has || has === want || e.kind !== "primary" || String(e.sessionID).startsWith("ses_kit")) return
        if (await gone(want)) tell(e.sessionID, want, has)
        return
      }
      if (named && has) { // a command of the owner's may name a model for its one turn, and the chat's own is there
        if (e.kind === "primary" && await gone(has)) tell(e.sessionID, has, id(e.model))
        return
      }
      if (named && id(e.model) === want) return
      const all = list(await ctx.model.list().catch(() => [])), there = all.some((m) => id(m) === want) // no list: nothing says that it is
      if (named && there) return passed(turn)
      const kits = roles[name]?.model
      const call = `in a terminal in ${root}: ${process.platform === "win32" ? "python" : "python3"} -I -X utf8 tools/kit/kit.py owner model ${kits ?? "<model>"}`
      const at = all.find((m) => id(m) === id(e.model))?.settings?.baseURL, away = !(URL.canParse(at) && HERE.test(new URL(at).hostname)) // no address known: outside
      // Not for a title: what makes one is no model for the role.
      const those = Object.keys(roles).filter((x) => kits && roles[x]?.model === kits).join(", ")
      const moves = those && `This moves every role that runs on \`${kits}\`, not this chat alone: ${those}. Back: the same line with \`${known[kits]?.id ?? want}\`. `
      const on = e.kind !== "primary" ? "" : ` Or, if you want it, ${call} ${id(e.model)}. ${away ? "It runs on a server outside, and your project text goes there. " : ""}${moves}Then send again.`
      throw new Error(refused(root, "model-there", turn, "Nothing was sent: " + (there
        ? `this ${e.kind === "primary" ? "chat" : e.kind} would go to \`${id(e.model)}\`, and no model of the kit or of .kit/kit.json names the provider \`${to}\`. ` +
          `Pick \`${want}\` with /models, then send again.${on}`
        : `this OpenCode does not have \`${want}\`, the model of \`${name}\`. 1. Sign in to its provider (/connect). Or name a model ` + // an open window keeps the old one, in a new chat too
          `you have, ${call} <provider>/<model>. 2. Pick that model here with /models, then send again.`)))
    })
  },
})

export default plugin()
