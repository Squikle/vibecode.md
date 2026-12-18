"""The rules of `tools/work/role-telemetry.py`: what one tool call is (`classify()`), and the shell parsing they
share with `telemetry_sessions.py`. A rule matches one command of a shell line and names it; a line is REPLACEABLE
only when every lookup command in it matches a rule, else MIXED. A command is a
pipeline: split on `;`, newlines, `&&` and `||` outside quotes; a `{...}` block stays inside its command (a loop is
one command, its body none of its own) and a here-string's body is dropped."""
import functools
import re

SEGMENT = re.compile(r"[;\n]|\|(?!\|)|&&")
SEARCH = re.compile(r"\b(git\s+grep|grep|rg|select-string|sls|findstr)\b", re.I)
GETCONTENT = re.compile(r"\b(get-content|gc|cat|type)\s+[^|;\s]", re.I)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"`]|`.)*\"")
HERESTR = re.compile(r"@(['\"])\r?\n[\s\S]*?\r?\n\1@")
BLOCK = re.compile(r"\{[^{}]*\}")
MARK = re.compile(r"\x00(\d+)\x00")
TOKEN = re.compile(r"'[^']*'|\"(?:[^\"`]|`.)*\"|\S+")
AT = r"^\s*(?:\$[\w:.]+\s*=\s*)?[(\s]*(?:&\s*)?"   # a command's start: `$x =`, `(` or `&` may stand before it
GIT = r"git(?:\s+(?:-C\s+\S+|--no-pager|-c\s+\S+))*\s+"
SEARCH_AT = re.compile(AT + r"(?:" + GIT + r"grep|grep|rg|select-string|sls|findstr)(?:\.exe)?(?=\s|$)", re.I)
READ_AT = re.compile(r"^\s*(?:get-content|gc|cat|type)(?=\s)", re.I)    # `$x = ...` and `(...)[a..b]` are ranges
DIFF_AT = re.compile(r"^\s*" + GIT + r"(diff|show)(?=\s|$)", re.I)
LOOKUP = re.compile(AT + r"(?:" + GIT + r"(?:grep|diff|show|cat-file)|grep|rg|select-string|sls|findstr|get-content|"
                    r"gc|cat|type)(?=\s|$)", re.I)                     # what a line must not hold beside a rule's match
CD_AT = re.compile(r"^\s*(?:cd|set-location|sl|pushd|push-location)(?=\s|$)", re.I)
VALUE_FLAGS = {"-t", "--type", "-g", "--glob", "-m", "--max-count", "-context", "-encoding", "-include", "-exclude",
               "--include", "--exclude", "-filter"}       # a number after a flag (`-A 12`) is skipped as well
REV = re.compile(r"(?:[0-9a-f]{6,40}|HEAD|@|(?:origin/)?[\w-]+|\$\w+)(?:[~^]\d*)*", re.I)
STATS = {"--stat", "--name-only", "--shortstat", "--name-status", "--numstat", "--dirstat"}
DEF = re.compile(r"\^?\s*(?:export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|const|class|interface|type|enum)|"
                 r"(?:async\s+)?(?:function\*?|def|class|interface))\s+[\w$]+\s*(?:\\b|\\?\()?", re.I)
SWEEPS = {"docs", "docs/specs"}                                 # docs-grep: a sweep of these, not one named doc
SEARCHED = re.compile(r"(^|[\\/])docs[\\/](DECISIONS|QUESTIONS|ROADMAP|MEASUREMENTS|MERGES)\.md$", re.I)
RANGE = re.compile(r"-(tail|totalcount|head|first|last|skip|index)\b|\bselect(-object)?\b", re.I)
OWN = re.compile(r"/scratchpad/|/opencode/shell/.*\.out$", re.I)
OWN_MAX = 12000      # chars of a whole read of a session's own saved output
ROLE_TOOL = re.compile(r"\b(python3?|py|pwsh|powershell|bash|sh|node)(\.exe)?\b[^|;\n]*?\btools[\\/][\w./\\-]+\."
                       r"(py|ps1|sh|mjs|js)\b|(^|[;&|]\s*)\.?[\\/]?tools[\\/][\w./\\-]+\.(ps1|sh)\b", re.I)
ADHOC = re.compile(r"@['\"]\s*\n[\s\S]*['\"]@\s*\|\s*(python3?|node|pwsh)|\b(python3?|py)(\.exe)?\s+(-I\s+)?"
                   r"(-X\s+\S+\s+)?-c\b|\bnode\s+-e\b|\$\w+\s*=\s*@['\"]\s*\n", re.I)
NORM = [(re.compile(r"(?:[A-Za-z]:|~)?[\\/][^\s'\"|;]+"), "<path>"), (re.compile(r"\b[0-9a-f]{7,40}\b"), "<sha>"),
        (re.compile(r"'[^']*'|\"[^\"]*\""), "<q>"), (re.compile(r"\d+"), "N")]


