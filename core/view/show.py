"""`kit view`: reads the records, git and the engine once, then writes the notes and, last, the page.

Whatever cannot be read is named on the page; the page itself is written all the same. Only a vault that cannot be written,
or where git would store the page, ends the command.
"""
import contextlib
import functools
import shutil
from datetime import datetime
from pathlib import Path

import common
from branch import missing, send, state, steps
from view import ask, data, facts, files, notice, now as page, others, pins, session_note

DAY_H, LONGEST_H = 24, 14 * 24        # how far back sessions are read: to the oldest open batch, at most two weeks
KINDS = {"ready": ("at", "round"), "conflict": ("at",), "result": ("at", "verdict", "sha"), "review": ("at", "verdict", "n")}


def main(argv):
    if argv[1:] not in ([], ["--print"]):
        common.refuse(f"unknown argument {argv[1]!r}", "kit view, or kit view --print: what it knows, in words", 2)
    with common.lock("view"):                               # two at once would write one note twice
        shelf = files.Shelf(_live(), common.work() / "kit" / "kept")
        changed = write(shelf, datetime.now().replace(microsecond=0))
        print(data.told(common.read(common.work() / "kit" / "now.json")) if argv[1:] else f"VIEW written {changed} notes")
        seen = " (git would store it: add .work/ to .gitignore)" * bool(shelf.kept and _seen(shelf.away))
    print(f"PAGE {(shelf.live / 'Now.md').as_posix()}")
    for path in shelf.kept:
        print(f"KEPT the owner's own text: {path.as_posix()}{seen}")
    return 0


