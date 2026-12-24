"""What is done again and again by hand (`agents`), or asked again and again (`owner`). One counter for both."""
import collections
import json
import re
import time

import common
from habits import calls
from tally import read

LEAST = 3
LONG = 3000  # characters that a call of a script brings back, above which it wants a quieter way
HELPER = 10, 3  # times, chats: a function typed anew
OUR_WORK = {"kit", "ci", "watch", "jobs", "flow", "research", "plan", "design", "groom", "audit", "vault"}  # a folder of `.work/` that is no job
RUN = re.compile(
    r"\bkit(?:\.py)?['\"]?\s+[a-z]+|tools[/\\][\w/\\.-]+\.(?:py|mjs|js|ps1|sh)(?:\s+[a-z][\w-]*)?|\.work[/\\][\w.-]+(?:[/\\][\w.-]+)?|"
    r"\bgit\s+(?:-C\s+(?:'[^']*'|\"[^\"]*\"|\S+)\s+)?[a-z][\w-]*|\bssh\s+\w+|\bnpm\s+run\s+\w+|\bnpx\s+[\w@/.-]+|\bdocker\s+\w+|"
    r"\b(?:cat|tail|head|grep|rg|sed|awk|find|wc|jq|curl)\b(?:\s+-[\w-]+)?|\bpytest\b|\bplaywright\b|\bnvidia-smi\b|\bopencode\s+[a-z]+|"
    r"\b(?:Get|Set|Add|Select|Remove|New|Start|Stop|Test|ConvertFrom|ConvertTo|Measure|Sort|Where|Invoke|Copy|Move|Out|Write)-[A-Z]\w+")
FILE = re.compile(r"(?<![\w.:/\\-])[\w.:/\\-]*[\w-]\.(?:md|jsonl?|csv|log|txt|py|tsx?|m?js|ya?ml|toml|ps1|sh)\b")
SCRIPT = re.compile(r"kit [a-z]+$|tools/\S+\.(?:py|mjs|js|ps1|sh)")
FUNCTION = re.compile(r"(?:^|[;\n{])\s*function\s+([A-Za-z_][\w-]*)|(?:^|[;\n])\s*([A-Za-z_]\w*)\s*\(\)\s*\{", re.I)
TEXT = re.compile(r"[\w-]+-brief\.md|(?:[A-Za-z]:/)?[\w.-]+/[\w./-]+\.md")
DO = {"by hand": "one script or one command for it",
      "read": "what they look for belongs in their text, or in a smaller file",
      "start": "a file that holds what is the same each time, and a start that names it",
      "long answer": "a quieter way, or a filter, for this command",
      "function": "a script that all can call"}
# words that make no other ask of it
SMALL = set("a an the please can could would you i me my we it is are be to of in on for and or now again just also do does did so then this that ok yes no".split())
LIKE, WORDS = 0.6, 40  # so many of the words are the same; a longer message tells a story of its own


def again(who, days=7, now=None):
    """[{"what", "times", "example"}], done or asked three times or more: `agents` the dearest first, `owner` the most asked first.
    For `agents` also `kind`, `chats`, `chars` (written and read back), `who` (the role that does it most) and `do`."""
    since = int(((now or time.time()) - days * 86400) * 1000)
    if who not in ("agents", "owner"):
        raise ValueError(f"again: {who!r} is neither agents nor owner")
    return _agents(since) if who == "agents" else _owner(since)


def _agents(since):
    seen, project = {}, common.main_tree().name

    def note(key, kind, sid, role, example, chars):
        one = seen.setdefault(key, {"what": key, "times": 0, "example": example, "kind": kind, "in": set(), "chars": 0, "back": 0, "roles": collections.Counter()})
        one["times"] += 1
        one["in"].add(sid)
        one["roles"][role] += 1
        one["chars"] += sum(chars)
        one["back"] += chars[1]
    with read.database() as db:
        for sid, chat in calls.chats(db, since).items():
            for c in calls.of(db, sid, since):
                chars = len(json.dumps(c.given, ensure_ascii=False)), len(c.out) + len(c.error)
                if got := shape(c, project):
                    note(*got, sid, chat["role"], c.text, chars)
                for name in {(a or b).lower() for a, b in FUNCTION.findall(c.text if c.tool == "shell" else "")}:
                    note(f"function {name}", "function", sid, chat["role"], c.text, (chars[0], 0))
    out = []
    for one in seen.values():
        n, kind = len(one.pop("in")), one["kind"]
        if kind == "script":
            kind = one["kind"] = "long answer" if one["back"] / one["times"] >= LONG else None
        if kind and one["times"] >= (HELPER[0] if kind == "function" else LEAST) and n >= {"function": HELPER[1], "read": LEAST}.get(kind, 1):
            out.append({**one, "chats": one["times"] if kind == "start" else n, "who": one["roles"].most_common(1)[0][0], "do": DO[kind],  # each start is a chat
                        "example": calls.short(one["example"], 120)})
    return sorted(out, key=lambda x: (-x["chars"] * x["chats"], x["what"]))


