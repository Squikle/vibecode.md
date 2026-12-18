// The one pin store every CLI reads and writes (OpenCode's tui.js + index.js, Claude Code's and pi's twins through
// the CLI below): `$NEWS_DATA`, else ~/.local/share/news; items.json (the pins), checks.json (who closed which),
// dones.json (`📌 [tag] done` lines). A pin closed in one CLI is closed in all: they share these files and this
// code; the view (filter, order, colours) is news-core.js `pinsView`.
//
//   node pins.js [--json] [--archive]            the view: open pins red first, then a collapsed Archive line
//   node pins.js close <tag> [--by <cli>]        close a pin (a check of its kind + text, as a press in /todo)
//   node pins.js reopen <tag>                    reopen a closed pin
//   node pins.js capture --session <id> [--dir <path>] [--title <t>] [--by <cli>]
//                                                read one assistant reply on stdin: its 📌 markers become pins,
//                                                its `📌 [tag] done` lines close that session's bugs + news
// Exit 0; 1 when close/reopen found no such pin; 2 a usage error.
import { readFileSync, mkdirSync, realpathSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { DATA, writeJson, fileStore, createCapture } from "./index.js"
import { parseStore, checkItem, uncheckItem, pruneChecks, applyWalkDone, pinsView, pinsLines } from "./news-core.js"

export const storeDir = () => DATA
const text = (p) => { try { return readFileSync(p, "utf8") } catch { return null } }
export const readItems = (dir = DATA) => parseStore(text(join(dir, "items.json")), "items")
export const readChecks = (dir = DATA) => parseStore(text(join(dir, "checks.json")), "checks").value

// close (on) or reopen (off) one pin; false: no such pin to close
export function setPin(dir, tag, on, now, by) {
  const it = readItems(dir)
  const item = it.value[tag]
  let checks = readChecks(dir)
  if (on) { if (!item) return false; checks = checkItem(checks, item, now, by) } else checks = uncheckItem(checks, tag)
  mkdirSync(dir, { recursive: true })
  writeJson(join(dir, "checks.json"), { v: 1, checks: pruneChecks(checks, it.ok ? it.value : undefined, now) })
  return true
}

export const view = (dir = DATA, now = Date.now()) => pinsView(readItems(dir).value, readChecks(dir), now)

// one reply from a CLI with no server plugin: the same capture index.js runs, then its done lines close that
// session's bugs + news (`applyWalkDone` with no walk: waits and blocks close only by a press)
export async function capture(dir, reply, { session, directory, title, by, now = Date.now } = {}) {
  const cap = createCapture({ getSession: async () => ({ title, directory }), ...fileStore(dir), now })
  const messageID = `${by ?? "cli"}-${now()}-${Math.random().toString(36).slice(2, 8)}`
  await cap.onEvent({ type: "session.text.ended", data: { sessionID: session, text: reply, messageID } })
  // this reply's done lines only: an older one must not re-close a pin the user reopened
  const dones = fileStore(dir).readDones().value.filter((d) => d.messageID === messageID)
  const it = readItems(dir)
  const r = applyWalkDone(readChecks(dir), it.value, null, dones, now())
  if (r.closed.length) writeJson(join(dir, "checks.json"), { v: 1, checks: pruneChecks(r.checks, it.value, now()) })
  return r.closed
}

const USAGE = "usage: pins.js [--json] [--archive] | close <tag> [--by <cli>] | reopen <tag> | capture --session <id> [--dir <path>] [--title <t>] [--by <cli>]"
// opts (tests): dir, out(line), stdin() -> text
export async function main(argv, { dir = DATA, out = (s) => process.stdout.write(s + "\n"), stdin = () => readFileSync(0, "utf8") } = {}) {
  const flags = {}, args = []
  for (let a = [...argv]; a.length;) {
    const x = a.shift()
    if (x === "--json" || x === "--archive") flags[x] = true
    else if (["--by", "--session", "--dir", "--title"].includes(x) && a.length) flags[x] = a.shift()
    else if (x.startsWith("--")) { out(USAGE); return 2 }
    else args.push(x)
  }
  const now = Date.now()
  if (!args.length) {
    const v = view(dir, now)
    out(flags["--json"] ? JSON.stringify(v) : pinsLines(v, now, { archive: !!flags["--archive"] }).join("\n"))
    return 0
  }
  if ((args[0] === "close" || args[0] === "reopen") && args.length === 2) {
    const on = args[0] === "close"
    if (!(on ? readItems(dir).value : readChecks(dir))[args[1]]) { out(`no ${on ? "" : "closed "}pin [${args[1]}]`); return 1 }
    setPin(dir, args[1], on, now, flags["--by"])
    out(`${on ? "closed" : "reopened"} [${args[1]}]`)
    return 0
  }
  if (args[0] === "capture" && args.length === 1 && flags["--session"]) {
    const closed = await capture(dir, stdin(), { session: flags["--session"], directory: flags["--dir"] ?? process.cwd(), title: flags["--title"], by: flags["--by"] })
    if (closed.length) out(`closed ${closed.map((t) => `[${t}]`).join(" ")}`)
    return 0
  }
  out(USAGE)
  return 2
}

const self = () => { try { return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(process.argv[1] ?? "") } catch { return false } }
if (self()) main(process.argv.slice(2)).then((c) => { process.exitCode = c })
