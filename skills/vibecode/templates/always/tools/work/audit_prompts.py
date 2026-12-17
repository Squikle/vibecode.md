"""coord-audit.py's checks of the messages: the spawn prompts, a brief's closing line and what is said to the owner.
Plain data in, one finding each out; `coord-audit.py` loads the data from the session database."""
import re

# Thresholds (value, seed), as coord-audit.py's LIMITS. seed = the kit's guess: tune each in place on your digests.
LIMITS = {
    "prompt_words": (300, True),    # a spawn prompt past this is counted, never a trip: its length is the owner's call
    "prompt_over": (0.25, True),    # the share of spawn prompts over prompt_words, shown beside it (a cap once tripped
                                    # here overrode an owner who wanted full context)
    "prompt_how": (0.10, True),     # share with a code fence (the brief holds the how; a file:line is an input path)
    "brief_line": (0, False),       # any role's brief with no `Brief:` closing line (docs/PROMPTS.md, the brief)
    "owner_numbers": (0, True),     # any text to the owner naming a number or slug with no quoted screen words
}
HOW = re.compile(r"```")
NUMBERED = re.compile(r"\b(?:items?|findings?|rows?|rules?) #?\d+", re.I)
QUOTED = re.compile(r'"[^"\n]{2,}"|“[^”\n]{2,}”')  # words of the screen, in double quotes
# A bare three-digit row id and a backticked slug count too. Not an id: a number in backticks (a sha, a gate line, a
# file:line), a pin's [tag], one inside a path, a time, a range's `~`, 3,800 or 107/0, and a count: after "of",
# "other", "only"... or a table bar, or before a plural or a unit ("191 files", "226 real answers").
TICKED = re.compile(r"`([^`\n]+)`")
SLUG = re.compile(r"(?!aria-|data-)[a-z][a-z0-9]*(?:-[a-z0-9]+)+")  # an `aria-pressed` is markup, no row
TAG = re.compile(r"\[[a-z0-9._-]+\]")
ROW_ID = re.compile(r"(?<![\w~:/.,\\–-])\d{3}(?![\w%]|-[a-z]|[.:,]\d|/\d{1,2}\b|/\d{4})"  # -[a-z]: "400-line"
                    r"(?:\*\*)?\)?(?:\s+(\S+)(?:\s+(\S+))?)?")
COUNT_BEFORE = re.compile(r"(?:\b(?:of(?: the| its| them| all)?|other|over|under|to|about|nearly|only)|\|)\s*(?:\*\*)?$",
                          re.I)
VERBS = {"is", "was", "has", "needs", "gets", "does", "goes", "waits", "blocks", "merges", "passes", "fails", "lands",
         "ships", "stays", "takes", "adds", "its", "this", "as", "us", "yes"}


def finding(check, value, limit, trip, evidence, guard):
    return {"check": check, "value": value, "limit": limit[0], "seed": limit[1],
            "trip": bool(trip), "evidence": evidence, "guard": guard}


def words(text):
    return len(text.split())


def check_prompts(prompts):
    """prompts: [{'id', 'tag', 'text'}], each child's first user message."""
    lw = LIMITS["prompt_words"][0]
    over = [p for p in prompts if words(p["text"]) > lw]
    how = [p for p in prompts if HOW.search(p["text"])]
    n = max(len(prompts), 1)
    ws = sorted(words(p["text"]) for p in prompts) or [0]
    out = [finding(f"spawn prompts over {lw} words", round(len(over) / n, 2), LIMITS["prompt_over"], False,
                   f"{len(over)}/{len(prompts)}; median {ws[len(ws) // 2]}, max {ws[-1]}; "
                   + ", ".join(f"{p.get('tag') or p['id']} {words(p['text'])}" for p in
                               sorted(over, key=lambda p: -words(p["text"]))[:3]),
                   "none: a report, never a trip; a long prompt with the how in it is the code-fence check's")]
    out.append(finding("spawn prompts with a code fence", round(len(how) / n, 2),
                       LIMITS["prompt_how"], len(how) / n > LIMITS["prompt_how"][0],
                       f"{len(how)}/{len(prompts)}: " + ", ".join(p.get("tag") or p["id"] for p in how[:5]),
                       "the same linter: no code fence in a spawn prompt"))
    return out


def check_briefs(prompts):
    """prompts: [{'id', 'tag', 'agent', 'text'}]. A role's brief asks for the reply's last line `Brief: ok` or
    `Brief: limited by "<line>"` (docs/PROMPTS.md, the brief: every spawn but a `helper`'s)."""
    roles = [p for p in prompts if p.get("agent") != "helper"]
    bare = [p for p in roles if "Brief:" not in p["text"]]
    lim = LIMITS["brief_line"]
    return finding("briefs with no Brief: line", f"{len(bare)}/{len(roles)}", lim, len(bare) > lim[0],
                   ", ".join(f"{p.get('agent')} {p.get('tag') or p['id']}" for p in bare[:5]),
                   "a prompt linter in the spawn path: the brief's closing line stands")


def _plural(w):
    w = (w or "").strip("*,.;:()").lower()
    return bool(re.fullmatch(r"[a-z]+s|ms|kb|mb|gb|tb|min|h|k|b|x|s|px|hz", w)) and w not in VERBS


def names_number(text):
    """True when text names an item, finding, row or rule number, a bare row id or a backticked slug."""
    if NUMBERED.search(text) or any(SLUG.fullmatch(s) for s in TICKED.findall(text)):
        return True
    x = TAG.sub(" ", TICKED.sub(" ", text))
    for m in ROW_ID.finditer(x):
        a, b = m.group(1) or "", m.group(2)
        count = (_plural(a) or a.lower() == "of" or re.match(r"\(~?\d", a)
                 or (a.lower() not in VERBS and "-" not in a and "'" not in a and _plural(b)))
        if not count and not COUNT_BEFORE.search(x[max(0, m.start() - 12):m.start()]):
            return True
    return False


def check_owner(texts):
    """texts: [{'id', 'text'}], what the root sessions said and asked the owner. "row 12", "finding 3", "306" or
    `login-page` with no quoted words of the screen makes the owner look the number up. Report only."""
    bare = [t for t in texts if names_number(t["text"]) and not QUOTED.search(t["text"])]
    lim = LIMITS["owner_numbers"]
    return finding("the owner asked by number", len(bare), lim, len(bare) > lim[0],
                   f"{len(bare)}/{len(texts)} texts: "
                   + " | ".join(" ".join(t["text"].split())[:60] for t in bare[:3]),
                   "a pre-send line: a number to the owner carries the screen words it means, in quotes")
