// What of the links in replies and of his list (`/todo`) is for him to look at now: his own addresses, the pages of his last
// messages, the open pins of this project. Reads files and OpenCode's own answers; no model is asked.
import { existsSync, readFileSync } from "node:fs"
import { homedir, hostname, networkInterfaces } from "node:os"
import { join, resolve, sep } from "node:path"
import { clock, line, near, tall } from "./facts.js"

export const PAST = 5 // so many messages of his later a page has had its turn. Not hours: in a pause nothing grows old
const PAGE = 100, PAGES = 8

const text = (path) => { try { return near({ path }) ? readFileSync(path, "utf8") : "" } catch { return "" } }

// `host/owner` of each place on the web that the project is kept at
export const owners = (top) => [...text(join(top, ".git/config")).matchAll(/^\s*url\s*=\s*(?:\w+:\/\/)?(?:[^@\s/]*@)?([^\s:/]+)(?::\d+)?[:/]+([^\s/]+)\//gm)]
  .map(([, host, owner]) => `${host}/${owner}`.toLowerCase())

// Is a link something of his? A file is, and on the web what lies on this computer or with an owner of `own`. Any other was a source.
export function isHis(to, own) {
  if (!/^https?:/i.test(to)) return true
  try {
    const u = new URL(to), host = u.hostname.replace(/^\[|\]$/g, "")
    const here = ["localhost", hostname().toLowerCase(), ...Object.values(networkInterfaces()).flat().map((x) => x.address)]
    return here.includes(host) || own.includes(`${host}/${u.pathname.split("/")[1]}`.toLowerCase())
  } catch { return false }
}

// When he typed his newest messages in a chat, PAST of them. What comes through his input box has `files` and `agents`, also
// without any; what an agent or a program sends lacks one of them.
export async function typed(client, sessionID, kept = { times: [], top: "" }) {
  const times = []
  let cursor, top = ""
  for (let n = 0; n < PAGES; n++) {
    const got = await client.message.list({ sessionID, limit: PAGE, type: "user", ...(cursor ? { cursor } : { order: "desc" }) })
    for (const m of got.data) {
      if (m.id === kept.top) return { times: [...times, ...kept.times].slice(0, PAST), top: top || m.id }
      top ||= m.id
      if (m.files && m.agents && !m.metadata?.automation) times.push(m.time.created)
    }
    cursor = got.cursor?.next
    if (!cursor || times.length >= PAST) break
  }
  return { times: times.slice(0, PAST), top }
}

// ---- his list

const same = (a, b) => { const [x, y] = [a, b].map((d) => resolve(d).toLowerCase()); return x === y || x.startsWith(y + sep) }

// The open pins that wait for him in the project that lies in `folders` or has the chats `ids`: { rows, whole }, a block of rows
// each, as `onYou`. `asked`: the kit's own questions stand there already, so its pins of them do not.
export async function pins({ folders, ids, asked }, now) {
  const dir = process.env.NEWS_DATA || join(homedir(), ".local", "share", "news")
  let core
  try { core = await import("../news/news-core.js") } catch { return { rows: [], whole: true } } // no such plug-in: no such list
  const [items, checks] = ["items", "checks"].map((name) => ({ there: existsSync(join(dir, `${name}.json`)), ...core.parseStore(text(join(dir, `${name}.json`)), name) }))
  const mine = core.openList(items.value, checks.value).filter((p) => (ids.has(p.sessionID) || folders.some((d) => d && p.directory && same(p.directory, d)))
    && !(asked && String(p.messageID).startsWith("kit-")))
  return { whole: [items, checks].every((x) => x.ok || !x.there), rows: mine.map((p) => tall({ key: `pin:${p.tag}`, title: `${p.kind === "blocks" ? "work stops: " : ""}${line(p.text, 480)}`,
    footer: `/todo, ${clock(p.updated, now)}`, ...(/^ses_/.test(p.sessionID) ? { chat: p.sessionID } : { about: "In /todo", says: line(p.text, 480) }) })) }
}
