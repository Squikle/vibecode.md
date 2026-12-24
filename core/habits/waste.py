"""What costs an agent steps or context, in one chat. Each rule names the way that costs less."""
import collections
import itertools
import re

import common
from habits.shell import DIFF, HERESTR, KIT, QUOTED, READ, SEARCH, TOKEN, commands, looked_for, names, search

# least: so often in one chat before it counts; total: so often in all chats of a role; part: the rule is silent without it
Rule = collections.namedtuple("Rule", "least total what do part", defaults=(None,))
RULES = {
    "waits": Rule(3, 3, "sleeps between looks", "start it in the background and go on: the coding tool says when it ends"),
    "one-by-one": Rule(5, 5, "lookups one after the other, none of which needed the one before", "put them all in one step"),
    "one-call": Rule(20, 20, "steps with a single call", "calls that do not need each other go in one step, a known order in one script"),
    "same-command": Rule(3, 3, "runs of the same command", "run it again only after a change; what is needed often is a script"),
    "same-error": Rule(2, 3, "the same error again", "read the message, then change the way: the same call fails again"),
    "rewrites": Rule(3, 3, "times one file was written whole", "write it once, then edit it"),
    "cd": Rule(10, 20, "commands that begin with `cd`", "give the call its folder (`workdir`)"),
    "whole": Rule(1, 3, "long files read whole", "`kit map <file>` or `kit section <doc>` first, then the lines it names", "lookup"),
    "big": Rule(1, 3, "answers longer than 15,000 characters", "ask for less: a filter, a range or a count"),
    "own-output": Rule(1, 3, "own saved outputs read whole", "let the command print only the answer, or read the lines that count"),
    "lookups": Rule(15, 20, "searches and file dumps by hand", "`kit grep`, `kit who`, `kit map`: cut to size, with the function around a hit", "lookup"),
    "find-code": Rule(1, 20, "searches for where a name is declared", "`kit map --find <name>`, or `kit who <name>` with its uses", "lookup"),
    "find-docs": Rule(1, 20, "searches through all docs", "`kit find <words>`", "find"),
    "whole-change": Rule(1, 20, "whole changes read as a raw diff", "`kit pack <id>`: one file, with what became weaker first", "pack"),
    "job-list": Rule(1, 20, "sweeps over all lanes by hand", "`kit batch` lists every open job", "branch"),
    "into-chats": Rule(1, 20, "looks into the coding tool's own store", "`kit tally now`, `kit find`, `kit habits chat <id>`", "tally"),
    "plan-by-hand": Rule(1, 5, "changes to the plan with a raw write", "`kit plan`", "plan"),
    "tests-first": Rule(1, 3, "test runs by a reviewer before any edit of its own", "the gate ran them: its last word stands in the pack"),
    "raw-tests": Rule(1, 20, "runs of tests by hand", "`kit test <files>`: only the red ones, each with its reason", "lookup"),
    "long-message": Rule(1, 3, "messages of more than 300 words to another agent", "name the file that says it; what it needs and no file has may stay"),
    "how-message": Rule(1, 3, "messages to another agent with code in them", "say what and where; how is in its text and its files"),
}
ROLE = {"whole-change": "reviewer", "tests-first": "reviewer", "job-list": "coordinator", "into-chats": "coordinator"}
BIG, WHOLE, OWN, WORDS = 15_000, 20_000, 12_000, 300
SHARE, ROW = 0.8, 10  # `one-call`: so many of its steps, and so many in a row
WAIT = re.compile(r"start-sleep|\bsleep\s+\d|wait-process[^|;\n]*-timeout", re.I)
CD = re.compile(r"^\s*(cd|set-location|sl|pushd|push-location)\s+[^;&|\n]+(;|&&|\n)", re.I)
PACK = re.compile(r"(^|[\\/\s])pack[^\\/\s]*\.md\b", re.I)  # meant to be read whole, once
SAVED = re.compile(r"[\\/](opencode[\\/](tool-output|shell)|scratchpad)[\\/]", re.I)
MISS = re.compile(r"^\s*(no files found|no matches found|0 matches|no hit|\(no output\)|$)", re.I)
TESTS = re.compile(r"\bkit(?:\.py)?['\"]?\s+(?:test|gate)\b|\bgate\.py['\"]?\s+run\b|-m\s+unittest\b|\bpytest\b|\bvitest\b|\bplaywright\s+test\b", re.I)
RAW = re.compile(r"-m\s+(?:unittest|pytest)\b|(?:^|[;&|\n]\s*|[\\/])pytest(?:\.exe)?(?=\s|$)", re.I)
NAMED = re.compile(r"\^?\s*(?:export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|const|class|interface|type|enum)|"
                   r"(?:async\s+)?(?:function\*?|def|class|interface))\s+[\w$]+\s*(?:\\b|\\?\()?", re.I)
STATS = {"--stat", "--name-only", "--shortstat", "--name-status", "--numstat", "--dirstat", "--no-index", "--"}
REV = re.compile(r"(?:[0-9a-f]{6,40}|HEAD|@|(?:origin/)?[\w-]+|\$\w+)(?:[~^]\d*)*", re.I)
SWEEP = re.compile(r"^\s*git\s+(-C\s+\S+\s+)?worktree\s+list\b|(?:^\s*(?:foreach|for)\b|(?:%|foreach-object)\s*\{)[\s\S]*\bgit\s.*\blog\s+-1\b", re.I)
STORE = re.compile(r"\bopencode\s+(session|export)\b|opencode\.db", re.I)
PLAN = re.compile(r"(set-content|out-file|writealltext|add-content|>>?)[^|;]*BACKLOG", re.I)


def there(part):
    return part is None or (common.HERE / part / "cli.py").is_file()


