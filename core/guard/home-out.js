// home-out: the owner's own rule files and skills stay out of the chats here, so that a project works the same on every machine. OpenCode
// has no setting for these two; plug-ins, tool servers and numbers are held by `wall` in `../engine/opencode.py`. What stays: all that
// lies in the project, in its hidden folder or in a worktree of either, and what OpenCode brings itself. `"let_in"` in `.kit/kit.json`
// names what comes back: a skill by its name, `rules` for the rule files. None of the owner's files is changed.
import { existsSync, readFileSync } from "node:fs"
import { dirname, isAbsolute, join } from "node:path"
import { commonOf, inside, topOf } from "./nested_rules.mjs"
import { hostOf, root as rootOf } from "./root.mjs"

const EVERY = 250, LOOKS = 120 // ms, for half a minute
const HEAD = "Instructions from: " // so OpenCode begins each rule file, with its path or web address
const AT = "(?=[A-Za-z]:[\\\\/]|/|https?:)"
// What changed while the chat is open comes as a message, the news of all sources in one text with a blank line between them. Of a rule file:
// the whole of it, new or changed; the lines that changed; that it is gone. OpenCode takes the shorter one of whole and lines.
const PIECE = `(?:(?:(?:The instructions changed|New instructions apply from):\\n)?${HEAD}${AT}(?<whole>.*)`
  + `|The instructions from ${AT}(?<some>.*) (?<how>changed\\. Here's the diff:|no longer apply\\.))$`
const PIECES = new RegExp(`^${PIECE}`, "gm")
// Where each ends. Behind a whole file only the next piece or news of another source shows it (as they begin in OpenCode 2.6.6).
const OTHER = "Today's date is now: |The environment you are running in is now:|The available environment secrets have been updated:|Your instructions as the |You are no longer the |<context key=\"|The context under \"|The previous working directory instructions |The server temporary directory |Prefer .* over generic system temporary "
const WHOLE_END = new RegExp(`\\n\\n(?=${PIECE}|${OTHER})`, "m"), LINES_END = /(?<=\n```)(?=\n|$)/
const SOURCES = ["core/instructions", "core/cwd-instructions"]
const list = (said) => said?.data ?? said ?? []
const repo = (folder) => commonOf(topOf(folder) || folder)

export const plugin = ({ root = rootOf() } = {}) => {
  const top = hostOf(root) || root
  const known = new Map() // the list is looked at often, and each path asks the disk
  const ours = (path) => {
    if (!known.has(path)) known.set(path, isAbsolute(path) && (inside(path, top) || [repo(root), repo(top)].some((x) => x && x === repo(dirname(path)))))
    return known.get(path)
  }
  const letIn = () => { // read each time: it holds from the next message on. A file that nobody can read lets nothing in
    try {
      const file = join(root, ".kit", "kit.json"), said = existsSync(file) ? JSON.parse(readFileSync(file, "utf8"))?.let_in : []
      return Array.isArray(said) ? said : []
    } catch (x) {
      console.error(`[home-out] ${x?.message ?? x}`)
      return []
    }
  }
  const clean = (text) => {
    let out = "", at = 0
    for (const piece of text.matchAll(PIECES)) {
      if (piece.index < at) continue // a line of the piece before it
      const { whole, some, how } = piece.groups, from = piece.index + piece[0].length, rest = text.slice(from)
      const long = whole !== undefined ? rest.search(WHOLE_END) : how.startsWith("changed") ? rest.search(LINES_END) : 0
      let end = long < 0 ? text.length : from + long
      while (text[end] === "\n") end++
      out += text.slice(at, ours((whole ?? some).trim()) ? end : piece.index)
      at = end
    }
    return out + text.slice(at)
  }
  return {
    id: "home-out",
    async setup(ctx) {
      let timer
      const out = (e) => {
        try {
          if (letIn().includes("rules")) return
          for (const part of e?.system ?? []) {
            if (typeof part?.text !== "string" || !part.text.includes(HEAD)) continue
            const from = part.metadata?.experimental?.instructions?.filter((x) => SOURCES.includes(x?.key)) ?? []
            for (const source of from.length ? from : [part]) {
              const was = source.text, now = clean(was), swap = (text) => text.split(was).join(now)
              part.text = swap(part.text)
              source.text = now
              // The provider of Claude takes them out of `metadata` into an option of its own, before this or after it.
              for (const [key, value] of Object.entries(e.options ?? {})) if (typeof value === "string" && was) e.options[key] = swap(value)
            }
          }
          for (const news of [...(e?.messages ?? [])]) {
            if (news?.role !== "system" || !Array.isArray(news.content)) continue
            const had = news.content.length
            for (const part of news.content) if (typeof part?.text === "string") part.text = clean(part.text)
            if (had && news.content.every((part) => part?.text === "")) e.messages.splice(e.messages.indexOf(news), 1)
          }
        } catch (x) {
          console.error(`[home-out] ${x?.message ?? x}`)
        }
      }
      for (const kind of ["context", "compaction", "generate"]) await ctx.session.hook(kind, out)
      // OpenCode adds the skill folders in a step of its own, some time after the plugins are set up, and what was registered before
      // that step never sees them. So it is looked whether one of the owner's is still there, and then registered anew, behind that step:
      // for half a minute, and before each message. A role of the kit has no skills at all: this is for the other chats.
      const his = (x) => { const at = x.path ?? x.location; return !!at && !/^[a-z]{2,}:/.test(at) && !letIn().includes(x.id) && !ours(at) }
      let held
      const tidy = async () => {
        try {
          if (!list(await ctx.skill.list()).some(his)) return
          const before = held
          held = await ctx.skill.transform((all) => { for (const x of [...all.list()]) if (his(x)) all.remove(x.id) })
          await before?.dispose?.()
        } catch (x) {
          console.error(`[home-out] ${x?.message ?? x}`)
        }
      }
      await ctx.session.hook("prompt", tidy)
      let left = LOOKS
      const look = async () => { await tidy(); if (left-- > 0) timer = setTimeout(look, EVERY) }
      timer = setTimeout(look, EVERY) // not in the setup: the list may wait for it
      return () => { left = 0; clearTimeout(timer) }
    },
  }
}

export default plugin()
