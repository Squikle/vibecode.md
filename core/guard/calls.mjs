// calls: every simple call of a shell text, for `outside.mjs`, with the program it runs: behind a keyword or an assignment, behind a
// program that runs another one (`sudo -u me`, `timeout 5`, `rtk`), in a text that a shell runs, or in one piped into it.
// `git_argv.mjs` has lists of its own for the same thing (`BLOCK`, `RUNNER`, `WRAPS`), as it takes the word `git` for a call wherever
// it stands. Here a name counts only where a program can stand: `rg gh pr create` is a search. So the two lists drift; both guards
// run against the one table of `tests/test_ways.py`. A way to run a program that is new here or there gets its row in it.
import { base, feeds, flat, program, SEP, SHELLS, subs, words } from "./git_argv.mjs"

const SHELL = { test: (prog) => SHELLS.test(prog) || prog === "fish" }
const RUNS_TEXT = /^(iex|invoke-expression|eval|wsl|ssh|su|script|trap|tmux|screen|watch|parallel|flock|busybox|concurrently|nodemon|hyperfine)$/  // besides the shells: a quoted word of theirs runs
const BEFORE = /^(&|!|do|then|else|if|elif|elseif|while|until|return|exit|throw|coproc|not|assert)$/i  // a word of the shell before the program
// a program that runs the one behind it, and how many words of its own stand before that, besides its options
const CARRIES = { env: 0, sudo: 0, doas: 0, time: 0, nice: 0, ionice: 0, nohup: 0, timeout: 1, gtimeout: 1, stdbuf: 0, setsid: 0, xargs: 0, watch: 0, parallel: 0, entr: 0, winpty: 0,
  caffeinate: 0, arch: 0, chronic: 0, unbuffer: 0, strace: 0, retry: 0, command: 0, builtin: 0, exec: 0, call: 0, npx: 0, pnpx: 0, bunx: 0, uvx: 0, rtk: 0, corepack: 0, "cross-env": 0, dotenv: 0,
  flock: 1, runuser: 0, chroot: 1, busybox: 0, wsl: 0, ssh: 1, eval: 0, powershell: 0, pwsh: 0 }
// the same behind a word of its own: `uv run`, `docker exec <box>`, `find . -exec`
const VERBS = { uv: /^run$/, pipx: /^run$/, poetry: /^run$/, pipenv: /^run$/, op: /^run$/, npm: /^(exec|x)$/, pnpm: /^(exec|dlx)$/, yarn: /^(exec|dlx)$/, bun: /^x$/, mise: /^(exec|x)$/,
  rtk: /^(proxy|err|test|summary|run)$/, find: /^-(exec|execdir|ok|okdir)$/, docker: /^(exec|run)$/, podman: /^(exec|run)$/, "docker-compose": /^(exec|run)$/, kubectl: /^exec$/, direnv: /^exec$/, tailscale: /^ssh$/ }
const NAMES_ONE = /^(docker|podman|docker-compose|kubectl|direnv|tailscale)$/  // of these: a box, a folder or a machine stands first
const ALONE = /^(--|--no|--yes|-y|--no-install)$/, SSH_ALONE = /^-[46AaCfGgKkMNnqsTtVvXxYy]+$/  // an option that takes no value
const PATH = /^([a-z]:|\.{0,2}|~|\$[\w:{}]+)?[\\/]|\\.*\.(exe|cmd|bat|com)$/i
export const called = (v) => (PATH.test(v) ? base(v) : base(flat(v)) || base(v))  // a program's name: `C:\x\gh.exe` is a path, `g\h` is bash's `gh`

