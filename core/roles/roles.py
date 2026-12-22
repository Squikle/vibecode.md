"""The table of roles: `roles.json`, with the project's `.kit/kit.json` laid over it, and the agent files made from it.
A project adds bans and roles of its own; it opens nothing. An entry with no `model` is the owner's own chat, an agent of
the coding tool: the guards read it, and it gets no file."""
import re
import sys
import time
from pathlib import Path

import common

HERE = Path(__file__).resolve().parent
NONE = type(None)
KEYS = {"model": str, "effort": str, "on": (str, NONE), "unless_level": [str], "reviews": bool, "may_spawn": [str],
        "edit": [str], "agent": dict, "deny": list, "brief_tokens": int, "default": bool}
AGENT = {"git_argv": [str], "delete_guard": bool, "main_commit": [str], "main_merge_ff_only": bool, "own_lane": bool,
         "owner_chat": bool, "outward_allow": [str]}  # what the guards read
MODEL = {"id": str, "rank": (int, float), "input": (int, NONE), "price": dict}
SETS = {"discard", "delete", "hooks", "history", "push", "lose"}  # of `guard/git_argv.mjs`
OPEN = {"model", "effort", "deny", "may_spawn"}  # what a project may say of a role, and `edit` of its own ones
PLACES = {".work/**", "docs/**"}  # where a project's own role may edit
STRICT = {"git_argv": ["discard", "delete", "hooks", "history", "push"], "delete_guard": True, "main_commit": [],
          "main_merge_ff_only": True}  # what the guards hold for it
TOOLS = {"edit", "glob", "grep", "question", "read", "shell", "webfetch", "websearch"}  # a ban on these was seen to work
MEANT = {"write": "edit", "patch": "edit", "bash": "shell"}  # these hang on another one
TAKEN = {"constructor", "general", "explore", "plan", "title", "summary", "compaction"}  # JavaScript's; the coding tool's agents
STILL_S = 10  # the coding tool's list of models fills up after it opened a folder (seen: half full and still for 3.6 s)
MOST_S = 30  # for a list that never stands still
TOKENS = 2000  # of a brief whose role names no limit


def main(what):
    top = common.root()
    return gen(top) if what == "gen" else check(top)


def gen(top):
    roles = entries(top)
    made = _made(top, roles)
    # `kit deploy` and `kit status` ask what this would write, with `common.write` and the test of the mark replaced
    gone = _gone(top, roles, made) if common.write.__module__ == common.__name__ else []
    for path in _keep(top, {**made, **dict.fromkeys(gone)}):
        print(f"KEPT a text that `kit roles gen` did not write: {path.as_posix()}")
    print(f"ROLES {len(common.engine().write_agents(roles))} written")
    for path in gone:
        (top / path).unlink()
        print(f"GONE {path}")
    if common.write.__module__ == common.__name__:
        bad, unseen = faults(roles, models(top))
        for line in [f"{why}; fix: {fix}" for why, fix, _ in bad] + unseen:
            print(f"kit: {line}", file=sys.stderr)
    return 0


def check(top):
    roles = entries(top)
    for name, role in roles.items():
        limit, size = role.get("brief_tokens", TOKENS), len(role["text"]) // 4
        if size > limit:
            common.refuse(f"the brief of {name} has {size} tokens, more than {limit}", "say it shorter")
    _files(top, roles)
    unseen = _models(top, roles)
    hooks = Path(common.git("rev-parse", "--git-path", "hooks", cwd=top))
    hooks = (top / hooks).resolve()
    if common.git("config", "--get", "--default", "", "core.hooksPath", cwd=top) and top in hooks.parents \
            and ".git" not in hooks.relative_to(top).parts:
        print(f"kit: git's hooks lie in the project, in {hooks}: the kit puts none there, so only its plugins guard main",
              file=sys.stderr)
    print(f"ROLES ok{', but ' if unseen else ''}{'; '.join(unseen)}")
    return 0


# The table

