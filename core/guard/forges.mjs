// forges: one call of `gh` or `glab`. What only reads is named here and passes; anything else counts as a write, so also a command
// that nobody thought of, an alias or an extension. A login shown is told apart: no chat may see one, the owner's own neither.
// Checked against gh 2.105 and glab's own pages, 2026-12.

import { TAKES_NEXT } from "./git_argv.mjs"

export const FORGES = /^(gh|glab)$/
const HOSTS = { gh: "GitHub", glab: "GitLab" }

const some = (text) => new Set(text.split(" ")), ALL = true
const PR = some("view list ls status checks"), MR = some("view show list ls diff issues approvers"), CI = some("view list ls status get trace artifact lint config")
const PROJECT = { "": some("view list ls search clone contributors archive"), members: some("list") }, SHOWN = some("list ls get view")
const READS = {
  gh: {
    pr: PR, issue: some("view list ls status"), run: some("view list ls watch download"), workflow: some("view list ls"),
    release: some("view list ls download verify verify-asset"), search: ALL, status: ALL, browse: ALL, api: ALL,
    repo: { "": some("view list ls clone read-dir read-file"), autolink: SHOWN, "deploy-key": SHOWN, gitignore: SHOWN, license: SHOWN },
    gist: some("view list ls clone"), label: SHOWN, secret: some("list ls"), variable: SHOWN, cache: some("list ls"), ruleset: some("view list ls check"),
    org: some("list ls"), project: some("view list ls field-list item-list"), discussion: SHOWN, "agent-task": SHOWN, skill: some("list ls preview search"),
    auth: some("status"), config: some("get list ls"), alias: some("list ls"), extension: some("list ls search browse"), "ssh-key": SHOWN, "gpg-key": SHOWN,
    attestation: some("verify download trusted-root"), codespace: some("list ls view logs ports"),
    help: ALL, version: ALL, completion: ALL, licenses: ALL,
  },
  glab: {
    mr: MR, issue: { "": some("view show list ls"), board: some("view") }, ci: CI, pipe: CI, pipeline: CI, job: some("artifact"),
    repo: PROJECT, project: PROJECT, release: some("view list ls download"), search: ALL, api: ALL, label: SHOWN, milestone: SHOWN, iteration: SHOWN, incident: SHOWN,
    variable: new Set(), var: new Set(),  // GitLab keeps keys in them, and `get` and `list` print the values
    schedule: SHOWN, "work-items": SHOWN, runner: some("list ls jobs managers"), user: some("events"), token: some("list ls"), "ssh-key": SHOWN, "gpg-key": SHOWN,
    "deploy-key": SHOWN, securefile: some("list ls get"), auth: some("status"), config: some("get path"), alias: some("list ls"),
    changelog: some("generate"), "check-update": ALL, help: ALL, version: ALL, completion: ALL, whatsnew: ALL,
  },
}
export const HIS = "the owner does it themselves, or asks for it in their own `build` chat"  // the way past what an agent may not do

// What git may bring in from elsewhere: a branch or a tag by its name, from where the project gets its own. A server keeps each pull request beside them
// (`refs/pull/<n>/head`, GitLab `refs/merge-requests/`), git reads `pull/7/head` as that, and a number can be anybody's. The commits `kit pulls` reads
// are not in the project, so no other git command can take one in and none is judged here.
const BY_NAME = /^(refs\/(heads|tags)\/|(?!refs\/|pull\/|pull-requests\/|merge-requests\/|\*)).+/i, NUMBER = /^([0-9a-f]{40}|[0-9a-f]{64})$/i
const TAKES = /^(--(upload-pack|depth|deepen|shallow-since|shallow-exclude|refmap|jobs|negotiation-tip|server-option|filter|strategy|strategy-option)|-[^-josX]*[josX])$/

