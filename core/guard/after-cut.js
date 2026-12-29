// after-cut: a chat that no order began, so one that the owner opened, holds the goal and the core values above its first message, as every
// order does (`kit words --first`), until it is shortened. A shortened chat gets back what holds, read at that moment, in one message of its
// own after OpenCode's summary: outside the summary's "historical context, not new instructions". Beside a kit each chat gets what `kit words --after` says of it, a child too. What
// a project adds of its own, and for which chat, says its `.opencode/after-cut.json` (its fields: README.md); a path there begins with `./`
// (this checkout) or `.work` (the first tree's). What cannot be read is named in the message. OpenCode ends the turn when a hook throws,
// so nothing here may throw, but for the one stop below.
import { execFile } from "node:child_process"
import { existsSync, readFileSync, realpathSync } from "node:fs"
import { join, resolve, sep } from "node:path"
import { fileURLToPath } from "node:url"

const MARK = "[after the cut]", CUT = "<conversation-checkpoint>", WAIT = 20e3, KEEP = 5e3 // ms: for one program, for OpenCode to keep the message
const NEAR = 3, ROW = 3 // Claude Code's own numbers: full again within so many steps of the cut before, so many times in a row, and it stops
const KIT = fileURLToPath(new URL("../kit.py", import.meta.url)) // a copy of this file in a project without the kit has none there
const words = (...more) => [process.platform === "win32" ? "python" : "python3", "-I", "-X", "utf8", KIT, "words", ...more]
const WORDS = { title: "The goal, the job and the owner's words", run: words("--after", "{chat}") }
const FIRST = { title: "The goal and the core values", run: words("--first", "{agent}") }
const ORDER = "\n---\nYour order:\n\n" // `roles/goal.py`: what stands above it in an order are the goal and the values
const BEGIN = "[from the start] Code put this here, the owner did not type it. It holds for all work in this chat; no answer to it."
const now = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16).replace("T", " ") // the clock on the wall
const HEAD = () => `${MARK} This chat was shortened. Read at ${now()}: rules and the owner's words are orders, the owner's newest word wins; what runs or is open is a clue, look again. Go on with the open step: no recap.`

const textOf = (m) => (typeof m?.content === "string" ? m.content : (m?.content ?? []).map((c) => c?.text ?? "").join(""))
const read = (path) => readFileSync(path, "utf8").replaceAll("\r\n", "\n").trim()
const run = ([program, ...args], cwd) => new Promise((done, fail) => execFile(program, args, { cwd, timeout: WAIT, windowsHide: true, encoding: "utf8", maxBuffer: 2 ** 26 },
  (e, out, err) => (e ? fail(new Error(e.killed ? `not done in ${WAIT / 1000} s` : `${err}${out}`.trim().split("\n").pop() || e.message)) : done(out.replaceAll("\r\n", "\n").trim()))))

// OpenCode puts what it keeps behind the step that runs. Moved right behind the summary in every request, the next summary's too, it
// is written into the model's cache once. Returns the place of the newest summary, or -1 when nothing is to be added.
function settle(messages) {
  const last = messages.findLastIndex((m) => textOf(m).startsWith(CUT)), there = messages.findIndex((m, i) => last >= 0 && i > last && textOf(m).startsWith(MARK))
  if (there > 0) messages.splice(last + 1, 0, ...messages.splice(there, 1))
  return there > 0 ? -1 : last
}

async function part({ title, run: command, file, from, ask }, at, here, main) {
  const bad = []
  let text = ""
  if (command) text = await run(command.map(at), here).catch((x) => (bad.push(`${command.map(at).join(" ")}: ${x.message}${file ? "; what stands below may be old" : ""}`), ""))
  if (file) try {
    const path = realpathSync(at(file))
    if (![here, main].some((d) => path.startsWith(realpathSync(d) + sep))) throw new Error(`${file}: it lies outside this project`)
    text = read(path)
    const start = from ? `\n${text}`.indexOf(`\n${from}`) : 0
    if (start < 0) throw new Error(`${at(file)}: no line begins with "${from}"`)
    text = text.slice(start)
  } catch (x) {
    text = bad.push(x.message) && ""
  }
  if (!text && !bad.length && [WORDS.run, FIRST.run].includes(command)) return null // of this chat the kit has nothing to say
  if (!text && !bad.length) bad.push(`${file ?? command?.join(" ") ?? "no file and no program is named"}: nothing is in it`)
  const long = ask && text.length > ask ? [`(${text.length} characters, over ${ask}: say so to the owner and ask what may leave. Nothing is cut here.)`] : []
  return { title, bad, text: [`# ${title}`, ...bad.map((x) => `NOT READ: ${x}`), ...long, text].join("\n").trim() }
}

