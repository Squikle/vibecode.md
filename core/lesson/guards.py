"""Does the check of a lesson stand? Judged by the names its `Guard` brings in, on `main` only: a branch's own is no check yet.

A name is a file, `<file>:<line>`, a test, a command of a file (`tool.py prune`) or of the kit, a key (`WATCH[dirt]`), a batch
(`row`, `lane` or `batch` before it, or `fixed-by`), a `commit <sha>`. The word in backticks right after `<file>:<line>` stands
near that line. A path in a folder that git does not see, or outside the project, decides nothing."""
import re
from collections import Counter

import common

OWED = re.compile(r"(?<!\bnone )(?<!\bnot )(?<!\bnothing )\b(?:to-?do|owed|debt|candidate)\b", re.I)
NONE = re.compile(r"^\W*(?:none\b.*)?$", re.I | re.S)
TICK = re.compile(r"`([^`\n]+)`")
CODE = r"py|tsx?|jsx?|mjs|cjs|ps1|sh|json|ya?ml|toml|css"
FILE = re.compile(rf"(?:[\w.-]+/)+[\w.-]*|[\w-]+(?:\.[\w-]+)*\.(?:{CODE}|md)")
BARE = re.compile(rf"(?<![\w`/.~:-])((?:[\w.-]+/)*[\w-][\w.-]*\.(?:{CODE}))(?::(\d+))?\b(?![/`])")  # a file outside backticks
AT = re.compile(r"(.*?):(\d+)(?:-(\d+))?")
COMMAND = re.compile(r"(?:python\S* (?:-\S+ )*)?((?:[\w.-]+/)*([\w-]+)(?:\.py)?) ([a-z][a-z-]+)\b.*")
KEY = re.compile(r"[A-Z]+\[([a-z0-9-]+)\].*")
SHA = re.compile(r"[0-9a-f]{7,40}")
BATCH = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")
BEFORE = re.compile(r"\b(?:inbox|row|lane|batch)\s*$", re.I)
FIXED = re.compile(r"\bfixed-by\s+`?([\w./-]*\w)")
TEST = re.compile(r"\btest_\w+\b(?!\.)")
PHRASE = re.compile(r"(?<!\w)'([^'\n]+)'(?!\w)")  # beside a commit: the line it brought
CITES = re.compile(r"(?i)\b(?:lessons?|rules?|repeats?(?: of)?|refines|corrects|extends|since|same as)\b[\s:]*(L?\d+[a-z]?\b"
                   r"(?:\s*(?:/|,|and|\+|&)\s*L?\d+[a-z]?\b)*)")
AGAIN = re.compile(r"\b(L\d+[a-z]?|\d{3}[a-z]?) (?:again|sibling)\b")
HOLDS = r"lesson L?[0-9]+[a-z]?'s guard"  # a line of code that names the lesson it is the check of
NEAR = 20  # lines around the one that is named: code moves
OUTSIDE = (".work", "..", "~", "origin/", ".git/")
ORDER = ("missing", "promised", "there", "words", "none", "held")  # what is owed most, first
SAYS = {"missing": "names what is not on main", "promised": "promised", "there": "still says it is owed, and what it names is there",
        "words": "words only", "none": "no guard", "held": "held"}


def names(guard):
    """[(kind, name, more)] of a guard's text, in its order."""
    text, out, last, kit, after = guard.replace("\\", "/"), [], None, False, None
    owed = OWED.search(text)
    for m in TICK.finditer(text):
        whole, before = m[1].strip(), text[:m.start()]
        at = AT.fullmatch(whole)
        path = at[1] if at else whole
        kit = kit or bool(re.search(r"\bkit\s+$", before))  # "kit `a.py`": that and what follows is the kit's own
        near, after = after, None
        if at and not path and last or FILE.fullmatch(path) and not path.startswith(OUTSIDE):  # `:216` after `a.py:27`
            last = path or last
            out.append(("kit" if kit else "file", last, (int(at[2]), int(at[3] or at[2])) if at else None))
            after = m.end(), len(out) - 1
        elif near and re.fullmatch(r"\s*\(?", text[near[0]:m.start()]) and not owed:
            kind, name, lines = out[near[1]]
            out[near[1]] = (kind, name, (*(lines or (1, 10 ** 9)), whole))
        elif SHA.fullmatch(whole) and re.search(r"\bcommit\s*$", before, re.I):
            out.append(("commit", whole, tuple(PHRASE.findall(text))))
        elif k := KEY.fullmatch(whole):
            out.append(("key", k[1], None))
        elif BATCH.fullmatch(whole) and (BEFORE.search(before) or owed):
            out.append(("batch", whole, None))
        elif c := COMMAND.fullmatch(whole):
            if c[2] == "kit" or c[1].endswith(".py"):
                out.append(("command", f"{c[1]} {c[3]}", None))
    bare = TICK.sub(lambda m: " " * len(m[0]), text)
    if not out:  # beside a name in backticks a bare one only tells the story
        out = [("file", m[1], (int(m[2]),) * 2 if m[2] else None) for m in BARE.finditer(bare) if not m[1].startswith(OUTSIDE)]
    fixed = [m[1] for m in FIXED.finditer(text)]
    out = [x for x in out if x[1] not in fixed] + [("fixed", name, None) for name in fixed]
    return list(dict.fromkeys(out + [("test", t, None) for t in TEST.findall(text)]))


