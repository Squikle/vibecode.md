"""`kit spawn`: gives a role a batch. A role and a batch have one session: the first call makes it, a later one speaks to
it. The message only points at things; what the role has to know stands in its brief, in the batch's files, and where the
lines of `knows` point: the spec and the decisions that fit this one job."""
import contextlib
import hashlib
import sys
from datetime import datetime

import common
from branch import asks, ready, state
from plan import rows
from roles import goal, roles, start
from view import ask

BUILDER = state.OWES["building"][0]
GONE, WIDE = 18, 140  # a message is one argument of a command: some systems take 32,000 signs, and a Cyrillic letter is six
KNOW = 12  # lines of what a job must know, all in all: more of them, and none is read


def main(role, batch, key=None, note=None, replaces=None):
    table = roles.table(common.home())
    entry, found, note = _role(table, role), _batch(batch), (note or "").strip()
    engine, plain, stands = common.engine(), entry.get("kind_of", role), common.read(_stands()) or {}
    if at := engine.who(sid := engine.session_id(plain, batch)):
        role, entry = _goes_on(table, plain, role, at, stands.get(sid))
    else:
        start.kind(role, table, note)
    if entry.get("reviews") and (not found["ready"] or found["ready"]["head"] != found["head"]):
        common.refuse(f"{batch} is not ready: nobody handed over the commit it stands at", f"kit ready {batch} comes first, from its builder")
    asked_for = own = roles.models(common.home())[entry["model"]]["id"]
    if at and at["model"] and sid in (common.window()["picked"] or []):  # the engine leaves this chat on it, whether the kit knows that model or not
        asked_for = at["model"][0]
    model, instead = _model(role, entry, plain, found, asked_for if asked_for != own or entry["model"] != table[role]["model"] else None)
    asked = asks.put(batch, note, replaces) if note and not key and plain == "builder" else None  # before it is sent
    if not asked and replaces is not None:
        common.refuse("--replaces is for what is asked of a builder", "leave it out", 2)
    text = goal.on(message(plain, entry, found, note, not at or not note, asked))
    text += f"\nThe model of this chat: {instead}. Say so in your report." if instead else ""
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
    if instead or sid in stands:
        row = {"role": plain, "batch": batch, "asked": asked_for, "using": model, "says": instead, "at": datetime.now().isoformat(timespec="seconds")}
        with common.lock("standin"):
            common.write(_stands(), {**{k: x for k, x in (common.read(_stands()) or {}).items() if k != sid}, **({sid: row} if instead else {})})
    print(f"SPAWNED {role} {batch} {sid}")
    if instead:
        print(f"STAND-IN {instead}")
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


def _stands():
    """{session: {"asked", "using", ...}} of each chat that the kit put on another model than the one asked for."""
    return common.work() / "kit" / "standin.json"


def _goes_on(table, plain, asked, at, stands):
    """(the agent, its entry) of a session that is there: it stays what it began as, on the model it has, for a change of the
    table holds from the next start. Unless that kind or that model is no more, or the kit itself put it there for one that was gone."""
    if (runs := table.get(at["agent"], {}).get("kind_of", at["agent"])) != plain and at["agent"] in table:
        common.refuse(f"this session runs as `{at['agent']}`", f"no other role takes it over: `kit spawn {runs}`, or another batch")
    now = at["agent"] if table.get(at["agent"], {}).get("kind_of", at["agent"]) == plain and at["agent"] in table else plain
    if asked not in (plain, now):
        print(f"kit: this session runs as {now} and stays so; {asked} holds for the next one", file=sys.stderr)
    known, top = roles.models(common.home()), common.owner("top_model")
    entry, (model, effort) = table[now], at["model"] or (None, None)
    name = next((x for x, one in known.items() if one["id"] == model), None)
    if name and name != entry["model"] and model != (stands or {}).get("using") and not (top in known and known[name]["rank"] > known[top]["rank"]):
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


def _model(role, entry, plain, found, chosen):
    """(the id for the engine, what to say when it is another one than asked for, or ""). `chosen`: the id of the model that this chat has by the
    owner's hand, None where it has the role's own: nothing stands in for that."""
    start.allowed(role, entry)
    known = roles.models(common.home())
    want = chosen or known[entry["model"]]["id"]
    if want == known[entry["model"]]["id"]:
        bad, unseen = roles.faults({role: entry}, known)
        live = common.engine().models() if any(dead for *_, dead in bad) else None
    else:
        live = roles.settled(lambda live: want in live)
        bad, unseen = [(f"the coding tool has no {want}", "pick another model in that chat", True)] * bool(live and want not in live), []
    if live and want not in live:
        spare = (roles._kit("roles").get(plain) or {}).get("model")
        if got := not chosen and roles.near(entry["model"], spare, entry["effort"], known, live):
            return got[0], f"`{want}` is not there, using `{got[0]}`" + f" (counts up to {got[1]} % more)" * bool(got[1])
        provider, _, name = want.partition("/")
        there = sorted((x.partition("/")[2] for x, one in live.items() if x.split("/")[0] == provider and one.get("on")),
                       key=lambda x: (roles._kin(x)[0] != roles._kin(name)[0], x))
        asks = [f"{want} is not in your OpenCode. Which model shall the {plain} use: {', '.join(there[:n])}?" for n in range(len(there) + 1)]
        says = max((x for x in asks if len(x) <= ask.LONGEST["question"]), key=len, default=asks[0])
        with contextlib.suppress(common.Refused):  # the refusal says it in any case
            ways = [x for x in there if len(x) <= ask.LONGEST["pick"]][:ask.CHOICES[1]]
            ask._tell(ask.add(found["id"], says, "not done", None, **({"choices": ways, "effects": dict.fromkeys(ways, f"the {plain} starts on this model"),
                                                                       "holds": "This job: nobody works on it until then"} if len(ways) >= ask.CHOICES[0] else {})), None)
        common.refuse(f"{bad[0][0]}, and nothing stands in for {'what the owner chose for this chat' if chosen else 'it'}",
                      f"{bad[0][1]}. Of this provider there is: {', '.join(there) or 'nothing'}")
    for why, fix, dead in bad:
        if dead:
            common.refuse(why, fix)
    for line in [why for why, *_ in bad] + unseen:
        print(f"kit: {line}", file=sys.stderr)
    return want, ""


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
    lines += knows(found) if first else []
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


def knows(found):
    """At most `KNOW` lines, each where it stands and one sentence. A list that cannot be read stops no job."""
    binds = _got("the plan", lambda: rows.about(found["id"], found["touch"]))
    room = KNOW - 1
    if len(binds) > room:
        asks = f"kit plan for {found['id']}" + f" --touch {','.join(found['touch'])}" * bool(found["touch"])
        binds = [*binds[:room - 1], f"and {len(binds) - room + 1} more: {asks}"]
    return ["Know this before you begin; each line names where the rest of it stands:", *(f"- {x}" for x in binds)] if binds else []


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
