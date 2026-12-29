// waits: no guard. A turn whose provider is closed waits here and goes on by itself, in every chat of the project.
// OpenCode asks the hook `retry` before it gives a turn up. While the hook holds its answer the chat is at work: the tick
// reminds nobody and stops nothing, Stop ends the wait, and after a restart the turn asks again and waits again. Only the
// answer "ask again" is given, never another model. A fault that fits no line here is left as OpenCode has it.
// One file for each chat, `.work/kit/waits/<chat>.json`, says who waits for what until when: `kit waits` reads them.
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { mainTree, root as rootOf } from "./root.mjs"

const HOUR = 60 // minutes
// The gaps in minutes. OpenCode asks the hook at most 10 times in one turn; null: its own gap, if it has one.
const GAPS = {
  limit: [10, 30, HOUR, HOUR, HOUR, HOUR, HOUR, HOUR, HOUR, HOUR], // only where nobody says when it ends
  busy: [null, null, null, null, 2, 5, 10, 20, 30, HOUR],
  away: [1, 2, 5, 10, 15, 30, 30, 30, HOUR, HOUR],
}
const ENDS = ["signed-out", "no-credit", "cap", "model-gone"] // waiting mends none of them
const FAR = 8 * 24 * HOUR * 60e3 // the longest reset there is, a week, and a day for a clock that is off
const SPEED = 15 * 60e3 // a provider that is only too busy asks for no longer wait; OpenCode cuts a longer one to that
// A used-up limit is waited for only when a window of the plan is proved: its reset costs nothing. PLAN: such a window in words, as
// the program `claude` 2.1.317 names them. MONEY beside it takes the proof away. Everything else that is a quota ends and says so:
// a chat that stands still costs a message, one that goes on by itself may cost money nobody agreed to.
const PLAN = /\b(5|five)[- ]hour\b|\breached for 5 hours|\bseven day|\bweekly|\bsession limit|hit your (opus|sonnet|fable) limit/i
const MONEY = /\bcredits?\b|\bbudget\b|\bspend(ing)?\b|\boverage\b(?! included)|\bbilling\b|\bbalance\b|\bfunds\b|\bpayment\b|\bmonthly\b|(extra|out of) usage|usage limit is set to|usage allocation|contact your admin/i
const CREDIT = /credit balance|more credits|add credits|exceeded your current quota|insufficient (account )?(credits?|funds|balance)|requires? usage credits|usage credits required|payment required|\binvoice\b|\brecharge\b/i // no window opens these
const LIMIT = /\b(hit|reached) your .*limit|(usage|subscription) limit reached/i // in mere words
// A 429 of `claude` is a quota for OpenCode, whatever it was. Only speed: its own words, or the API's "rate limit". Behind its bare
// "Request rejected (429)" the API's message follows, and that can be a cap on money; behind "(not your usage limit)" as well.
const SPEEDY = /request rejected \(429\)( · this may be a temporary capacity issue.*)?$|temporarily limiting requests(?! \(not your usage limit\)[^]*usage limit)|experiencing high load|\brate limit/i
// A quota that OpenCode takes for speed or for a fault of the server, because in a stream it has no 429.
const QUOTA = /\busage limit|\bquota exceeded|package has expired|plan does not yet include/i
const BUSY = /overloaded|high (load|demand)|returned HTTP 5\d\d|at capacity|server-side issue|server error mid-response/i
const AWAY = /can't reach the API server|unable to connect to API|connection (dropped|refused|lost)|connection to the API was lost|no internet route|connect through your proxy|request timed out|temporary network issue|response stalled|computer went to sleep|response never arrived|did not start within \d+ seconds/i
const SIGN_IN = /OAuth session expired|OAuth token revoked|claude auth login|not logged in|invalid (api key|auth token)|authentication required/i

/** The milliseconds a provider names, or undefined where they cannot be: OpenCode hands on up to 285,000 years. */
const near = (ms) => typeof ms === "number" && ms >= 0 && ms <= FAR ? ms : undefined
/** What the provider answered, as OpenCode hands it on. */
const answer = (response) => {
  try { return JSON.parse(response.body) ?? {} } catch { return {} }
}
/** How long until a used-up limit opens again, by a field. ChatGPT names it only in its answer. */
const opens = ({ retryAfterMs, response }) => {
  const { resets_in_seconds: seconds } = answer(response).error ?? {}
  return near(retryAfterMs) ?? near(typeof seconds === "number" ? 1000 * seconds : undefined)
}
/** ChatGPT's 5 hours or week by its older sign-in. Its spend limit comes with the same type and a `code` of its own. */
const chatgpt = ({ type, code, plan_type, limit_window_minutes: window }) =>
  type === "usage_limit_reached" && (code ?? type) === type && !!plan_type && window > 0 && window <= 7 * 24 * HOUR
