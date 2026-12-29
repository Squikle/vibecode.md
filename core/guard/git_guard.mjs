// git_guard: every git and delete rule for one shell call, in order: deletes, the permit and git's hooks, `main`, the
// role's git sets. No engine in here: `git-guard.js` hands it the call and throws what comes back.
import { existsSync, readFileSync } from "node:fs"
import { join, resolve } from "node:path"
import { calls, commits, deleteRefusal, given, hooksOff, kitSets, mayGit, onDisk, plainPush, refusal, shown } from "./git_argv.mjs"
import { lanes } from "./lane.mjs"
import { install, PERMIT } from "./main_hook.mjs"
import { mainRefusal } from "./main_rule.mjs"
import { once, patient } from "./patient.mjs"
import { branchOf, hostOf } from "./root.mjs"

const ALL = { sets: ["discard", "delete", "hooks", "history", "push"], pushAllow: [], pushAt: [], deletes: true, main: [],
  ffOnly: true, ownLane: false }
const POLICY = /roles\.json|roles\.py|gate_coord\.py/i  // the coordinator's own policy files

const STRICT = { git_argv: ALL.sets, delete_guard: true, main_commit: [], main_merge_ff_only: true }  // as in `roles.py`
const OPEN = ["model", "effort", "color", "deny", "may_spawn", "his", "kinds"]  // what a project may say of a role
const OWN = ["edit", "when", "gives"]  // and of its own ones
const TOOLS = ["browser", "edit", "glob", "grep", "question", "read", "shell", "webfetch", "websearch"]

const plain = (x) => !!x && typeof x === "object" && !Array.isArray(x)

function laid(reg, kit) {
  // a project's `.kit/kit.json` over the kit's table: it adds a ban, or a role with the strictest rules. What `roles.py`
  // (`_opens`, `_shape`) refuses of what a guard reads is refused here too, so the two never disagree on a rule
  const roles = Object.fromEntries(Object.entries(reg.roles).map(([n, r]) => [n, { ...r, agent: r.agent ?? STRICT }]))
  const no = (name, why) => { throw new Error(`role ${name}: ${why}`) }
  if (!plain(kit) || !plain(kit.roles === undefined ? {} : kit.roles)) throw new Error("it, or its `roles`, is no object")
  for (const [name, r] of Object.entries(kit.roles ?? {})) {
    const kits = Object.hasOwn(roles, name) ? roles[name] : null, { agent: _, deny = [], ...rest } = plain(r) ? r : no(name, "is no object")
    if (kits?.agent.owner_chat) no(name, "is the owner's own chat, a project sets nothing there")
    if (!kits && (!/^[a-z][a-z0-9-]{0,39}$/.test(name) || name === "constructor")) no(name, "a name is small letters, digits and `-`")
    const odd = [...("agent" in r ? ["agent"] : []), ...Object.keys(rest).filter((k) => !OPEN.includes(k) && (kits || !OWN.includes(k)))]
    if (odd.length) no(name, `a project cannot set ${odd.join(", ")}`)
    const says = (v) => typeof v === "string" && !!v.trim(), cases = (d) => !("but" in d) || (Array.isArray(d.but) && d.but.length > 0 && d.but.every(says))
    const ban = (d) => TOOLS.includes(d) || (plain(d) && /^(but,)?shell,why$/.test(Object.keys(d).sort().join()) && says(d.shell) && says(d.why) && cases(d))
    if (!Array.isArray(deny) || !deny.every(ban)) no(name, "`deny` holds tools and `{\"shell\", \"why\"}`")
    const kinds = rest.kinds ?? kits?.kinds ?? {}
    if (!plain(kinds) || Object.keys(kinds).some((k) => !/^[a-z][a-z0-9]{0,19}$/.test(k) || k === "other")) no(name, "a kind is small letters and digits")
    roles[name] = { ...(kits ? { ...kits, deny: [...(kits.deny ?? []), ...deny] } : { deny, agent: STRICT }), kinds }
  }
  const at = docsFolder(kit.docs_folder), out = {}
  for (const [name, r] of Object.entries(roles)) {
    const main = r.agent.main_commit?.flatMap((x) => (x !== "docs/" ? [x] : at.startsWith(".work/") ? [] : [`${at}/`]))
    out[name] = { ...r, agent: { ...r.agent, ...(main ? { main_commit: main } : {}) } }
    // a kind is the same role on another model
    for (const kind of Object.keys(r.kinds ?? {})) {
      if (Object.hasOwn(roles, `${name}-${kind}`)) no(`${name}-${kind}`, "a role has this name already")
      out[`${name}-${kind}`] = { ...out[name], kind_of: name }
    }
  }
  return { ...reg, roles: out }
}