export function strangers(args, ours) {  // {why, fix} when this git call brings in what somebody outside wrote, or null. `args`: its words, `ours(from)`: does the project get its own from there
  let k = 0
  while (args[k]?.startsWith("-")) k += TAKES_NEXT.has(args[k]) ? 2 : 1
  const sub = args[k]?.toLowerCase(), pos = [], rest = args.slice(k + 1)
  for (let i = 0; i < rest.length; i++) TAKES.test(rest[i]) ? i++ : rest[i].startsWith("-") || pos.push(rest[i])
  const no = (what) => ({ why: `\`git ${sub}\` ${what} brings a stranger's commits into this project, unseen`,
    fix: "a branch or a tag of this project by its name: `git fetch origin <branch>`; a pull request: `kit pulls look <n>`, then the coordinator's `kit pulls take <n> --words \"<the owner's words>\"`; else the owner does it" })
  if (sub === "submodule" && pos[0] === "add") return no("add")
  if (!/^(fetch|pull)$/.test(sub ?? "") || pos[0] === ".") return null
  const from = (rest.includes("--multiple") ? pos : pos.slice(0, 1)).find((v) => !ours(v)), specs = rest.includes("--multiple") ? [] : pos.slice(1)
  if (from) return no(`from \`${from}\`, which is no remote this project has noted,`)
  const hit = specs.map((v) => v.replace(/^[+^]/, "").split(":")[0]).find((v) => v && (NUMBER.test(v) || !BY_NAME.test(v)))
  return hit ? no(`of \`${hit}\``) : null
}

const LOGIN = /^(token|git-credential|credential-helper|docker-helper|dpop-gen)$/  // of `auth`: each prints one, or a proof made with it
const SECRET_KEY = /token|secret|password|client_key/i  // of `config get`

function command(prog, args) {
  // {at: the words that name the command, rest: what stands behind them, reads, why: what hides it}
  const at = []
  let tree = READS[prog], k = 0
  for (; k < args.length && at.length < 3; k++) {
    const { v, dark } = args[k]
    if (dark) return { at, rest: args.slice(k), why: `${v} cannot be read here` }
    if (v.startsWith("-")) {
      if (/^(-R|--repo|--hostname)$/.test(v)) { k++; continue }
      if (/^(-R.|--(repo|hostname)=)/.test(v)) continue
      if (!at.length && /^(-v|--version|-h|--help)$/.test(v)) return { at, rest: [], reads: true }
      // nobody knows whether the next word is its value: `gh pr --x view close`
      return { at, rest: args.slice(k), why: `${v} stands before the command's own words` }
    }
    at.push(v)
    const next = tree instanceof Set ? tree.has(v) && ALL : Object.hasOwn(tree, v) && v ? tree[v] : tree[""] instanceof Set && tree[""].has(v) && ALL
    if (!next || next === ALL) return { at, rest: args.slice(k + 1), reads: !!next }
    tree = next
  }
  return { at, rest: args.slice(k), reads: true }  // `gh pr` alone lists its commands
}

function asksHelp(args, at) {  // not when it may be the value of an option: `gh pr create --title --help` creates one
  const k = args.findIndex((w) => w.v === "--help" || (w.v === "-h" && !/^(auth|config)$/.test(at[0] ?? "")))
  return k >= 0 && !(k && /^-/.test(args[k - 1].v)) && !args.slice(0, k).some((w) => w.dark || w.v === "--") && !args.some((w) => /^--help=/.test(w.v))
}

const VALUES = /^--(cache|header|hostname|jq|template|preview|input|field|raw-field|method|form|output|placeholder)$/, LETTERS = { gh: "FfHqtXp", glab: "FfHX" }
const FULL = { F: "field", f: "raw-field", H: "header", X: "method" }

function options(prog, args) {  // [[an option, its value], ..] and the plain words of an `api` call
  const got = [], loose = []
  for (let k = 0; k < args.length; k++) {
    const w = args[k], v = w.v, value = (own) => (own ? { ...w, v: own } : args[++k] ?? { v: "" })
    if (v === "--") { loose.push(...args.slice(k + 1)); break }
    if (v.startsWith("--")) {
      const i = v.indexOf("="), name = i < 0 ? v : v.slice(0, i)
      if (VALUES.test(name)) got.push([name.slice(2), i < 0 ? value() : { ...w, v: v.slice(i + 1) }])
    } else if (/^-./.test(v)) {
      const i = [...v].findIndex((c, n) => n && LETTERS[prog].includes(c))
      if (i > 0) got.push([FULL[v[i]] ?? v[i], value(v.slice(i + 1).replace(/^=/, ""))])
    } else loose.push(w)
  }
  return [got, loose]
}

