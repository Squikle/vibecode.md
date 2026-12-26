import { mock, test } from "node:test"
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, utimesSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { basename, join } from "node:path"
import { pathToFileURL } from "node:url"
import { given, NAME, parts, setupNow } from "../../plugins/now/tui.js"
import { footerText, linksIn, near, onYou, ours, place, shows, toOpen } from "../../plugins/now/facts.js"
import { typed } from "../../plugins/now/own.js"

mock.timers.enable({ apis: ["setTimeout"] }) // no real clock: a pop-up that forgets to stop turns a test red, it does not hang the run
const NOW = new Date(2026, 11, 24, 14, 0).getTime(), MIN = 60e3
const ago = (m) => NOW - m * MIN
const chat = (id, time, more = {}) => ({ id, title: `t-${id}`, agent: "builder", projectID: "p", location: { directory: "/x/p" }, time: { created: 1, updated: ago(1), ...time }, ...more })
const many = (n, f) => Array.from({ length: n }, (_, i) => f(i + 1))

// one row per case: the chats, who has a turn running, who owns a background run; then head and chats of each part
const EMPTY = ["AT WORK (0)", "WAITING FOR A RUN OF ITS OWN (0)", "QUIET (0 in the last hour)"]
for (const [name, chats, active, jobs, heads, ids] of [
  ["nobody", [], [], [], EMPTY, [[], [], []]],
  ["a turn that runs is work, also with a run beside it and an older end", [chat("a", { busy: ago(3), idle: ago(9) })], ["a"], ["a"], ["AT WORK (1)", EMPTY[1], EMPTY[2]], [["a"], [], []]],
  ["a stopped chat with a run waits, however long ago it stopped", [chat("a", { busy: ago(400), idle: ago(300) })], [], ["a"], [EMPTY[0], "WAITING FOR A RUN OF ITS OWN (1)", EMPTY[2]], [[], ["a"], []]],
  ["quiet for under an hour stands there, longer does not", [chat("a", { busy: ago(70), idle: ago(59) }), chat("b", { busy: ago(70), idle: ago(61) })], [], [], [EMPTY[0], EMPTY[1], "QUIET (1 in the last hour)"], [[], [], ["a"]]],
  ["busy by its clock, but OpenCode runs nothing: quiet since its last change", [chat("a", { busy: ago(20), idle: ago(50), updated: ago(10) })], [], [], [EMPTY[0], EMPTY[1], "QUIET (1 in the last hour)"], [[], [], ["a"]]],
  ["a closed chat stays out, whatever it does", many(3, (i) => chat(`${i}`, { idle: ago(2), archived: ago(1) })), ["1"], ["2"], EMPTY, [[], [], []]],
  ["five a part, the newest, and how many there are", many(7, (i) => chat(`${i}`, { idle: ago(i * 5) })).reverse(), [], [], [EMPTY[0], EMPTY[1], "QUIET (7 in the last hour, newest 5)"], [[], [], ["1", "2", "3", "4", "5"]]],
  ["the cut holds for those at work too", many(6, (i) => chat(`${i}`, { busy: ago(i) })), ["1", "2", "3", "4", "5", "6"], [], ["AT WORK (6, newest 5)", EMPTY[1], EMPTY[2]], [["1", "2", "3", "4", "5"], [], []]],
]) test(name, () => {
  const got = parts({ chats, active: Object.fromEntries(active.map((id) => [id, { type: "running" }])), jobs: jobs.map((sessionID) => ({ sessionID })) }, NOW)
  assert.deepEqual(got.asks, [])
  assert.deepEqual(got.work.map((p) => p.head), heads)
  assert.deepEqual(got.work.map((p) => p.rows.map((r) => r.id)), ids)
})

