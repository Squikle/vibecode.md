// bans: does a call fit a role's `{"shell": "npm ci", "why": ..}`. Its words count from the program, or a script's name, on. An option
// may stand anywhere behind it, and what an option takes is skipped. `*` in a word stands for any letters (`clean -*x*`), `?` for one;
// `*` alone for any number of words, none too (`chat * --confirm`). Its `but` holds the cases that pass all the same:
// `{"shell": "rm", "but": ["rm .work/*"], "why": ..}`. A ban is wide, a case is narrow: the call is the case word for word, from its
// program on, and what the case does not name stays banned. And which call fetches a program and runs it.
import { base } from "./git_argv.mjs"

const RUNS_IT = /^(python[\d.]*|py|node|uv|npx|pnpx|bunx|uvx|pwsh|powershell|bash|sh)$/
const OPTION = /^[*?]*-/, STARRED = /^[*?]/  // `down *-v*`: an option, or a word such as `a-v`
const slashed = (v) => v.replace(/\\/g, "/")
const like = (pattern) => {
  const re = new RegExp(`^${pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[^]*").replace(/\?/g, "[^]")}$`, "i")
  return (v) => re.test(v)
}

function follows(want, have) {  // do the words of the ban open the plain words of the call
  if (!want.length) return true
  if (want[0] === "*") return have.some((_, i) => follows(want.slice(1), have.slice(i))) || follows(want.slice(1), [])
  return have.length > 0 && like(want[0])(have[0]) && follows(want.slice(1), have.slice(1))
}

function place(head, words, prog) {  // where in the call the program or the script of the ban stands, or -1
  const named = [like(head), like(head.replace(/\.(exe|cmd|bat|com)$/i, ""))], below = head.includes("/") ? like(`*/${head}`) : () => false
  const k = words.findIndex((w) => named[0](w) || named[1](base(w)) || below(w))
  return k && prog !== base(words[k] ?? "") && !RUNS_IT.test(base(words[0])) ? -1 : k
}

function fits([head, ...more], words, prog) {
  const k = place(head, words, prog)
  if (k < 0) return false
  const after = words.slice(k + 1), want = more.filter((m) => !OPTION.test(m)), first = like(want.find((m) => m !== "*") ?? "")
  const bare = after.filter((v, i) => !v.startsWith("-") && (!/^-[^=]+$/.test(after[i - 1] ?? "") || after[i - 1] === "--" || first(v)))  // no option's value
  return [after.filter((v) => !v.startsWith("-")), bare].some((have) => follows(want, have))
    && more.every((m) => !OPTION.test(m) || after.some((v) => (v.startsWith("-") || STARRED.test(m)) && (like(m)(v) || (!m.includes("=") && like(`${m}=*`)(v)))))
}

const OUT = /(^|[\\/,{])\.\.([\\/,}]|$)|[\\/]\.?$/  // a path that leaves its folder, or names the folder itself

function covers(want, have, dark) {  // is the call the case, word for word. `*` alone: whatever stands there; the last word may come again, as in `rm .work/a .work/b`
  if (!want.length) return !have.length
  if (want[0] === "*") return have.some((_, i) => covers(want.slice(1), have.slice(i), dark.slice(i))) || covers(want.slice(1), [], [])
  const one = have.length > 0 && !dark[0] && have[0].split(",").every((v) => like(want[0])(v) && !(want[0].includes("*") && OUT.test(v)))
  return one && (covers(want.slice(1), have.slice(1), dark.slice(1)) || (want.length === 1 && covers(want, have.slice(1), dark.slice(1))))
}

export function banned({ shell, but = [] }, call, prog, dark = []) {
  // `call`: its words, by their value; `dark`: for each word behind the program, is its value not known
  const words = call.map(slashed), [head, ...more] = slashed(shell).trim().split(/\s+/)
  if (/^[*?]*$/.test(head)) return false  // it would shut everything
  // `python*tools?up.py`: in the program's word a `*` between letters reaches over words too, as in the older kit
  const over = /^([^*]+)\*([^*]+)$/.exec(head)
  if (!fits([head, ...more], words, prog) && !(over && fits([`${over[1]}*`, "*", `*${over[2]}`, ...more], words, prog))) return false
  const unknown = words.map((_, i) => !!dark[i - words.length + dark.length])
  return !but.some((one) => {
    const [first, ...rest] = slashed(one).trim().split(/\s+/), k = place(first, words, prog)
    return k >= 0 && covers(rest, words.slice(k + 1), unknown.slice(k + 1))
  })
}