def write(shelf, now):
    """Notes first: what went wrong with one of them stands on the page. Returns how many notes changed."""
    live = shelf.live
    batches, tick, asks = _got(state.batches), _got(_record, "state.json"), _got(_record, "asks.json")
    known = [] if isinstance(batches, Exception) else batches
    engine = _got(common.engine)
    sessions = engine if isinstance(engine, Exception) else _got(engine.sessions, _hours(known, asks, live, now))
    f = facts.collect(
        batches, _got(state.queue, known), _got(state.main), tick, asks, sessions, _commits,
        lambda bid: common.read(common.work() / bid / "report.md"), lambda sid, since=None: common.engine().messages(sid, since),
        _got(lambda: {"unfit": {key: x for key, x in common.settings()["unfit"].items() if not common.word(key)}, **{key: common.owner(key) for key in ("builders", "ship", "night")}, "send": send.on(), "unheld": _unheld()}), _got(_free_gb, instead=None), now,
        _others(known, sessions, now))
    f.update(_got(_place, instead={}))
    left = _got(lambda: missing.waiting(None))
    f["left_out"] = [] if isinstance(left, Exception) else left
    f["trouble"] += [f"what was left out cannot be read: {facts.reason(left)}"] if isinstance(left, Exception) else []
    f["trouble"] += steps.note(known)                       # what changed by itself, and what a command could not write
    stands = {(x["batch"], x["role"]): x["says"] for x in (_got(_record, "standin.json", instead=None) or {}).values()}
    for b in f["batches"]:
        b["stands"] = stands.get((b["id"], b.get("who")))
    changed = 0
    f["trouble"] += [f'git stores the note "{Path(x).stem}", which holds your words: git rm --cached "{x}", in the folder of this page' for x in shelf.check()]
    try:
        if isinstance(sessions, Exception):                 # else each note would lose its last words until the engine is back
            notes = [*_unread(known, f, asks, live, now)]
        else:
            notes = [*_batches(known, f, asks if isinstance(asks, list) else [], sessions, engine, now), *_chats(sessions, engine, live, now)]
        changed, trouble = session_note.update(live / "sessions", notes, shelf)
    except Exception as e:
        trouble = [f"the notes cannot be written: {facts.reason(e)}"]
    f["trouble"] += trouble
    shelf.rescue(live / "Now.md")                           # before the page is made, as it says where the text went
    kept = sorted(shelf.away.glob("*.md"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    f["kept"] = [p.as_posix() for p in kept], bool(kept) and _seen(shelf.away)
    _tell(f, known, sessions, engine, _got(common.settings))
    f["chat"] = _got(_last, sessions, engine, instead=None)
    rows = _got(_queued, engine, f["chat"]) if f["chat"] else []
    f["queued"] = [] if isinstance(rows, Exception) else rows
    f["trouble"] += [f"what waits for the coordinator cannot be read: {facts.reason(rows)}"] if isinstance(rows, Exception) else []
    try:
        data.write(f)
    except Exception as e:
        f["trouble"].append(f"now.json cannot be written: {facts.reason(e)}")
    page.save(live / "Now.md", page.page(f), shelf, now)
    return changed


def _queued(engine, chat):
    rows = engine.waiting(chat)
    if rows is None:
        common.refuse("this OpenCode does not say it", "tell the coordinator", 2)
    return [{**x, "at": page.stamp(x["at"])} for x in rows]


def _others(known, sessions, now):
    """What the other parts tell, with the estimate each job began with, which is kept here."""
    out = others.gather(known, sessions, now)
    if not any(isinstance(out[key], Exception) for key in ("eta", "estimates")):
        before = out["estimates"] or {}
        out["estimates"] = _got(others.estimates, before, known, out["eta"], now)
        if isinstance(out["estimates"], dict) and out["estimates"] != before and known:
            common.write(common.work() / "kit" / "estimates.json", out["estimates"])
    return out


def _tell(f, known, sessions, engine, conf):
    """Pins and a notice for the owner. Before the page is written, as it names what failed here. With the engine of the tests nobody is there,
    and settings that cannot be read do not say which engine it is."""
    if isinstance(conf, Exception) or conf["engine"] == "fake":
        return
    lanes = [b["batch"]["tree"] for b in known if b["batch"]]
    name, chat = conf["name"], _talk(sessions, engine) if isinstance(sessions, list) else None
    for what, act in (("the pins cannot be written", lambda: pins.update(f, name, common.main_tree(), pins.program(), chat and chat["id"], lanes) if pins.program() else []),
                      ("no notice can be shown", lambda: notice.update(f, name))):
        try:
            f["old_pins"] = act() or f.get("old_pins") or []
        except Exception as e:
            f["trouble"].append(f"{what}: {facts.reason(e)}")


def _got(make, *args, **otherwise):
    """What `make` gives, or its error, which `facts.collect` names on the page; `instead`: what to go on with quietly."""
    try:
        return make(*args)
    except Exception as e:
        return otherwise.get("instead", e)


def _record(name):
    return common.read(common.work() / "kit" / name)


def _unheld():
    """The `pre-push` that git runs in the project, when `mails` is on and the check of `guard/main_hook.mjs` is not in it. Not known
    by that file's mark: the older kit's hook has the same one, and no such check."""
    if common.settings()["mails"] == "any":
        return None
    hook = Path(common.git("rev-parse", "--path-format=absolute", "--git-path", "hooks/pre-push", cwd=common.project()))
    kept = (hook, hook.parents[1] / hook.name)  # husky runs `.husky/_/pre-push`, and that one `.husky/pre-push`
    return None if any(x.is_file() and b"mails=$(" in x.read_bytes() for x in kept) else hook.as_posix()


def _commits(a, b):
    return set(common.git("rev-list", f"{a}..{'refs/heads/main' if b == 'main' else b}", "--", cwd=common.main_checkout()).split())


def _free_gb():
    return shutil.disk_usage(common.main_tree()).free / 1e9


def _old(b, asks, now):
    """Does its note go to `old/`? Not while a question about it is unsettled: the answer is written nowhere else."""
    return session_note.moved_out(b, now) and not facts.unsettled(b, asks, now)


def _hours(batches, asks, live, now):
    there = session_note.ours(live / "sessions")            # one that goes to `old/` now is written once more
    begun = [page.stamp(b["batch"]["at"]) for b in batches if b["batch"] and (b["id"] in there or not _old(b, asks, now))]
    oldest = min((at for at in begun if at), default=now)
    return min(max(DAY_H, (now - oldest).total_seconds() / 3600 + 1), LONGEST_H)


# ---- where things are in this project ----

def _live():
    """The vault's `live/`, made when it is missing. While the settings cannot be read it is where it was last, as the owner looks there: the page names them."""
    said = _got(common.owner, "vault")
    unread, last = isinstance(said, Exception), _got(_record, "page.json", instead=None) or {}
    said = last.get("vault") or common.DEFAULTS["vault"] if unread else str(said)
    vault = common.home() / Path(said).expanduser()
    live, fix = vault / "live", 'ask the owner for another folder: kit owner set vault "<folder>" --words "<their words>"'
    try:
        live.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        common.refuse(f"the folder {vault} for the page cannot be made: {e.strerror}", fix)
    if not unread and last != {"vault": said}:
        common.write(common.work() / "kit" / "page.json", {"vault": said})
    return live


def _seen(folder):
    """Would git store what is in this folder of the project's? `kit deploy` ignores `.work/`; somebody may have undone it."""
    return common.run(["git", "check-ignore", "-q", "--", folder / "Now.md"], 60, cwd=common.home()).returncode == 1


def _place():
    """How this project is reached, for a page that is read outside of any chat."""
    main, kit = common.home(), Path(common.kit_cmd()[-1])
    kit = (kit.relative_to(main) if kit.is_relative_to(main) else kit).as_posix()
    names = _got(lambda: [name for name in _talks() for folder in common.engine().OWN["generated"] if (main / folder / f"{name}.md").is_file()], instead=[])
    return {"kit": common.by_hand(kit),
            "folder": main.as_posix(), "agent": names[0] if names else None}


def _talks():
    """The roles the owner talks to: `"default": true` in the table of roles, the project's own entries laid over it."""
    table = common.read(common.HERE / "roles" / "roles.json") or {}
    table, own = table.get("roles", table), common.settings()["roles"]
    return [name for name in {**table, **own} if {**(table.get(name) or {}), **(own.get(name) or {})}.get("default")] or ["coordinator"]


# ---- the notes: (key, title, does it go to `old/`, its text) ----

def _batches(batches, f, asks, sessions, engine, now):
    for b in batches:
        yield b["id"], b["title"], _old(b, asks, now), functools.partial(_batch, b, f, asks, sessions, engine)


def _unread(batches, f, asks, live, now):
    """With no sessions to read, the notes that are there still say where their job stands."""
    there = session_note.ours(live / "sessions")
    for b in batches:
        if b["id"] in there:
            yield b["id"], b["title"], _old(b, asks, now), lambda b=b: session_note.status_only(b, f, _as_it_is(there[b["id"]]))


def _batch(b, f, asks, sessions, engine):
    folder, mine = common.work() / b["id"], [s for s in sessions if s["batch"] == b["id"]]
    ready = _whole(folder / "ready.json", "ready")
    result = _whole(common.work() / "ci" / f"{ready['head'][:8]}.json", "result") if ready and ready.get("head") else None
    records = {"ready": ready, "result": result if result and result["sha"] == ready["head"] else None,
               "conflict": _whole(folder / "conflict.json", "conflict"),
               "reviews": [r for r in (_whole(p, "review") for p in sorted(folder.glob("review-*.json"))) if r]}
    return session_note.batch_text(
        b, f, common.read(folder / "brief.md"), common.read(folder / "report.md"), records, [a for a in asks if isinstance(a, dict) and a.get("batch") == b["id"]],
        [(s["role"], m) for s in mine for m in engine.messages(s["id"])], _spent(engine, mine))


def _whole(path, kind):
    """A record with all a note reads of it, or None: `branch.state` names a bad one, and the page shows that."""
    with contextlib.suppress(common.Refused):
        found = common.read(path)
        return found if isinstance(found, dict) and all(k in found for k in KINDS[kind]) else None


def _spent(engine, sessions):
    out = {"in": 0, "cached": 0, "out": 0, "steps": 0}
    if hasattr(engine, "spend"):
        for one in [engine.spend(s["id"]) for s in sessions]:
            out = {k: out[k] + one[k] for k in out}
    return out


def _talk(sessions, engine):
    """The chat where the owner talks now, or None."""
    talks = _talks()
    return ask.talks_in(engine, [s for s in sessions if s["role"] in talks and not (s["ours"] or s["parent"] or s["closed"])])


def _last(sessions, engine):
    """The id of the chat where the owner talked last, also after a weekend: `sessions` may go back one day only."""
    return (_talk(sessions, engine) or _talk(engine.sessions(LONGEST_H), engine) or {}).get("id")


def _chats(sessions, engine, live, now):
    """The chat where the owner talks now. The one before it keeps its last text and goes a day after its last message."""
    chat, by_id = _talk(sessions, engine), {s["id"]: s for s in sessions}
    if not chat:
        return
    yield chat["id"], chat["title"], False, lambda: session_note.chat_text([(chat["role"], m) for m in engine.messages(chat["id"])], _spent(engine, [chat]))
    for key, path in session_note.ours(live / "sessions").items():
        if key.startswith("ses_") and key != chat["id"]:
            last = page.stamp(by_id[key]["last"]) if key in by_id else None
            yield key, path.stem, last is None or now - last >= session_note.KEPT, functools.partial(_as_it_is, path)


def _as_it_is(path):
    return files.body_of(files.raw(path))