// a made-up OpenCode: any call but these seven reads throws, one to a model too; `pick(options)` is what he presses
function fake(world, pick) {
  const seen = { went: [], toasts: [], reads: 0, pages: [], ran: [], opened: [], alerts: [] }
  const answer = (f) => async (a) => { if (world.down) throw new Error("refused"); return world.silent ? new Promise(() => {}) : f(a) }
  const context = {
    client: {
      session: {
        list: answer(() => { seen.reads++; return { data: [...world.chats] } }), active: answer(() => ({ data: world.active })),
        get: answer(({ sessionID }) => world.old[sessionID]),
        form: { list: answer(({ sessionID }) => ({ data: world.form?.[sessionID] ?? [] })) },
      },
      message: { list: answer((a) => { if (a.type === "user") return { data: world.typed?.[a.sessionID] ?? [] }; seen.pages.push(a.cursor ?? a.order); return world.messages?.[a.sessionID]?.[a.cursor ?? 0] ?? { data: [] } }) },
      permission: { list: answer(({ sessionID }) => world.permission?.[sessionID] ?? []) },
      experimental: { job: { list: answer((a) => { assert.deepEqual(a, { status: "running" }); return { data: world.jobs } }) } },
    },
    data: { session: { get: () => ({ projectID: "p" }) }, project: { get: (id) => (id === "q" ? { canonical: "\\x\\other" } : world.top ? { canonical: world.top } : undefined) } },
    keymap: { layer: (f) => { seen.layer = f() } },
    ui: {
      toast: { show: (t) => seen.toasts.push(t) },
      router: { current: () => ({ type: "session", sessionID: "me" }), navigate: (r) => seen.went.push(r) },
      dialog: { set() {}, alert: async (a) => { seen.alerts.push(a.message) }, select: async (o) => { seen.dialog = o; return pick?.(o) } },
    },
  }
  let value
  const now = setupNow(context, { now: () => NOW, amber: (text) => () => `amber ${text}`, run: (kit, args, done) => { seen.ran.push(args.join(" ") === "view" ? kit : args.join(" ")); seen.done = done }, open: async (what) => { seen.opened.push(what[1].at(-1).replace(/^"|"$/g, "")) }, createSignal: (v) => { value = v; return [() => value, (n) => { value = n }] } })
  return { seen, now }
}
const WORLD = () => ({
  chats: [chat("me", { busy: ago(1) }), chat("a", { busy: ago(18) }, { agent: "designer", title: "Draft" })], active: { me: {}, a: {} },
  jobs: [{ sessionID: "old" }], old: { old: chat("old", { busy: ago(1500), idle: ago(1450) }, { projectID: "q" }) },
})

test("the pop-up: the rows he sees, without the chat he is in, and Enter opens the chat", async () => {
  const { seen, now } = fake(WORLD(), (o) => o.options[1].value)
  assert.deepEqual(seen.layer.commands.map((c) => c.slash.name), ["whatsup"])
  await now.open()
  assert.deepEqual([seen.dialog.title, seen.dialog.current], [`/${NAME}`, "me"]) // without `current` the cursor leaves his chat when rows move
  assert.deepEqual(seen.dialog.options, [
    { title: "designer    Draft", value: "a", category: "AT WORK (1)", footer: "since 13:42" },
    { title: "builder     other: t-old", value: "old", category: "WAITING FOR A RUN OF ITS OWN (1)", footer: "since 12-23 13:50" },
  ])
  assert.deepEqual([seen.went, seen.toasts], [[{ type: "session", sessionID: "old" }], []])
})

test("a turn that stands at his question or permission waits for him, not at work", async () => {
  const { seen, now } = fake({ ...WORLD(), active: { a: {}, old: {} }, form: { a: [{ sessionID: "a" }] }, permission: { old: [{ sessionID: "old" }] } })
  await now.open()
  assert.deepEqual(seen.dialog.options.map((o) => [o.value, o.category, o.footer]), [["a", "ON YOU (2)", "turn since 13:42"], ["old", "ON YOU (2)", "turn since 12-23 13:00"]])
})

test("it stays live while open; no contact shows no chat; Esc opens nothing", async () => {
  const world = WORLD(), steps = []
  const next = async () => { mock.timers.tick(2000); for (let i = 0; i < 20; i++) await Promise.resolve() }
  const { seen, now } = fake(world, async (o) => {
    for (const change of [() => { world.active = {} }, () => { world.down = true }, () => { world.down = false }]) {
      change()
      await next()
      steps.push([o.title, o.options.map((r) => r.value)])
    }
  })
  await now.open()
  assert.deepEqual(steps, [[`/${NAME}`, ["old", "a"]], [`/${NAME}   no contact with OpenCode, so nothing is shown (refused)`, []], [`/${NAME}`, ["old", "a"]]])
  assert.deepEqual([seen.went, seen.toasts], [[], []])
})

test("a silent OpenCode is waited for 3 s, then said, not for ever", async () => {
  const { seen, now } = fake({ ...WORLD(), silent: true })
  void now.open()
  for (const ms of [0, 3000]) { mock.timers.tick(ms); for (let i = 0; i < 20; i++) await Promise.resolve() }
  assert.equal(seen.dialog?.title, `/${NAME}   no contact with OpenCode, so nothing is shown (silent for 3 s)`)
})

for (const [when, midway] of [["between two reads", false], ["in the middle of a read", true]]) test(`closed ${when}, it asks OpenCode nothing more`, async () => {
  const settle = async () => { for (let i = 0; i < 20; i++) await Promise.resolve() }
  const { seen, now } = fake(WORLD(), async () => { if (midway) mock.timers.tick(2000) })
  await now.open()
  await settle()
  assert.equal(seen.reads, midway ? 2 : 1)
  for (let i = 0; i < 3; i++) { mock.timers.tick(2000); await settle() }
  assert.equal(seen.reads, midway ? 2 : 1)
})

// ---- what the kit and the replies say

