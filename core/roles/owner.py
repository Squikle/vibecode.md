"""`kit owner`: the owner's settings and their yes, in `.work/kit/owner.json`; this file alone writes it. An agent quotes the
owner, and the quote is looked up in their own chats: that finds invented consent. It does not prove that they meant this,
so the whole message is printed and kept beside the quote. Without a quote only the owner may set something, at a keyboard
of their own."""
import itertools
import json
import os
import re
import socket
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import common
from deploy import look
from engine import said as quotes
from roles import roles, start

BACK, KITS = "back", "back to what the kit has"
AGENT = "OPENCODE_SESSION_ID"  # stands in an agent's shell


def set_(key, value, words=None):
    value, found = _value(key, value), _said(words) if words is not None else _typed()
    _keep("set", key, {"value": value, "words": words, **found})
    print(f"OWNER {key} {value}{_whole(found)}")
    return _tick()


def yes(key, words, drop=False):
    """`live.<name>`: the coordinator may set up this one machine from now on, until `drop`."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", key):
        common.refuse(f"no key {key!r}", "small letters, digits, `.`, `_` and `-`", 2)
    if drop:
        return _shut(key)
    if key.startswith("live."):
        _afar(name := key[5:])
        if not re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-]|\.\w)", words, re.I):
            common.refuse(f"these words do not name {name}", "quote the part of their message that does; else ask them, with the name in the answer they pick")
    odd, asks = start.edits() if key.startswith(start.SETTINGS) else ([], key)
    if key != asks:
        common.refuse("the settings are not as they were shown any more", "ask the owner about the new ones: the next start names them and the key")
    found = _said(words)
    if odd:
        if found["at"] < (since := start.edited(odd)):  # an old "yes" was for something else
            common.refuse(f"the owner wrote that at {found['at']}, before these settings were changed at {since}", "show them the change, and ask")
        top = _on_main()
        common.git("add", "-A", "--", *odd, cwd=top)
        common.git("commit", "-q", "-m", "Save the owner's own edit of the settings, by their word.", "--", *odd, cwd=top, permit=True)
        if (top / ".kit/kit.json").is_file():
            _commit(top, "Write the agent files anew after the owner's edit.")
    _keep("yes", key, {"words": words, **found})
    print(f"OWNER yes {key}{_whole(found)}")
    return _tick()


def _shut(key):
    name = key.removeprefix("live.")
    if name == key or name not in common.machines():
        common.refuse(f"no yes of the owner lets anybody set up {name}", "kit status names the machines")
    _keep("yes", key, {"words": None, "at": datetime.now().isoformat(timespec="seconds"), "off": True})  # it stays: no words from before it count again
    print(f"OWNER yes {key} is taken back: no agent sets up {name} any more")
    return _tick()


def live(name):
    """The guard asks this before the coordinator sets what starts by itself on another machine. Silent, or refused."""
    _afar(name)
    if name not in common.machines():
        common.refuse(f"the owner has not said that you may set up {name}", f'ask them, with its name in the answer they pick; then kit owner yes live.{name} --words "<their words>"')
    return 0


def _afar(name):
    """Refuses this computer, by each name it has for itself: what starts by itself here no yes opens."""
    own, first = socket.gethostname().lower(), name.split(".")[0]
    if not name:
        common.refuse("no name of a machine", 'kit owner yes live.<machine> --words "<their words>"')
    if name == own or first == own.split(".")[0] or re.fullmatch(r"(.+\.)?localhost(\..+)?|ip6-.*|(127|0+)(\.\d+){0,3}|\d+|0x.*", name):
        common.refuse(f"{name} is this computer, or may be: what starts by itself here no agent sets", "the owner does it, or asks for it in their own `build` chat")


def model(name, wanted):
    """Names the model that `name` of the kit is on this machine, writes the agent files and commits both. Only the owner at
    their keyboard: it says where the project's code goes."""
    _typed("the owner types this same line in a terminal window: it says where the code goes, so no words and no chat can stand for it")
    top, known, there = _on_main(), roles.models(common.home()), common.engine().models() or {}
    if name not in known:
        common.refuse(f"no model {name!r}", f"one of {', '.join(known)}", 2)
    if wanted not in there:
        common.engine().refuse_from_temp()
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