def table(top):
    """{name: entry} as it holds in `top`, or a refusal that names what is wrong."""
    roles, known, bad = _kit("roles"), models(top), []
    _refuse(_faults(roles, known), "roles/roles.json of the kit")
    for name, over in _own(top, "roles").items():
        kit = roles.get(name)
        if why := _shape(over, KEYS) or _opens(name, over, kit, known):
            bad += [f"{name}: {x}" for x in why]
        elif kit:
            roles[name] = {**kit, **over, **{key: kit.get(key, []) + [x for x in over.get(key, []) if x not in kit.get(key, [])]
                                             for key in ("deny", "may_spawn")}}
        else:
            roles[name] = {"deny": [], "may_spawn": [], **over, "agent": STRICT}
    _refuse(bad or _faults(roles, known), ".kit/kit.json")
    return roles


def models(top):
    """{name: {"id", "rank", "input", "price"}}: the kit's, with the project's own laid over them."""
    out, own = _kit("models"), _own(top, "models")
    kits = {name: one.get("rank") for name, one in out.items() if isinstance(one, dict)}
    for rows, where in ((dict(out), "roles/models.json of the kit"), (own, ".kit/kit.json")):
        bad = []
        for name, one in rows.items():
            if not (why := _shape(one, MODEL)):
                out[name] = one = {**out.get(name, {}), **one}
                why += ['needs an "id": <provider>/<id>'] * (not re.fullmatch(r"[^/\s]+/\S+", one.get("id", "")))
                why += ['needs a "rank"'] * ("rank" not in one)
                why += ["a project cannot set the rank of a model of the kit"] * (one.get("rank") != kits.get(name, one.get("rank")))
            bad += [f"model {name}: {x}" for x in why]
        _refuse(bad, where)
    return out


def _kit(part):
    """`roles` or `models` of the kit itself."""
    path = HERE / f"{part}.json"
    rows = common.read(path)
    rows = rows.get(part) if isinstance(rows, dict) else None
    if not rows or not isinstance(rows, dict):
        common.refuse(f"{path} holds no {part}", "take the kit's own file: kit deploy")
    return dict(rows)


def _own(top, part):
    """The same part of the project, by the checkout at hand: a lane that changes it makes its own agent files."""
    rows = common.read(top / ".kit" / "kit.json")
    rows = {} if rows is None else rows.get(part, {}) if isinstance(rows, dict) else None
    if not isinstance(rows, dict):
        common.refuse(f'"{part}" in .kit/kit.json is no object', f'write {{"{part}": {{"<name>": {{...}}}}}}')
    return rows


def _refuse(bad, where):
    if bad:
        common.refuse("; ".join(bad), f"put it right in {where}")


def _is(value, kind):
    if kind == [str]:
        return isinstance(value, list) and all(_is(x, str) for x in value)
    if kind is str:
        return isinstance(value, str) and bool(value.strip())
    return isinstance(value, kind) and isinstance(value, bool) == (kind is bool)


def _shape(entry, keys):
    """What is wrong with one entry by itself."""
    if not isinstance(entry, dict):
        return ["is no object"]
    bad = [f"no key {key!r}" for key in entry if key not in keys]
    bad += [f"{key!r} holds a wrong value" for key in entry if key in keys and not _is(entry[key], keys[key])]
    if keys is KEYS and not bad:
        bad = [why for x in entry.get("deny", []) for why in _ban(x)] + _shape(entry.get("agent", {}), AGENT)
    return bad


def _ban(x):
    if isinstance(x, dict):
        fits = set(x) == {"shell", "why"} and _is(list(x.values()), [str])
        return [] if fits else [f'a ban of a command needs a "shell" and a "why", not {dict(x)}']
    if x in list(TOOLS):
        return []
    return [f"a ban on {x!r} does nothing: " + (f'"{MEANT[x]}" is its name' if x in list(MEANT) else
            f'a tool is one of {", ".join(sorted(TOOLS))}, a command {{"shell": "<words>", "why": "<reason>"}}')]


