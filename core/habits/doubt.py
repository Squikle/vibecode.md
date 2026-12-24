"""Places that make agents ask why the code is so: named in a `doubt:` line, or looked up right after they were read."""
import collections
import re
from pathlib import PurePosixPath

import common
from habits import calls
from habits.errors import READS
from habits.shell import commands
from tally import read

WINDOW = 5  # calls after the read in which a look for the reason is still about it
LEAST = 2  # chats
CODE = set(".py .pyi .ts .tsx .js .jsx .mjs .cjs .vue .svelte .go .rs .java .kt .cs .c .h .cc .cpp .hpp .rb .php .swift .scala .lua .sh .ps1 .psm1 .sql .css "
           ".scss .html".split())
DOC = {".md", ".mdx", ".rst", ".txt", ".adoc"}
REASON = re.compile(r"decision|design|architect|spec|adr|rfc", re.I)  # it says why; a backlog or a handover says what is
NO_REASON = re.compile(r"(^|/)docs/(workflow|plans)/", re.I)
LINE = re.compile(r"(?im)^[\s>*_-]*doubt:[\s*_]*(`[^`\n]+`|[^\s|`]+)\s*(\|?)\s*(\S.*?)\s*[`*_]*\s*$")
PLACE = re.compile(r"(.+?)(?::(\d+)(?:-(\d+))?)?")
BLAME = re.compile(r"\bgit\b(\s+-C\s+\S+)?\s+(blame|annotate)\b|\bgit\b(\s+-C\s+\S+)?\s+log\b.*\s-L\s*\S")
SPAN = re.compile(r"-L\s*(\d+)(?:,(\+?)(\d+))?")
WRITES = re.compile(r"\b(Set-Content|Add-Content|Out-File|New-Item|Remove-Item|Copy-Item|Move-Item|rm|cp|mv|tee)\b|"
                    r"\bgit\b.*\s(commit|add|mv|rm|checkout|switch|apply|merge|rebase|stash|restore)\b|(^|\s)>{1,2}\s*\S")


class Files:
    """The project's files. A path from anywhere, a lane too, is the file or folder whose whole name ends it, or none."""

    def __init__(self, names):
        self.files = {x.lower(): x for x in names if x}
        self.dirs = {str(d).lower(): str(d) for x in self.files.values() for d in PurePosixPath(x).parents if str(d) != "."}
        self.last = {"files": collections.defaultdict(list), "dirs": collections.defaultdict(list)}
        for kind in self.last:
            for low in getattr(self, kind):
                self.last[kind][low.rsplit("/", 1)[-1]].append(low)

    def find(self, path, kind="files"):
        path = re.sub(r"#.*$", "", str(path or "").strip().strip("'\"`,").replace("\\", "/")).lower()
        path = re.sub(r"^\./|(:\d+([:-]\d+)?)?/?$", "", path)
        real, ends = getattr(self, kind), self.last[kind][path.rsplit("/", 1)[-1]] if path else []
        if path in real:
            return real[path]
        whole = [x for x in ends if path.endswith("/" + x)]
        part = [x for x in ends if x.endswith("/" + path)] if "/" in path else ends
        return real[max(whole, key=len)] if whole else real[part[0]] if len(part) == 1 else None


def _doc(name):
    return PurePosixPath(name).suffix.lower() in DOC and bool(REASON.search(name)) and not NO_REASON.search(name)


def _code(name):
    return PurePosixPath(name).suffix.lower() in CODE


def _folder(name):  # all of `docs/` is a search for a name, not for a reason
    return bool(REASON.search(name)) and not NO_REASON.search(name + "/")


def _span(first, last=None):
    return f"{first}" if last in (None, first) else f"{first}-{last}"


def _events(some, files):
    """([(number of the call, `read`, `doc` or `blame`, file, lines)], the files the chat wrote)."""
    out, own = [], set()
    for i, c in enumerate(some, 1):
        if c.failed:
            continue
        path = c.given.get("path") or c.given.get("filePath")
        if c.tool in ("edit", "write"):
            own |= {files.find(x) for x in calls.written(c.given)}
        elif c.tool in ("read", "grep"):
            name = files.find(path)
            folder = None if name or c.tool == "read" or not path else files.find(path, "dirs")
            if name and _doc(name) or folder and _folder(folder):
                out.append((i, "doc", name or folder + "/", None))
            elif name and _code(name):
                first, n = c.given.get("offset"), c.given.get("limit")
                out.append((i, "read", name, _span(first, first + n - 1) if isinstance(first, int) and isinstance(n, int) and c.tool == "read" else None))
        elif c.tool == "shell":
            for stage in (x for stages in commands(c.text) for x in stages):
                out += [] if WRITES.search(stage) else [(i, *x) for x in _shell(stage, files)]
    return out, own - {None}


