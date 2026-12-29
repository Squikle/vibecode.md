"""`kit roles start`: may this call of the tool `subagent` begin? The guard asks (`guard/starts.mjs`), with the call as JSON on the
standard input: {"by": the agent that calls, "session": its id, "role", "title", "text", "resumes": the id of a session or null}.
A refusal is one line. `kit spawn` asks the same of its own starts, as far as it applies there. What it prints of a start that may
begin: the owner's word it rests on, then the goal (`goal.py`), both for the guard to put into the order.

A start that owes a file is written down in `.work/kit/started/`: the rule `planning` of the tick looks whether the file came."""
import fnmatch
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import common
from engine import said as quotes
from roles import goal, roles

KEEP_S = 30 * 86400
LEAST_GB = 5  # the owner, 2026-12-23: "refuse under 5gb or so"; one agent is a program of about half a GB
SETTINGS = "settings-"  # how the key of a yes to an edit of the settings begins
NOT_YET = "not built yet: ask the owner"
ALONE = "without the owner's ask: "  # how the record of a start begins that need alone opened
WAITING = 3  # rows that need the role, for it to begin so
PASS = re.compile(r"\.work/plan/([^/]+)/")
WALLS = "tools/kit", ".opencode", ".kit", "opencode.json", "opencode.jsonc", "AGENTS.md", ".gitignore", ".gitattributes"  # guards and settings, and what hides a file from git


def main():
    text, entry = _judge()
    if above := goal.head(text, only=entry.get("values")):
        print(goal.MARK + above)
    return 0


def _judge():
    """The text of the call, when it may begin, and the role's entry."""
    try:
        call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        by, name, text, resumes = call["by"], call["role"], call.get("text") or "", call.get("resumes")
    except (ValueError, KeyError, TypeError, AttributeError):
        common.refuse("no start to judge on the standard input", "the guard calls this, nobody else", 2)
    main, engine = common.home(), common.engine()
    table, old = roles.table(main), None
    if resumes:
        old = engine.who(resumes) or common.refuse(f"no session {resumes}", "leave `sessionID` out: a new session begins")
        if name != old["agent"]:  # the coding tool would turn that session into the role that the call names
            common.refuse(f"this session runs as `{old['agent']}`", "name that one, or leave `sessionID` out: a new session begins")
    _known(table, by, name)
    if name not in table:  # an agent of the owner's own, in a chat of the owner's own
        return text, {}
    entry = table[name]
    allowed(name, entry)
    agent_file(name, common.desk())
    room(resumes)
    whose, title, sort, mine = call["session"], call.get("title") or "", None, []
    if old:
        whose, title = old["parent"] or whose, old["title"]
        mine = [x for x in started() if (x["by"], x["role"], x["title"]) == (whose, name, title)]
        if _line(text, "Result") is None:  # a word on the job it has
            _again([x for x in mine if x.get("ended") != "handed in"])
            return text, entry
    else:
        sort = kind(name, table, text)
    result = _result(name, entry, text)
    if same := [x for x in mine if x["result"] == result]:
        _rounds(name, entry, result)
        _again(same)
        return text, entry
    asked, about, found = _asked(table, by, name, text, result)
    _rounds(name, entry, result)
    if result:
        row = {"at": _now(), "role": name, "by": whose, "by_role": by, "title": title, "result": result,
               "asked": asked, "row": about, "said": found, "kind": sort}
        _keep(row | ({"began": mine[0].get("began", mine[0]["at"])} if mine else {}))
    return text, entry


def _known(table, by, name):
    caller = table.get(by, {})
    if "model" not in caller:  # a chat of the owner's own: they start whom they like
        return
    may = caller.get("may_spawn", [])
    if name in may:
        return
    ways = f"you may start {', '.join(f'`{x}`' for x in may)}" if may else "you may start none: do it yourself only if it is part of your own job, else say in your answer what is needed"
    if name == "general":
        common.refuse("`general` is no role of the kit: no rules, no model of its own, and nobody hears how it ends",
                      "start `hand` for a side job" if "hand" in may else f"a side job is for `hand`, which the coordinator starts; {ways}")
    common.refuse(f"`{by}` does not start `{name}`" if name in table else f"no role `{name}`", ways)