const HOME = mkdtempSync(join(tmpdir(), "now-")), settle = async () => { for (let i = 0; i < 40; i++) await Promise.resolve() }
process.env.HOME = process.env.USERPROFILE = HOME
process.on("exit", () => rmSync(HOME, { recursive: true, force: true }))
const put = (path, text) => { mkdirSync(join(path, ".."), { recursive: true }); writeFileSync(path, typeof text === "string" ? text : JSON.stringify(text)); return path }
const iso = (t) => { const d = new Date(t - new Date(t).getTimezoneOffset() * MIN); return d.toISOString().slice(0, 19) }
const QUESTION = { n: 3, stands: "open", ask: "Does anything stick out?", pick: "No", others: ["Yes"], until: iso(NOW + 30 * MIN), by: "a" }
let shops = 0
function shop(more = {}) { // a project whose kit lies in it; `mine`: made on this computer
  const top = join(HOME, `shop${++shops}`), kit = join(top, ".vibecode")
  const facts = { form: 1, at: iso(ago(5)), whole: true, waits: [], questions: [], jobs: [], ...more }
  put(join(kit, ".work/kit/now.json"), facts)
  put(join(kit, ".git/vibecode-mine"), `w${shops}`)
  return { top, kit, facts, page: put(join(top, "looks/four.html"), "x"), write: (f) => put(join(kit, ".work/kit/now.json"), { ...facts, ...f }) }
}
const reply = (id, minutes, text, finish = "stop") => ({ id, finish, time: { created: ago(minutes) }, content: [{ type: "text", text }] })
const rows = (seen, head) => seen.dialog.options.filter((o) => o.category.startsWith(head)).map((o) => [o.title, o.footer].filter(Boolean).join(" # "))

test("a question, its link and its answers are one block; answered, the block is gone", async () => {
  const s = shop()
  s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "Question 3" }, { key: "push:b", text: "\"Cards\" is ready" }],
    questions: [{ ...QUESTION, open: s.page }, { ...QUESTION, n: 4, stands: "went on" }],
    jobs: [{ id: "a", title: "Search", state: "queued", wait: "starts when a builder is free" }, { id: "b", title: "Cards", state: "building" }] })
  const world = { ...WORLD(), top: s.top }, press = async (key) => { const { seen, now } = fake(world, () => key); await now.open(); return seen }
  const seen = await press("question:3:open")
  assert.deepEqual(rows(seen, "ON YOU (2)"), ["3. Does anything stick out? # answer by 14:30", "    Open: four.html", "    No (taken so far) | Yes # say \"3 ok\"", "\"Cards\" is ready"])
  assert.deepEqual(rows(seen, "JOBS THAT WAIT (1)"), ["Search: starts when a builder is free"])
  assert.deepEqual([seen.opened, seen.ran, seen.dialog.title], [[s.page], [], `/${NAME}`])
  assert.deepEqual((await press("question:3")).went, [{ type: "session", sessionID: "a" }])
  assert.match((await press("push:b")).toasts[0].message, /coordinator: none is open/)
  world.chats.push(chat("lead", {}, { agent: "coordinator" }))
  assert.deepEqual((await press("push:b")).went, [{ type: "session", sessionID: "lead" }])
  s.write({ at: iso(NOW) })
  assert.deepEqual([rows(await press(), "ON YOU"), rows(await press(), "JOBS")], [[], []])
  s.write({ at: iso(NOW), waits: "abcdefg".split("").map((k) => ({ key: k, text: k })) })
  assert.deepEqual(rows(await press(), "ON YOU (7, first 5)"), ["a", "b", "c", "d", "e"])
  s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "" }], questions: [{ ...QUESTION, pick: "not done", others: [], until: null }] })
  assert.deepEqual(rows(await press(), "ON YOU"), ["3. Does anything stick out?", "    Nothing is done until you answer # say \"3 and your words\""])
  s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "" }], questions: [{ ...QUESTION, pick: "not done", others: [], until: null, holds: "Every chat of this project" }] }) // one the kit asks by itself
  assert.deepEqual(rows(await press(), "ON YOU").slice(1), ["    Nothing is done until you answer # say \"3 and your words\"", "    Waits for it: Every chat of this project"])
})