def role(name, wanted, effort, kind, drop, words, since=None):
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
        _about(found, since, name, called, None, None, {}, known, {})
        rows[key] = {} if kind else {x: y for x, y in mine.items() if x not in ("model", "effort", "his")}
    else:
        now = {**(rows.get(key) or {})}
        runs = wanted or now.get("model") or (None if kind else table[name]["model"])
        if not runs:
            common.refuse(f"{name} has no kind {kind!r}", f"name its model too: kit owner role {name} <model> --kind {kind} --words \"<their words>\"", 2)
        now |= {"model": runs} if wanted else {}
        now |= {"effort": x} if (x := _effort(known[runs]["id"], effort, now.get("effort", table[name]["effort"]))) else {}
        rows[key] = {**now, "his": found["at"][:10]}
        limit = common.owner("top_model")
        if limit in known and known[runs]["rank"] > known[limit]["rank"]:
            common.refuse(f"{runs} is stronger than {limit}, the strongest the owner allows{start.both(called, words)}",
                          f"ask which one holds: a weaker model here, or kit owner set top_model {runs} --words \"<their words>\"")
        warned = _about(found, since, name, called, wanted, effort, table.get(called, table[name]), known, {"model": runs, "effort": rows[key].get("effort", table[name]["effort"])})
    for rows, key in ((mine.get("kinds", {}), kind), (mine, "kinds"), (own["roles"], name), (own, "roles")):
        if not rows.get(key, True):
            del rows[key]
    before = path.read_bytes() if path.is_file() else b"{}\n"
    common.write(path, own)
    try:
        now = roles.table(top).get(called, {})
        _keep("role", called, {"words": words, "model": None if drop else now["model"], "effort": None if drop else now["effort"], **found})
    except common.Refused:
        path.write_bytes(before)
        raise
    says = f"{now['model']}, effort {now['effort']}" if now else f"no kind any more: {name} does that work"
    _commit(top, f"Put {called} back to what the kit has." if drop else f"Run {called} on {says}, by the owner's word.", called if drop and kind else None)
    print(f"OWNER role {called}: {says}. It holds from the next start: a session at work keeps what it has{_whole(found)}")
    if not drop and warned:
        print(f"\nTell the owner now, word for word: {warned}")
    return _tick()


def _about(found, since, name, called, wanted, effort, had, known, runs):
    """Refuses words of the owner that are no order for this role (`orders`), and answer no question of an agent that names it and the model or effort. With
    neither one it is about the way back to what the kit has: all they wrote is `put the <role> back`, or that question names the role and says `KITS`.
    A role that judges gets weaker only by such an order, or when that message held the warning. What they wrote later may
    take it back (`since`). The warning, when it does get weaker."""
    from branch import core_change
    of = lambda x: {"rank": core_change.rank(x["model"], known[x["model"]]["id"], roles._kit("models")), "effort": x["effort"]}
    drop = not (wanted or effort)
    down = not drop and name in core_change.JUDGES and core_change.weaker(of(had), of(runs))
    theirs = ordered(found["text"], {name, called}, *([BACK] if drop else [wanted, effort]))
    before, after = around(found)
    told = asked(found, before)["text"]
    put = [x for x in re.split(r"(?<=[.!?])\s+", flat(told)) if x.endswith("?") and has(x, name) and (KITS in x if drop else names_run(x, wanted, effort))]
    told = told if put else ""  # in one question: "The builder on fable is done. Shall I tidy the folder?" asks for no model
    what = f'"{KITS}"' if drop else " and ".join([wanted] * bool(wanted) + [f"effort {effort}"] * bool(effort))
    if not theirs and not told:
        common.refuse(f"nothing says that the owner's words of {found['at']} are about {called} and {what}: they are no order for it, and the message right before them asks for no such thing",
                      f"tell them that this changed nothing, and ask in one question that names `{name}` and {what}; quote their answer to that one. Or they write, and nothing else: put the {called} {'back' if drop else 'on ' + (' at '.join(x for x in (wanted, effort) if x))}")
    if not theirs and not agrees(found["text"]):
        common.refuse(f"the owner's words of {found['at']} are no clear yes to that question", f"tell them that this changed nothing. Or they write, and nothing else: put the {called} {'back' if drop else 'on ' + (' at '.join(x for x in (wanted, effort) if x))}")
    if down and not theirs and flat(core_change.WARNING) not in flat(told):
        common.refuse(f"{called} judges the work of others, and {what} is weaker than what it runs on: the owner was not told that",
                      f"ask them in one message that names `{name}` and {what}, with this in it, word for word: \"{core_change.WARNING}\"")
    core_change.settled(after, since, "this")
    return core_change.WARNING if down else ""


