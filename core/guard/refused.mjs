// refused: writes each refusal of a guard down, one line each in `.work/kit/refused.jsonl` of the main checkout, and beside it
// the minutes until the same session got the same thing through (`passed_after`). A rule that is passed within a minute each time
// shuts nothing, or its text says the wrong way out. No text of a call and no secret stands there: `what` is a hash.
// A log that cannot be written never stops a call.
import { createHash } from "node:crypto"
import { appendFileSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { patched } from "./patched.mjs"
import { mainTree } from "./root.mjs"

const MOST = 1_000_000, LAST_MS = 24 * 3600e3, OPEN = 200
const open = (globalThis[Symbol.for("vibecode.kit.refused")] ??= [])  // the guards are loaded one by one and share this list

const command = (input) => String(input?.command ?? "").replace(/"[^"]*"|'[^']*'/g, " ")
const target = (input) => input?.path ?? input?.filePath ?? patched(input?.patchText ?? input?.patch).files[0]

function what(tool, input) {  // the file, the role that is started, or the command without what stands in quotes
  const said = target(input) ?? (input?.command !== undefined ? command(input) : `${input?.agent ?? input?.model ?? ""}`)
  return createHash("sha256").update(`${tool} ${String(said).replace(/\\/g, "/").replace(/\s+/g, " ").trim()}`).digest("hex").slice(0, 12)
}

const words = (text) => String(text).toLowerCase().replace(/\bkit\.py\b/g, "kit").split(/[^\w-]+/).filter(Boolean)

function rule(guard, why) {  // the guard and its own words, with nothing of the call in them; a quote may hold quotes, so all between the first and the last goes
  const said = why.replace(/^gate: /, "").split("; fix:")[0].replace(/`[^`]*`/g, " ").replace(/(^|[\s(])["'].*["'](?=\W|$)/s, " ").split(/\s+/)
  return `${guard}: ${said.filter((x) => /^[a-z][a-z'-]*[,.:]?$/i.test(x)).slice(0, 12).join(" ").replace(/[,.:]$/, "")}`
}

const file = (root) => join(mainTree(root), ".work", "kit", "refused.jsonl")

export function refused(root, guard, { tool, role, session, input }, why) {  // `why` again, so that a guard can throw it
  try {
    const at = file(root), row = { at: stamp(), role, session: String(session ?? ""), rule: rule(guard, why), tool, what: what(tool, input), passed_after: null }
    mkdirSync(join(at, ".."), { recursive: true })
    try { if (statSync(at).size > MOST) put(at, readFileSync(at, "utf8").slice(-MOST / 2).replace(/^.*\n/, "")) } catch (x) { if (x.code !== "ENOENT") throw x }
    appendFileSync(at, JSON.stringify(row) + "\n")
    const named = /`([^`]+)`/.exec(why.split("; fix:")[0])?.[1]  // "`kit drop` is the coordinator's": the command the rule is about
    open.push({ at, row, since: Date.now(), form: tool === "shell" || tool === "bash" ? words(named ?? "") : [] })
    if (open.length > OPEN) open.shift()
  } catch (x) {
    console.error(`[refused] ${x?.message ?? x}`)
  }
  return why
}

export function passed({ tool, session, input }) {  // a call that ran: was it, or its rule's command in another form, refused before?
  try {
    const mine = open.filter((x) => x.row.session === String(session ?? "") && x.row.tool === tool && Date.now() - x.since < LAST_MS)
    if (!mine.length) return
    const same = what(tool, input), has = words(input?.command ?? "")
    for (const x of mine.filter((x) => x.row.what === same || (x.form.length && x.form.every((w) => has.includes(w))))) {
      open.splice(open.indexOf(x), 1)
      const line = JSON.stringify(x.row), now = JSON.stringify({ ...x.row, passed_after: Math.round((Date.now() - x.since) / 6000) / 10 })
      const text = readFileSync(x.at, "utf8")
      if (text.includes(`${line}\n`)) put(x.at, text.replace(`${line}\n`, () => `${now}\n`))
    }
  } catch (x) {
    console.error(`[refused] ${x?.message ?? x}`)
  }
}

function put(at, text) {
  writeFileSync(`${at}.new`, text)
  renameSync(`${at}.new`, at)
}

function stamp() {  // the time of this place, as every record of the kit has it
  const now = new Date()
  return new Date(now - now.getTimezoneOffset() * 60e3).toISOString().slice(0, 19)
}