export function docsFolder(said = "docs/") {  // where this project keeps its docs, read as `_docs_in` of `common.py` does
  const raw = typeof said === "string" ? said.split(/[\\/]/) : [""], parts = raw.filter((x) => x && x !== ".")
  const names = parts.map((x) => x.replace(/[. ]+$/, "").toLowerCase()), two = names.slice(0, 2).join("/")
  if (!raw[0] || !parts.length || parts[0][0] === "~" || parts.join("").includes(":") || names.some((x) => !x || x === ".git")
    || [".kit", ".opencode"].includes(names[0]) || ["tools", ".work", "tools/kit", ".work/kit"].includes(two))
    throw new Error("`docs_folder` is no folder inside the project that docs may stand in")
  return [names[0] === ".work" ? ".work" : parts[0], ...parts.slice(1)].join("/")
}

export function guarded(file, kitFile = "") {
  // {roles: {agent: {sets, pushAllow, pushAt, deletes, main, ffOnly, ownLane, chat, reviews, kit, looks, deny, base}}, broken, own}. A table that cannot be
  // read closes: `broken` says why, and every agent gets every rule. `own`: the file its owner edits: a project's
  // `.kit/kit.json` (the kit's copy is not its own to change), `roles.json` in the kit itself
  const own = /[\\/]core[\\/]roles[\\/]roles\.json$/.test(file) ? "core/roles/roles.json" : ".kit/kit.json"
  let reading = "roles.json"
  try {
    let kit = {}
    reading = ".kit/kit.json"
    if (kitFile) try { kit = JSON.parse(readFileSync(kitFile, "utf8")) ?? {} } catch (x) { if (x.code !== "ENOENT") throw x }
    reading = "roles.json"
    const table = JSON.parse(readFileSync(file, "utf8"))
    laid(table, {})
    reading = ".kit/kit.json"
    const reg = laid(table, kit), sets = kitSets(reg), roles = {}
    reading = "roles.json"
    for (const [name, { agent = {}, reviews, kit, edit, deny, kind_of: base = name } = {}] of Object.entries(reg.roles)) {
      roles[name] = { sets: [], pushAllow: [], pushAt: [], ...sets[name], deletes: !!agent.delete_guard,
        main: agent.main_commit ?? null, ffOnly: !!agent.main_merge_ff_only, ownLane: !!agent.own_lane,
        chat: !!agent.owner_chat, reviews: !!reviews, kit, looks: !!kit && edit?.length === 0, base, deny: (deny ?? []).filter((d) => d?.shell) }
    }
    if (!Object.values(roles).some((r) => r.ffOnly)) throw new Error("no role in it has main_merge_ff_only")
    return { roles, broken: "", own }
  } catch (x) {
    return { roles: {}, own, broken: `${reading} could not be read (${x?.message ?? x}), so every rule holds for every ` +
      `role; fix: ${reading === ".kit/kit.json" ? "the coordinator runs `kit settings back`, then the owner restarts OpenCode by `opencode service restart`; if either does not help, " : ""}the owner puts ${reading} right` }
  }
}

export const LEFT_OUT = "main hook not installed: "
export function start(root) {  // main's own hooks, put back at each start; "" or one line to log (`LEFT_OUT`: try again)
  try {
    if (branchOf(root) !== "main") return ""  // a lane shares the hooks folder: it would write its own version there
    const host = hostOf(root), said = [install(root, undefined, !!host)], kit = join(root, ".kit/kit.json")
    const mails = host && existsSync(kit) && JSON.parse(readFileSync(kit, "utf8").replace(/^\uFEFF/, "")).mails
    if (mails && mails !== "any") said.push(install(host, ["pre-push"]))  // what goes out is the project's, not the hidden folder's
    // `branchOf` has read `main` here, so "not a repository" is a git that could not look
    const news = said.filter((s) => s !== "current")
    return news.length ? `${news.some((s) => s.startsWith("not ")) ? LEFT_OUT : "main hook: "}${news.join("; in the project: ")}` : ""
  } catch (x) {
    return LEFT_OUT + (x?.message ?? x)
  }
}

const SETS_PERMIT = new RegExp(`\\b${PERMIT}(['"]\\]?\\s*[=,:]|\\}?\\s*[=,])|(^|[^\${\\w])env:${PERMIT}\\b|\\bsetx\\s+${PERMIT}\\b`, "i")

// the owner's yes (2026-12-22): in his own chat the permit may stand in front of a hand merge or commit on `main`
const PERMITTED = new RegExp(`^\\s*(\\$env:${PERMIT}\\s*=\\s*(['"]?)1\\2\\s*;|export\\s+${PERMIT}=1\\s*(;|&&)|${PERMIT}=1\\s)`, "i")