def orders(text):
    """{(role, the model or effort, or `BACK`)} of a message that is nothing but the order `put the <role> on <model or effort>`, `use <model> for the <role>` or
    `put the <role> back`, also of several in one. Of any other sentence nothing: "the reviewer came back with two red tests", "never put the builder on fable"."""
    text = re.sub(r"^(?:(?:yes|ok|okay),? )?(?:please,? )?|(?: from now on)?[.!]?$", "", flat(text).casefold())
    if use := re.fullmatch(r"use (\S+) for (.+)", text):
        text = f"put {use[2]} on {use[1]}"
    out, some = set(), []
    for piece in re.split(r",? and |, ", text[4:]) if re.match("(?:put|run) ", text) else ():
        one = re.fullmatch(r"(?:the )?([\w-]+(?: reviewer)?)(?: (?:(back)(?: to what the kit has)?|on (\S+)(?: effort)?(?: (?:at|with) (\w+)(?: effort)?)?))?", piece)
        if not one:
            return set()
        some.append(re.sub("^plan[- ]review(er)?$", "plan-review", one[1]))
        if what := {x for x in one.groups()[1:] if x}:
            out |= {(role, x) for role in some for x in what}
            some = []
    return set() if some else out


def ordered(text, who, *what):
    """Is the text the order for one of these names, with each of these models and efforts?"""
    got = {x for role, x in orders(text) if role in who}
    return bool(got) and all(got & {x.casefold(), short(x).casefold()} for x in what if x)


def short(model):
    """"haiku" will do for one of the kit; a project's own `a-small` is no "a"."""
    return model in roles._kit("models") and re.match(r"[^\W\d_]*", model)[0] or model


def has(text, word, end=""):
    other = "(?<!plan )(?<!security )" * (word == "reviewer")  # "the plan reviewer" is a role of its own
    return bool(re.search(rf"(?<![\w-]){other}{re.escape(word).replace(chr(92) + '-', '[- ]')}{end}", flat(text), re.I))


def names_run(text, *what):
    """Does the text name each of these, a model or an effort?"""
    return all(has(text, short(x), r"(?![^\W\d_])") for x in what if x)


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
        common.refuse(f"{key} is {', '.join(can[:-1])}{' or ' * (len(can) > 1)}{can[-1]}, not {value!r}", f"kit owner set {key} <what the owner said> --words \"<their words>\"", 2)
    if key == "top_model":
        known = roles.models(common.home())
        return value if value in known else common.refuse(f"no model {value!r}", f"one of {', '.join(known)}", 2)
    if key == "send":
        return value if value in ("yes", "no") else common.refuse(f"send is yes or no, not {value!r}", "kit owner set send <yes or no, as the owner said it> --words \"<their words>\"", 2)
    if key == "backup":
        from branch import backup
        return value if backup.fits(value) else common.refuse(f"backup is yes, no, or besides the copy on this computer a private repository on GitHub or a bare one in a folder; not {value!r}", "kit owner set backup <yes, no or a place, as the owner said it> --words \"<their words>\"", 2)
    if key == "vault":
        return value if value and value.isprintable() else common.refuse("vault is a folder", "kit owner set vault <the folder the owner named> --words \"<their words>\"", 2)
    common.refuse(f"no setting {key!r}", f"one of builders, top_model, vault, ship, send, backup, {', '.join(x for x in {**common.NUMBERS, **common.CHOICES} if x not in ('builders', 'ship'))}", 2)


def _typed(fix='add --words "<their words>", as they said them in this chat'):
    """An agent's shell may look like a terminal, so its mark counts too; the guard refuses such a call before it runs."""
    if os.environ.get(AGENT) or not _keyboard():
        common.refuse("no words of the owner", fix)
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
        "(a message of one or two words counts for a day), but not the text of a `/command`, which they did not type. Else ask them")


