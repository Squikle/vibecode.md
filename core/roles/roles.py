"""The table of roles: `roles.json`, with the project's `.kit/kit.json` laid over it, and the agent files made from it.
A project adds roles and rules; what the kit's own table refuses stays refused. An entry with no `model` is one of the
coding tool's own agents: the guards read it, and it gets no file."""
import contextlib
import os
import re
import sys
import tempfile
from pathlib import Path

import common

HERE = Path(__file__).resolve().parent
SETS = {"discard", "delete", "hooks", "history", "push", "lose"}  # of `guard/git_argv.mjs`
KEYS = {"model": str, "effort": str, "on": (str, type(None)), "unless_level": list, "reviews": bool, "may_spawn": list,
        "edit": list, "agent": dict, "deny": list, "brief_tokens": int, "default": bool}
OVER = {"model", "effort", "brief_tokens", "deny", "may_spawn", "edit", "agent"}  # what a project may say of a kit's role
ADDS = {"git_argv", "main_commit", "outward_allow"}  # and of its `agent`: the guards add these, and read no other
TOKENS = 2000  # of a brief whose role names no limit


def main(what):
    top = common.root()
    return gen(top) if what == "gen" else check(top)


def gen(top):
    print(f"ROLES {len(common.engine().write_agents(entries(top)))} written")
    return 0


def check(top):
    roles = entries(top)
    for name, role in roles.items():
        limit, size = role.get("brief_tokens", TOKENS), len(role["text"]) // 4
        if size > limit:
            common.refuse(f"the brief of {name} has {size} tokens, more than {limit}", "say it shorter")
    _files(top, roles)
    _models(top, roles)
    hooks = Path(common.git("rev-parse", "--git-path", "hooks", cwd=top))
    hooks = (top / hooks).resolve()
    if common.git("config", "--get", "--default", "", "core.hooksPath", cwd=top) and top in hooks.parents \
            and ".git" not in hooks.relative_to(top).parts:
        print(f"kit: git's hooks lie in the project, in {hooks}: the kit puts none there, so only its plugins guard main",
              file=sys.stderr)
    print("ROLES ok")
    return 0


# The table

def settings(top):
    """`.kit/kit.json` of this checkout: a lane that changes it makes its own agent files."""
    return common.read(top / ".kit" / "kit.json") or {}


def table(top):
    """{name: entry} as it holds in `top`, or a refusal that names what is wrong."""
    roles, kits, bad = dict(common.read(HERE / "roles.json")["roles"]), settings(top).get("roles") or {}, []
    if not isinstance(kits, dict):
        common.refuse('"roles" in .kit/kit.json is no object', 'write {"roles": {"<name>": {...}}}')
    for name, over in kits.items():
        bad += [f"{name}: {why}" for why in _shape(over)]
        if not bad:
            roles[name] = _laid(roles[name], over, lambda why: bad.append(f"{name}: {why}")) if name in roles else dict(over)
    bad = bad or _faults(roles, models(top))
    if bad:
        common.refuse(f"the table of roles: {'; '.join(bad)}", "put it right in .kit/kit.json" if kits else
                      "put it right in roles/roles.json of the kit")
    return roles


def models(top):
    """{name: {"id", "rank", "input", "price"}}: the kit's, with the project's own laid over them."""
    out = dict(common.read(HERE / "models.json")["models"])
    for name, over in (settings(top).get("models") or {}).items():
        out[name] = one = {**out.get(name, {}), **over} if isinstance(over, dict) else {}
        if not re.fullmatch(r"[^/\s]+/\S+", str(one.get("id"))) or type(one.get("rank")) not in (int, float):
            common.refuse(f'model {name} in .kit/kit.json needs an "id" and a "rank"', f'"{name}": {{"id": "<provider>/<id>", "rank": 2}}')
    return out


def _shape(role):
    """What is wrong with one entry by itself."""
    if not isinstance(role, dict):
        return ["is no object"]
    bad = [f"no key {key!r}" for key in role if key not in KEYS]
    bad += [f"{key!r} holds a wrong value" for key, kind in KEYS.items() if key in role and (
        not isinstance(role[key], kind) or kind is int and (isinstance(role[key], bool) or role[key] < 1))]
    if bad:
        return bad
    for key in ("may_spawn", "edit", "unless_level"):
        bad += [f"{key!r} holds {x!r}, not a text" for x in role.get(key, []) if not isinstance(x, str) or not x.strip()]
    for x in role.get("deny", []):
        if isinstance(x, dict):
            bad += [f"a ban needs \"shell\" and a \"why\": {dict(x)}"] * (not all(
                isinstance(x.get(key), str) and x[key].strip() for key in ("shell", "why")) or len(x) > 2)
        elif not isinstance(x, str) or not re.fullmatch(r"[\w*-]+", x):
            bad.append(f"\"deny\" holds {x!r}: a tool's name, or {{\"shell\": \"<words>\", \"why\": \"<reason>\"}}")
    agent = role.get("agent", {})
    bad += [f"\"agent\": {key!r} is no list of texts" for key in ADDS if not isinstance(agent.get(key, []), list)
            or not all(isinstance(x, str) for x in agent.get(key, []))]
    if not bad and (odd := set(agent.get("git_argv", [])) - SETS):
        bad.append(f"no set {', '.join(sorted(odd))} in \"git_argv\"")
    return bad