function opened(seg, from) {  // a call without the words of a block and without what its value goes to, where `program` knows only `$x =`
  let s = seg
  for (let k = 1; k < seg.length; k++) if (/^[^(]*\)/.test(from.slice(seg[k - 1].e ?? from.length, seg[k].s ?? 0))) s = seg.slice(k)  // `case x in a) gh ..`
  if (/^param\( \)$/i.test(s[0].v) && s[1]) s = s.slice(1)
  if (s[1]?.v === "in" && /^\$/.test(s[0].v)) s = s.slice(2)  // `foreach ($x in gh ..)`
  if (s[0]?.v === "for") s = s.slice(s.findIndex((w) => !w.q && w.v === "do") + 1)  // cmd's `for %i in (1 2) do gh ..`
  const one = s[0] && !/['"]/.test(from[s[0].s] ?? "") && /^(?:\[[\w.[\]]+\])+(\$[\w:]+[-+*/]?=.*)$/s.exec(s[0].v)  // `[string]$x=gh ..`
  if (one) return [{ ...s[0], v: one[1] }, ...s.slice(1)]
  // `[string]$x = gh ..`, `$h.y = ..`, `$a, $b = ..`, `$x ??= ..`, `@{ a = .. }`
  const eq = /^(\[[\w.[\]]+\])*[$@]/.test(s[0]?.v ?? "") ? s.findIndex((w, k) => k && !w.q && /^([-+*/%]|\?\?)?=$/.test(w.v)) : -1
  return eq > 0 ? [{ v: "$x", vars: true }, { v: "=" }, ...s.slice(eq + 1)] : s
}

function condition(s) {  // cmd's `if not exist a gh ..`: what stands behind the question
  while (s[1] && !s[0].q && /^(\/i|not)$/i.test(s[0].v)) s = s.slice(1)
  return s[2] && /^(exist|defined|errorlevel)$/i.test(s[0].v) ? s.slice(2) : s[1] && /[^=!]==[^=]/.test(s[0].v) ? s.slice(1) : s
}

function places(s) {
  // [where in `s` a program may stand that `s[0]` runs, is there only one, is there a word behind its own ones]. A word behind an option
  // may be the option's value or the program: both are places
  const prog = called(String(s[0].v)), dash = (w) => !!w && !w.q && String(w.v).startsWith("-")
  let k = 1
  if (/^(python[\d.]*|py)$/.test(prog)) {
    while (dash(s[k]) && s[k].v !== "-m") k += /^-[XW]$/.test(s[k].v) ? 2 : 1  // `-X utf8`
    return s[k]?.v === "-m" && s[k + 1] ? [[k + 1], true, true] : [[], false, false]
  }
  let own = Object.hasOwn(CARRIES, prog) ? CARRIES[prog] : null
  const first = s.findIndex((w, i) => i && !dash(w)), verb = !Object.hasOwn(VERBS, prog) ? -1 : prog === "rtk" ? (VERBS.rtk.test(s[first]?.v) ? first : -1) : s.findIndex((w, i) => i && VERBS[prog].test(w.v))
  if (dash(s[0])) k = own = 0  // `program` took the carrier off: `env -i gh ..`
  else if (verb > 0) k = verb + 1, own = NAMES_ONE.test(prog) ? 1 : 0
  if (own === null) return [[], false, false]
  const at = []
  let sure = own === 0 && !SHELL.test(prog) && !RUNS_TEXT.test(prog)
  for (; k < s.length; k++) {
    const before = s[k - 1], v = String(s[k].v)
    if (dash(s[k]) || (!s[k].q && /^\w+=/.test(v))) continue
    at.push(k)
    if (dash(before) && !ALONE.test(before.v) && !before.v.includes("=") && !(prog === "ssh" && SSH_ALONE.test(before.v))) { sure = false; continue }
    if (own-- <= 0) return [at, sure, true]
  }
  return [at, false, false]
}

function find(seg, from) {  // [the words from the program on, the words from each other place on where one may stand]
  let s = program(opened(seg, from))[0]
  for (let i = 0; s[0] && i < 20; i++) {
    if (s[0].q && !String(s[0].v).trim() && s[1]) { s = s.slice(1); continue }  // cmd's `start "" gh ..`
    if (!s[0].q && s[1] && BEFORE.test(s[0].v)) { s = program(condition(s.slice(1)))[0]; continue }
    if (!s[0].q && s[1] && /^\/(b|min|max|wait|low|high|i)$/i.test(s[0].v)) { s = s.slice(1); continue }  // its options
    const [at, sure] = places(s), text = (w) => w.q && /\s/.test(w.v) && !/^([a-z]:)?[\\/]/i.test(w.v)  // no program's name
    if (!sure || text(s[at[0]])) return [s, at.filter((k) => !text(s[k])).map((k) => s.slice(k))]
    s = program(s.slice(at[0]))[0]
  }
  return [s, []]
}

export const dim = (w) => !!w.vars || /%\w+%/.test(w.v)  // it holds a variable or a `( )`

const PLAIN = { ssh: { word: /^ssh(\.exe)?$/i, alone: /^-[tT]$/, takes: { "-i": /^[\w.\\/~][\w.\\/:~-]*$/, "-p": /^\d+$/, "-l": /^\w[\w.-]*$/ }, name: /^(?:\w[\w.-]*@)?([a-z0-9](?:[\w.-]*[a-z0-9])?)$/i },
  docker: { word: /^docker(\.exe)?$/i, alone: /^-(i|t|it|ti|d)$/, takes: { "-u": /^\w[\w.:-]*$/, "-w": /^[\w./-]+$/ }, name: /^([a-z0-9][\w.-]*)$/ } }

function machine(prog, s) {  // where the words behind this call run: a machine's or a box's name, "" when that is not plain, null: here
  if (prog !== "ssh" && prog !== "wsl" && !NAMES_ONE.test(prog)) return null
  const is = Object.hasOwn(PLAIN, prog) && PLAIN[prog], ws = s.slice(1)
  if (!is || !is.word.test(s[0].v) || (prog === "docker" && ws.shift()?.v !== "exec")) return ""
  let name = ""
  for (let k = 0; k < ws.length; k++) {
    const w = ws[k], v = String(w.v), takes = Object.hasOwn(is.takes, v) && is.takes[v]
    if (name && (prog === "docker" || !v.startsWith("-"))) return name  // `ssh` takes its options behind the host too
    if (w.q || dim(w) || w.inner) return ""
    if (is.alone.test(v)) continue
    if (takes) { if (ws[++k]?.q || !takes.test(String(ws[k]?.v ?? ""))) return "" } else name = (is.name.exec(v)?.[1] ?? "")[prog === "ssh" ? "toLowerCase" : "toString"]()
    if (!takes && !name) return ""
  }
  return name
}

const STARTS = /^(start-process|saps|start)$/

function started(args) {  // the program line of a `Start-Process`
  const at = (w, k) => (k && !args[k - 1].q ? String(args[k - 1].v) : "")  // the parameter it belongs to
  const mine = args.filter((w, k) => (w.q || !/^([-/]|$)/.test(w.v)) && !/^-(wo|wi|v|r|c|e)/i.test(at(w, k)))
  const file = mine.find((w) => /^-(f|pa)/i.test(at(w, args.indexOf(w)))) ?? mine[0], path = String(file?.v ?? "")
  const spaced = /\s/.test(path) && PATH.test(path) ? { v: `"${path}"` } : file  // `C:\Program Files\x.exe` stays one word
  return [spaced, ...mine.filter((w) => w !== file)].flatMap((w) => (w?.inner?.length ? w.inner.flat() : [w])).map((w) => String(w?.v ?? "").replace(/,/g, " ")).join(" ")
}

const SAYS = /^(echo|printf|write-output|write-host|write)$/
const NEW_BLOCK = /scriptblock\]::create\( \)/i  // `& ([scriptblock]::Create('..'))`

