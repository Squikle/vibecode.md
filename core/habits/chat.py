"""Where the tokens of a chat went, and what the agents of each role read."""
import bisect
import collections
import re
import statistics

import common
from habits import calls, errors, waste
from habits.shell import KIT, SEARCH, commands, inside
from tally import read

KINDS = [(name, re.compile(says, re.I)) for name, says in (
    ("waits", r"wait-process|start-sleep|get-process|\bsleep \d|\bwait \$"), ("browser tests", r"playwright|\be2e\b|cypress"),
    ("tests", r"pytest|vitest|jest|go test|cargo test|unittest"), ("build", r"\bnpm |\bpnpm |\byarn |\btsc\b|cargo build|\bmake\b"), ("docker", r"docker"),
    ("ssh", r"\bssh\b"), ("logs", r"\.log\b|get-content.*-tail|\btail\b"), ("git", r"\bgit\b"), ("search", r"select-string|\brg\b|\bgrep\b"),
    ("files", r"get-content|\bcat\b|\bhead\b"))]
OVERFLOW = re.compile(r"[\\/]opencode[\\/](tool-output|shell)[\\/]|[\\/]\.local[\\/]share[\\/]opencode[\\/]", re.I)
SCRATCH = re.compile(r"[\\/](temp|tmp)[\\/]", re.I)
SHELL_READ = re.compile(r"\b(?:get-content|gc|cat|type)\s+(?:-path\s+|-raw\s+)*(?:'([^']+\.\w+)'|\"([^\"]+\.\w+)\"|([\w.:\\/-]+\.\w+))|\bkit(?:\.py)?['\"]?\s+section\s+([\w./-]+)", re.I)
RANGED = re.compile(r"-totalcount|-tail|-head|-first|-skip|-index|select-object|\bsection\b|\bhead\b|\btail\b", re.I)
TOOLS = {"grep": "search", "glob": "search", "subagent": "answers of agents", "webfetch": "web", "websearch": "web", "edit": "edits", "write": "edits"}
JOB = 10  # calls
WHOLE = 20 * 1024


def _kind(c):
    if c.tool != "shell":
        return c.tool
    if m := KIT.search(c.text):
        return f"kit {m[1]}"
    return next((name for name, says in KINDS if says.search(c.text)), "other commands")


def chat(name, finds=False):
    with read.database() as db:
        some = {k: c for k, c in calls.chats(db, 0).items() if k == name or len(name) > 6 and k.startswith(name)}
        if len(some) != 1:
            common.refuse(f"{len(some) or 'no'} chats of this project are called {name!r}", "its whole id: `kit tally cost --role <role>` lists them", 2)
        (sid, c), = some.items()
        asked, did = [r for r in read.requests(db, sid=sid) if r.step], calls.of(db, sid)
    found = sorted(waste.hits(c["role"], did).items(), key=lambda x: -x[1][0])
    least = "\n".join(f"- {n} x {waste.RULES[rule].what}, e.g. \"{calls.short(example)}\". Do: {waste.RULES[rule].do}" for rule, (n, example) in found)
    if finds:
        print(least or "none")
        return 0
    full = [r.tokens[0] + r.tokens[2] + r.tokens[3] for r in asked if r.tokens]
    print(f"{sid}, {c['role']}: {calls.short(c['title'])}")
    if not full:
        print("no finished request yet" if not asked else f"{len(asked)} requests, none with a token count")
        return 0
    print(f"{len(asked)} requests{f', {len(asked) - len(full)} without a token count' * (len(full) < len(asked))}. Context: {read.short(full[0])} at first, "
          f"{read.short(sum(full) / len(full))} on average, {read.short(full[-1])} at last. Sent in all: {read.short(sum(full))}.\n")
    at, kinds, big = [r.at for r in asked], collections.defaultdict(lambda: [0, 0, 0]), []
    size = [sum(r.tokens[i] for i in (0, 2, 3)) if r.tokens else None for r in asked]
    cuts, last = [], None  # where the context shrank to half: what stood before is sent no more
    for i, n in enumerate(size):
        cuts += [i] if last and n and n < last / 2 else []
        last = n or last
    for x in did:  # each later request sends an answer again
        first = bisect.bisect_right(at, x.at)
        after = next((i for i in cuts if i > first), len(at)) - first
        for i, n in enumerate((1, len(x.out), len(x.out) / 4 * after)):
            kinds[_kind(x)][i] += n
        big.append((len(x.out) / 4 * after, len(x.out), _kind(x), x.text))
    print(read.table(("Kind", "Calls", "Characters", "Sent again, about, in tokens"), [
        (k, n, read.short(chars), read.short(again)) for k, (n, chars, again) in sorted(kinds.items(), key=lambda x: -x[1][2])[:9]]))
    print("\nThe dearest answers:")
    print("\n".join(f"- {read.short(cost)} tokens, {read.short(chars)} characters, {kind}: {calls.short(text)}"
                    for cost, chars, kind, text in sorted(big, key=lambda x: -x[0])[:5]) or "- none")
    wrong = [(name or calls.short(line), command) for _, name, _, line, command in errors.of(did)]
    if wrong:
        print("\nErrors:")
        for name, n in collections.Counter(name for name, _ in wrong).most_common(5):
            print(f"- {n} x {name}: {calls.short(dict(reversed(wrong))[name])}")
    print("\nWhat costs less:")
    print(least or "- nothing stands out")
    return 0