function behindPermit(command) {  // the calls behind it, or "" when one is no `git merge` or `git commit`: it holds for each
  const rest = command.replace(PERMITTED, ""), others = []
  if (rest === command || SETS_PERMIT.test(rest)) return ""
  const git = calls(rest, 0, undefined, others), cs = commits(rest)
  return git.length && !others.length && cs.length + cs.merges.filter((m) => !m.pull).length === git.length ? rest : ""
}

export async function judge(table, root, call) {
  // "" or why this shell call is refused. `call`: {agent, command, workdir, session, dir: the session's folder, async,
  // chat: is this a chat of the owner's own, async, push: may this one go out, async (`push.mjs`)}. An entry with
  // `owner_chat` holds in such a chat only. A push that may go leaves in `call.runs` what is to run in its place
  const { agent } = call
  const named = !table.broken && Object.hasOwn(table.roles, agent)
  const role = named ? table.roles[agent] : ALL, child = !!role.chat && !(await call.chat?.())
  const why = await read(child ? ALL : role, root, call, table.own)
  if (why && table.broken) return `${why} (${table.broken})`
  if (why && child) return `${why} (role \`${agent}\` has its own rules in the owner's chat only; as another session's ` +
    "child every rule holds; fix: the owner asks for it in their own `build` chat)"
  return why && !named ? `${why} (role \`${agent}\` is in no role table, so every rule holds; ` + (table.own === ".kit/kit.json"
    ? "a role that `.kit/kit.json` adds gets the same; fix: a role of the kit does it, or the owner)"
    : `fix: the owner names it under \`roles\` in \`${table.own}\`)`) : why
}

async function read(g, root, call, file) {
  const { agent, command: typed, workdir, session, dir } = call
  let command = shown(typed)  // quoted words that are only printed or searched for are no command
  if (g.chat) command = behindPermit(command) || command
  const bare = command.replace(/[`^\\'"]/g, "")
  const at = resolve(await dir(), given(workdir ?? "."))
  const trees = once(() => lanes({ root, role: g.base ?? agent, ownLane: g.ownLane, session }))
  if (g.deletes) {
    try {
      const why = await patient(() => deleteRefusal(command, { dirs: [at], place: (...a) => trees().place(...a),
        tree: (...a) => trees().tree(...a), plain: g.chat ? (...a) => trees().plain(...a) : undefined }))
      if (why) return why
    } catch (x) {
      return `delete-guard: this call could not be read (${x?.message ?? x}): split it into plain commands`
    }
  }
  // a TAB or a `\`-newline splits words where a glob over the text sees none
  if (agent === "coordinator" && /\t|\\\r?\n/.test(command) && POLICY.test(command))
    return "git-guard: a TAB or a `\\`-newline beside the coordinator's own policy files: use spaces"
  // main_hook.mjs's permit, and git config moved by the environment (a `core.hooksPath` that skips the hooks:
  // `GIT_CONFIG_GLOBAL` or a moved `HOME`), with or without a git call in the same line; reading either passes
  if (SETS_PERMIT.test(command) || SETS_PERMIT.test(bare))
    return `main-guard: ${PERMIT} is set by \`kit merge\` and \`kit gate ship\` in their own process, or by ` +
      "the owner, never by an agent's shell call" + (g.chat ? "; in this chat it passes as the first word of a call " +
      "that holds only `git merge` and `git commit`" : "")
  // run in git's own folder (`workdir`, the session's folder) its bare names are git's files: read as after a `cd` there
  const off = hooksOff(/(^|[\\/])\.git([\\/]|$)/i.test(at) ? `cd '${at.replace(/'/g, "''")}'; ${command}` : command)
  if (off) return off
  if (!mayGit(command)) return ""
  const push = g.base === "coordinator" && call.push && plainPush(typed)
  if (push && await call.chat?.()) {
    const said = await call.push({ chat: session, dir: resolve(at, onDisk(push.at || ".") ?? push.at), from: push.from, to: push.to })
    call.runs = said.command
    return said.why ?? ""
  }
  if (g.main) {
    try {
      const cs = commits(command)
      const why = cs.length || cs.merges.length || cs.moves.length ? await patient(() => mainRefusal(command, g.main, at, g.ffOnly)) : ""
      if (why) return why
    } catch (x) {
      return `main-guard: this commit could not be read (${x?.message ?? x}): split it into plain commands`
    }
  }
  if (!g.sets.length) return ""
  try {  // a shell run in another folder is outside this project's repository
    return await patient(() => refusal(command, g.sets, { pushAllow: g.pushAllow, pushAt: g.pushAt, table: file, chat: g.chat, dirs: [at],
      moved: Boolean(workdir) && resolve(root, given(workdir)) !== resolve(root), own: (d) => trees().own(d) }))
  } catch (x) {
    return `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
  }
}
