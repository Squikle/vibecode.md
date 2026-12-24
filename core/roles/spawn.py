"""`kit spawn`: gives a role a batch. A role and a batch have one session: the first call makes it, a later one speaks to
it. The message only points at things; what the role has to know stands in its brief, in the batch's files, and where the
lines of `knows` point: the spec, the decisions and the lessons that fit this one job."""
import contextlib
import hashlib
import sys

import common
from branch import asks, ready, state
from lesson import rules
from plan import rows
from roles import goal, roles, start
from view import ask

BUILDER = state.OWES["building"][0]
GONE, WIDE = 20, 160  # a message is one argument of a command: some systems take 32,000 signs, and a Cyrillic letter is six
KNOW = 12  # lines of what a job must know, all in all: more of them, and none is read
ACT = {"builder": "build", "reviewer": "review", "designer": "design", "librarian": "docs"}  # of its lessons; for the others `plan`


def main(role, batch, key=None, note=None, replaces=None):
    table = roles.table(common.home())
    entry, found, note = _role(table, role), _batch(batch), (note or "").strip()
    engine, plain = common.engine(), entry.get("kind_of", role)
    if at := engine.who(sid := engine.session_id(plain, batch)):
        role, entry = _goes_on(table, plain, role, at)
    else:
        start.kind(role, table, note)
    if entry.get("reviews") and (not found["ready"] or found["ready"]["head"] != found["head"]):
        common.refuse(f"{batch} is not ready: nobody handed over the commit it stands at", f"kit ready {batch} comes first, from its builder")
    model = _model(role, entry)
    asked = asks.put(batch, note, replaces) if note and not key and plain == "builder" else None  # before it is sent
    if not asked and replaces is not None:
        common.refuse("--replaces is for what is asked of a builder", "leave it out", 2)
    text = goal.on(message(plain, entry, found, note, not at or not note, asked))
    start.agent_file(role, common.home())  # the folder that the session runs in
    if had := not key and _has(engine, sid, text):  # one text is one message, however often it is sent
        print(f"kit: the session of {role} {batch} has this very message already; if it does not wake, "
              "say what is new with --note", file=sys.stderr)
    start.room(sid)
    sid = engine.start(plain, batch, text, key or hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], model,
                       entry.get("effort"), role)
    if not had:
        ask.went_on(sid)
    if plain == BUILDER:
        ask.told(batch, text)
    print(f"SPAWNED {role} {batch} {sid}")
    if asked and (beside := asks.beside(batch, asked)):
        print(beside)
    return 0


def _role(table, name):
    free = [x for x, role in table.items() if "model" in role and not role.get("default")
            and not any(x in other.get("may_spawn", []) for other in table.values())]
    if name in free:
        return table[name]
    why = f"no role {name}" if name not in table else \
        f"{name} is the owner's own session: they start it" if "model" not in table[name] or table[name].get("default") else \
        f"{name} runs only as the child of a role that names it in \"may_spawn\""
    common.refuse(why, f"kit spawn {'|'.join(free)} <batch>")


def _goes_on(table, plain, asked, at):
    """(the agent, its entry) of a session that is there: it stays what it began as, on the model it has, for a change of the
    table holds from the next start. Unless that kind or that model is no more."""
    if (runs := table.get(at["agent"], {}).get("kind_of", at["agent"])) != plain and at["agent"] in table:
        common.refuse(f"this session runs as `{at['agent']}`", f"no other role takes it over: `kit spawn {runs}`, or another batch")
    now = at["agent"] if table.get(at["agent"], {}).get("kind_of", at["agent"]) == plain and at["agent"] in table else plain
    if asked not in (plain, now):
        print(f"kit: this session runs as {now} and stays so; {asked} holds for the next one", file=sys.stderr)
    known, top = roles.models(common.home()), common.owner("top_model")
    entry, (model, effort) = table[now], at["model"] or (None, None)
    name = next((x for x, one in known.items() if one["id"] == model), None)
    if name and name != entry["model"] and not (top in known and known[name]["rank"] > known[top]["rank"]):
        entry = {**entry, "model": name, "effort": effort or "default"}
    return now, entry


def _batch(batch):
    found = state.of(batch)
    if not found or found["id"] != batch:  # Windows finds `a` for `A`
        common.refuse(f"no batch {batch}", "kit batch lists them")
    if found["below"] == "stopped":  # a record of it cannot be read
        common.refuse(found["stop"]["why"], "correct that file, then run this again")
    if found["below"] in ("merged", "closed"):
        common.refuse(f"{batch} is {found['below']}", "kit start a new batch")
    return found