const WITH = { npm: /^(exec?|x)$/, pnpm: /^dlx$/, yarn: /^dlx$/, bun: /^x$/ }  // runs a tool: one that is there with `--no`, else what it fetches. npm takes a short form of a verb too
const NEW = { npm: /^(cre\w*|inn?it?)$/, pnpm: /^create$/, yarn: /^create$/, bun: /^c(reate)?$/ }  // `npm create vite` fetches `create-vite`. npm's `init` without a name does not
const TAKES = /^(-[CFfp]|--(prefix|dir|cwd|filter|workspace|registry|cache|cache-dir|userconfig|loglevel|scope|init-[\w.-]+|directory|project|config|config-file|python|with|with-editable|with-requirements|((default|extra)-)?index(-url)?|find-links|import-map|lock))$/
const ALONE = /^(-[aAnqsvxy]|-(race|msan|asan|work|trimpath)|--(yes|silent|quiet|offline|bun|frozen|locked|script|if-present|(allow|no|unstable)(-[\w-]+)?))$/
const WEB = /^https?:\/\//i

function plain(words, prog) {  // which words may be the verb: the first that is no option, nor what one takes. Behind an option that stands in no list above the next word may be either, so both count
  const at = []
  for (let i = 0; i < words.length; i++) {
    const before = words[i - 1] ?? "", takes = /^-[^=]+$/.test(before) && before !== "--"
    if (words[i].startsWith("-") || (takes && (TAKES.test(before) || (before === "-w" && prog !== "pnpm")))) continue
    at.push(i)
    if (!takes || ALONE.test(before)) return { at, end: i }
  }
  return { at, end: words.length }
}

function behind(words, prog, verb) {  // what follows this verb, or null
  const i = verb ? plain(words, prog).at.find((x) => verb.test(words[x])) : undefined
  return i === undefined ? null : words.slice(i + 1)
}

function other(prog, rest) {  // the form in which a program that has other uses fetches one and runs it, or ""
  const after = (...verbs) => verbs.reduce((words, verb) => words && behind(words, prog, verb), rest), asks = (words) => !words || (words.length === 1 && HELP.test(words[0]))
  const names = (words) => !!words && plain(words, prog).at.length > 0, some = (words, what) => !!words && plain(words, prog).at.some((i) => what.test(words[i]))
  if (names(after(NEW[prog]))) return `${prog} create`
  if (prog === "uv") {
    const run = after(/^run$/)
    if (!asks(after(/^tool$/, /^(run|install|upgrade)$/))) return "uv tool"
    return run && (some(run, WEB) || run.slice(0, plain(run, prog).end).some((v) => /^(-w|--with|--with-requirements)(=|$)/.test(v))) ? "uv run --with" : ""
  }
  if (prog === "deno") return !asks(after(/^x$/)) ? "deno x" : some(after(/^run$/) ?? rest, /^(https?:\/\/|npm:|jsr:)/i) ? "deno run <address>" : ""
  if (prog === "go") return some(after(/^run$/), /@/) ? "go run <path>@<version>" : ""
  if (prog === "dnx") return rest.length && !asks(rest) ? prog : ""
  return prog !== "dotnet" ? "" : !asks(after(/^dnx$/)) ? "dotnet dnx" : !asks(after(/^tool$/, /^exec(ute)?$/)) ? "dotnet tool exec" : ""
}
const HELP = /^(--version|-v|--help|-h)$/

export function fetches(call, tools) {  // why this call of `npx` or one like it does not run, or "". `tools`: the ones a project allows; without a list each that is installed
  const [first, ...rest] = call, prog = base(first), form = other(prog, rest)
  if (form) return `\`${form}\` fetches a program and runs it`
  const verb = WITH[prog], words = verb ? behind(rest, prog, verb) : rest
  if (!words || /^(uv|deno|go|dotnet|dnx)$/.test(prog)) return ""  // `npm ci` fetches no tool
  if (words.length === 1 && HELP.test(words[0])) return ""
  if (/^(uvx|pipx)$/.test(prog)) return `\`${prog}\` fetches a program and runs it`
  const front = rest.slice(0, rest.length - words.length), k = words.findIndex((v) => !/^(--no|--no-install|--)$/.test(v)), name = verb ? `${prog} ${front.at(-1)}` : prog
  if (k < 0 || !words.slice(0, k).some((v) => v !== "--")) return `\`${name}\` without \`--no\` in front fetches whatever has that name`
  const end = words.indexOf("--", k), yes = verb && [...front, ...words.slice(k, end < 0 ? undefined : end)].some((v) => /^(-y|--y(es?)?)(=|$)/.test(v))  // npm reads its own options also behind the tool, and in a short form
  const still = /^(pnpx|pnpm|yarn)$/.test(prog) || (/^bunx?$/.test(prog) && !words.slice(0, k).includes("--no-install"))
  if (yes || still || /^-/.test(words[k])) return `\`${name}\` may fetch a program in this form too`
  return !tools || tools.includes(words[k]) ? "" : `\`${name}\` runs only the tools this project lists, and \`${words[k]}\` is none of them`
}