def commands(cmd):
    """Each command of a shell line as the list of its pipe stages (the module's docstring says how it splits)."""
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"

    s = QUOTED.sub(hold, HERESTR.sub("@''@", cmd))
    while (t := BLOCK.sub(hold, s)) != s:
        s = t

    def back(text):
        while MARK.search(text):
            text = MARK.sub(lambda m: held[int(m.group(1))], text)
        return text.strip()

    out = []
    for part in re.split(r"[;\n]|&&|\|\|", s):
        stages = [back(x) for x in re.split(r"\|", part) if x.strip()]
        if stages:
            out.append(stages)
    return out


@functools.cache
def checkout():
    """A path's checkout prefix: the main tree's folder `<name>/` or a worktree's `<name>-wt/<branch>/`."""
    import role_data  # its folder: the one `tools/work/` sits in
    name = re.escape(role_data.main_work(role_data.HERE.parents[1]).parent.name)
    return re.compile(rf"^(?:[a-z]:)?/(?:.*/)?{name}(?:-wt/[^/]+)?/", re.I)


def wide(p):
    """code-def-grep: a path no narrower than a top folder or its source root (`src`, `app/src`): two parts at most,
    none of them a file."""
    return p in ("", ".") or (p.count("/") <= 1 and "." not in p.rsplit("/", 1)[-1])


def path_of(p):
    """A path operand as the repository sees it: `/`, no quotes, no worktree prefix, no trailing glob or `/`."""
    p = re.sub(r"^\$\w+/", "", p.strip("'\"").replace("\\", "/"))
    p = checkout().sub("", p)
    return re.sub(r"(/\*[^/]*|/\*\*)*/?$", "", p)


def search_args(stage):
    """(pattern, [path operands]) of a search command: paths after `--`, `-Path`, else the positionals after the
    pattern; the pattern unquoted, None when there is none."""
    m = SEARCH_AT.match(stage)
    toks = TOKEN.findall(stage[m.end():] if m else stage)
    findstr = bool(m) and m.group(0).strip().lower().endswith(("findstr", "findstr.exe"))
    named, pos, pat, i = [], [], None, 0
    while i < len(toks):
        t, low = toks[i], toks[i].lower()
        i += 1
        if t == "--":
            named += toks[i:]
            break
        if low in ("-path", "-literalpath") and i < len(toks):
            named += toks[i].split(",")
            i += 1
        elif low in ("-pattern", "-e", "--regexp") and i < len(toks):
            pat, i = (toks[i] if pat is None else "|"), i + 1        # a second pattern: an alternation
        elif re.match(r"\d*>", t):
            continue
        elif t.startswith("-") or (findstr and re.fullmatch(r"/\w+(:\S*)?", t)):
            if low in VALUE_FLAGS or (i < len(toks) and re.fullmatch(r"\d+(,\d+)?", toks[i])):
                i += 1
        else:
            pos.append(t)
    if pat is None and pos:
        pat, pos = pos[0], pos[1:]
    paths = [p for p in named + pos if not p.startswith("-") and not re.match(r"\d*>", p)]
    return (pat.strip("'\"") if pat is not None else None), [path_of(p) for p in paths]


def sweeps_docs(stages):
    """docs-grep: a search whose operands sweep `docs/` or `docs/specs/` whole, all of them under `docs/` (`find.py`
    covers no code); quoted text never counts."""
    paths = search_args(stages[0])[1]
    return any(p in SWEEPS for p in paths) and all(p == "docs" or p.startswith(("docs/", ":!docs")) for p in paths)


def one_def(stages):
    """code-def-grep: one definition name (no alternation) over no path narrower than `wide()`."""
    pat, paths = search_args(stages[0])
    return bool(pat) and "|" not in pat and bool(DEF.fullmatch(pat)) and all(wide(p) for p in paths)


def whole_range(stages):
    """review-diff: `git diff`/`git show` over a range (`a..b`; diff: two revisions), no stat flag, no path."""
    m = DIFF_AT.match(stages[0])
    toks = TOKEN.findall(stages[0][m.end():])
    if "--" in toks or "--no-index" in toks or any(t.split("=")[0].lower() in STATS for t in toks):
        return False
    revs = [t for t in toks if not t.startswith("-") and not re.match(r"\d*>", t)]
    two = len(revs) == 2 and all(REV.fullmatch(r) for r in revs)                # `git diff a.ts b.ts` is no range
    return any(".." in r for r in revs) or (m.group(1).lower() == "diff" and two)


def whole_searched(stages):
    """doc-whole-read: one stage reading a `SEARCHED` doc with no range flag."""
    if len(stages) > 1 or RANGE.search(stages[0]):
        return False
    return any(SEARCHED.search(path_of(t)) for t in TOKEN.findall(stages[0])[1:] if not t.startswith("-"))