# What `kit spawn` asks too

def untouched():
    """A pull or a switch in the project may write into the kit's hidden folder: git writes over an ignored file and asks nobody. `kit.py`
    refuses while the project's git holds such a file; when it holds none any more, what was written still stands there. So once a commit
    of the project had one, no role starts on guards that the folder's own `main` does not have, also a new file. Settings alone may as
    well be the owner's own edit: they are asked, once for each state of them, and meanwhile a start is "not now", so no job is stopped."""
    if not common.place():
        return
    top, (odd, asks) = common.home(), edits()
    if odd and (by := common.git("log", "-1", "--all", "--reflog", "--format=%h", "--", f":(top,icase){common.HIDDEN}", ":(top,icase,glob)vi*~[0-9]*/**", cwd=top.parent)):
        if asks:
            common.refuse(f"are these settings the owner's own edit? {', '.join(x for x in odd if x.startswith('.kit/'))}, not saved in git, and commit {by} of the project once wrote into that folder",
                          f'ask them once, with what git -C "{top.as_posix()}" diff shows. Yes: the coordinator runs kit owner yes {asks} --words "<their words>", which saves it, and the start goes on. '
                          f'No: they say in their own `build` chat: run git -C "{top.as_posix()}" stash push -u -- .kit .opencode', 3)
        common.refuse(f"not as `main` of {top} has it: {', '.join(odd[:5])}" + f" and {len(odd) - 5} more" * (len(odd) > 5) + f"; commit {by} of the project wrote into that folder",
                      f'git -C "{top.as_posix()}" diff shows it. Ask the owner what stays. In their own `build` chat they have that committed there, and put the rest aside with `git -C \"{top}\" stash push -u -- <files>`, which keeps it; no agent discards it')


def edits():
    """(the guards and settings that `main` of the hidden folder has otherwise, the key of the owner's yes to them). The key holds for these
    very bytes, and is None when more is in it than settings and what `kit roles gen` makes of them."""
    top = common.home()
    odd = [x[3:] for x in common.git("status", "--porcelain", "-z", "--no-renames", "-uall", "--", *WALLS, cwd=top).split("\0") if x]
    now = {x: (top / x).read_bytes() if (top / x).is_file() else b"" for x in odd}
    if not any(x.startswith(".kit/") for x in odd):
        return odd, None
    rest = [x for x in odd if not x.startswith(".kit/")]
    made = roles._made(top, roles.entries(top)) if rest else {}
    if any(now[x].decode("utf-8", "replace").replace("\r\n", "\n") != made.get(x) for x in rest):
        return odd, None
    return odd, SETTINGS + hashlib.sha256(repr(sorted(now.items())).encode()).hexdigest()[:12]


def edited(odd):
    """When the newest of these settings was changed; of one that is gone, when its folder was. A pull gives a file the time of the pull."""
    at = [next(os.lstat(x) for x in (common.home() / one, *(common.home() / one).parents) if os.path.lexists(x)) for one in odd if one.startswith(".kit/")]
    return datetime.fromtimestamp(max(x.st_mtime for x in at)).isoformat(timespec="seconds")


def allowed(name, entry):
    """Nothing falls back: a model that may not run is a refusal."""
    untouched()
    known, top, model = roles.models(common.home()), common.owner("top_model"), entry["model"]
    if top and top not in known:
        common.refuse(f"top_model is {top}, which models.json does not have", "ask the owner which model may be the strongest here; on their word the coordinator runs: kit owner set top_model <model> --words \"<their words>\"")
    if top and known[model]["rank"] > known[top]["rank"]:
        common.refuse(f"{model} is stronger than {top}, the strongest the owner allows{both(name, runs=model)}",
                      f"ask the owner which holds: a stronger top model, or a weaker model for {name}. On their word the coordinator runs: kit owner set top_model {model} --words \"<their words>\" for the first, kit owner role {name} {top} --words \"<their words>\" for the second")


def room(sid=None):
    """No agent begins, and none that rests is woken, when the memory is short. `sid`: its session, when it has one."""
    engine = common.engine()
    free = engine.free_gb()
    if free is None:
        print("kit: free memory cannot be read here, so nothing holds this start back when it is short", file=sys.stderr)
    elif free < LEAST_GB and not (sid and any(x["id"] == sid and x["busy"] for x in engine.sessions())):
        common.refuse(f"{int(free * 10) / 10} GB of memory free, under {LEAST_GB}", "start nothing new, wait until an agent ends", 3)  # "not now": the tick asks again, and stops no job for it