function runsInput(prog, s) {  // does it run the text piped into it: `| bash -s`, `| pwsh -`, `| iex`, `| ssh <host>`
  const args = s.slice(1).map((w) => String(w.v))
  if (/^(iex|invoke-expression)$/.test(prog)) return true
  if (prog === "ssh") return !places(s)[2]  // its host alone
  return SHELL.test(prog) && (args.includes("-") || args.every((v) => /^[-/]/.test(v) && !/^(-\w*c|-com\w*|\/[ck])$/i.test(v)) || (!/^(pwsh|powershell|cmd)$/.test(prog) && args.some((v) => /^-\w*s$/.test(v))))
}

function read(list, source, { depth: top = 0, far: away = false, on: outside = null, turn = 0, feed: before = [] } = {}) {
  const out = []
  let far = away, adds = false  // behind `ssh`: another machine's folders; behind `xargs`: words nobody sees here come in
  let on = outside, texts = top ? 1 : -1  // the machine or box it runs on, see `segments`; in how many texts of another shell
  // `feed`: the calls whose output comes in from outside of these words
  const walk = (ws, from, depth, paren, feed) => {
    let seg = [], block = 0, pipe = feed
    const flush = () => {
      if (!seg.length) return
      const [s, others] = find(seg, from), prog = s[0] ? called(String(s[0].v)) : "", near = far, home = on, plain = adds, runs = SHELL.test(prog) || RUNS_TEXT.test(prog)
      if (!/(^|[^|])\|&?\s*&?\s*$/.test(from.slice(Math.max(0, (seg[0].s ?? 0) - 200), seg[0].s ?? 0))) pipe = feed
      const given = pipe, fed = given.length > 0 && !!prog && runsInput(prog, s), deep = depth + top <= 6
      far ||= prog === "ssh"
      adds ||= seg.slice(0, seg.length - s.length + 1).some((w) => /^(xargs|parallel)$/.test(called(String(w.v))))
      const there = machine(prog, s), next = there === null ? on : on === null && !adds && !texts ? there : ""  // one machine from another, or in another shell's text: not plain
      for (const w of seg) {
        on = home  // a `( )` runs before the call, on this side
        for (const inner of w.inner ?? []) walk(inner, from, depth + 1, true, [])
        if (deep && NEW_BLOCK.test(w.v)) for (const x of w.inner?.flat() ?? []) if (x.q) text(x.v, depth + 1, [])
        if (!deep || !w.q) continue
        on = w.sub && next ? "" : next
        if (runs && (!w.here || feeds(seg, w))) text(w.v, depth + 1, given)
        else if (w.sub) for (const inner of subs(w.v)) walk(inner, w.v, depth + 1, true, [])
      }
      on = next
      out.push(Object.assign(seg, { text: from, depth: top + depth + block, paren, prog, args: s.slice(1), head: s[0], far: near, on: home, adds, turn, given: fed ? given : [], before: given }))
      if (deep) {
        for (const o of others) walk(o, from, depth + 1, false, given)
        // a shell's `-c` with the words of its call bare behind it
        const at = SHELL.test(prog) ? s.findIndex((w) => /^(-\w*c|-com\w*|\/[ck])$/i.test(w.v)) : -1
        if (at > 0 && s[at + 1] && !s[at + 1].q) walk(s.slice(at + 1), from, depth + 1, false, given)
        if (fed) for (const x of given) {
          for (const w of x) if (w.q) text(w.v, depth + 1, [])
          if (SAYS.test(x.prog) && x.args.some((w) => !w.q)) text(x.args.map((w) => w.v).join(" "), depth + 1, [])
        }
        const k = seg.findIndex((w) => !w.q && STARTS.test(base(flat(w.v))))  // `program` takes `start` off as a runner
        const line = k >= 0 && k <= seg.length - s.length ? started(seg.slice(k + 1)) : ""
        if (line) text(line, depth + 1, [])
      }
      pipe = [...given, seg]
      seg = [], far = near, on = home, adds = plain
    }
    for (const w of ws) {
      if (w === SEP || w.brace) { flush(); block += w.brace ?? 0 } else seg.push(w)
    }
    flush()
    if (ws.to) out.push(Object.assign([], { text: from, depth: top + depth, paren, prog: "", args: [], given: [], to: ws.to }))
  }
  const text = (t, depth, feed) => { texts++; walk(words(t)[0], t, depth, false, feed); texts-- }
  if (list) walk(list, source, 0, false, before)
  else text(source, 0, before)
  return out
}