test("a question that says what each answer does: each on its row, then what waits for it and what to type", async () => {
  const s = shop(), whole = { ...QUESTION, asked: iso(ago(40)), holds: "The finished look", say: ["3 ok", "3 yes"],
    answers: [{ answer: "No", does: "it goes out tonight" }, { answer: "Yes", does: "you say what, and it waits until that is mended" }] }
  const press = async (q) => { s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "" }], questions: [{ ...whole, ...q }] }); const { seen, now } = fake({ ...WORLD(), top: s.top }, () => "question:3:a1"); await now.open(); return seen }
  const seen = await press({ open: s.page })
  assert.deepEqual(rows(seen, "ON YOU"), ["3. Does anything stick out? # asked 13:20", "    Open: four.html", "    No (our pick) = it goes out tonight", "    Yes = you say what, and it waits until that is", "      mended",
    "    Waits for it: The finished look # answer by 14:30", "    Say \"3 ok\" or \"3 yes\""])
  assert.deepEqual(seen.went, [{ type: "session", sessionID: "a" }])
  assert.deepEqual(rows(await press({ pick: "not done", until: null, holds: "none", say: ["3 no", "3 yes", "3 and your words"] }), "ON YOU").slice(1).filter((x) => !/=|mended/.test(x)), ["    Waits for it: nothing", "    Say \"3 no\", \"3 yes\" or \"3 and your words\""])
  assert.equal(rows(await press({ answers: [null], say: "x", holds: null }), "ON YOU").length, 4) // a record of another shape costs no pop-up
})

test("to open: a row a page, and only drafts that differ by one number are one", () => {
  const top = join(HOME, "pages"), at = (name) => put(join(top, name), "x")
  const titles = (...names) => toOpen(names.map((name, i) => ({ name, to: String(pathToFileURL(at(name))), at: i, base: "" })), NOW).map((r) => r.title)
  const many22 = many(22, (i) => `update-${"abcdefghijklmnopqrstuv"[i - 1]}.md`)
  assert.equal(titles(...many22).length, 22)
  assert.deepEqual(titles("r30.html", "r31.html", "r9.html"), ["r9.html"]) // the last given, not the highest number
  assert.deepEqual(titles("s1-r30.html", "s2-r31.html", "s2-r30.html"), ["s2-r30.html"])
  assert.deepEqual(titles("s1-r30.html", "s2-r31.html"), ["s2-r31.html", "s1-r30.html"]) // two numbers apart
  assert.deepEqual(titles("day-1.md", "day-2.md"), ["day-2.md", "day-1.md"])
  assert.deepEqual(titles("r1.html", "other/r2.html", "r.html"), ["r.html", "other/r2.html", "r1.html"])
  assert.deepEqual(toOpen([{ name: "one", to: "a.md#x", at: 1, base: top }, { name: "two", to: "a.md#y", at: 2, base: top }, { name: "gone", to: "r99.html", at: 9, base: top }, { name: "there", to: "r31.html", at: 3, base: top }], NOW, (p) => { if (/r99/.test(p)) throw new Error("gone"); return { mtimeMs: 1 } }).map((r) => r.title), ["there", "two"])
})

test("a long question, its answers and a job's reason go on in further rows, and no control sign is drawn", async () => {
  const s = shop(), ask = "Does anything still stick out in the new dark look, or may I send it tonight\u001b]0;x\u0007 and drop the old light one?"
  s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "" }, { key: "y", text: "a\u202Eb" }],
    questions: [{ ...QUESTION, ask, pick: "No, send it and delete the light look", others: ["Yes, I say what sticks out first"], until: null }],
    jobs: [{ id: "a", title: "Search by street", state: "queued", wait: "starts when the job before it is merged and a builder is free" }] })
  const { seen, now } = fake({ ...WORLD(), top: s.top }, () => "question:3:1")
  await now.open()
  assert.deepEqual(rows(seen, "ON YOU (2)"), ["3. Does anything still stick out in the new dark", "   look, or may I send it tonight ]0;x and drop the old", "   light one?",
    "    No, send it and delete the light look (taken so far) # say \"3 ok\"", "    | Yes, I say what sticks out first", "a b"])
  assert.deepEqual(rows(seen, "JOBS THAT WAIT (1)"), ["Search by street: starts when the job before it is", "   merged and a builder is free"])
  assert.deepEqual(seen.went, [{ type: "session", sessionID: "a" }]) // a further row leads where the first does
})