def _opens(name, over, kit, known):
    """What a project may not say of a role: the guards, the flow and the limits are the kit's."""
    if kit and "model" not in kit:
        return ["is the owner's own chat, a project sets nothing there"]
    if kit and "edit" in over:
        return ['a project cannot set "edit" of a role of the kit, it would shut its lane; take a tool from it with "deny"']
    odd = [f"agent.{key}" for key in over.get("agent", {})] or ["agent"] * ("agent" in over)
    if odd := odd + [key for key in over if key not in OPEN | {"edit", "agent"}]:
        return [f"a project cannot set {', '.join(odd)}: what the guards and the flow hold is the kit's"]
    if kit:
        bad = {**kit, **over}["model"]
        return [f"{bad} is stronger than the kit's {kit['model']}"] * (
            bad in known and known[bad]["rank"] > known[kit["model"]]["rank"])
    bad = [] if re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name) and name not in TAKEN else [
        "a role's name is small letters, digits and `-`, and none of the coding tool's own"]
    return bad + ['"edit" of a project\'s own role is a list: ".work/**", "docs/**", both or none'] * (
        not isinstance(over.get("edit"), list) or not set(over["edit"]) <= PLACES)


def _faults(roles, known):
    """What is wrong with a whole table."""
    bad = [f"{name}: {why}" for name, role in roles.items() for why in _shape(role, KEYS) or _role(role, roles, known)]
    if not bad and sum(role.get("default", False) for role in roles.values()) != 1:
        bad.append('one role has "default": true, no more and no fewer')
    return bad


def _role(role, roles, known):
    agent = role.get("agent", {})
    must = {"delete_guard": True}
    if "model" not in role:  # the owner's own chat
        must["owner_chat"] = True
    else:
        must |= {"main_merge_ff_only": True, "owner_chat": False}
    bad = [f'"agent.{key}" is not {str(want).lower()}' for key, want in must.items() if agent.get(key, False) is not want]
    if odd := set(agent.get("git_argv", [])) - SETS:
        bad.append(f"no set {', '.join(sorted(odd))} in \"agent.git_argv\"")
    if "model" not in role:
        return bad
    bad += [f"needs {key!r}" for key in ("effort", "deny") if key not in role]
    bad += ['needs "edit": only a role with a lane of its own edits everything'] * ("edit" not in role and not agent.get("own_lane"))
    bad += ['"agent.git_argv" lacks push'] * ("push" not in agent.get("git_argv", []))
    bad += ['needs "agent.main_commit"'] * ("main_commit" not in agent)
    bad += [f"no model {role['model']}"] * (role["model"] not in known)
    return bad + [f'"may_spawn" names {x}: a child is a role with "edit": []' for x in role.get("may_spawn", [])
                  if roles.get(x, {}).get("edit") != []]


# The agent files

def entries(top):
    """{name: entry, with its `text`} of each role that gets an agent file. `starts_on` stands only where no `kit spawn`
    gives the model; `top_model` stays out of it, so that changing it touches no file of the project."""
    known = models(top)
    return {name: {**role, "text": _text(top, name, role),
                   **({"starts_on": [known[role["model"]]["id"], role["effort"]]} if role.get("default") else {})}
            for name, role in table(top).items() if "model" in role}


def _text(top, name, role):
    kits = name in _kit("roles")
    own, more, shared = (_brief(path) for path in (
        HERE / f"briefs/{name}.md", top / f".kit/briefs/{name}.md", HERE / "briefs/shared.md"))
    if not shared or not (own if kits else more):
        at = "roles/briefs/ of the kit" if not shared or kits else ".kit/briefs/"
        common.refuse(f"no brief {'shared' if not shared else name}.md", f"write it in {at}")
    out = [own, *([f"## In this project\n\n{more}"] if more else [])] if kits else [more]
    if (edit := role.get("edit")) is not None:
        out.append(f"You may edit only {', '.join(f'`{x}`' for x in edit)}." if edit else "You edit no file.")
    here = common.HERE.relative_to(common.root(common.HERE)).as_posix()
    return "\n\n".join([*out, shared.replace("{kit}", f"{here}/kit.py")]) + "\n"


def _brief(path):
    return (common.read(path) or "").strip()


def _made(top, roles):
    """{path: text} of what the engine writes for these roles. It writes with `common.write`, so nothing is written here."""
    out, write = {}, common.write
    common.write = lambda path, text: out.update({Path(path).relative_to(top).as_posix(): text})
    try:
        common.engine().write_agents(roles)
    finally:
        common.write = write
    return out


