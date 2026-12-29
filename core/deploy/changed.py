"""The changes of vibecode's core in this project, for `kit status`. Each stands in the commit that `kit merge` made of it, with the owner's yes
(`branch/core_change.py`)."""
import collections
import contextlib
import json
import re

import common
from deploy import look

RECORD = re.compile(r'^Core: (.*); words: "(.*)"; job (\S+); kit (\S+)$', re.M)


def record(what: str, words: str, job: str) -> str:
    return f'Core: {what}; words: "{words}"; job {job}; kit {_version()}'


def _version() -> str:
    return common.read(common.HERE / "VERSION").strip()


def show(top, odd) -> None:
    """Each change of the core that holds here, and each judge that runs weaker; none: nothing is said. `odd`: the files that are not as the kit's manifest says."""
    version = _version()
    log = look.ask(top, "log", "--first-parent", "-E", "--grep=^Core: ", "--format=%H\x1f%cs\x1f%B\x1e", "HEAD") or ""
    rows = [(day, *said.groups()) for row in log.split("\x1e") if row.strip() for sha, day, text in [row.strip().split("\x1f")]
            if (said := RECORD.search(text)) and _stands(top, sha, odd)]
    if rows:
        print(f"CORE changed here: {len(rows)}", flush=True)
    for day, what, words, job, made in rows:
        print(f'CORE {day} {job}: {what}; their words: "{words}"; take back: say "undo {job}"' + f"; look again: made under {made}, and this is {version}" * (made != version), flush=True)
    _judges(top)


def _judges(top) -> None:
    """Each role that judges and runs weaker than what ships: it misses more, and nobody sees that. `kit owner role` sets it, or a hand."""
    if not (common.HERE / "branch/core_change.py").is_file():  # a kit without that part
        return
    from branch import core_change
    said = (common.read(top / ".work/kit/owner.json") or {}).get("role") or {}
    for who, ships, runs in core_change.judges(top):
        one = said.get(who) or {}
        meant = one.get("model") == runs["model"] and one.get("effort", runs["effort"]) == runs["effort"]  # else somebody wrote this one in later
        words = " ".join(str(meant and one.get("words") or "").split())[:160]
        open_ = " (of the model; which effort they meant was not kept)" * ("effort" not in one and runs["effort"] != ships["effort"])
        print(f"WEAKER {who} runs on {runs['model']}, effort {runs['effort']}, and vibecode ships {ships['model']}, effort {ships['effort']}: it may miss more; "
              + (f'their words: "{words}"{open_}' if words else "no word of theirs to `kit owner role` is on record for it"), flush=True)


def _stands(top, sha: str, odd) -> bool:
    """Does anything of this change still hold? Nothing does once each line and each setting it touched is as it was before."""
    seen = False
    for path in (look.ask(top, "diff", "--name-only", "--no-renames", "-z", f"{sha}^", sha) or "").split("\0"):
        if path.startswith((look.KIT, common.engine().OWN["guarded"][0])):
            held = path in odd  # an update writes them anew
        elif path.startswith(".kit/") or path.endswith(("AGENTS.md", "CLAUDE.md")):
            before, then, now = (_marks(top, x, path) for x in (f"{sha}^", sha, "HEAD"))
            held = any(before[x] != then[x] and (now[x] - before[x]) * (then[x] - before[x]) > 0 for x in before | then)
        else:
            continue
        if held:
            return True
        seen = True
    return not seen


def _marks(top, commit: str, path: str) -> collections.Counter:
    """How often each line stands in a text; of settings each single one, however the file is written."""
    text = look.ask(top, "show", f"{commit}:{path}") or ""

    def single(value, at=()):
        if isinstance(value, dict):
            return [y for key, x in value.items() for y in single(x, (*at, key))]
        return [y for x in value for y in single(x, (*at, "[]"))] if isinstance(value, list) else [(at, repr(value))]
    with contextlib.suppress(ValueError):
        if path.endswith(".json"):
            return collections.Counter(single(json.loads(text or "{}")))
    return collections.Counter(x.strip() for x in text.splitlines() if re.search(r"\w", x))
