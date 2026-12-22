"""`kit spawn`: gives a role a batch. A role and a batch have one session: the first call makes it, a later one speaks to
it. The message only points at things; what the role has to know stands in its brief and in the batch's files."""
import contextlib
import hashlib
import sys

import common
from branch import state
from roles import roles


def main(role, batch, key=None, note=None):
    table = roles.table(common.main_checkout())
    entry, found = _role(table, role), _batch(batch)
    if entry.get("reviews") and (not found["ready"] or found["ready"]["head"] != found["head"]):
        common.refuse(f"{batch} is not ready: nobody handed over the commit it stands at", f"kit ready {batch} comes first, from its builder")
    model, note = _model(role, entry), (note or "").strip()
    text = message(role, entry, found, note)
    engine = common.engine()
    if not key and _has(engine, engine.session_id(role, batch), text):  # one text is one message, however often it is sent
        print(f"kit: the session of {role} {batch} has this very message already; if it does not wake, "
              "say what is new with --note", file=sys.stderr)
    sid = engine.start(role, batch, text, key or hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], model,
                       entry.get("effort"))
    print(f"SPAWNED {role} {batch} {sid}")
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
    """The id for the engine. Nothing falls back: a model that may not run is a refusal."""
    known, top, name = roles.models(common.main_checkout()), common.owner("top_model"), entry["model"]
    if top and top not in known:
        common.refuse(f"top_model is {top}, which models.json does not have", "kit owner set top_model <model>")
    if top and known[name]["rank"] > known[top]["rank"]:
        common.refuse(f"{name} is stronger than {top}, the strongest the owner allows",
                      'a "model" for that role in .kit/kit.json, or the owner\'s word: kit owner set top_model')
    bad, unseen = roles.faults({role: entry}, known)
    for why, fix, dead in bad:
        if dead:
            common.refuse(why, fix)
    for line in [why for why, *_ in bad] + unseen:
        print(f"kit: {line}", file=sys.stderr)
    return known[name]["id"]


def message(role, entry, found, note):
    folder = common.work() / found["id"]
    names = ["brief.md", *(["report.md", "level.json"] if entry.get("reviews") else [])]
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
    lines += [note] if note else []
    return "\n".join(lines + ([f"The job ends with: {ends}"] if ends else []))


def _ends(role, found):
    """The command that ends the role's job; None for a role the state table does not know."""
    if found["owes"] and found["owes"][0] == role:
        return found["owes"][1]
    return next((command.format(id=found["id"], head=found["head"]) for who, command in state.OWES.values() if who == role), None)


def _has(engine, sid, text):
    with contextlib.suppress(common.Refused):
        return any(m["who"] == "code" and m["text"].strip() == text for m in engine.messages(sid))
    return False