function api(prog, args) {  // what an `api` call does beside reading, or ""
  const [got, loose] = options(prog, args), of = (...names) => got.filter(([name]) => names.includes(name)).map(([, w]) => w)
  const to = loose[0]?.v ?? "", fields = of("field", "raw-field"), sends = [...fields, ...of("input", "form")], methods = of("method")
  if (loose.some((w, k) => /^@/.test(w.v) || (w.dark && loose.length > 1 && (k || /^\$\w+$/.test(w.v))))) return "with options that cannot be read here"
  if (of("header").some((w) => /method-override/i.test(w.v))) return "with another method in a header"
  if (/(^|\/)graphql\/?$/i.test(to)) {  // always a POST: its text says what it does
    const query = fields.filter((w) => /^query=/.test(w.v))
    if (query.length === 1 && sends.length === fields.length && !query[0].dark && !/^query=@|\b(mutation|subscription)\b/i.test(query[0].v)) return ""
    return "on `graphql` with a mutation, or with a query that cannot be read here,"
  }
  if (methods.some((w) => w.dark || !/^(get|head)$/i.test(w.v))) return "with a method other than GET"
  return sends.length && !methods.length ? "with a field" : ""
}

export function forge(prog, args) {
  // null for a call that only reads, else {prog, at, why, fix, login}. `args`: [{v, dark: nobody can read it here}]
  const { at, rest, reads, why } = command(prog, args), name = [prog, ...at].join(" "), words = rest.map((w) => w.v)
  if (asksHelp(args, at)) return null
  const login = (what, fix) => ({ login: true, prog, at, why: `\`${name}\` ${what}`, fix })
  const HOW = `leave it out: \`${prog}\` signs in by itself, and \`${prog} auth status\` says who is signed in`
  if (at[0] === "auth" && LOGIN.test(at[1] ?? "")) return login("shows a login", HOW)
  if (at[0] === "auth" && at[1] === "status" && words.some((v) => /^(--show-token|-a*t)/.test(v))) return login("with the token shows a login", HOW)
  if (at[0] === "config" && at[1] === "get" && words.some((v) => SECRET_KEY.test(v))) return login("shows a login", HOW)
  if (prog === "glab" && ((/^var(iable)?$/.test(at[0] ?? "") && /^(get|list|ls|export)$/.test(at[1] ?? "")) || (at[0] === "api" && words.some((v) => /\/variables([/?]|$)/i.test(v)))))
    return login("shows the values of CI variables, keys among them", "the owner looks them up; a job gets them by their name")
  const does = reads && at[0] === "api" ? api(prog, rest) : ""
  if (reads && !does) return null
  if (does) return { prog, at, why: `\`${name}\` ${does} writes on ${HOSTS[prog]}`,
    fix: `read by a plain GET (\`-X GET\` when it needs a field), or ${HIS}` }
  if (why) return { prog, at, why: `\`${name}\`: ${why}, so it may be one that writes on ${HOSTS[prog]}`, fix: `write the command first and its options behind, as in \`${prog} ${prog === "gh" ? "pr" : "mr"} list -R <repo>\`` }
  if (prog === "gh" && at.join(" ") === "pr diff") return { prog, at, why: `\`${name}\` hands a stranger's change to the shell as it is, one step from this folder`,
    fix: "`kit pulls show <n>`, or `kit pulls show <n> <path>`, once `kit pulls look <n>` was there; of a branch of this project: `git diff main...<branch>`" }
  if (/^(co|(pr|mr) (checkout|co))$/.test(at.join(" "))) return { prog, at, why: `\`${name}\` puts a stranger's files into this folder, where hooks, tests and the kit run them`,
    fix: prog === "gh" ? "`kit pulls look <n>`, then `kit pulls show <n>`; to work on it the coordinator has `kit pulls take <n> --words \"<the owner's words>\"`; a branch of this project: `git switch <branch>`" : "`glab mr diff <n>`; a branch of this project: `git switch <branch>`" }
  return { prog, at, why: `\`${name}\` writes on ${HOSTS[prog]}, or is no read this guard knows`,
    fix: /^(pr|mr) (create|new)$/.test(at.join(" ")) ? `the coordinator's \`kit send\` opens it on the owner's word; or ${HIS}` : HIS }
}