test("old facts stand there at once with their time, and the kit looks anew, but only one that was made here", async () => {
  const s = shop({ waits: [{ key: "x", text: "old" }] }), world = { ...WORLD(), top: s.top }
  const next = async () => { mock.timers.tick(2000); await settle() }
  const says = (seen) => [seen.dialog.title.replace(`/${NAME}`, "").trim(), rows(seen, "ON YOU"), seen.dialog.options.filter((o) => o.titleView).map((o) => o.titleView())]
  const stranger = fake(world); await stranger.now.open()
  assert.deepEqual([stranger.seen.ran, says(stranger.seen)], [[], ["the kit's part: written 13:55, nothing newer", ["old"], ["amber old"]]])
  put(join(HOME, ".vibecode-yes"), `made w${shops}\n`)
  const steps = [], { seen, now } = fake(world, async (o) => {
    steps.push(says(seen))
    seen.done("gate: held; fix: wait"); await next(); steps.push(says(seen))
    s.write({ at: iso(NOW), waits: [{ key: "x", text: "new" }], whole: false }); await next(); steps.push(says(seen))
    writeFileSync(join(s.kit, ".work/kit/now.json"), "{"); await next(); steps.push(says(seen))
    return "x" // the row he pressed is gone by now
  })
  await now.open()
  assert.deepEqual(seen.ran, [s.kit]) // once, not at each of the four looks
  const more = "maybe more: the kit has a record that it cannot read"
  assert.deepEqual(steps, [["the kit's part: written 13:55, it looks anew", ["old"], ["amber old"]], ["the kit's part: written 13:55, nothing newer: gate: held; fix: wait", ["old"], ["amber old"]],
    ["", ["new", more], [`amber ${more}`]], ["the kit's part: its file cannot be read, nothing newer: gate: held; fix: wait", [], []]])
  assert.deepEqual([seen.went, seen.toasts.map((t) => t.message)], [[], ["That row went away just now"]])
  assert.deepEqual([footerText(null), ...[[0, true], [1, true], [12, true], [0, false], [2, false]].map(([n, whole]) => footerText({ waits: Array(n).fill({}), whole }))], ["", "", " 1 on you", "12 on you", " ? on you", " 2 on you"])
  s.write({ at: iso(NOW), waits: [], whole: false }); await stranger.now.open()
  assert.deepEqual(stranger.seen.dialog.options.filter((o) => o.category === "ON YOU (?)").map((o) => o.title), [more]) // never "0"
  s.write({ waits: [{ key: "x", text: "" }] }); assert.equal(now.label(), " 1 on you")
  const link = shop(); rmSync(join(link.kit, ".git"), { recursive: true }); symlinkSync(join(s.kit, ".git"), join(link.kit, ".git"), "junction")
  assert.deepEqual([ours(s.kit, HOME), ours(link.kit, HOME), ours(shop().kit, HOME)], [true, false, false])
})

test("cost, words and update: rows that show what one command of the kit says, and only of a kit that was made here", async () => {
  const s = shop({ at: iso(NOW) }), world = { ...WORLD(), top: s.top, chats: [], active: {}, jobs: [] }
  const press = async (key, then) => { let n = 0; const { seen, now } = fake(world, async () => (n++ ? then?.(seen) : key)); await now.open(); return seen }
  const none = await press()
  assert.deepEqual([none.dialog.options, /no other chat works/.test(none.dialog.title)], [[], true])
  put(join(HOME, ".vibecode-yes"), `made w${shops}\n`)
  const seen = await press()
  assert.deepEqual([rows(seen, "MORE"), seen.ran, /no other chat works/.test(seen.dialog.title)], [["cost: what the work cost in 7 days", "words: what you said in 7 days, and where it stands", "update: is there a newer kit"], [], true])
  for (const [word, args] of [["cost", "tally cost --since 7d"], ["words", "words"], ["update", "status"]]) {
    const steps = [], seen = await press(`more:${word}`, async (seen) => {
      const reads = seen.reads; mock.timers.tick(2000); await settle(); assert.equal(seen.reads, reads) // nothing is read behind it
      steps.push(seen.dialog.options.map((o) => o.title)); await settle(); seen.done("", "builder  $1.20\n\nreviewer $0.40\n"); steps.push(seen.dialog.options.map((o) => o.title))
      return 1
    })
    assert.deepEqual([seen.ran, seen.dialog.title, steps, seen.alerts], [[args], `/${NAME}   ${word}`, [["it looks"], ["builder  $1.20", "reviewer $0.40"]], ["reviewer $0.40"]])
  }
  const failed = await press("more:cost", (seen) => { seen.done("gate: no record; fix: wait", "") })
  assert.deepEqual(failed.dialog.options.map((o) => o.title), ["gate: no record; fix: wait"])
})