# (name, a command's pattern, the tool that covers it, the roles it applies to or None for all, a check or None)
RULES = [
    ("code-def-grep", SEARCH_AT.pattern, "map.py --find <name>", None, one_def),
    ("docs-grep", SEARCH_AT.pattern, "find.py <term> / kmap.py <topic>", None, sweeps_docs),
    ("doc-whole-read", READ_AT.pattern, "find.py --toc / --section", None, whole_searched),
    ("status-sweep", r"^\s*git\s+worktree\s+list\b|^\s*(?:foreach|for)\b[\s\S]*\bgit\s+log\s+-1\b|"
                     r"\|\s*(?:%|foreach-object)\s*\{[\s\S]*\bgit\s+log\s+-1\b", "coord-beat.py", {"coordinator"}, None),
    ("session-peek", r"opencode\s+(session|export)|sqlite3|opencode\.db", "session-audit.py --peek / coord-beat.py", {"coordinator"},
     None),
    ("review-diff", DIFF_AT.pattern, "review-pack.py <branch>", {"reviewer"}, whole_range),
    ("polling", r"start-sleep|\bsleep\s+\d|wait-process[^|;]*-timeout", "a foreground run / the background notice",
     None, None),
    ("backlog-edit", r"(set-content|out-file|writealltext|add-content)[^|;]*BACKLOG", "order.py word (rows by id)",
     None, None),
]
RULES = [(n, re.compile(p, re.I), h, r, c) for n, p, h, r, c in RULES]
HINT = {n: h for n, _, h, _, _ in RULES}
HINT["searched-doc-whole"] = "find.py --section / kmap.py <topic> --level 3"
HINT["own-output-whole"] = "print the answer from the script; read a saved output by range"
WHOLE = {"polling"}  # its tool replaces the whole line: the notice, not the poll, brings the log's tail


def norm(cmd):
    s = cmd.strip().splitlines()[0] if cmd.strip() else ""
    for rx, rep in NORM:
        s = rx.sub(rep, s)
    return re.sub(r"\s+", " ", s)[:90]


def classify(tool, inp, role, out_len=0):
    """(kind, key, the matching command or the read's path) for one tool call; `out_len`: its output's chars."""
    if tool not in ("shell", "bash"):
        path = str(inp.get("path") or inp.get("filePath") or "")
        whole = tool == "read" and not (inp.get("offset") or inp.get("limit"))
        if whole and SEARCHED.search(path.replace("\\", "/")):
            return "REPLACEABLE", "searched-doc-whole", path
        if whole and out_len > OWN_MAX and OWN.search(path.replace("\\", "/")):
            return "REPLACEABLE", "own-output-whole", path
        return "BUILTIN", tool + ("-whole" if whole else ""), path
    c = inp.get("command") or ""
    if m := ROLE_TOOL.search(c):
        t = re.search(r"tools[\\/]([\w./\\-]+\.(?:py|ps1|sh|mjs|js))\s*([\w-]*)", c[m.start():], re.I)
        return "ROLE-TOOL", (t.group(1).replace("\\", "/") + " " + t.group(2)).strip() if t else norm(c), ""
    hits, loose = [], 0
    for stages in commands(c):
        text = " | ".join(stages)
        hit = next((i for i, (_, rx, _, roles, check) in enumerate(RULES) if (roles is None or role in roles)
                    and rx.search(text) and (check is None or check(stages))), None)
        if hit is not None:
            hits.append((hit, text))
        elif LOOKUP.match(stages[0]):
            loose += 1
    if hits:
        i, text = min(hits)
        return ("MIXED" if loose and RULES[i][0] not in WHOLE else "REPLACEABLE"), RULES[i][0], text
    return ("ADHOC" if ADHOC.search(c) else "RAW"), norm(c), ""


def lookup_target(tool, inp):
    """What a call looks up when it is one read-only command: a read's file name, the `grep` or `glob` tool's
    pattern, a one-command shell search's pattern or a `Get-Content`'s file name (a `cd` before it aside); else None."""
    if tool == "read":
        return re.split(r"[\\/]", str(inp.get("path") or inp.get("filePath") or ""))[-1] or None
    if tool in ("grep", "glob"):
        return str(inp.get("pattern") or "") or None
    cmds = [s for s in commands(inp.get("command") or "") if not CD_AT.match(s[0])] if tool in ("shell", "bash") else []
    if len(cmds) != 1:
        return None
    st = cmds[0][0]
    if SEARCH_AT.match(st):
        return search_args(st)[0]
    if m := re.match(AT + r"(?:get-content|gc|cat|type)(?=\s)", st, re.I):
        files = [t for t in TOKEN.findall(st[m.end():]) if not t.startswith("-")]
        return path_of(re.split(r"[)\[]", files[0])[0]).rsplit("/", 1)[-1] or None if files else None
    return None