def _shell(stage, files):
    words = [re.sub(r"^(?:-L)?(?:\d+,\+?\d+|:[^:]+):", "", w) for w in re.split(r"[\s'\"`()=]+", stage) if w]  # `-L 5,9:<file>`
    named = [x for x in (files.find(w) for w in words if re.search(r"[\\/.]", w)) if x]
    if BLAME.search(stage):
        m = SPAN.search(stage)
        lines = m and _span(int(m[1]), int(m[3]) + (int(m[1]) - 1) * bool(m[2]) if m[3] else None)
        return [("blame", x, lines) for x in named if _code(x)]
    docs = [x for x in named if _doc(x)] + [f"{x}/" for x in (files.find(w, "dirs") for w in words if REASON.search(w)) if x and _folder(x)]
    return [("read", x, None) for x in named if _code(x) and READS.search(stage)] + [("doc", x, None) for x in docs[:1]]


def places(chats, files):
    """[{"file", "chats", "lines", "said", "looked", "why"}], the most doubted first. `chats`: [(id, calls, own texts, texts it got)]."""
    out = {}

    def note(sid, file, kind, lines, why):
        one = out.setdefault(file, {"file": file, "chats": set(), "lines": collections.Counter(), "said": 0, "looked": 0, "why": ""})
        one["chats"].add(sid)
        one[kind] += 1
        one["lines"].update([lines] if lines else [])
        if kind == "said" and one["said"] == 1 or not one["why"]:  # what somebody wrote says more than what they opened
            one["why"] = why
    for sid, some, said, told in chats:
        events, own = _events(some, files)
        brief = "\n".join(told).replace("\\", "/").lower()

        def task(name):  # its own job is no doubt
            last = name.lower().rsplit("/", 1)[-1]
            return name in own or not name.endswith("/") and (name.lower() in brief or len(files.last["files"][last]) == 1 and bool(
                re.search(rf"(?<![\w.-]){re.escape(last)}(?![\w-])", brief)))
        before = None  # the code read last: [call, file, lines, was it asked about]
        for i, kind, name, lines in events:
            if kind == "read":
                before = [i, name, lines, False]
                continue
            near = before and i - before[0] <= WINDOW and (kind == "doc" or before[1] == name)
            if near and before[3] or kind == "doc" and not near:
                continue
            if near:
                before[3] = True
            about, lines = (name, lines or (before[2] if near else None)) if kind == "blame" else (before[1], before[2])
            if not task(about) and not (kind == "doc" and task(name)):
                note(sid, about, "looked", lines, "then `git blame`" if kind == "blame" else f"then {name}")
        for where, bar, why in (m for text in said for m in LINE.findall(text)):
            if not bar and not re.search(r"\.\w+(:[\d-]+)?$", where.strip("`")):  # a doubt in plain words, about no file
                continue
            place, first, last = PLACE.fullmatch(where.strip("`")).groups()
            known = files.find(place)  # no file of the project: the number behind it may be anything
            note(sid, known or calls.short(place.replace("\\", "/")), "said", known and first and _span(first, last), calls.short(why, 100))
    return sorted(out.values(), key=lambda x: (-len(x["chats"]), -x["said"] - x["looked"], x["file"]))


def doubt(since, top):
    files = Files(common.git("ls-files", "-z", cwd=common.main_checkout()).split("\0"))
    with read.database() as db:
        jobs = [sid for sid, c in calls.chats(db, since).items() if c["role"] == "builder"]  # to read code and docs is the others' work
        some = [x for x in places([(sid, calls.of(db, sid, since), calls.said(db, sid, since), calls.told(db, sid)) for sid in jobs], files)
                if len(x["chats"]) >= LEAST]
    if not some:
        print(f"none: no code that {LEAST} of {len(jobs)} builders doubted")
        return 0
    print(f"A job for the architect: mend or leave, and say why at the place. {len(some)} places that {LEAST} or more of {len(jobs)} builders doubted.")
    print(read.table(("Place", "Builders", "Said", "Looked up", "Lines", "Why"), [
        (x["file"], len(x["chats"]), x["said"], x["looked"], ", ".join(k for k, _ in x["lines"].most_common(3)), x["why"]) for x in some[:top]]))
    if len(some) > top:
        print(f"{len(some) - top} more: --top {len(some)}")
    return 0
