"""What a shell line does: its commands, and what it looks for. For PowerShell and for bash."""
import functools
import os
import re

import common

HERESTR = re.compile(r"@(['\"])\r?\n[\s\S]*?\r?\n\1@")
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"`]|`.)*\"")
BLOCK = re.compile(r"\{[^{}]*\}")
MARK = re.compile(r"\x00(\d+)\x00")
TOKEN = re.compile(r"'[^']*'|\"(?:[^\"`]|`.)*\"|\S+")
AT = r"^\s*(?:\$[\w:.]+\s*=\s*)?[(\s]*(?:&\s*)?"  # `$x =`, `(` or `&` may stand before a command
GIT = r"git(?:\s+(?:-C\s+(?:'[^']*'|\"[^\"]*\"|\S+)|--no-pager|-c\s+\S+))*\s+"
SEARCH = re.compile(rf"{AT}(?:{GIT}grep|grep|rg|select-string|sls|findstr)(?:\.exe)?(?=\s|$)", re.I)
READ = re.compile(rf"{AT}(?:get-content|gc|cat|type)(?=\s)", re.I)
DIFF = re.compile(rf"{AT}{GIT}(diff|show)(?=\s|$)", re.I)
MOVE = re.compile(r"^\s*(?:cd|set-location|sl|pushd|push-location)(?=\s|$)", re.I)
KIT = re.compile(r"(?:^|[;&|\n(]|[\\/ ])kit(?:\.py)?['\"]?\s+([a-z]+)")
VALUED = {"-t", "--type", "-g", "--glob", "-m", "--max-count", "-context", "-encoding", "-include", "-exclude", "--include", "--exclude", "-filter"}


@functools.lru_cache(8)  # each rule asks for the same line again
def commands(line):
    """Each command as the list of its pipe stages. Quotes and `{...}` hold together: a loop is one command."""
    held = []

    def hold(m):
        held.append(m[0])
        return f"\x00{len(held) - 1}\x00"
    line = QUOTED.sub(hold, HERESTR.sub("@''@", line))
    while (now := BLOCK.sub(hold, line)) != line:
        line = now

    def back(text):
        while MARK.search(text):
            text = MARK.sub(lambda m: held[int(m[1])], text)
        return text.strip()
    split = [[back(x) for x in part.split("|") if x.strip()] for part in re.split(r"[;\n]|&&|\|\|", line)]
    return [stages for stages in split if stages]


def search(stage):
    """(pattern, [paths]) of a search command, or None."""
    m = SEARCH.match(stage)
    if not m:
        return None
    toks, named, free, pattern = iter(TOKEN.findall(stage[m.end():])), [], [], None
    findstr = "findstr" in m[0].lower()
    for t in toks:
        low = t.lower()
        if t == "--":
            named += toks
        elif low in ("-path", "-literalpath"):
            named += next(toks, "").split(",")
        elif low in ("-pattern", "-e", "--regexp"):
            one = next(toks, "")
            pattern = one if pattern is None else "|"  # a second one: this or that
        elif low in VALUED or re.fullmatch(r"-[ABC]|--(after|before)?-?context", t):
            next(toks, None)
        elif not (t[0] == "-" or re.match(r"\d*>", t) or findstr and re.fullmatch(r"/\w+(:\S*)?", t)):
            free.append(t)
    if pattern is None and free:
        pattern = free.pop(0)
    return (pattern or "").strip("'\""), [inside(x) for x in named + free]


@functools.lru_cache(8)
def _names(cwd):
    return common.main_tree().name, common.docs_folder()


def names():
    """(the project's folder name, its docs folder), asked of the disk once."""
    return _names(os.getcwd())


def inside(path):
    """A path as the project has it, of any lane, with `/` and no pattern at its end."""
    path = str(path).strip("'\"").replace("\\", "/")
    name = re.escape(names()[0])
    path = re.sub(rf"^(?:[a-z]:)?/(?:.*?/)?{name}(?:-wt/[^/]+|/\.vibecode(?:/jobs/[^/]+)?)?(?:/|$)|^\$\w+/|^\./", "", path, flags=re.I)
    return re.sub(r"(/\*[^/]*)*/?$", "", path)


def looked_for(call):
    """What a call looks for when that is all it does: a file's name or a pattern. Else None."""
    if call.tool == "read":
        return re.split(r"[\\/]", call.text)[-1] or None
    if call.tool in ("grep", "glob"):
        return str(call.given.get("pattern") or "") or None
    some = [x[0] for x in commands(call.text) if not MOVE.match(x[0])] if call.tool == "shell" else []
    if len(some) != 1:
        return None
    if got := search(some[0]):
        return got[0] or None
    if m := READ.match(some[0]):
        files = [x for x in TOKEN.findall(some[0][m.end():]) if x[0] != "-"]
        return inside(re.split(r"[)\[]", files[0])[0]).rsplit("/", 1)[-1] or None if files else None
    return None