export function segments(source) {
  // every simple call, in order: its words, with `text` (what they stand in), `depth` (of `( )`, blocks and quoted scripts), `paren`
  // (inside a `( )`: its value is used, not shown), `head`, `prog` and `args` (the program's word, its name and what stands behind
  // it), `far` (on another machine), `on` (the name of the machine or box that it runs on, "" for one these words do not say plainly,
  // null for this computer), `adds` (its input adds words), `given` (the calls whose output it runs)
  return read(null, source)
}

const NAMED = /^[$%]\{?(?:env:)?(gh|glab|py|python|node|npm|npx|pnpm|yarn|uv|uvx|curl|kit|bash|sh|zsh|pwsh|shell|comspec|opencode|docker|hf|twine)(exe|cli|cmd|path|bin)?\}?%?$/i
const MEANT = { py: "python", shell: "bash", comspec: "cmd" }

export function named(w, value) {  // the program a word with a variable stands for: by its value (`value`: a word's, or null), else by the variable's own name; or null
  const known = /^\$?\( \)$/.test(w.v) ? null : value(w)
  if (known !== null) return known
  const inner = w.inner?.flat().filter((x) => x.v !== undefined).map((x) => String(x.v)) ?? []
  if (/get-command|gcm|which|where/i.test(inner[0] ?? "")) return called(inner.filter((v) => !v.startsWith("-")).at(-1))
  const name = NAMED.exec(w.v)?.[1].toLowerCase()
  return name ? MEANT[name] ?? name : null
}