def place(path, docs, tops):
    """(class, name) of a file that was read."""
    name = inside(path)
    if re.match(r"[A-Za-z]:|/|~", name):
        return "saved outputs" if OVERFLOW.search(path) else "scratch" if SCRATCH.search(path) else "outside", None
    first = name.split("/")
    if first[-1] == "AGENTS.md" or name.startswith((f"{docs}/workflow/", "tools/kit/", ".opencode/")):
        return "rules", name
    if name.startswith(".work/"):
        return ".work", name
    if name.startswith(f"{docs}/"):
        return "/".join(first[:-1][:2]), name
    return f"code: {'/'.join(first[:-1][:2])}" if first[0] in tops and len(first) > 1 else "code: other", name


def _read(c, docs, tops):
    """(class, file or None, was it a part) of a call."""
    if c.tool == "read":
        return *place(c.text, docs, tops), bool(c.given.get("offset") or c.given.get("limit"))
    if c.tool != "shell":
        return TOOLS.get(c.tool, "other"), None, True
    for m in SHELL_READ.finditer(c.text):
        kind, name = place(next(filter(None, m.groups())), docs, tops)
        if name:
            return kind, name, bool(RANGED.search(c.text))
    if m := KIT.search(c.text):
        return f"kit {m[1]}", None, True
    if any(SEARCH.match(x) for some in commands(c.text) for x in some):
        return "search", None, True
    kind = _kind(c)
    return "tests" if kind == "browser tests" else kind if kind in ("tests", "git", "logs", "search") else "commands", None, True


def reads(since, role, top):
    """By role: how much one job reads. By class: whole files and files read again. In KB of text."""
    jobs, kinds = collections.defaultdict(list), collections.defaultdict(lambda: [0] * 6)
    docs, tops = common.docs_folder(), set(common.git("ls-tree", "-d", "--name-only", "HEAD", cwd=common.main_checkout()).split("\n"))
    with read.database() as db:
        for sid, c in calls.chats(db, since).items():
            some = calls.of(db, sid, since) if role in (None, c["role"]) else []
            if len(some) < JOB:
                continue
            files, rules = collections.Counter(), 0
            for x in some:
                kind, name, part = _read(x, docs, tops)
                size, again = x.out.size, name in files
                whole = bool(name) and not part and size > WHOLE
                kinds[kind] = [a + b for a, b in zip(kinds[kind], (size, 1, whole, size * whole, again, size * again))]
                rules += size * (kind == "rules")
                files.update({name: size} if name else {})
            jobs[c["role"]].append((sum(x.out.size for x in some), rules, files))
    if not jobs:
        print(f"none: no chat with {JOB} calls or more in this time")
        return 0
    kb = lambda n: f"{n / 1024:,.0f}"  # noqa: E731
    print(read.table(("Role", "Jobs", "KB of a job", "of it rules", "Most read, KB in all"), [
        (r, len(some), *(kb(statistics.median(x[i] for x in some)) for i in (0, 1)),
         ", ".join(f"{calls.short(name, 200)} {kb(n)}" for name, n in sum((x[2] for x in some), collections.Counter()).most_common(3)))
        for r, some in sorted(jobs.items(), key=lambda x: -sum(y[0] for y in x[1]))]))
    print("\nA job here is a chat with 10 calls or more; its KB are the middle of all jobs of the role.\n")
    print(read.table(("What", "KB", "Calls", "Long files whole", "KB", "Read again", "KB"), [
        (calls.short(k), kb(a), n, w, kb(wk), g, kb(gk)) for k, (a, n, w, wk, g, gk) in sorted(kinds.items(), key=lambda x: -x[1][0])[:top]]))
    return 0
