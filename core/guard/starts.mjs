// starts: may this call of the tool `subagent` begin? The table of roles, the owner's words and the records are read by the
// kit's own code, `kit roles start` (`roles/start.py`); this hands the call over and gives back its refusal. A start that
// cannot be looked at is refused: it would run by nobody's rules.
// What it says of a start that may begin, the owner's word it rests on, goes under the child's text (`shown` reads it again), and
// the goal of all the work, which it prints behind `GOAL` (`MARK` in `roles/goal.py`), on top of it.
import { fileURLToPath } from "node:url"
import { launch } from "./program.mjs"

const KIT = fileURLToPath(new URL("../kit.py", import.meta.url)), LIMIT_MS = 60000
const SHOWN = "\n\n## Shown by the guard: what this start rests on\nWhether it was a yes, to this step, and still holds, is for you to judge. If not: stop, and say so.\n\n"
export const shown = (input) => { const [, ...rest] = String(input?.prompt ?? "").split(SHOWN); return rest.length ? (SHOWN + rest.at(-1)).trim() : "" }
const GOAL = "\n== the goal, for the top of the order ==\n"
const gate = (why, fix) => `gate: ${why}; fix: ${fix}`

const PYTHON = process.platform === "win32" ? "python" : "python3"

function ask(args, { cwd, input = "" }, { python = PYTHON, kit = KIT } = {}) {  // `kit <args>`: { code, word: what it prints, said: what it says beside that }, or { code: null, said: why it did not run }
  return new Promise((done) => {
    let said = "", word = ""
    const child = launch(python, ["-I", "-X", "utf8", kit, ...args], { cwd, timeout: LIMIT_MS, stdio: ["pipe", "pipe", "pipe"] })
    child.on("error", (x) => done({ code: null, said: x.message, word }))
    child.stderr.setEncoding("utf8").on("data", (x) => { said += x })
    child.stdout.setEncoding("utf8").on("data", (x) => { word += x })
    child.stdin.on("error", () => {})  // it ended before it read: `close` tells
    child.on("close", (code) => done({ code: code ?? "no code", said, word }))
    child.stdin.end(input)
  })
}

const lastGate = (said) => said.split("\n").map((x) => x.trim()).filter(Boolean).findLast((x) => x.startsWith("gate: "))

export async function live(name, cwd, how) {  // "" when the owner said that the coordinator may set up this machine, or why not
  const { code, said } = await ask(["owner", "live", name], { cwd }, how)
  return code === 0 ? "" : lastGate(said) ?? gate(`whether the owner lets you set up ${name} could not be looked at`, "kit status")
}

export async function start(table, { agent, input, session, dir }, how) {
  const role = String(input.agent ?? input.subagent_type ?? ""), of = (name) => Object.hasOwn(table.roles ?? {}, name) && table.roles[name]
  if (!table.broken && !of(role) && (!of(agent) || of(agent).chat)) return ""  // the owner's own chat, an agent of their own
  const call = { by: agent, session, role, title: String(input.description ?? ""), text: String(input.prompt ?? ""), resumes: input.sessionID ?? input.task_id ?? null }
  const no = (why) => gate(`this start could not be looked at (${why})`, "start it again; still so: what `helper` was to read, read yourself; leave any other job undone, and tell the owner")
  const { code, said, word } = await ask(["roles", "start"], { cwd: dir, input: JSON.stringify(call) }, how)
  if (code === null) return no(said)
  if (code === 0) {
    if (said.trim()) console.error(`[starts] ${said.trim()}`)
    const [rests, ...more] = word.replaceAll("\r\n", "\n").split(GOAL), goal = more.join(GOAL)
    if (word.trim()) input.prompt = (goal && `${goal.trim()}\n\n`) + call.text + (rests.trim() && SHOWN + rests.trim())
    return ""
  }
  const why = lastGate(said)
  return why && (code === 1 || code === 3) ? why : no((why ?? said.split("\n").map((x) => x.trim()).filter(Boolean).at(-1) ?? `it ended with ${code}`).slice(0, 300))
}