def both(name, words=None, runs=None):
    """What the owner said of this role's model, and of the strongest one: side by side, for only they can end that. When another model
    than theirs `runs`, somebody wrote it in later: their words were not about that one."""
    said = common.read(common.work() / "kit" / "owner.json") or {}
    his = (said.get("role") or {}).get(name) or {}
    meant = his.get("model") and runs in (None, his["model"])
    words = words or (meant and his.get("words"))
    top = ((said.get("set") or {}).get("top_model") or {}).get("words")
    rows = [f"{what}: \"{x}\"" for what, x in ((f"of {name}", words), ("of the strongest", top)) if x]
    return f". The owner's words {'; '.join(rows)}" if rows else ""


def agent_file(name, top):
    """OpenCode takes another agent when the one it is asked for has no file, and says nothing."""
    made = roles._made(top, roles.entries(top))
    path = next(x for x in made if Path(x).stem == name)
    if (have := roles._text_of(top / path)) == made[path]:
        return
    why = f"{path} in {top} is {'not there' if have is None else 'not what `kit roles gen` makes'}: {name} would run by other rules, or not as {name}"
    common.refuse(why, "kit roles gen" if top == common.home() else "this folder is behind `main`: git merge main, then kit roles gen")


def kind(name, table, text):
    """A role with kinds is started as one of them, or it is said that none fits: else the owner's word on a model is passed by.
    Gives "other" when that was said, for the record."""
    kinds, said = table[name].get("kinds"), (_line(text, "Kind") or "").lower()
    if not kinds or said == "other":
        return "other" if kinds else None
    if said in kinds:
        common.refuse(f"the kind `{said}` of `{name}` is a role by itself", f"start `{name}-{said}`")
    rows = ", ".join(f"`{name}-{x}` ({table[f'{name}-{x}']['model']})" for x in kinds)
    common.refuse(f"the owner set another model for some of the work of `{name}`: {rows}",
                  f"start the one that this is, or say on a line `Kind: other` that it is none: then `{name}` runs on {table[name]['model']}")


def _line(text, word):
    """What stands behind `<word>:` on the first line that begins with it."""
    found = re.search(rf"^[ \t>*`-]*{word}:[ \t*`]*(.*?)[ \t*`]*$", text.replace("\r", ""), re.M)
    return found and found[1]


# What the coordinator owes with a start

def _result(name, entry, text):
    if ".work/" not in entry.get("gives", ""):
        return None
    said = (_line(text, "Result") or "").replace("\\", "/")
    if not re.fullmatch(r"\.work/[^<>|*?\":]+", said) or ".." in said.split("/"):
        common.refuse(f"`{name}` hands in a file, and this start does not say which: nobody would see that it never came",
                      f"add a line `Result: .work/<the file>`; it hands in {entry['gives']}")
    if (may := entry.get("edit")) and not any(fnmatch.fnmatchcase(said, x) for x in may):
        common.refuse(f"`{name}` may not write {said}, so it would never come", f"a `Result:` in {' or '.join(f'`{x}`' for x in may)}; it hands in {entry['gives']}")
    return said


def _asked(table, by, name, text, result):
    """(what opens the start of a role that begins only on the owner's ask, the row and their message when they wrote one), or
    (None, None, None) where nothing has to."""
    if not table.get(by, {}).get("default") or table[name].get("starts") != "asked":
        return None, None, None
    if _line(text, "Asked") is None:
        return _opened(table, name, text, result), None, None
    whole = re.search(r'^[ \t>*`-]*Asked:[ \t*`]*"(.*?)"[ \t*`]*$', text.replace("\r", ""), re.M | re.S)  # their message may have lines
    words, row = whole[1] if whole else _line(text, "Asked"), _line(text, "Row")
    return words, row, _said(words, row)