def hits(role, calls):
    """{rule: (times, example)} of one chat."""
    out, eg = collections.Counter(), {}

    def hit(rule, example, times=1):
        out[rule] += times
        eg.setdefault(rule, example)
    edited = raw = asked = 0
    looked = None
    writes, runs, errors = (collections.Counter() for _ in range(3))
    for c in calls:
        for rule, example in _each(c, bool(edited)):
            hit(rule, example)
        edited += c.tool in ("edit", "write")
        writes[c.text] += c.tool == "write"
        if c.tool == "shell":
            runs[c.text.strip()] += 1
            mine = [x for x in KIT.findall(QUOTED.sub("", c.text)) if x in ("map", "who", "grep", "tail", "section", "find", "relate")]
            asked += bool(mine)
            by_hand = not mine and next((x[0] for x in commands(c.text) if SEARCH.match(x[0]) or READ.match(x[0])), None)
        else:
            by_hand = c.tool == "grep" and str(c.given.get("pattern") or "a grep")
        if by_hand:
            raw, looked = raw + 1, looked or by_hand
        if c.failed and not c.error.startswith("gate: "):  # a guard's refusal is counted by its own rule
            errors[re.sub(r"\d+", "N", f"{c.text[:80]} -> {c.error[:60]}")] += 1
    for rule, counted in (("rewrites", writes), ("same-command", runs), ("same-error", errors)):
        for what, n in counted.items():
            if n >= RULES[rule].least:
                hit(rule, what, n)
    if raw >= RULES["lookups"].least and raw >= 2 * asked:
        hit("lookups", looked, raw)
    steps = [list(x) for _, x in itertools.groupby(calls, lambda c: c.step)]
    if (row := _row(steps))[0]:
        hit("one-by-one", row[1], row[0])
    ones = [len(x) == 1 for x in steps]
    if ones and sum(ones) >= SHARE * len(ones) and max((len(list(x)) for one, x in itertools.groupby(ones) if one), default=0) >= ROW:
        hit("one-call", f"{sum(ones)} of {len(ones)} steps", sum(ones))
    return {rule: (n, eg[rule]) for rule, n in out.items() if n >= RULES[rule].least and ROLE.get(rule, role) == role and there(RULES[rule].part)}


def _each(c, edited):
    """(rule, example) of each rule that one call meets."""
    if c.tool == "read":
        if not (c.given.get("offset") or c.given.get("limit")):
            if SAVED.search(c.text):
                if len(c.out) > OWN:
                    yield "own-output", c.text
            elif len(c.out) >= WHOLE and not PACK.search(c.text):
                yield "whole", c.text
        return
    if c.tool == "subagent":
        said = str(c.given.get("prompt") or "")
        yield from [("long-message", said)] * (len(said.split()) > WORDS) + [("how-message", said)] * ("```" in said)
        return
    if len(c.out) >= BIG:
        yield "big", c.text
    if c.tool != "shell":
        return
    bare = QUOTED.sub("''", HERESTR.sub("''", c.text))
    if m := WAIT.search(bare):
        yield "waits", _near(m)
    if m := CD.match(c.text):
        yield "cd", _near(m)
    if (m := TESTS.search(bare)) and not edited:
        yield "tests-first", _near(m)
    if m := RAW.search(bare):
        yield "raw-tests", _near(m)
    found, loose = {}, False  # a line that also looks for what no rule covers is no waste
    for stages in commands(c.text):
        if rule := _covered(stages):
            found.setdefault(rule, " | ".join(stages))
        elif SEARCH.match(stages[0]) or READ.match(stages[0]) or DIFF.match(stages[0]):
            loose = True
    yield from () if loose else found.items()


def _near(m):
    """The command around a match, from its line."""
    return re.split(r"[;\n]|&&", m.string[:m.start() + 1])[-1].lstrip()[:-1] + re.split(r"[;\n]|&&", m.string[m.start():])[0]


def _covered(stages):
    """The rule for a command that a command of the kit does better."""
    whole = " | ".join(stages)
    if got := search(stages[0]):
        pattern, paths = got
        docs = names()[1]
        if any(p in (docs, f"{docs}/specs") for p in paths) and all(p == docs or p.startswith((f"{docs}/", f":!{docs}")) for p in paths):
            return "find-docs"
        wide = all(p in ("", ".") or p.count("/") <= 1 and "." not in p.rsplit("/", 1)[-1] for p in paths)
        return "find-code" if "|" not in pattern and wide and NAMED.fullmatch(pattern) else None
    if m := DIFF.match(stages[0]):
        toks = TOKEN.findall(stages[0][m.end():])
        revs = [t for t in toks if t[0] != "-" and not re.match(r"\d*>", t)]
        two = m[1].lower() == "diff" and len(revs) == 2 and all(REV.fullmatch(r) for r in revs)
        return "whole-change" if not any(t.split("=")[0].lower() in STATS for t in toks) and (two or any(".." in r for r in revs)) else None
    return "job-list" if SWEEP.search(whole) else "into-chats" if STORE.search(whole) else "plan-by-hand" if PLAN.search(whole) else None


def _row(steps):
    """(how many, the last) of the longest row of steps with one lookup each that the step before did not lead to. A try after
    a miss needed the miss."""
    best, row, before = (0, ""), 0, None
    for step in steps:
        target = looked_for(step[0]) if len(step) == 1 else None
        if not target:
            row, before = 0, None
            continue
        free = before is not None and not before.says(MISS, 200) and not before.says(re.compile(re.escape(target), re.I))
        row, before = row + 1 if free else 0, step[0].out
        best = max(best, (row, step[0].text), key=lambda x: x[0])
    return best
