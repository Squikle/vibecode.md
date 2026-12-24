"""`kit owner`: the owner's settings and their yes, in `.work/kit/owner.json`; this file alone writes it. An agent quotes the
owner, and the quote is looked up in their own chats: that finds invented consent. It does not prove that they meant this,
so the whole message is printed and kept beside the quote. Without a quote only the owner may set something, at a keyboard
of their own."""
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import common
from deploy import look
from roles import roles, start

AGENT = "OPENCODE_SESSION_ID"  # stands in an agent's shell


def set_(key, value, words=None):
    value, found = _value(key, value), _said(words) if words is not None else _typed()
    _keep("set", key, {"value": value, "words": words, **found})
    print(f"OWNER {key} {value}{_whole(found)}")
    return _tick()


def yes(key, words):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", key):
        common.refuse(f"no key {key!r}", "small letters, digits, `.`, `_` and `-`", 2)
    found = _said(words)
    _keep("yes", key, {"words": words, **found})
    print(f"OWNER yes {key}{_whole(found)}")
    return _tick()


def model(name, wanted):
    """Names the model that `name` of the kit is on this machine, writes the agent files and commits both. Only the owner at
    their keyboard: it says where the project's code goes."""
    _typed()
    top, known, there = _on_main(), roles.models(common.home()), common.engine().models() or {}
    if name not in known:
        common.refuse(f"no model {name!r}", f"one of {', '.join(known)}", 2)
    if wanted not in there:
        common.refuse(f"OpenCode does not have {wanted!r}", f"one of {', '.join(sorted(there)) or 'those it shows in /models'}", 2)
    path = top / ".kit/kit.json"
    own = common.read(path) or {}
    named = own.setdefault("models", {})
    named[name] = {key: x for key, x in {**named.get(name, {}), "id": wanted}.items() if key != "input"}
    common.write(path, own)
    has, size = there[wanted]["input"], roles.models(top)[name].get("input")
    if has and (not size or has < size):  # else the kit's own size holds, or that of its maker: the coding tool names the most a model takes
        named[name]["input"] = has
        common.write(path, own)
    _commit(top, f"Run {name} as {wanted}.")
    print(f"OWNER model {name} is {wanted}. In an open OpenCode pick it with /models")
    return 0


def role(name, wanted, effort, kind, drop, words):
    """Sets the model and the effort a role runs on, or those for one kind of its work, by the owner's words. Up or down is
    theirs to say; only `top_model` stands above it."""
    if drop == bool(wanted or effort):
        common.refuse("a model, an effort, or `--drop`", 'kit owner role <role> [<model>] [--effort <effort>] [--kind <word>] | --drop, with --words "<their words>"', 2)
    found, top = _said(words), _on_main()
    known, table, path = roles.models(top), roles.table(top), top / ".kit/kit.json"
    if "model" not in table.get(name, {}) or "kind_of" in table[name]:
        plain = table.get(name, {}).get("kind_of")
        common.refuse(f"{name!r} is {f'a kind of {plain}' if plain else 'no role that the kit starts'}",
                      f"{plain} --kind {name[len(plain) + 1:]}" if plain else f"one of {', '.join(x for x, y in table.items() if 'model' in y and 'kind_of' not in y)}", 2)
    if wanted and wanted not in known:
        common.refuse(f"no model {wanted!r}", f"one of {', '.join(known)}", 2)
    own = common.read(path) or {}
    mine = own.setdefault("roles", {}).setdefault(name, {})
    rows, key, called = (mine.setdefault("kinds", {}), kind, f"{name}-{kind}") if kind else (own["roles"], name, name)
    if drop:
        if "his" not in rows.get(key, {}):
            common.refuse(f"no word of the owner sets the model or the effort of {called}", "nothing to do: the kit's holds")
        rows[key] = {} if kind else {x: y for x, y in mine.items() if x not in ("model", "effort", "his")}
    else:
        now = {**(rows.get(key) or {})}
        runs = wanted or now.get("model") or (None if kind else table[name]["model"])
        if not runs:
            common.refuse(f"{name} has no kind {kind!r}", f"name its model too: kit owner role {name} <model> --kind {kind}", 2)
        now |= {"model": runs} if wanted else {}
        now |= {"effort": x} if (x := _effort(known[runs]["id"], effort, now.get("effort", table[name]["effort"]))) else {}
        rows[key] = {**now, "his": found["at"][:10]}
        limit = common.owner("top_model")
        if limit in known and known[runs]["rank"] > known[limit]["rank"]:
            common.refuse(f"{runs} is stronger than {limit}, the strongest the owner allows{start.both(called, words)}",
                          f"ask which one holds: a weaker model here, or kit owner set top_model {runs} --words \"<their words>\"")
    for rows, key in ((mine.get("kinds", {}), kind), (mine, "kinds"), (own["roles"], name), (own, "roles")):
        if not rows.get(key, True):
            del rows[key]
    before = path.read_bytes() if path.is_file() else b"{}\n"
    common.write(path, own)
    try:
        now = roles.table(top).get(called, {})
        _keep("role", called, {"words": words, "model": None if drop else now["model"], **found})
    except common.Refused:
        path.write_bytes(before)
        raise
    says = f"{now['model']}, effort {now['effort']}" if now else f"no kind any more: {name} does that work"
    _commit(top, f"Put {called} back to what the kit has." if drop else f"Run {called} on {says}, by the owner's word.", called if drop and kind else None)
    print(f"OWNER role {called}: {says}. It holds from the next start: a session at work keeps what it has{_whole(found)}")
    return _tick()