def around(found):
    """What an agent and they wrote in that chat before their message, and what after it, also what may be theirs (`unsure`): it is no yes, and it may be a no.
    The message is not found there: by the time."""
    if common.engine().waits(found["sid"]):  # before the messages: it leaves there in the one moment in which it is one
        common.refuse("something was sent into that chat that its agent was not given yet: if it is the owner's, it may take their yes back",
                      "read it first: it comes with the next step of that chat, or when its turn ends")
    since = (datetime.fromisoformat(found["at"]) - timedelta(days=7)).isoformat(timespec="seconds")
    rows = [{**m, "sid": found["sid"]} for m in common.engine().messages(found["sid"], since) if (m["who"] in ("owner", "agent") or m.get("unsure")) and m["text"].strip()]
    at = next((i for i, m in enumerate(rows) if m["who"] == "owner" and (m["at"], m["text"]) == (found["at"], found["text"])), None)
    if at is None:
        return [m for m in rows if m["at"] < found["at"] or m["at"] == found["at"] and m["who"] == "agent"], [m for m in rows if m["at"] > found["at"]]
    return rows[:at], rows[at + 1:]


YES = re.compile(r"\b(?:yes|yeah|yep|yup|ok|okay|sure|ja|agreed|approved|go ahead|do it|do that)\b|^go\b", re.I)
NO = re.compile(r"\b(?:no|nope|nah|not|never|none|nothing|neither|cannot|dont|cant|wont|wait|later|yet|stop|hold|cancel|refuse|reject|forget|drop|undo|revert|bad|wrong|leave|skip|instead|but|only|except|unless|without|until|if|nein|nicht)\b|n['\u2019]t\b|[?\uff1f\u061f]", re.I)


def agrees(text):
    """Is that a yes to what was asked right before? A word of `YES` in it and none of `NO`: a yes in other words is asked for once more, and that is all it costs,
    also one with a letter that is not Latin in it: these lists cannot read that.
    So a word may be missing in `YES`, and one too many stand in `NO`; it is no list of what lets something in."""
    return bool(YES.search(text.strip())) and not NO.search(text) and all("LATIN" in unicodedata.name(x, "") for x in text if x.isalpha())


def asked(found, before):
    """The one message that theirs answers: the question they chose an answer of, else what stands right before it (`before`, of `around`), when an agent wrote
    that. A "yes" does not say to what it is one. So what was asked earlier counts for nothing here once an agent wrote on: news and a proposal look alike.
    A message without a letter in it ("." after each hand-in) is none."""
    if found.get("question"):
        return {"who": "agent", "at": found["at"], "text": found["question"]}
    last = next((m for m in reversed(before) if m["who"] != "agent" or re.search(r"\w", m["text"])), {"who": ""})
    return last if last["who"] == "agent" else {"who": "", "at": "", "text": ""}


def flat(text):
    """Without line ends and the marks of a quote, which a chat may set otherwise."""
    return " ".join(re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", text).split())


def _whole(found):
    """The message the quote is from: a "no" before it, or a text they only pasted, shows there."""
    behind = ", ".join(x for x in (found.get("at"), quotes.behind(found)) if x)
    return "".join([f"\nThe owner, {behind}:", *(f"\n> {x}" for x in quotes.shown(common.engine(), found).splitlines())]) if "text" in found else ""


def opens(project):
    """`vibecode` asks this before it starts anything in the folder: is the hidden folder there of this computer? One that came with the
    project would run its own plug-ins. A folder made before this was noted costs the owner one yes. Then the settings around it."""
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
    for file, rows in common.engine().unasked(None if top in there else top):
        if shut := [key for key, _, mark in rows if not mark]:
            common.refuse(f"{common.seen(file)} sets {common.seen(', '.join(shut))}, which can take away what keeps the project's programs out",
                          "the owner takes it out of that file")
        said = (common.seen(f"  {key}: {json.dumps(says, ensure_ascii=False)}") for key, says, _ in rows)
        _ask("\n".join([f"{common.seen(file)} sets", *said]), "This can run programs or send your chats elsewhere, and what a program does can change later. Open anyway?", top,
             f"{common.seen(file)} sets {common.seen(', '.join(key for key, *_ in rows))}: that can run programs or send the chats elsewhere")
        for *_, mark in rows:
            common.yes("settings", mark, True)
    return 0


def _ask(what, question, top, short=None):
    """`short`: what an agent hears in place of `what`, or whoever has no keyboard, for a value may hold a key."""
    if os.environ.get(AGENT) or not _keyboard():
        common.refuse(short or what, f"the owner types `vibecode` in {top}, in a terminal, and answers there")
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
        since = (part != "yes" or key.startswith("live.")) and (rows.get(key) or {}).get("at")
        if entry["words"] is not None and since and entry["at"] < since:
            common.refuse(f"the owner wrote that at {entry['at']}, before the setting of {since}", "ask the owner again")
        common.write(path, {**have, part: {**rows, key: entry}})


def _tick():
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())
    return 0