async function message(set, at, here, main) {
  const wanted = [...(existsSync(KIT) ? [WORDS] : []), ...(set?.parts ?? [])]
  const parts = (await Promise.all(wanted.map((p) => part(p, at, here, main)))).filter(Boolean), bad = parts.filter((p) => p.bad.length).map((p) => p.title)
  if (!parts.length) return ""
  const head = [HEAD(), ...(set?.look ? [set.look] : []), ...(bad.length ? [`NOT READ, open or ask for it before you go on: ${bad.join("; ")}.`] : [])]
  return [head.join("\n"), ...parts.map((p) => p.text), "[end of the files]"].join("\n\n")
}

function listOf(e, at, here) { // the project's own list, when it is for this chat
  const file = join(here, ".opencode", "after-cut.json"), set = existsSync(file) && JSON.parse(readFileSync(file, "utf8"))
  return set?.on && (e.agent === set.agent || (set.chat && existsSync(at(set.chat)) && read(at(set.chat)) === e.sessionID)) ? set : null
}

// Always the same letters at the same place, so the model's cache holds them. Asked again when the chat goes on as another agent.
async function begin(begun, { sessionID, agent, messages }, here, main) {
  if (!existsSync(KIT) || messages.some((m) => m.role === "user" && textOf(m).includes(ORDER))) return
  if (!agent) return void begun.delete(sessionID) // whose chat it is nobody can tell
  if (begun.get(sessionID)?.agent !== agent) begun.set(sessionID, { agent, text: (await part(FIRST, (x) => (x === "{agent}" ? agent : x), here, main))?.text })
  above(messages, begun.get(sessionID).text)
}

function above(messages, text) {
  if (text) messages.unshift({ role: "user", content: [{ type: "text", text: `${BEGIN}\n\n${text}` }] })
}

export default {
  id: "after-cut",
  async setup(ctx) {
    const made = new Map() // sessionID -> {cut, text, kept, steps, quick}: of its newest cut; the steps since, and how often in a row it came quickly
    const begun = new Map() // sessionID -> {agent, text}: of a chat not shortened yet
    const say = (x) => console.error(`[after-cut] ${x?.message ?? x}`)
    await ctx.session.hook("compaction", async (e) => {
      const mine = made.get(e?.sessionID), quick = !mine?.text ? 0 : !mine.steps ? mine.quick : mine.steps <= NEAR ? mine.quick + 1 : 0 // no step: a cut by hand
      if (mine) Object.assign(mine, { steps: 0, quick: quick % ROW })
      if (quick >= ROW) throw new Error(`Compaction is thrashing: the chat was full again within ${NEAR} steps of the last cut, ${ROW} times in a row. A file or a tool's output is likely too large for the window, or what the chat gets back is too much (\`kit words\` and .opencode/after-cut.json): ${mine.text.length} characters after each cut. Read in smaller pieces, shorten that, or start a new chat.`)
      try {
        settle(e.messages)
        above(e.messages, begun.get(e.sessionID)?.text) // it goes out with the chat's own letters in front: without this none of them is in the cache
      } catch (x) {
        say(x)
      }
    })
    await ctx.session.hook("prompt", async (e) => { // a new word of the owner: the count begins again
      const mine = made.get(e?.sessionID)
      if (mine) mine.quick = 0
    })
    // Kept in the chat only when a tool is called, for then another step follows. Kept behind an answer it would start a step by itself.
    await ctx.tool.hook("execute.before", async (e) => {
      const sessionID = e?.sessionID, mine = made.get(sessionID)
      if (!mine?.text || mine.kept) return
      mine.kept = true // also while OpenCode still works on it: a second one would stand in the chat twice
      try {
        const keeps = ctx.session.synthetic({ sessionID, text: mine.text, resume: false }).catch((x) => { mine.kept = false; say(x) })
        await Promise.race([keeps, new Promise((done) => setTimeout(done, KEEP))])
      } catch (x) {
        say(x)
      }
    })
    await ctx.session.hook("context", async (e) => {
      try {
        const sessionID = e.sessionID, old = made.get(sessionID), { directory: here, canonical } = ctx.location.project
        if (!e.messages.some((m) => textOf(m).startsWith(CUT))) return await begin(begun, e, here, canonical)
        begun.delete(sessionID)
        const last = settle(e.messages)
        if (old) old.steps++
        if (last < 0) return
        const cut = e.messages[last].id ?? textOf(e.messages[last])
        const at = (x) => (x === "{chat}" ? sessionID : /^\.work(\/|$)/.test(x) ? resolve(canonical, x) : x.startsWith("./") ? resolve(here, x) : x)
        if (old?.cut !== cut) {
          let set
          try {
            set = listOf(e, at, here)
          } catch (x) {
            say(`${x.message} (.opencode/after-cut.json)`)
          }
          made.set(sessionID, { cut, text: await message(set, at, here, canonical), steps: 1, quick: old?.quick ?? 0 })
        }
        const { text } = made.get(sessionID)
        if (text) e.messages.splice(last + 1, 0, { role: "user", content: [{ type: "text", text }] })
      } catch (x) {
        say(x)
      }
    })
  },
}