function values(ws, deep = 0) {  // the quoted texts a call keeps or hands on, not the words of a program: `$s = '..'`, `('..' -replace ..)`, `foreach ($c in '..')`
  const out = []
  let seg = []
  const flush = () => {
    const head = seg.find((w) => !/^(\$[\w:]+|[-+*/]?=|in|foreach|for|do|\[[\w.]+\])$/i.test(w.v))
    if (head?.q || /^\$[\w:]+=|^@?\( \)/.test(head?.v ?? "")) out.push(...seg.filter((w) => w.q && /\s/.test(w.v)))
    seg = []
  }
  for (const w of [...ws, SEP]) {
    if (w === SEP || w.brace) { flush(); continue }
    if (deep < 6) for (const inner of w.inner ?? []) out.push(...values(inner, deep + 1))
    seg.push(w)
  }
  return out
}

export function behind(s, value, whole) {  // the calls that stand in variables: the program itself, a text that a shell runs or that is piped into one
  if (s.turn > 2 || !s.prog) return []
  const at = { depth: s.depth + 1, far: s.far, on: s.on, turn: s.turn + 1 }, texts = [], out = []
  if (SHELL.test(s.prog) || RUNS_TEXT.test(s.prog)) texts.push(...s.args)
  for (const x of s.given) texts.push(...x)
  for (const w of s) if (NEW_BLOCK.test(w.v)) texts.push(...w.inner?.flat() ?? [])
  let dark = false
  for (const w of texts) if (w !== SEP && dim(w)) { const v = value(w); dark ||= v === null; if (v && /\s/.test(v)) out.push(...read(null, v, at)) }
  // a script nobody can read (`$s.Replace(..)`, `$_`): each text that the whole command holds as a value may be it
  if (dark && !s.turn) for (const w of values(words(whole)[0])) out.push(...read(null, w.v, at))
  const head = s.head
  if (!head || !dim(head) || (head.q && /\s/.test(head.v))) return out
  const own = /^\$(\w+)$/.exec(head.v)?.[1], runs = /(^|[^&])[&.]\s*$/.test(s.text.slice(0, head.s ?? 0))
  if (own && !runs && new RegExp(`\\$${own}\\s*=`, "i").test(s.text)) return out  // pwsh's `$s = '..'; $s | Set-Content a` shows it
  const name = named(head, value), args = s.args.map((w) => ({ ...w, s: undefined, e: undefined }))  // their places are those of another text
  if (name && /\s/.test(name)) out.push(...read([...words(name)[0], ...args], name, { ...at, feed: s.before }))  // bash's `$c`
  if (name && (!/\s/.test(name) || PATH.test(name))) out.push(...read([{ v: name, q: /\s/.test(name) }, ...args], name, { ...at, feed: s.before }))
  return out
}