def shape(c, project):
    """(what it is without what differs each time, its kind), or None for a call that is no routine."""
    if c.tool == "read":
        path = plain(c.text, project)
        return None if "<" in path else (f"read {path}", "read")
    if c.tool == "subagent":
        if c.given.get("sessionID"):
            return None
        said = str(c.given.get("prompt") or "").replace("\\", "/")
        named = TEXT.search(said)
        return f"start {c.given.get('agent') or '?'}: {plain(named[0], project) if named else ' '.join(plain(said, project).split())[:70]}", "start"
    if c.tool != "shell":
        return None
    runs = list(dict.fromkeys(plain(re.sub(r"^git -C (?:'[^']*'|\"[^\"]*\"|\S+) ", "git ", re.sub(r"\bkit\.py['\"]?", "kit", re.sub(r"\s+", " ", x))), project)
                              for x in RUN.findall(c.text)))
    files = [x for x in dict.fromkeys(plain(x, project).lstrip("/") for x in FILE.findall(c.text))
             if x != "kit.py" and not x.endswith("/kit.py") and not any(r.split()[0].endswith(x) or x.endswith(r.split()[0]) for r in runs)]
    some = runs[:4] + files[:5 - min(4, len(runs))]
    if not some or len(some) == 1 and not SCRIPT.match(some[0]):  # one command needs no script
        return None
    script = bool(runs) and all(SCRIPT.match(x) or x.startswith(".work/") for x in some)
    return " + ".join(some), "script" if script else "by hand"


def plain(text, project):
    """The text without the names of lanes, jobs, chats and commits, long strings and numbers."""
    text, name = text.replace("\\", "/"), re.escape(project)
    text = re.sub(rf"(?i)(?:[a-z]:|~|(?<![\w.])/(?:Users|home))/(?:[\w. -]+/)*?{name}(?:-wt/[\w.-]+|/\.vibecode(?:/jobs/[\w.-]+)?)?/", "", text)
    text = re.sub(rf"{name}-wt/[\w.-]+", f"{project}-wt/<lane>", text)
    text = re.sub(r"\.work/([\w.-]+)/", lambda m: m[0] if m[1] in OUR_WORK else ".work/<job>/", text)
    text = re.sub(r"\bses_[A-Za-z0-9]{6,}", "<chat>", text)
    text = re.sub(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", "<commit>", text)
    text = re.sub(r"(['\"])[^'\"\n]{40,}\1", r"\1<text>\1", text)
    return re.sub(r"\b\d+\b", "<n>", text)


def _owner(since):
    asks = []
    with read.database() as db:
        mine = [sid for sid, c in calls.chats(db, since).items() if not c["parent"] and not c["ours"]]
    first = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(since / 1000))
    for sid in mine:
        asks += calls.asked(sid, first)
    groups = []
    for _, text in reversed(sorted(asks, key=lambda x: x[0])):  # the newest wording stands for them all
        text = re.sub(r"<(\w+)[^>]*>[\s\S]*?</\1>", " ", text)  # what was pasted or added is not his ask
        words = {w for w in re.findall(r"[^\W\d_]+", text.casefold())} - SMALL
        if len(words) < 2 or len(text.split()) > WORDS or re.match(r"\s*\[[\w-]+\]", text):  # `[watch] ...`: a script wrote it
            continue
        group = next((g for g in groups if len(words & g[0]) >= LIKE * len(words | g[0])), None)
        if group:
            group[1].append(text)
        else:
            groups.append((words, [text]))
    return [{"what": calls.short(min(some, key=len)), "times": len(some), "example": calls.short(some[0], 200)}
            for _, some in sorted(groups, key=lambda g: -len(g[1])) if len(some) >= LEAST]


def routines(days, now, top):
    some = again("agents", days, now)
    if not some:
        print(f"none: nothing was done by hand {LEAST} times or more")
        return 0
    print(read.table(("What", "Times", "Chats", "Tokens, about", "Who", "Do", "Example"), [
        (x["what"][:90], x["times"], x["chats"], read.short(x["chars"] / 4), x["who"], x["do"], x["example"]) for x in some[:top]]))
    if len(some) > top:
        print(f"{len(some) - top} more, each cheaper: --top {min(len(some), 999)}")
    return 0