const bare = (text) => text.replace(/https?:\/\/\S+|(?<![\w.-])[\w.-]+\.[a-z]{2,}\/\S*/gi, "") // an address says "billing" where no sentence does

/** What kind of fault it is, or "". Type and fields count first; Claude sends most of its own as mere words. */
export function kind({ type = "", status, message = "", retryAfterMs, response }) {
  const text = bare(message), says = (words) => words.test(text), nameless = type === "provider.unknown" || type === "unknown"
  if (/^provider\.(go|free|chatgpt)-limit$/.test(type)) return "limit" // OpenCode's own names for a window of a plan
  if (says(CREDIT)) return "no-credit"
  if (says(/disabled for your org/i)) return "" // it ends by itself, and credit does not mend it
  if (type === "provider.transport") return says(/certificate/i) ? "" : "away"
  if (type === "provider.invalid-request") return status === 404 && says(/model/i) ? "model-gone" : ""

  const free = opens({ retryAfterMs, response }), said = answer(response), window = String(said.rateLimitType ?? ""), speed = type === "provider.rate-limit"
  const quota = type === "provider.quota" || status === 402 || ((speed || type === "provider.internal") && says(QUOTA))
  const plan = /^(five_hour|seven_day)/.test(window) || chatgpt(said.error ?? {}) // also `seven_day_overage_included`: the plan's own week for one model, free
  const money = window === "overage" || /^provider\.(budget|chatgpt-workspace)-limit$/.test(type) || says(MONEY) || (speed && MONEY.test(bare(String(response?.body ?? ""))))
  if (quota && status !== 402 && !money && !(retryAfterMs > SPEED) && says(SPEEDY)) return "busy"
  if (money || quota || (nameless && says(LIMIT))) {
    if (money ? plan && free !== undefined : plan || says(PLAN)) return "limit"
    return says(/\bout of\b/i) ? "no-credit" : "cap"
  }
  if (speed) return free > SPEED ? "limit" : "busy"
  if (type === "provider.internal") return "busy"
  if (type === "provider.auth") return "signed-out"
  if (!nameless) return ""
  if (says(SPEEDY) || says(BUSY)) return "busy"
  if (says(AWAY)) return says(/certificate|SSL error/i) ? "" : "away"
  if (says(SIGN_IN)) return "signed-out"
  return says(/\bmodel\b.*(is not available|does not exist|may not exist)/i) ? "model-gone" : ""
}

/** When a used-up limit ends: what the provider says in a field, else the time in its words; 0 where neither can be. */
export function reset({ message = "", retryAfterMs, response }, now) {
  const left = opens({ retryAfterMs, response }) ?? near(Date.parse(/Resets at (\d{4}-\d\d-\d\dT\S+Z)/.exec(message)?.[1] ?? "") - now)
  return left === undefined ? 0 : now + left
}

const read = (file) => {
  try { return JSON.parse(readFileSync(file, "utf8")) } catch { return null }
}
const SLEPT = 60e3 // a look that took this long: the machine slept, and the places are given anew
const OVER = 5 * 60e3 // an end this long past, with no new one written: nobody waits there any more, as `branch/steps.py` has it
const nap = (ms) => new Promise((done) => setTimeout(done, ms))