test("to open: links of his chat and of the coordinator, a row each, what he can try among them", async () => {
  const s = shop({ at: iso(NOW), jobs: [{ id: "c", title: "Cards", try: "Move a card.", merged_at: iso(ago(20)) }, { id: "d", title: "Old", try: "x", merged_at: iso(ago(1500)) }] })
  put(join(s.top, ".git/config"), "[remote \"origin\"]\n\turl = https://x.test/r/app.git\n") // his own place on the web, so a link to it stands there
  const other = put(join(s.top, "looks/older.md"), "x"), plan = put(join(s.top, "plan/a b.md"), "x")
  for (const [p, m] of [[s.page, 50], [other, 50], [plan, 10]]) utimesSync(p, ago(m) / 1000, ago(m) / 1000)
  const world = { ...WORLD(), top: s.top, messages: {
    me: [{ data: [reply("m2", 30, `[Four \`looks\`](${pathToFileURL(s.page)}) and [gone](${pathToFileURL(join(s.top, "none/x.md"))})`), reply("m1", 40, `[Older](${pathToFileURL(other)})`)] }],
    lead: [{ data: [reply("n1", 35, `[The plan](${pathToFileURL(plan)}), [out](https://x.test/r/v3)`), reply("n0", 5, "[half](https://y.test/)", "tool-calls")] }] } }
  world.chats.push(chat("lead", {}, { agent: "coordinator" }))
  const { seen, now } = fake(world, async (o) => { await settle(); mock.timers.tick(2000); await settle(); return "try:c" })
  await now.open()
  assert.deepEqual(rows(seen, "TO OPEN (5)"), ["Try Cards", "Four looks # given 13:30", "The plan # given 13:25, changed 13:50", "out # given 13:25", "Older # given 13:20"])
  assert.deepEqual([seen.alerts, seen.pages], [["Move a card."], ["desc", "desc"]]) // two chats once, not again after 2 s
  const { seen: twice, now: same } = fake(world); await same.open(); await settle(); await same.open()
  assert.deepEqual(rows(twice, "TO OPEN").length, 5) // at the second press at once
  world.messages = { me: [{ data: 0 }] } // not as OpenCode gives it: said, not "nothing to open"
  const bad = fake(world, async () => { await settle(); mock.timers.tick(2000); await settle() }); await bad.now.open()
  assert.deepEqual(rows(bad.seen, "TO OPEN"), ["Try Cards", "maybe more: the replies cannot be read"])
})

test("the links of a long chat: pages until there are enough, later only the new replies", async () => {
  const page = (n, count, cursor) => ({ data: Array.from({ length: count }, (_, i) => reply(`p${n}-${i}`, n * 10 + i, `[a](https://x.test/${n}-${i}/)`)), cursor: { next: cursor } })
  const asked = [], pages = { desc: page(0, 4, "c1"), c1: page(1, 6, "c2"), c2: page(2, 1) }
  const client = { message: { list: async ({ cursor, order }) => { asked.push(cursor ?? order); return pages[cursor ?? order] } } }, c = chat("me", {})
  const first = await given(client, c)
  assert.deepEqual([asked, first.links.length, first.top], [["desc", "c1"], 10, "p0-0"])
  pages.desc = { data: [reply("new", 0, "[n](https://x.test/n/)"), ...pages.desc.data], cursor: { next: "c1" } }
  const then = await given(client, c, first)
  assert.deepEqual([asked.length, then.links.length, then.links[0].name, then.top], [3, 11, "n", "new"])
  const half = reply("last", 0, "[l](https://x.test/l/)", undefined), all = pages.desc.data // still being written: read when it is whole
  delete half.finish
  pages.desc = { data: [half, ...all], cursor: { next: "c1" } }
  const during = await given(client, c, then)
  pages.desc = { data: [{ ...half, finish: "stop" }, ...all], cursor: { next: "c1" } }
  const after = await given(client, c, during)
  assert.deepEqual([during.links.length, during.top, after.links.length, after.links[0].name], [11, "new", 12, "l"])
})

test("to open: no source on the web, and no page from before his last messages", async () => {
  const s = shop(), old = put(join(s.top, "work/pick.html"), "x"), fresh = put(join(s.top, "flow/pick.html"), "x")
  for (const p of [old, fresh]) utimesSync(p, ago(60) / 1000, ago(60) / 1000)
  put(join(s.top, ".git/config"), "[remote \"origin\"]\n\turl = git@github.com:Mia/shop.git\n[remote \"b\"]\n\turl = https://t:x@git.test:8443/team/shop\n")
  const his = (m, more = {}) => ({ id: `u${m}`, type: "user", text: "yes", time: { created: ago(m) }, files: [], agents: [], ...more })
  const agent = (m) => ({ id: `a${m}`, type: "user", text: "From: builder", time: { created: ago(m) } })
  const world = { ...WORLD(), top: s.top, messages: { me: [{ data: [
    reply("m5", 2, "[Release](https://github.com/mia/shop/releases/tag/v1) [Not theirs](https://github.com/other/shop) [App](http://localhost:5173/a) [Team](https://git.test/team/shop/wiki)"),
    reply("m4", 3, `[The new flow](${pathToFileURL(fresh)})`),
    reply("m3", 31, "[GitHub tests](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)"),
    reply("m2", 34, `[Does the "working" animation look choppy?](${pathToFileURL(old)})`)] }] } }
  const press = async (typed, key) => { const { seen, now } = fake({ ...world, typed: { me: typed } }, async () => { await settle(); mock.timers.tick(2000); await settle(); return key }); await now.open(); return seen }
  const five = [his(1), agent(4), his(8), agent(9), his(12), his(16), agent(20), his(24)], own = ["Release # given 13:58", "App # given 13:58", "Team # given 13:58", "The new flow # given 13:57"]
  assert.deepEqual(rows(await press(five), "TO OPEN (4)"), [...own, "1 older, from before your last 5 messages; 2 web sources # in the chat"])
  for (const four of [five.slice(0, -1), [...five.slice(0, -1), his(24, { metadata: { automation: {} } })], [...five.slice(0, -1), agent(24), agent(25), agent(26)]]) // agents and a timer are not he
    assert.deepEqual(rows(await press(four), "TO OPEN (5)"), [...own, 'Does the "working" animation look choppy? # given 13:26', "2 web sources # in the chat"])
  world.chats.push(chat("lead", {}, { agent: "coordinator" }))
  world.messages.lead = [{ data: [reply("n1", 1, "[Source](https://docs.github.com/en/rest)")] }] // newer, but no page to go back to
  assert.deepEqual((await press(five, "past")).went, [{ type: "session", sessionID: "me" }]) // where the older page was given
})