def _model(role, entry):
    """The id for the engine."""
    start.allowed(role, entry)
    known = roles.models(common.home())
    bad, unseen = roles.faults({role: entry}, known)
    for why, fix, dead in bad:
        if dead:
            common.refuse(why, fix)
    for line in [why for why, *_ in bad] + unseen:
        print(f"kit: {line}", file=sys.stderr)
    return known[entry["model"]]["id"]


def message(role, entry, found, note, first=True, asked=None):
    """`first`: it begins this work, so it hears what it must know; a later word to it repeats none of that."""
    folder = common.work() / found["id"]
    names = ["brief.md", "asks.md", *(["report.md", "level.json", "pack.md"] if entry.get("reviews") else [])]
    files = [str(folder / name) for name in names if (folder / name).is_file()]
    ends = _ends(role, found) if found["tree"] else None  # without a lane no command would take it
    if not note and not found["tree"]:
        common.refuse(f"{found['id']} has no lane yet: {found['state']}",
                      'wait for its start (kit batch), or say what to do without one: --note "<the job>"')
    if not note and not files:
        common.refuse(f"{found['id']} has no brief.md", f"write {folder / 'brief.md'}")
    if not note and not ends:
        common.refuse(f"nothing says what {role} is to do in {found['id']}", 'say it: --note "<the job>"')
    lines = [f"You are the {role} of batch {found['id']}."]
    lines += [f"Lane: {found['tree']}"] if found["tree"] else []
    lines += [f"{word}: {found[key]}" for word, key in (("Base", "base"), ("Head", "head")) if found[key]]
    lines += [f"Read first: {', '.join(files)}"] if files else []
    lines += knows(role, found) if first else []
    if gone := entry.get("reviews") and ready.gone(found["id"], found["head"]):
        rows = [f"- {name} -> {said}" for name, said in gone.items()]
        lines += ["Tests gone, and what the report says of each, for you to judge:",
                  *(x if len(x) <= WIDE else x[:WIDE - 3] + "..." for x in rows[:GONE])]
        lines += [f"- and {len(rows) - GONE} more: tests_gone in level.json, their lines in report.md"] if len(rows) > GONE else []
    if asked:
        lines += [f"Asked now, number {asked['n']} in asks.md, for a line under `## Asked` in report.md:", *asks.told(asked)]
        if others := [str(x["n"]) for x in asks.ended(found["id"], *asks.LEFT) if x["n"] < asked["n"]]:
            lines.append(f"Not done beside it: {', '.join(others)}. Where one of them goes against this one, this one wins.")
    lines += [note] if note and not asked else []
    lines += [ask.passed_on(a) for a in state.unheard(found["id"])] if role == BUILDER else []
    return "\n".join(lines + ([f"The job ends with: {common.typed(ends)}"] if ends else []))


def knows(role, found):
    """At most `KNOW` lines, each where it stands and one sentence. A list that cannot be read stops no job."""
    act, brief = ACT.get(role, "plan"), common.read(common.work() / found["id"] / "brief.md") or ""
    binds = _got("the plan", lambda: rows.about(found["id"], found["touch"]))
    lessons = _got("the lessons", lambda: [x for x in rules.told(act, role, "\n".join([found["title"], brief, *found["touch"]])) if x != rules.left()])
    room = KNOW - 1 - len(lessons)
    if len(binds) > room:
        asks = f"kit plan for {found['id']}" + f" --touch {','.join(found['touch'])}" * bool(found["touch"])
        binds = [*binds[:room - 1], f"and {len(binds) - room + 1} more: {asks}"]
    return ["Know this before you begin; each line names where the rest of it stands:", *(f"- {x}" for x in (*binds, *lessons))] if binds or lessons else []


def _got(what, get):
    try:
        return get()
    except Exception as e:
        print(f"kit: {what} cannot be read, so the job is not told of it: {e}", file=sys.stderr)
        return []


def _ends(role, found):
    """The command that ends the role's job; None for a role the state table does not know."""
    if found["owes"] and found["owes"][0] == role:
        return found["owes"][1]
    return next((command.format(id=found["id"], head=found["head"]) for who, command in state.OWES.values() if who == role), None)


def _has(engine, sid, text):
    with contextlib.suppress(common.Refused):
        return any(m["who"] == "code" and m["text"].strip() == text for m in engine.messages(sid))
    return False