def _opened(table, name, text, result):
    for word in "Waiting", "Blocked":
        if (said := _line(text, word)) is not None:
            return _needed(name, table[name]["model"], word, said)
    if (said := _line(text, "Round")) is not None:
        rows = common.read(common.work() / "kit" / "rounds.json")
        if rows is None:
            common.refuse(f"`Round: {said}` opens nothing", NOT_YET)
        return f"round {said}" if any(x.get("kind") == said and x.get("due") for x in rows) else common.refuse(
            f"no round `{said}` is due", "`Asked: \"<the owner's message>\"` with `Row: <id>`, or ask them")
    if (said := _line(text, "Ask")) is not None:
        row = next((x for x in common.read(common.work() / "kit" / "asks.json") or [] if str(x["n"]) == said.lstrip("#")), {})
        if (answer := " ".join((row.get("answer") or "").split())) and answer.casefold() not in (row["pick"].casefold(), "ok"):  # "ok": what the page tells them to type for the pick
            common.refuse(f"`Ask: {said}` opens nothing: the owner answered {_cut(answer)}", "do what they said; only if it was a yes: `Asked: \"<their whole message>\"` with `Row: <id>`")
        if row.get("until") and (row.get("taken_at") or "") >= row["until"] and row["pick"].lower().startswith("start"):
            return f"ask {said}: {row['pick']}"
        common.refuse(f"`Ask: {said}` opens nothing: only an ask whose time ran out with a pick that begins with \"start\"", NOT_YET if "until" not in row
                      else "did they say yes already: the lines `Asked:` and `Row:`; else wait for their answer")
    of = PASS.match(result or "") if _base(table, name) == "plan-review" else None
    if opened := [x for x in started() if of and x.get("asked") and (at := PASS.match(x["result"])) and at[1] == of[1]]:
        if (x := next((x for x in reversed(opened) if x.get("row")), None)) and (yes := _plan("yes")):  # the pass goes on, and what became of their word is seen
            found, why = yes.heard(x["asked"], x["row"])
            print(yes.show(found, [x["row"]]) if found else f"This pass was opened by the owner's words {_cut(x['asked'])} on `{x['row']}`. Now they count no more: {why}")
        return f"pass {of[1]}"
    common.refuse(f"`{name}` starts only on the owner's ask", "add the lines `Asked: \"<their whole message>\"` and `Row: <id>`, as the kit kept it for that row, "
                  "or `Round: <kind>` for a round that is due, or `Blocked: <job or row>: <why>` when a job they decided on "
                  "stands still for it; else ask them")


def _needed(name, model, word, said):
    """Enough rows that wait for this role, or work that is blocked, open its start with no ask. The owner's page shows it, with what it
    will cost. The dearest model never begins so."""
    known = roles.models(common.home())
    if known[model]["rank"] >= max(x.get("rank", 0) for x in known.values()):
        common.refuse(f"`{word}:` does not open `{name}`: it runs on {model}, the dearest model there is", "ask the owner")
    plan = _plan("rows") or common.refuse(f"`{word}:` cannot be looked up: the kit has no part `plan` here", NOT_YET)
    which, _, why = said.partition(":") if word == "Blocked" else (said, "", "")
    names, now = list(dict.fromkeys(re.findall(r"[\w.-]+", which))), plan.Now(plan.Backlog(common.home()))
    if odd := [x for x in names if not _waits(now, x, word == "Blocked")]:
        common.refuse(f"`{word}:` names {', '.join(f'`{x}`' for x in odd)}, which waits for nobody: no open row, on hold, dropped, at work, or free to start", "kit plan list shows each row and what it waits for")
    if word == "Waiting" and len(names) < WAITING:
        common.refuse(f"`Waiting:` names {len(names)} of the {WAITING} rows that open a start", "`Blocked: <job or row>: <why>` when work stands still for it; else ask the owner")
    if word == "Blocked" and (len(names) != 1 or not why.strip(" <>.") or why.strip() == "<why>"):
        common.refuse("`Blocked:` does not say what stands still, and why", "`Blocked: <job or row>: <why this role is needed>`")
    line = (f"{', '.join(f'`{x}`' for x in names)} wait for it" if word == "Waiting" else f"`{names[0]}` stands still: {why.strip()}") + f"; {_cost(name, model)}"
    print(f"It begins {ALONE}{line}. Their page shows them this line")
    return ALONE + line