test("when he typed last: read back once, later only what is new", async () => {
  const at = (m, mine = true) => ({ id: `u${m}`, time: { created: ago(m) }, ...(mine ? { files: [], agents: [] } : {}) }), asked = []
  const pages = { desc: { data: [at(1), at(2, false), at(3)], cursor: { next: "c1" } }, c1: { data: [at(4), at(5), at(6), at(7)], cursor: { next: "c2" } } }
  const client = { message: { list: async ({ cursor, order, type }) => { asked.push(`${type} ${cursor ?? order}`); return pages[cursor ?? order] } } }
  const first = await typed(client, "me")
  assert.deepEqual([asked, first], [["user desc", "user c1"], { times: [1, 3, 4, 5, 6].map(ago), top: "u1" }])
  pages.desc = { ...pages.desc, data: [at(0), ...pages.desc.data] }
  assert.deepEqual([await typed(client, "me", first), asked.length], [{ times: [0, 1, 3, 4, 5].map(ago), top: "u0" }, 3])
})

test("on you: the open pins of this project, those that stop work first, none of another and none twice", async () => {
  const s = shop(), dir = join(HOME, ".local/share/news")
  const pin = (tag, minutes, more) => ({ [tag]: { tag, kind: "waits on you", text: `do ${tag}`, sessionID: "ses_c", messageID: "msg_1", directory: s.top, updated: ago(minutes), ...more } })
  const items = { ...pin("new", 5), ...pin("old", 300, { directory: "/elsewhere", sessionID: "lead" }), ...pin("stop", 90, { kind: "blocks", directory: join(s.top, "deep") }), ...pin("ticked", 1),
    ...pin("other", 1, { directory: `${s.top}-2` }), ...pin("fyi", 1, { kind: "news" }), ...pin("shop.question-3", 2, { messageID: "kit-1", sessionID: "kit" }) }
  put(join(dir, "items.json"), { v: 1, items }), put(join(dir, "checks.json"), { v: 1, checks: { ticked: { at: NOW, kind: "waits on you", text: "do ticked" } } })
  const world = { ...WORLD(), top: s.top }, press = async (key) => { const { seen, now } = fake(world, () => key); await now.open(); return seen }
  world.chats.push(chat("lead", {}, { agent: "coordinator" }))
  const all = ["work stops: do stop # /todo, 12:30", "do new # /todo, 13:55", "do old # /todo, 09:00"]
  rmSync(join(s.kit, ".work/kit/now.json"))
  const seen = await press("pin:new")
  assert.deepEqual([rows(seen, "ON YOU (4)"), seen.went], [[all[0], "do shop.question-3 # /todo, 13:58", ...all.slice(1)], [{ type: "session", sessionID: "ses_c" }]]) // no file of the kit: its pin is all there is
  assert.deepEqual((await press("pin:shop.question-3")).alerts, ["do shop.question-3"])
  s.write({ at: iso(NOW), waits: [{ key: "question:3", text: "Question 3" }], questions: [QUESTION] })
  assert.deepEqual(rows(await press(), "ON YOU (4)").filter((x) => x.includes("/todo")), all)
  put(join(dir, "items.json"), "{half")
  assert.deepEqual(rows(await press(), "ON YOU").at(-1), "maybe more: the list of /todo cannot be read")
  rmSync(dir, { recursive: true })
  assert.deepEqual(rows(await press(), "ON YOU (1)").filter((x) => /todo/.test(x)), [])
})