def _laid(role, over, bad):
    """The kit's entry with the project's over it. The guards lay `deny` and `agent` over in the same way."""
    if odd := [key for key in over if key not in OVER] + [f"agent.{key}" for key in over.get("agent", {}) if key not in ADDS]:
        bad(f"a project cannot set {', '.join(odd)} of a role of the kit")
        return role
    out, both = {**role, **over}, lambda a, b: [*a, *(x for x in b if x not in a)]
    for key in ("deny", "may_spawn"):
        out[key] = both(role.get(key, []), over.get(key, []))
    if "edit" in role and (wide := [x for x in over.get("edit", []) if x not in role["edit"]]):
        bad(f"a project cannot let it edit {', '.join(wide)}")
    mine, more = role["agent"], over.get("agent", {})
    out["agent"] = {**mine, **{key: both(mine.get(key, []), more[key]) for key in more}}
    return out


def _faults(roles, known):
    """What is wrong with the whole table."""
    bad, children = [], {x for role in roles.values() for x in role.get("may_spawn", [])}
    for name, role in roles.items():
        agent = role.get("agent", {})
        why = [] if agent.get("owner_chat") or "push" in agent.get("git_argv", []) else ['"agent.git_argv" lacks push']
        if "model" in role:
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name):
                why.append("a role's name is small letters, digits and `-`")
            if role["model"] not in known:
                why.append(f"no model {role['model']} in models.json")
            if agent.get("owner_chat"):
                why.append('"owner_chat" belongs to the owner\'s own chat')
            why += [f'"agent.{key}" is not true' for key in ("delete_guard", "main_merge_ff_only") if agent.get(key) is not True]
            if not isinstance(agent.get("main_commit"), list):
                why.append('"agent.main_commit" is no list')
        if name in children and ("model" not in role or role.get("on") or role.get("default")):
            why.append('it is in a "may_spawn", but only a role of the kit with neither "on" nor "default" runs as a child')
        bad += [f"{name}: {x}" for x in why]
    bad += [f"{name}: in a \"may_spawn\", and in no table" for name in sorted(children - set(roles))]
    if sum(bool(role.get("default")) for role in roles.values()) != 1:
        bad.append('one role has "default": true, no more and no fewer')
    return bad


# The agent files

def entries(top):
    """{name: entry, with its `text`} of each role that gets an agent file."""
    return {name: {**role, "text": _text(top, name, role)} for name, role in table(top).items() if "model" in role}


def _text(top, name, role):
    here = common.HERE.relative_to(common.root(common.HERE)).as_posix()
    own, more = (common.read(at / "briefs" / f"{name}.md") for at in (HERE, top / ".kit"))
    if not (own or more or "").strip():
        common.refuse(f"no brief for {name}", f"write .kit/briefs/{name}.md")
    out = [own or more, *(["## In this project\n\n" + more] if own and (more or "").strip() else [])]
    if (edit := role.get("edit")) is not None:
        out.append(f"You may edit only {', '.join(f'`{x}`' for x in edit)}." if edit else "You edit no file.")
    out.append(common.read(HERE / "briefs" / "shared.md").replace("{kit}", f"{here}/kit.py"))
    return "\n\n".join(x.strip() for x in out) + "\n"


def _files(top, roles):
    """Refuses agent files that are not what `kit roles gen` makes."""
    engine = common.engine()
    folder, want = top / engine.OWN["generated"][0], _made(engine, roles)
    odd = [path for path, data in want.items() if not (top / path).is_file() or _lf(top / path) != data]
    if odd:
        common.refuse(f"not what `kit roles gen` makes: {', '.join(sorted(odd))}",
                      "change roles.json, a brief or .kit/ instead, then kit roles gen")
    old = [at.name for at in sorted(folder.glob("*")) if at.is_file() and at.stem not in roles
           and not engine.foreign_agents([at.stem])]
    if old:
        common.refuse(f"the agent files of roles that are gone: {', '.join(old)}", "delete them")


def _made(engine, roles):
    """{path: bytes} of what the engine writes for these roles. It writes into the checkout it stands in, so it is given
    an empty one."""
    before = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / ".git").mkdir()
        os.chdir(folder)
        try:
            return {path: _lf(Path(folder) / path) for path in engine.write_agents(roles)}
        finally:
            os.chdir(before)


def _lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


# The models

def _models(top, roles):
    known, notes = models(top), []
    names = {role["model"] for role in roles.values()}
    with contextlib.suppress(common.Refused):
        names |= {common.owner("top_model")} - {None}
    live = listed()
    for name in sorted(names) if live else []:
        if name not in known:
            common.refuse(f"top_model is {name}, which models.json does not have", "kit owner set top_model <model>")
        notes += [note] if (note := against(name, known[name], live)) else []
    if notes:
        common.refuse("; ".join(notes), "correct the number in one of the two places")


def listed():
    """The coding tool's own list, or None with a word about it on stderr."""
    live = common.engine().models()
    if live is None:
        print("kit: models not checked: the coding tool gives no list of them", file=sys.stderr)
    return live


def against(name, entry, live):
    """Refuses a model that the coding tool does not have; gives a line when its context limit is another one."""
    if entry["id"] not in live:
        same = sorted(x for x in live if x.split("/", 1)[-1] == entry["id"].split("/", 1)[-1])
        common.refuse(f"model {name}: the coding tool has no {entry['id']}{', but ' + ' and '.join(same) if same else ''}",
                      f'in .kit/kit.json: "models": {{"{name}": {{"id": "<provider>/<id>"}}}}. Another provider may cost money')
    has = live[entry["id"]]["input"]
    return "" if has == entry.get("input") else f"model {name}: input limit {has}, models.json says {entry.get('input')}"