def _waits(now, name, job):
    """Is it an open row that cannot start by itself, or, with `job`, a job that is not done?"""
    state = now.jobs.get(name, "closed")
    if state not in ("merged", "closed"):
        return job
    row = next((x for x in now.book.rows if x.id == name), None)
    held = row and now.stops(name, row)
    return bool(row and state == "closed" and (not held or held == now.held.get(name)) and now.why(row))


def _cost(name, model):
    """What it will cost, by the last chats of this role here."""
    try:
        from tally import cost
        found = cost.middle(name)
    except (ImportError, common.Refused, OSError):
        found = None
    return f"about ${found[0]:,.2f}, the middle of its last {found[1]} here" if found else f"what it costs is not known here yet, it runs on {model}"


def _said(words, row):
    """Their message. Whether it is their word on the row says `plan/yes.py` alone, and it is printed whole, with what it answers and
    what they wrote after it: whether it was a yes, and to what, no code knows, so whoever reads it judges."""
    yes = _plan("yes") or common.refuse("`Asked:` cannot be looked up: the kit has no part `plan` here", NOT_YET)
    if not row:
        common.refuse("`Asked:` does not say which row of the plan it is about", "add a line `Row: <id>`; a wish with no row gets one first: "
                      "kit plan add <id> \"<title>\" --words \"<their words>\"")
    found, why = yes.heard(words, row)
    if found and (of := _command(found["text"])):
        why = f"all of it is the text of the command `{of}`, which nobody typed"
    if why:
        common.refuse(f"the owner's words {_cut(words)} open nothing for `{row}`: {why}", "quote the newest message that the kit kept for this row, "
                      "whole, as `kit plan word` or `kit plan add --words` printed it; there is none: ask them, and name the row by its id")
    print(yes.show(found, [row]))
    return {key: found[key] for key in ("sid", "at", "text", "before")}


def _command(text):
    """The `/command` that this whole message is. The engine gives no such one; an older kit may have kept it as theirs."""
    mine, name = quotes.typed(text, common.engine().commands())
    return name if name and not mine else None


def _cut(text, most=300):
    flat = " ".join(text.split())
    return f'"{flat if len(flat) <= most else flat[:most] + "..."}"'


def _rounds(name, entry, result):
    """The third look at one plan mostly finds what the second one could have: it begins only with its reason (`passes.more`)."""
    if entry.get("kind_of", name) != "plan-review":
        return
    of = PASS.match(result) or common.refuse(f"{result} is in no planning pass", "`Result: .work/plan/<pass>/plan-review.md`")
    if (plan := _plan("passes")) and plan.full(of[1]):
        common.refuse(f"the pass {of[1]} had its {plan.rounds(of[1])} plan reviews", f'the `architect` decides what is still open. Or one more: kit plan pass {of[1]} --more "<why>"')


def _plan(name):
    """A module of the part `plan`, or None while the kit has no such part."""
    if not (common.HERE / "plan" / f"{name}.py").is_file():
        return None
    return __import__(f"plan.{name}", fromlist=[name])


def _base(table, name):
    return table[name].get("kind_of", name)


# The record of the starts

def _folder():
    return common.work() / "kit" / "started"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def started():
    """Every record that can be read, the oldest first, with its `path`."""
    out = []
    for path in sorted(_folder().glob("*.json")):
        try:
            row = common.read(path)
        except (common.Refused, OSError):
            continue
        if isinstance(row, dict) and {"at", "role", "by", "title", "result"} <= set(row):
            out.append({**row, "path": path})
    return out


def _keep(row):
    for old in _folder().glob("*.json"):
        if time.time() - old.stat().st_mtime > KEEP_S:
            old.unlink(missing_ok=True)
    common.write(_folder() / f"{datetime.now().strftime('%Y%m%dT%H%M%S%f')}-{row['role']}.json", row)


def _again(rows):
    """The last of these files is owed anew. `began` stays: by it the session is found again."""
    if rows:
        row = {key: value for key, value in rows[-1].items() if key not in ("path", "ended")}
        with common.lock("started"):  # the tick may mark this very one as ended
            common.write(rows[-1]["path"], {**row, "began": row.get("began", row["at"]), "at": _now()})