test("where a link leads, and what shows it: only a page is opened, nothing else can be started", () => {
  const top = join(HOME, "x"), inside = (...p) => join(top, ...p)
  for (const [to, want] of [
    ["https://x.test/a/b?c=1", { folder: "https://x.test/a/", web: "https://x.test/a/b?c=1" }], ["docs/a.md#part", { folder: inside("docs"), path: inside("docs", "a.md") }],
    ["docs/a.md:12", { folder: inside("docs"), path: inside("docs", "a.md") }], [String(pathToFileURL(inside("a b.md"))), { folder: top, path: inside("a b.md") }],
    ["file://server/share/a.md", null], ["\\\\server\\share\\a.md", null], ["//server/share/a.md", null], ["javascript:alert(1)", null], ["mailto:x@example.com", null], ["%E0%A4%A", null],
  ]) assert.deepEqual(place(to, top), want, to)
  const at = inside("run", "me.html"), run = (name) => inside("run", name)
  for (const name of ["me.html", "me.bat", "me.command", "a.app/Contents/x"]) put(run(name), "x")
  mkdirSync(run("folder.txt"))
  symlinkSync(run("a.app"), run("app.txt"), "junction")
  const selected = (p) => ["explorer.exe", [`/select,"${p}"`]]
  if (process.platform !== "win32") symlinkSync(run("me.command"), run("cmd.txt"))
  for (const [open, system, want] of [
    [{ path: at }, "win32", ["explorer.exe", [`"${at}"`]]], [{ path: run("me.bat") }, "win32", selected(run("me.bat"))],
    [{ path: run("folder.txt") }, "win32", selected(run("folder.txt"))], [{ path: run("app.txt") }, "win32", selected(run("app.txt"))],
    [{ path: run("gone.html") }, "win32", selected(run("gone.html"))], [{ path: run('a" b.bat') }, "win32", selected(run("a b.bat"))],
    [{ web: "https://x.test/" }, "win32", ["rundll32.exe", ["url.dll,FileProtocolHandler", "https://x.test/"]]],
    [{ path: at }, "darwin", ["open", [at]]], [{ path: run("me.command") }, "darwin", ["open", ["-R", run("me.command")]]],
    [{ path: run("a.app/Contents") }, "darwin", ["open", ["-R", run("a.app/Contents")]]], [{ path: run("app.txt") }, "darwin", ["open", ["-R", run("app.txt")]]],
    ...(process.platform === "win32" ? [] : [[{ path: run("cmd.txt") }, "darwin", ["open", ["-R", run("cmd.txt")]]]]),
    [{ path: run("me.command") }, "linux", ["xdg-open", [inside("run")]]], [{ web: "https://x.test/" }, "linux", ["xdg-open", ["https://x.test/"]]],
  ]) { const [program, args] = shows(open, system, { SystemRoot: "C:\\W" }); assert.deepEqual([basename(program), args], want) }
  assert.equal(shows({ path: at }, "win32")[2].windowsVerbatimArguments, true) // quoted once more, Explorer would read another name
  assert.deepEqual(linksIn("[a](<x y>) [b](c) ![pic](p.png) [n]\n(z)").map((l) => l.to), ["c", "p.png"])
  assert.deepEqual(toOpen([{ name: "a", to: "https://x.test/", at: 1, base: "" }, { name: "b", to: "https://x.test/", at: 2, base: "" }], NOW).map((r) => r.title), ["b"])
  assert.equal(basename(at), "me.html")
})

test("a link of the file system that leads to another computer: nobody asks that computer, and no row stands there", (t) => {
  const top = join(HOME, "far"), at = (...p) => join(top, ...p), asked = []
  put(at("real", "a.md"), "x"); symlinkSync(at("real"), at("here"), "junction")
  try { symlinkSync("\\\\far.invalid\\share", at("away"), "dir"); symlinkSync("//far.invalid/share/a.md", at("one.md"), "file"); symlinkSync("away", at("two"), "dir") }
  catch { return t.skip("this Windows lets no program make a link") }
  const names = ["away/a.md", "one.md", "two/x/a.md", "here/a.md"], rows = names.flatMap((to) => toOpen([{ name: to, to, at: 1, base: top }], NOW, (p) => { asked.push(p); return { mtimeMs: 1 } }))
  assert.deepEqual([rows.map((r) => r.title), asked], [["here/a.md"], [at("here", "a.md")]])
  const f = { waits: [{ key: "question:3", text: "" }], questions: [{ ...QUESTION, open: "one.md" }] }
  assert.equal(onYou(f, NOW, top)[0].some((r) => r.open), false)
  symlinkSync("loop", at("loop"), "junction")
  assert.deepEqual([near({ path: at("loop", "a.md") }), near(null), near({ web: "https://x.test/" })], [null, null, { web: "https://x.test/" }])
})

test("on macOS a page with a mark that starts a program is shown in its folder, not opened", { skip: process.platform !== "darwin" }, () => {
  for (const [name, mark] of [["plain.txt", ""], ["alias.txt", "com.apple.FinderInfo"], ["with.txt", "com.apple.LaunchServices.OpenWith"], ["other.txt", "com.apple.quarantine"]]) {
    const path = put(join(HOME, "marks", name), "x")
    if (mark) execFileSync("/usr/bin/xattr", ["-wx", mark, `616c6973${"00".repeat(28)}`, path])
    assert.equal(shows({ path }, "darwin")[1][0], /alias|with/.test(name) ? "-R" : path, name)
  }
})