def _keep(top, made):
    """Copies what `gen` would write over or delete and nobody could bring back: it is neither committed nor what `gen` makes."""
    kept = []
    for path, text in made.items():
        have = _text_of(top / path)
        if have in (None, text) or have == common.run(["git", "show", f"HEAD:./{path}"], 60, cwd=top).stdout:
            continue
        name = Path(path)
        for n in range(1, 1000):
            to = common.work() / "kit" / "kept" / f"{name.stem}{f'-{n}' * (n > 1)}{name.suffix}"
            if (old := _text_of(to)) in (None, have):
                break
        if old is None:
            common.write(to, have)
        kept.append(to)
    return kept


def _text_of(path):
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n") if path.is_file() else None
    except ValueError:
        common.refuse(f"{path} is no UTF-8 text", "move it away")


def _files(top, roles):
    """Refuses agent files that are not what `kit roles gen` makes."""
    made = _made(top, roles)
    if odd := [path for path, text in made.items() if _text_of(top / path) != text]:
        common.refuse(f"not what `kit roles gen` makes: {', '.join(sorted(odd))}",
                      "change roles.json, a brief or .kit/ instead, then kit roles gen")
    if gone := _gone(top, roles, made):
        common.refuse(f"the agent files of roles that are gone: {', '.join(Path(x).name for x in gone)}", "kit roles gen")


def _gone(top, roles, made):
    """The files with the kit's own mark whose role is no more."""
    some = top / next(iter(made))
    return [at.relative_to(top).as_posix() for at in sorted(some.parent.glob(f"*{some.suffix}"))
            if at.is_file() and at.stem not in roles and not common.engine().foreign_agents([at.stem])]


# The models

def _models(top, roles):
    """Refuses what is wrong; gives what could not be looked at."""
    known, limit = models(top), common.owner("top_model")
    if limit and limit not in known:
        common.refuse(f"top_model is {limit}, which is no model here", "kit owner set top_model <model>")
    bad, unseen = faults(roles, known, [limit] if limit else [])
    if bad:
        common.refuse("; ".join(why for why, *_ in bad), "; ".join(dict.fromkeys(fix for _, fix, _ in bad)))
    return unseen


def faults(roles, known, more=()):
    """What the coding tool's own list says against the models and efforts of these roles, and against the models `more`:
    ([(what, the fix, does a session with it fail)], [what could not be looked at])."""
    ask, names = common.engine().models, sorted({role["model"] for role in roles.values()} | {*more})
    first = time.monotonic()
    live, since = ask(), time.monotonic()
    while live is not None and (bad := _against(roles, known, names, live)) and time.monotonic() < min(
            since + STILL_S, first + MOST_S):
        time.sleep(1)
        if (now := ask()) != live:
            live, since = now, time.monotonic()
    if live is None:
        return [], ["models not checked: the coding tool gives no list of them"]
    mute = [name for name in names if (one := live.get(known[name]["id"])) and one.get("efforts") is None]
    return bad, [f"efforts of {', '.join(mute)} not checked: the coding tool does not list them"] * bool(mute)


def _against(roles, known, names, live):
    out = []
    for name in names:
        want = known[name]
        if want["id"] not in live:
            same = sorted(x for x in live if x.split("/", 1)[-1] == want["id"].split("/", 1)[-1])
            out.append((f"model {name}: the coding tool has no {want['id']}{', but ' + ' and '.join(same) if same else ''}",
                        f'in .kit/kit.json: "models": {{"{name}": {{"id": "<provider>/<id>"}}}}. Another provider may cost money', True))
        elif (has := live[want["id"]]["input"]) != want.get("input"):
            out.append((f"model {name}: input limit {has}, models.json says {want.get('input')}",
                        "correct the number in one of the two places", False))
    for name, role in roles.items():
        efforts = live.get(known[role["model"]]["id"], {}).get("efforts")
        if efforts is not None and role["effort"] not in efforts:
            out.append((f"{name}: {role['model']} has no effort {role['effort']!r}, only {', '.join(efforts)}",
                        f'in .kit/kit.json: "roles": {{"{name}": {{"effort": "<one of them>"}}}}, then kit roles gen', True))
    return out