class Main:
    """What stands on `main`, asked once for all lessons: a git takes up to a second to start on Windows."""

    def __init__(self, top, asked):
        self.top = top
        self.files = common.git("ls-tree", "-r", "--name-only", "main", cwd=top).split("\n")
        self.known, self.base, self.texts = set(self.files), {}, {}
        for f in self.files:
            self.base.setdefault(f.rsplit("/", 1)[-1], []).append(f)
        log = [row.partition(" ") for row in common.git("log", "main", "--format=%H %s", cwd=top).split("\n")]
        self.commits = [sha for sha, _, _ in log]
        self.merged = {m[1] for *_, said in log if (m := re.match(r"Merge (?:branch ')?([\w.-]+)", said))} | {x.parent.name for x in common.work().glob("*/merged.json")}
        words = sorted({name for kind, name, _ in asked if kind in ("key", "batch", "test", "fixed")})
        code = self._grep("-F", words, ":!*.md", ":!*.txt")
        self.said = {w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", code)}
        self.held = set(re.findall(r"(?i)\blesson L?(\d+[a-z]?)'s guard\b", self._grep("-iE", [HOLDS], ":!*.md", ":!*.txt")))
        self.phrases = self._grep("-F", sorted({p for kind, _, more in asked if kind == "commit" for p in more}))
        self._read({self.where(name if kind == "file" else name.split(" ")[0]) for kind, name, more in asked
                    if kind == "file" and more or kind == "command"} - {None})

    def _grep(self, how, words, *but):
        """The lines of `main` that hold one of the words."""
        said = [common.run(["git", "grep", "-hI", how, *(a for w in some for a in ("-e", w)), "main", "--", ".", *but], 120, cwd=self.top).stdout
                for some in _some(words)]
        return "\n".join(said)

    def _read(self, paths):
        for some in _some(sorted(paths)):
            rows = common.run(["git", "--literal-pathspecs", "-c", "core.quotepath=off", "grep", "-nI", "--full-name", "-e", "", "main", "--", *some],
                              120, cwd=self.top).stdout.split("\n")
            for m in filter(None, (re.match(r"main:(.+?):\d+:(.*)", row, re.S) for row in rows)):
                self.texts.setdefault(m[1], []).append(m[2])

    def where(self, name):
        """The one file a path means: itself, or the only one whose path ends so (it may have moved)."""
        if name in self.known:
            return name
        there = self.base.get(name.rsplit("/", 1)[-1], [])
        same = [f for f in there if f.endswith("/" + name)] or there
        return same[0] if len(same) == 1 else None

    def look(self, kind, name, more):
        """(is it there, does it hold: code and no line in a doc). None: not to be seen from here."""
        if kind in ("key", "test"):
            return name in self.said, True
        if kind in ("batch", "fixed"):
            there = name in self.merged or name in self.said or any(f"/done/{name}.md" in f"/{f}" for f in self.base.get(f"{name}.md", ()))
            return there or kind == "fixed" and any(n in self.base for n in (name, *(f"{name}.{e}" for e in ("py", "ts", "js")))), True
        if kind == "commit":
            return any(sha.startswith(name) for sha in self.commits) and all(p in self.phrases for p in more), True
        if kind == "command":
            tool, word = name.split(" ")
            if tool == "kit":
                import kit
                part = kit.PARTS.get(word)
                return bool(part) and (common.HERE / part / "cli.py").is_file(), True
            return bool(re.search(rf"""["']{re.escape(word)}["']""", "\n".join(self.texts.get(self.where(tool), ())))), True
        if kind == "kit":
            at = next((p for p in (common.HERE.parent / name, common.HERE / name) if p.is_file()), None)
            return (_near((common.read(at) if at.suffix != ".json" else "").splitlines(), more), not name.endswith(".md")) if at else (None, False)
        if name.endswith("/") or (path := self.where(name)) is None:
            return any(f.startswith(name.rstrip("/") + "/") for f in self.files), False
        return _near(self.texts.get(path, []), more), not path.endswith(".md")


def _some(words, most=150):
    """In portions: a command line of Windows has an end."""
    return [words[k:k + most] for k in range(0, len(words), most)]


def _near(rows, more):
    if not more:
        return True
    first, last, *phrase = more
    if last < 10 ** 9 and not 1 <= first <= last <= len(rows):
        return False
    return not phrase or any(phrase[0] in row for row in rows[max(0, first - 1 - NEAR):last + NEAR])


def again(lessons):
    """How often later lessons name each number: its mistake came back, also when nobody counted it up."""
    out, own = Counter(), {n: k for k, x in enumerate(lessons) for n in (x["id"], *x["also"])}
    for k, x in enumerate(lessons):
        text = " ".join((x["rule"], x["guard"], *(t for _, t in x["rest"])))
        named = {f"L{n.lstrip('L')}" for form in (CITES, AGAIN) for m in form.finditer(text) for n in re.findall(r"L?\d+[a-z]?", m[1])}
        out.update({lessons[own[n]]["id"] for n in named if n in own and own[n] < k})
    return out


def judge(lessons, top):
    """Each lesson with `state` (see SAYS), `why`, `back` (how often its mistake came back) and `owed`; the most owed first.
    One held by words only is owed as soon as it came back: the words did not hold."""
    if not lessons:
        return []
    asked = {x["id"]: names(x["guard"]) for x in lessons}
    main, cited, out = Main(top, [n for rows in asked.values() for n in rows]), again(lessons), []
    for x in lessons:
        seen = [(kind, name, more, *main.look(kind, name, more)) for kind, name, more in asked[x["id"]]]
        lost = [_shown(k, n, more) for k, n, more, there, _ in seen if there is False]
        promise = bool(OWED.search(x["guard"]))  # there a file is where the check is to go, never the check
        holds = x["id"][1:] in main.held or any(there and hard and not (promise and kind in ("file", "kit"))
                                                for kind, _, _, there, hard in seen)
        if holds and not promise:  # a doc of the past beside the check that stands
            lost = [n for n in lost if not n.endswith(".md")]
        if NONE.match(x["guard"]) and not holds and not promise:  # "none yet; to-do: ..." is a promise
            state = "none"
        elif lost:
            state = "missing"
        elif promise:
            state = "there" if holds else "promised"
        else:
            state = "held" if holds else "words"
        back = max(x["seen"] - 1, cited[x["id"]])
        out.append({**x, "state": state, "why": f"not on main: {', '.join(lost)}" if lost else SAYS[state], "back": back,
                    "owed": state in ("missing", "promised", "there") or state in ("words", "none") and back > 0})
    return sorted(out, key=lambda x: (not x["owed"], x["state"] == "there", -x["back"], ORDER.index(x["state"]), -int(re.search(r"\d+", x["id"])[0])))


def _shown(kind, name, more):
    lines = f":{more[0]}" + f"-{more[1]}" * (more[1] != more[0]) if kind in ("file", "kit") and more and more[1] < 10 ** 9 else ""
    return {"key": f"the key {name}", "commit": f"commit {name}"}.get(kind, name) + lines + (
        f" ({more[2]!r})" if kind in ("file", "kit") and more and len(more) > 2 else "")


def line(x, wide=110):
    from lesson.rules import sentence
    came = f", came back {x['back']} times" if x["back"] > 1 else ", came back" if x["back"] else ""
    guard = f" | guard: {sentence(x['guard'], 90)}" if x["guard"] and x["state"] != "none" else ""
    return f"{x['id']} {sentence(x['rule'], wide)} ({x['why']}{came}){guard}"
