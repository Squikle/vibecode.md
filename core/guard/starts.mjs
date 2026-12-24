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

export function start(table, { agent, input, session, dir }, { python = process.platform === "win32" ? "python" : "python3", kit = KIT } = {}) {
  const role = String(input.agent ?? input.subagent_type ?? ""), of = (name) => Object.hasOwn(table.roles ?? {}, name) && table.roles[name]
  if (!table.broken && !of(role) && (!of(agent) || of(agent).chat)) return ""  // the owner's own chat, an agent of their own
  const call = { by: agent, session, role, title: String(input.description ?? ""), text: String(input.prompt ?? ""), resumes: input.sessionID ?? input.task_id ?? null }
  return new Promise((done) => {
    let said = "", word = ""
    const no = (why) => done(gate(`this start could not be looked at (${why})`, "do the job yourself, and say so to the owner"))
    const child = launch(python, ["-I", "-X", "utf8", kit, "roles", "start"], { cwd: dir, timeout: LIMIT_MS, stdio: ["pipe", "pipe", "pipe"] })
    child.on("error", (x) => no(x.message))
    child.stderr.setEncoding("utf8").on("data", (x) => { said += x })
    child.stdout.setEncoding("utf8").on("data", (x) => { word += x })
    child.stdin.on("error", () => {})  // it ended before it read: `close` tells
    child.on("close", (code) => {
      if (code === 0) {
        if (said.trim()) console.error(`[starts] ${said.trim()}`)
        const [rests, ...more] = word.replaceAll("\r\n", "\n").split(GOAL), goal = more.join(GOAL)
        if (word.trim()) input.prompt = (goal && `${goal.trim()}\n\n`) + call.text + (rests.trim() && SHOWN + rests.trim())
        return done("")
      }
      const lines = said.split("\n").map((x) => x.trim()).filter(Boolean)
      const why = lines.findLast((x) => x.startsWith("gate: "))
      return why && (code === 1 || code === 3) ? done(why) : no((why ?? lines.at(-1) ?? `it ended with ${code}`).slice(0, 300))
    })
    child.stdin.end(JSON.stringify(call))
  })
}