def _effort(model, wanted, had):
    """The effort to write down, or None: what the role had goes on. A model that lacks that one runs without."""
    can = ((common.engine().models() or {}).get(model) or {}).get("efforts")
    if wanted and can is not None and wanted not in can:
        common.refuse(f"{model} has no effort {wanted!r}", f"one of {', '.join(can)}", 2)
    return wanted or ("default" if can is not None and had not in can else None)


def _on_main():
    top = common.home()
    if common.git("branch", "--show-current", cwd=top) != "main":
        common.refuse(f"{top} is not on main", "git switch main")
    return top if common.desk() == top else common.refuse("this folder is a lane, and the agent files of `main` change", f'cd "{top}"')


def _commit(top, message, dropped=None):
    """`.kit/kit.json` and the agent files that follow from it. `dropped`: a role that is no more."""
    roles.gen(top)  # says what else is wrong with it, such as an effort it lacks
    files = [".kit/kit.json", *common.engine().write_agents(roles.entries(top))]
    if dropped:
        files += common.git("ls-files", "--", Path(files[1]).with_stem(dropped).as_posix(), cwd=top).splitlines()
    common.git("add", "--", *files, cwd=top)
    if common.git("diff", "--cached", "--name-only", "--", *files, cwd=top):
        common.git("commit", "-q", "-m", message, "--", *files, cwd=top, permit=True)


def _value(key, value):
    value = value.strip()
    if key in common.NUMBERS or key in common.CHOICES:
        words, (low, high) = common.CHOICES.get(key, ()), common.NUMBERS.get(key, (1, 0))
        if value in words:
            return value
        if re.fullmatch(r"\d{1,7}", value, re.A) and low <= int(value) <= high:
            return int(value)
        can = [*words] + [f"a number from {low} to {high}"] * (high >= low)
        common.refuse(f"{key} is {', '.join(can[:-1])}{' or ' * (len(can) > 1)}{can[-1]}, not {value!r}", f"kit owner set {key} {common.DEFAULTS[key]}", 2)
    if key == "top_model":
        known = roles.models(common.home())
        return value if value in known else common.refuse(f"no model {value!r}", f"one of {', '.join(known)}", 2)
    if key == "send":
        return value if value in ("yes", "no") else common.refuse(f"send is yes or no, not {value!r}", "kit owner set send no", 2)
    if key == "vault":
        return value if value and value.isprintable() else common.refuse("vault is a folder", "kit owner set vault .work/vault", 2)
    common.refuse(f"no setting {key!r}", f"one of builders, top_model, vault, ship, send, {', '.join(x for x in {**common.NUMBERS, **common.CHOICES} if x not in ('builders', 'ship'))}", 2)


def _typed():
    """An agent's shell may look like a terminal, so its mark counts too; the guard refuses such a call before it runs."""
    if os.environ.get(AGENT) or not _keyboard():
        common.refuse("no words of the owner", 'add --words "<their words>"; the owner sets it in kit menu')
    return {"at": datetime.now().isoformat(timespec="seconds")}


def _keyboard():
    if not sys.stdin or not sys.stdin.isatty():
        return False
    if not common.WIN:
        return True
    import ctypes  # for Windows `nul` is a terminal too: only a console has a mode
    import msvcrt
    mode = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(mode)))


def _said(words):
    return common.engine().owner_said(words) or common.refuse(
        f"the owner did not write {words!r} in a chat of this project in the last 7 days",
        'quote one message letter by letter, in its order: all of it, or pieces of three words or more with "..." between them '
        "(a message of one or two words counts for a day). Else ask them")


def _whole(found):
    """The message the quote is from: a "no" before it, or a text they only pasted, shows there."""
    return "".join([f"\nThe owner, {found['at']}:", *(f"\n> {x}" for x in found["text"].splitlines())]) if "text" in found else ""


def opens(project):
    """`vibecode` asks this before it starts anything in the folder: is the hidden folder there of this computer? One that came with the
    project would run its own plug-ins. A folder made before this was noted costs the owner one yes."""
    top = look.enter(project)
    look.hidden(top)  # refuses
    common.refuse_planted()  # the same folder by another name (`VIBECO~1`); `kit.py` looked where `vibecode` was typed
    at = top / common.HIDDEN  # not by `look.hidden`: with a broken git in it that says None, and `vibecode` opens it all the same
    there = [at] if at.is_dir() and any(at.iterdir()) else []
    if (top / look.MANIFEST).exists() and not (at / look.MANIFEST).is_file():
        there.append(top)  # an early one lies in the project itself
    for at in there:
        if not look.mine(at):
            _ask(f"vibecode does not know this folder on this computer: {at}",
                 "Did you set vibecode up in it, here? If you cloned or downloaded the project with it, answer no.", top)
            look.mine(at, True)
    return 0


def _ask(what, question, top):
    if os.environ.get(AGENT) or not _keyboard():
        common.refuse(what, f"the owner types `vibecode` in {top}, in a terminal, and answers there")
    print(what)
    if input(f"{question} [y/N]: ").strip().lower() not in ("y", "yes"):
        common.refuse("nothing was opened", "move away what you do not know, then `vibecode` again")


def _keep(part, key, entry):
    """A setting takes no words older than the entry it replaces."""
    common.refuse_planted()
    path = common.work() / "kit" / "owner.json"
    with common.lock("owner"):
        have = common.read(path) or {}
        rows = have.get(part) or {}
        since = part != "yes" and (rows.get(key) or {}).get("at")
        if entry["words"] is not None and since and entry["at"] < since:
            common.refuse(f"the owner wrote that at {entry['at']}, before the setting of {since}", "ask the owner again")
        common.write(path, {**have, part: {**rows, key: entry}})


def _tick():
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())
    return 0
