// patient: a guard asks git in the middle of its reading, and OpenCode has one thread for every chat: as long as that waits for git, all of them
// stand still, and a server that gives no answer for some seconds is ended by the next `opencode` command. So a reading is made again: what it
// asked is answered beside the thread, and then it starts anew with the answers. What a reading said while one was missing counts for nothing,
// and no answer is kept for the next call. Outside of `patient`, as in git's own hooks, `ask` waits on the thread.
import { run, runSync } from "./program.mjs"

class Open extends Error {}  // not answered yet
export const isOpen = (x) => x instanceof Open
let now = null  // the reading under way: it never waits, so there is one at a time

export function ask(program, args, how) {  // its output; throws on a red exit
  if (!now) return runSync(program, args, how)
  const what = JSON.stringify([program, args]), nth = (now.times.get(what) ?? 0) + 1, key = `${nth} ${what}`  // asked twice it is answered twice
  now.times.set(what, nth)
  const got = now.said.get(key)
  if (!got) {
    if (!now.open.has(what)) now.open.set(what, [key, program, args, how])  // asked again on purpose, after a failure: only once the first has its answer, never both by one
    throw new Open(`${program} was not answered yet`)
  }
  if (got.error) throw got.error
  return got.out
}

const told = new Map()  // asked, and not started yet: to start a program holds the thread as well, so calls that come together share one answer. It is never older than its question
const answer = (...asked) => {
  const key = JSON.stringify(asked)
  if (!told.has(key)) told.set(key, new Promise((done) => setImmediate(() => (told.delete(key), start(done, ...asked)))))
  return told.get(key)
}
const start = (done, program, args, how) => {
  try {
    run(program, args, how, (x, out) => done(!x ? { out } : { error: Object.assign(new Error(x.message), { signal: x.signal },  // the fields of an `execFileSync` that failed
      typeof x.code === "number" ? { status: x.code } : { status: null, code: x.killed ? "ETIMEDOUT" : x.code }) }))
  } catch (error) { done({ error }) }
}

export async function patient(read) {  // what `read` gives or throws once each of its questions has an answer. It is called again, so it may only look
  for (const said = new Map(); ;) {
    const mine = now = { said, open: new Map(), times: new Map() }
    let out, error
    try { out = read() } catch (x) { error = x } finally { now = null }
    if (!mine.open.size) {
      if (error) throw error
      return out
    }
    await Promise.all([...mine.open.values()].map(async ([key, ...asked]) => said.set(key, await answer(...asked))))
  }
}

export function once(make) {  // `make()`, kept, but not when it was made while an answer was missing
  let kept
  return () => {
    if (kept) return kept
    const got = make()
    if (!now?.open.size) kept = got
    return got
  }
}
