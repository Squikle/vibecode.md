// A pop-up, opened by the command NAME: what waits on him, what he was given to open, who works, who waits for a run of its
// own and who is quiet. Asked of OpenCode itself at the press and again every 2 s while it is open; what only a project's
// kit knows comes from its file (facts.js), and the kit looks anew at the press. Enter opens the chat, page or link of the
// row, Esc closes. The last rows (MORE) show what one command of the kit says. No model is asked and nothing enters a chat. No answer from OpenCode: it says so and shows no chat.
import { Plugin } from "@opencode/plugin/tui"
import { execFile, spawn } from "node:child_process"
import { existsSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { ROWS, clock, facts, footerText, kitOf, linksIn, onYou, ours, shows, toOpen, toTry, waiting } from "./facts.js"
import { PAST, isHis, owners, pins, typed } from "./own.js"

export const NAME = "whatsup" // the command he types; this is its only place (`/now` is pacer's)
const HOUR = 3600e3, EVERY = 2000, PATIENCE = 3000, FRESH = 30e3
const LINKS_EVERY = 10e3, PAGE = 100, PAGES = 8 // a page of replies took 130 ms in a chat of 40 hours
const PYTHON = process.platform === "win32" ? "python" : "python3"

// the last rows, each of one command of the kit (`status` ends with 1 where something is to be done)
const MORE = {
  cost: { args: ["tally", "cost", "--since", "7d"], says: "what the work cost in 7 days" },
  words: { args: ["words"], says: "what you said in 7 days, and where it stands" },
  update: { args: ["status"], says: "is there a newer kit" },
}

// one command of the kit; then done("" or why it failed, what it said). `view` took 1.3 s in an empty project
const tell = (kit, args, done) => execFile(PYTHON, ["-I", "-X", "utf8", join(kit, "tools/kit/kit.py"), ...args], { cwd: kit, timeout: 60e3, windowsHide: true, maxBuffer: 8e6 },
  (e, out, err) => done(e ? String(err || e.message).trim().split("\n").pop() : "", out))
const start = ([program, args, how]) => new Promise((yes, no) => {
  const p = spawn(program, args, { stdio: "ignore", detached: true, windowsHide: true, ...how })
  p.on("error", no).on("spawn", () => { p.unref(); yes() })
})

// when its last turn ended; a turn that OpenCode never saw end (it was restarted) counts from the chat's last change
const stopped = ({ busy = 0, idle = 0, updated }) => (idle && idle >= busy ? idle : updated)

// chats: OpenCode's sessions; active: { id: ... } of those with a turn running; jobs: the background runs still going;
// asks: the chats that stand at a question or permission; work: a { head, rows } of each other part
export function parts({ chats, active, jobs, asked = new Set() }, now) {
  const owners = new Set(jobs.map((j) => j.sessionID)), asks = [], work = [], wait = [], quiet = []
  for (const c of chats) {
    if (c.time.archived) continue
    const end = stopped(c.time)
    if (asked.has(c.id)) asks.push({ ...c, since: c.time.busy, of: "turn " })
    else if (active[c.id]) work.push({ ...c, since: c.time.busy })
    else if (owners.has(c.id)) wait.push({ ...c, since: end })
    else if (now - end < HOUR) quiet.push({ ...c, since: end })
  }
  const newest = (all) => all.sort((a, b) => (b.since ?? 0) - (a.since ?? 0))
  return { asks: newest(asks), work: [["AT WORK", work, ""], ["WAITING FOR A RUN OF ITS OWN", wait, ""], ["QUIET", quiet, " in the last hour"]].map(([name, all, when]) => ({
    head: `${name} (${all.length}${when}${all.length > ROWS ? `, newest ${ROWS}` : ""})`, rows: newest(all).slice(0, ROWS),
  })) }
}

async function read(client) {
  const [chats, active, jobs] = await Promise.all([
    client.session.list({ limit: 200, archived: false }), client.session.active(), client.experimental.job.list({ status: "running" }),
  ])
  const got = { chats: chats.data, active: active.data ?? active, jobs: jobs.data ?? jobs }
  const asks = await Promise.all(Object.keys(got.active).flatMap((sessionID) => [client.session.form, client.permission].map((a) => a.list({ sessionID }))))
  got.asked = new Set(asks.flatMap((a) => a.data ?? a).map((a) => a.sessionID)) // OpenCode calls such a chat "active"
  const known = new Set(got.chats.map((c) => c.id))
  const older = new Set([...Object.keys(got.active), ...got.jobs.map((j) => j.sessionID)].filter((id) => !known.has(id)))
  got.chats.push(...await Promise.all([...older].map((sessionID) => client.session.get({ sessionID }))))
  return got
}

// The links in the replies of one chat, the newest first: page by page until there are enough, later only what is new.
export async function given(client, chat, kept = { links: [], top: "" }) {
  const links = [], pages = new Set()
  let cursor, top = ""
  for (let n = 0; n < PAGES; n++) {
    const got = await client.message.list({ sessionID: chat.id, limit: PAGE, type: "assistant", ...(cursor ? { cursor } : { order: "desc" }) })
    for (const m of got.data) {
      if (m.finish) top ||= m.id // one still being written is read again
      if (m.id === kept.top) return { links: [...links, ...kept.links], top }
      if (!m.finish || m.finish === "tool-calls") continue // no whole reply
      const text = (m.content ?? []).filter((c) => c.type === "text").map((c) => c.text).join("\n")
      for (const l of linksIn(text)) {
        links.push({ ...l, at: m.time.created, base: chat.location.directory })
        pages.add(l.to.replace(/#.*$/, ""))
      }
    }
    cursor = got.cursor?.next
    if (!cursor || pages.size >= 2 * ROWS) break // twice as many as he sees: some files are gone
  }
  return { links, top }
}

export function setupNow(context, { now = Date.now, createSignal, run = tell, open: opens = start, amber } = {}) {
  const kept = new Map(), turns = new Map() // of a chat: its links so far, and when he typed there last
  const top = (id, or) => context.data.project.get(id)?.canonical ?? or

  function where() { // the chat he is in, and the kit of its project
    const route = context.ui.router.current(), here = route?.type === "session" ? route.sessionID : "", mine = context.data.session.get(here)
    const base = top(mine?.projectID, mine?.location?.directory ?? context.location?.directory ?? "")
    return { here, mine, base, kit: kitOf(base) }
  }
  const label = () => { try { return footerText(facts(where().kit)) } catch { return "" } }

  async function open() {
    let up = true, timer, acts = new Map(), readAt = 0, looks = false, trouble = "", unseen = ""
    try {
      const signal = createSignal ?? (await import("solid-js")).createSignal
      const { here, mine, base, kit } = where(), pressed = now(), trusted = kit && ours(kit), own = owners(base)
      const old = (f) => !f || f.at < pressed - FRESH
      if (trusted && old(facts(kit))) {
        looks = true
        run(kit, ["view"], (why) => { looks = false; trouble = why })
      }

      // the chats he reads: the one he is in, and the coordinator of this project. It takes longer than the rest, which does not wait for it
      async function links(chats) {
        await Promise.all(chats.map(async (c) => {
          const [its, his] = await Promise.all([given(context.client, c, kept.get(c.id)), typed(context.client, c.id, turns.get(c.id))])
          kept.set(c.id, its), turns.set(c.id, his)
        }))
        unseen = ""
      }

      async function page() {
        let late
        const options = [], does = new Map()
        const say = (category, rows) => {
          for (const { key, title, footer = "", ...act } of rows) {
            does.set(key, act)
            options.push({ title, value: key, category, footer })
          }
        }
        const some = (all, which) => (all.length > ROWS ? `${all.length}, ${which} ${ROWS}` : all.length)
        try {
          const silent = new Promise((_, no) => { late = setTimeout(() => no(new Error(`silent for ${PATIENCE / 1000} s`)), PATIENCE) })
          const got = await Promise.race([read(context.client), silent])
          const project = mine?.projectID ?? got.chats.find((c) => top(c.projectID, c.location.directory) === base)?.projectID // none on the home screen
          const lead = got.chats.filter((c) => c.agent === "coordinator" && c.projectID === project && !c.parentID && !c.time.archived)
            .sort((a, b) => b.time.updated - a.time.updated)[0]
          const reads = [...new Set([got.chats.find((c) => c.id === here), lead])].filter(Boolean)
          if (now() - readAt >= LINKS_EVERY) {
            readAt = now()
            links(reads).catch((e) => { unseen = String(e?.message ?? e).slice(0, 60) }) // those there are stay
          }
          got.chats = got.chats.filter((c) => c.id !== here) // the chat he looks at
          const row = (c) => ({ key: c.id, chat: c.id, footer: `${c.of ?? ""}since ${clock(c.since, now())}`,
            title: `${(c.agent ?? "").padEnd(12)}${c.projectID === project ? "" : `${top(c.projectID, c.location.directory).split(/[\\/]/).pop()}: `}${c.title}` })
          const led = (rows) => rows.map((r) => (r.chat === "" ? { ...r, chat: lead?.id ?? "" } : r))
          const { asks, work } = parts(got, now()), f = kit && facts(kit)

          const aged = kit && old(f), kits = (rows) => led(rows).map((r) => ({ ...r, old: aged }))
          const unread = { key: "kit:unread", old: true, about: "The kit", says: "Ask the coordinator. The page Now.md names the record.", title: "maybe more: the kit has a record that it cannot read" }
          const todo = await pins({ folders: [base, mine?.location?.directory], ids: new Set(got.chats.filter((c) => c.projectID === project).map((c) => c.id).concat(here || [])), asked: !!f }, now())
          const waits = [...asks.map((c) => [row(c)]), ...(f ? onYou(f, now(), base).map(kits) : []), ...todo.rows]
          say(`ON YOU (${some(waits, "first") || "?"})`, [...waits.slice(0, ROWS).flat(), ...(f && !f.whole ? [unread] : []),
            ...(todo.whole ? [] : [{ key: "pins:unread", old: true, about: "/todo", says: "Its files cannot be read.", title: "maybe more: the list of /todo cannot be read" }])])
          const told = reads.flatMap((c) => (kept.get(c.id)?.links ?? []).map((l) => ({ ...l, chat: c.id, web: !isHis(l.to, own), past: l.at < (turns.get(c.id)?.times[PAST - 1] ?? 0) })))
          const its = told.filter((l) => !l.web), pages = toOpen(its.filter((l) => !l.past), now()), past = toOpen(its, now()).length - pages.length
          const web = new Set(told.filter((l) => l.web).map((l) => l.to)).size // sources of what he was told
          const out = told.filter((l) => l.past || l.web).sort((a, b) => a.web - b.web || b.at - a.at)[0] // a page before a source
          const left = [past && `${past} older, from before your last ${PAST} messages`, web && `${web} web source${web > 1 ? "s" : ""}`].filter(Boolean).join("; ")
          const see = [...pages, ...(f ? kits(toTry(f, now())) : [])].sort((a, b) => b.at - a.at)
          say(`TO OPEN (${some(see, "newest")})`, [...see.slice(0, ROWS),
            ...(left ? [{ key: "past", chat: out.chat, title: left, footer: "in the chat" }] : []), ...(unseen ? [{ key: "unseen", old: true, about: "OpenCode said", says: unseen, title: "maybe more: the replies cannot be read" }] : [])])
          for (const { head, rows } of work) say(head, rows.map(row))
          const still = f ? waiting(f).map(kits) : []
          say(`JOBS THAT WAIT (${some(still, "first")})`, still.slice(0, ROWS).flat())
          const any = options.length
          if (trusted) say("MORE", Object.entries(MORE).map(([word, { says }]) => ({ key: `more:${word}`, title: `${word}: ${says}`, more: word })))
          acts = does
          const written = !aged ? "" : `   the kit's part: ${f ? `written ${clock(f.at, now())}` : "its file cannot be read"}${looks ? ", it looks anew" : `, nothing newer${trouble && `: ${trouble.slice(0, 60)}`}`}`
          return { title: `/${NAME}${any ? "" : "   no other chat works, none stopped in the last hour"}${written}`, options }
        } catch (e) {
          return { title: `/${NAME}   no contact with OpenCode, so nothing is shown (${String(e?.message ?? e).slice(0, 60)})`, options: [] }
        } finally { clearTimeout(late) }
      }

      const [view, set] = signal(await page(), { equals: (a, b) => JSON.stringify(a) === JSON.stringify(b) })
      const again = async () => { set(await page()); if (up) timer = setTimeout(again, EVERY) }
      timer = setTimeout(again, EVERY)
      const drawn = (o) => (amber && acts.get(o.value)?.old ? { ...o, titleView: amber(o.title) } : o)
      // `current` (never in the list) makes OpenCode's list keep the cursor on its row when rows move
      const shown = context.ui.dialog.select({ get title() { return view().title }, get options() { return view().options.map(drawn) }, current: here })
      context.ui.dialog.set({ size: "large" })
      const key = await shown, act = acts.get(key)
      up = false; clearTimeout(timer) // no more reads behind what comes next
      if (act?.chat) context.ui.router.navigate({ type: "session", sessionID: act.chat })
      else if (act?.open) await opens(shows(act.open))
      else if (act?.more) await more(kit, act.more)
      else if (act?.says) await context.ui.dialog.alert({ title: act.about, message: act.says })
      else if (key !== undefined) context.ui.toast.show({ title: NAME, message: act ? "Its place is the chat of the coordinator: none is open in this project" : "That row went away just now", variant: "warning" })
    } catch (e) {
      context.ui.toast.show({ title: NAME, message: `/${NAME}: ${e?.message ?? e}`, variant: "error" })
    } finally { up = false; clearTimeout(timer) }
  }

  async function more(kit, word) { // what one command says, its lines as rows; Enter shows a long one whole
    const [lines, set] = (createSignal ?? (await import("solid-js")).createSignal)(["it looks"])
    run(kit, MORE[word].args, (why, out) => set((String(out ?? "").trim() || why || "it said nothing").split(/\r?\n/).filter((x) => x.trim())))
    const shown = context.ui.dialog.select({ title: `/${NAME}   ${word}`, get options() { return lines().map((title, value) => ({ title, value })) } })
    context.ui.dialog.set({ size: "xlarge" })
    const n = await shown, line = lines()[n]
    if (line) await context.ui.dialog.alert({ title: word, message: line })
  }

  context.keymap.layer(() => ({
    mode: "global",
    commands: [{ id: "now.open", title: `${NAME}: what waits on you, what to open, who works`, group: "Session", palette: true, slash: { name: NAME }, run: () => { void open() } }],
  }))
  return { open, label }
}

export default Plugin.define({ id: "now", async setup(context) {
  const look = await import("./look.jsx").catch(() => ({}))
  const { open, label } = setupNow(context, { amber: look.amber?.(context) })
  // the count of `news` holds the kit's waits already, as pins: one number once
  if (!existsSync(fileURLToPath(new URL("../news/tui.js", import.meta.url)))) look.count?.(context, label, () => { void open() })
} })