export const plugin = ({ root = rootOf(), minute = 60e3, apart = 5e3, look = 500 } = {}) => ({
  id: "waits",
  async setup(ctx) {
    let dir = "" // no repository: no place for the records, and all is as without this file
    try { if (root) dir = join(mainTree(root), ".work", "kit", "waits") } catch {}
    const asking = new Set()
    const at = (chat) => join(dir, `${chat}.json`), go = (chat) => join(dir, `${chat}.go`)
    const drop = (file) => { try { rmSync(file, { force: true }) } catch {} }
    const note = (rec) => { // without the file it still waits, only nobody sees why
      try {
        mkdirSync(dir, { recursive: true })
        writeFileSync(at(rec.chat), JSON.stringify(rec))
      } catch (x) { console.error(`[waits] ${x?.message ?? x}`) }
    }
    /** The records of the other chats that met this provider's wall. */
    const others = (me) => {
      try {
        return readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => read(join(dir, f))).filter((r) => r?.case === "limit" && r.provider === me.provider && r.chat !== me.chat)
      } catch { return [] }
    }
    /** How many of them met it before this one and still waited at `then`: they go first, one after the other. Not "still wait now": on a
     *  full machine an end passes while the others count, and one that slept has the ends of those that did not wake up yet behind it. */
    const before = (me, then) => others(me).filter((r) => r.until > then && (r.since - me.since || (r.chat < me.chat ? -1 : 1)) < 0).length
    /** When the next one may go: a machine that stood still has several due at the same moment. */
    const free = (me) => Math.max(0, ...others(me).filter((r) => r.went && r.until <= Date.now()).map((r) => r.until)) + apart

    try { // after a restart, or a new copy of this file: those that waited ask again, and keep since when. A file whose end is long over was left by a turn that ended
      for (const file of readdirSync(dir)) if (file.endsWith(".json") && read(join(dir, file))?.until > Date.now() - OVER) asking.add(file.slice(0, -5))
    } catch {}

    await ctx.session.hook("experimental.model.resolve", async (e) => {
      // Asked before each call to a model. A record of an earlier turn is old then; that of this wait stays until its answer.
      if (dir && e.kind === "primary" && !asking.delete(e.sessionID)) drop(at(e.sessionID))
    })
    const hold = async (e) => {
      const what = kind(e.error), chat = e.sessionID, now = Date.now(), own = e.decision
      if (!what || !dir) return
      const old = read(at(chat)), rec = { chat, provider: e.model.providerID, model: e.model.id, case: what,
        says: e.error.message, since: old?.case === what ? old.since : now, until: null }
      if (ENDS.includes(what)) {
        e.decision = { retry: false }
        return note(rec)
      }
      const gap = GAPS[what][e.attempt - 2], ends = what === "limit" ? reset(e.error, now) : 0
      const least = 0.1 * 2 ** e.attempt * minute // 24 s, 48 s, ...: a wall that still stands at its own end must not use up all tries
      asking.add(chat)
      if (!ends && own.retry && (gap === null || gap === undefined || /Check the network connection/.test(rec.says)))
        return note({ ...rec, until: now + own.delay }) // its own gaps are short here, for a lost network an hour long
      note({ ...rec, until: rec.until = ends ? Math.max(ends, now + least) : now + Math.max(gap ? gap * minute : least, near(e.error.retryAfterMs) ?? 0) })
      drop(go(chat))
      let stopped = false
      ctx.session.wait({ sessionID: chat }).then(() => { stopped = true }, () => {}) // ends when somebody presses Stop
      const queue = async (from, then) => {
        note({ ...rec, until: rec.until = from })
        await nap(look) // eight that meet the wall, or wake up, at once have all written their file by now
        note({ ...rec, until: rec.until += before(rec, then) * apart })
      }
      let seen = now
      if (ends) await queue(rec.until, now)
      while (true) {
        const last = seen
        seen = Date.now()
        if (ends && seen - last > SLEPT && seen > ends) await queue(seen + apart, last) // slept over the reset: the places count from now
        if (stopped || existsSync(go(chat))) break
        if (Date.now() >= rec.until) {
          const next = ends ? free(rec) : 0
          if (Date.now() >= next) break
          note({ ...rec, until: rec.until = next })
        }
        await nap(look)
      }
      drop(go(chat))
      if (stopped) return asking.delete(chat), drop(at(chat))
      note({ ...rec, until: Date.now(), went: true }) // it asks now; stays until there is an answer, or as the reason why it ended
      e.decision = { retry: true, delay: 0 }
    }
    await ctx.session.hook("retry", async (e) => {
      try { await hold(e) } catch (x) { // a throw here would end a turn that OpenCode itself asks again
        console.error(`[waits] ${x?.message ?? x}`)
        asking.delete(e?.sessionID)
        if (dir && e?.sessionID) drop(at(e.sessionID))
      }
    })
  },
})

export default plugin()
