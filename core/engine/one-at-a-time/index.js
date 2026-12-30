// one-at-a-time: while a turn of the coordinator runs, the results of its agents wait, and each then gets a turn of its own.
// OpenCode has the queue for it in its database: an item is `steer` (goes in before the next step, also in the middle of the work) or
// `queue` (one for each turn that has ended, any `steer` first). It hands in each result as `steer`; before each step this moves those
// that must wait to `queue`. So nothing is held here: a crash, a restart or a stop loses nothing, and without this file all is as before.
// Only results are ever moved, never a message of the user. What the kit itself sends goes into that queue at once (../turns.py). OpenCode ends the turn when a hook throws, so nothing here may throw.
// Off, from the next step on: a file `.work/one-at-a-time.off` in the hidden folder.
import { existsSync, readFileSync } from "node:fs"
import { request } from "node:http"
import { homedir } from "node:os"
import { isAbsolute, join } from "node:path"
import { fileURLToPath } from "node:url"

const LOOK_MS = 2000 // for the whole look at what waits: the step waits for it
const OFF = fileURLToPath(new URL("../../../../.work/one-at-a-time.off", import.meta.url)) // from `tools/kit/engine/one-at-a-time/`
const STATE = process.env.XDG_STATE_HOME ?? ""
const SERVER = join(isAbsolute(STATE) ? STATE : join(homedir(), ".local/state"), "opencode/service.json") // as `registered` in ../opencode.py
const HERE = { "127.0.0.1": "127.0.0.1", localhost: "127.0.0.1", "0.0.0.0": "127.0.0.1", "[::1]": "::1", "[::]": "::1" }
const GONE = [404, 409] // the item went in or was moved meanwhile

/** Why a look came to nothing, in a fixed word: the text of an error may hold a piece of the password. */
class Fault extends Error {
  constructor(word, status) {
    super(word)
    this.status = status
  }
}

/** The address and the login of the server this runs in. */
function server(file) {
  let said, at
  try { said = JSON.parse(readFileSync(file, "utf8")) } catch { throw new Fault("server-file") }
  if (said?.pid !== process.pid) throw new Fault("other-server")
  try { at = new URL(said.url) } catch { throw new Fault("server-address") }
  if (at.protocol !== "http:" || !Object.hasOwn(HERE, at.hostname)) throw new Fault("server-address")
  return { host: HERE[at.hostname], port: at.port, login: Buffer.from(`opencode:${said.password ?? ""}`).toString("base64") }
}

/** One call to that server. `node:http` and no agent: past any proxy, and a redirect is not followed but a fault. */
const call = ({ host, port, login }, signal, method, path, body) => new Promise((done, fail) => {
  const headers = { authorization: `Basic ${login}`, "content-type": "application/json" }
  const line = request({ host, port, method, path, headers, signal, agent: false }, (got) => {
    let text = ""
    got.setEncoding("utf8")
    got.on("data", (piece) => { text += piece })
    got.on("error", () => fail(new Fault("cut-off")))
    got.on("end", () => {
      if (got.statusCode >= 300) return fail(new Fault("refused", got.statusCode))
      try { done(text ? JSON.parse(text) : null) } catch { fail(new Fault("odd-answer")) }
    })
  })
  line.on("error", () => fail(new Fault("no-answer")))
  line.end(body && JSON.stringify(body))
})

/** Which of the waiting items have to wait longer. When a turn begins, one thing starts it: what else came, or else the oldest result. */
function later(waiting, goesOn) {
  const next = waiting.filter((x) => x.delivery === "steer")
  const results = next.filter((x) => x.type === "synthetic" && x.payload?.metadata?.source === "subagent")
  return goesOn || results.length < next.length ? results : results.slice(1)
}

export const plugin = ({ off = OFF, file = SERVER } = {}) => ({
  id: "one-at-a-time",
  async setup(ctx) {
    const called = new Set() // chats in which a tool was called since their last step: the turn goes on. A call that a guard refuses never comes here
    const ours = new Map() // chat: is it the coordinator's own?
    const told = new Map() // chat: the last fault that was logged, so that one that stays is logged once

    async function isOurs(chat) {
      if (!ours.has(chat)) {
        const said = await ctx.session.get({ sessionID: chat }).catch(() => { throw new Fault("chat") })
        const { agent, parentID } = said?.data ?? said ?? {}
        ours.set(chat, agent === "coordinator" && !parentID)
      }
      return ours.get(chat)
    }

    async function hold(chat, goesOn) {
      const to = server(file), signal = AbortSignal.timeout(LOOK_MS), inbox = `/api/session/${encodeURIComponent(chat)}/inbox`
      const waiting = (await call(to, signal, "GET", inbox))?.data ?? []
      for (const item of later(waiting, goesOn))
        await call(to, signal, "PATCH", `${inbox}/${encodeURIComponent(item.id)}`, { delivery: "queue" })
          .catch((fault) => { if (!GONE.includes(fault.status)) throw fault })
    }

    await ctx.tool.hook("execute.before", async ({ sessionID }) => { called.add(sessionID) })
    await ctx.session.hook("experimental.step", async ({ sessionID: chat }) => {
      const goesOn = called.delete(chat)
      try {
        if (existsSync(off) || !(await isOurs(chat))) return
        await hold(chat, goesOn)
        told.delete(chat)
      } catch (fault) {
        const why = fault instanceof Fault ? [fault.message, fault.status].filter(Boolean).join(" ") : "unknown"
        if (told.get(chat) !== why) console.error(`[one-at-a-time] ${chat}: ${why}; what waits goes in at once`)
        told.set(chat, why)
      }
    })
  },
})

export default plugin()
