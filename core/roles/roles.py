"""The table of roles: `roles.json`, with the project's `.kit/kit.json` laid over it, and the agent files made from it.
A project adds bans and roles of its own; it opens nothing.
A role may have kinds, `<role>-<kind>`: the same role on another model. An entry with no `model` is the owner's own chat, an agent of
the coding tool: the guards read it, and it gets no file."""
import re
import sys
import time
from pathlib import Path

import common

HERE = Path(__file__).resolve().parent
NONE = type(None)
KEYS = {"model": str, "effort": str, "color": str, "on": (str, NONE), "unless_level": [str], "reviews": bool, "may_spawn": [str],
        "edit": [str], "agent": dict, "deny": list, "brief_tokens": int, "default": bool, "chat": bool, "kit": [str],
        "when": str, "gives": str, "with": [str], "shared": [str], "values": [str], "starts": str, "kinds": dict, "skills": [str], "his": str}
KIND = {"model": str, "effort": str, "when": str, "his": str}
AGENT = {"git_argv": [str], "delete_guard": bool, "main_commit": [str], "main_merge_ff_only": bool, "own_lane": bool,
         "owner_chat": bool, "outward_allow": [str]}  # what the guards read
MODEL = {"id": str, "rank": (int, float), "input": (int, NONE), "price": (dict, list)}
SETS = {"discard", "delete", "hooks", "history", "push", "lose"}  # of `guard/git_argv.mjs`
OPEN = {"model", "effort", "color", "deny", "may_spawn", "his", "kinds"}  # what a project may say of a role
OWN = {"edit", "when", "gives"}  # and of its own ones
PLACES = {".work/**", ".work/research/**", "docs/**"}  # where a child, a chat and a project's own role may edit; `docs/` is `common.docs()`
SAID = ", ".join(f'"{x}"' for x in sorted(PLACES))
STRICT = {"git_argv": ["discard", "delete", "hooks", "history", "push"], "delete_guard": True, "main_commit": [],
          "main_merge_ff_only": True}  # what the guards hold for it
TOOLS = {"browser", "edit", "glob", "grep", "question", "read", "shell", "webfetch", "websearch"}  # a ban on these was seen to work
MEANT = {"write": "edit", "patch": "edit", "bash": "shell"}  # these hang on another one
TAKEN = {"constructor", "general", "explore", "plan", "title", "summary", "compaction"}  # JavaScript's; the coding tool's agents
STILL_S = 10  # the coding tool's list of models fills up after it opened a folder (seen: half full and still for 3.6 s)
MOST_S = 30  # for a list that never stands still
DEPTH = 3  # coordinator, product, pregroomer, helper
TOKENS = 1500  # of what a project adds to a prompt: more is only said


def main(what):
    top = common.desk()
    return {"gen": gen, "check": check, "depth": depth}[what](top)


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
        bad, unseen = _faults_in(top, roles, models(top))
        odd = [_odd(str(x), repr(x)) for x in common.settings()["unfit"].get("let_in", [])]
        for line in [f"{why}; fix: {fix}" for why, fix, _ in bad] + odd + unseen + _shallow():
            print(f"kit: {line}", file=sys.stderr)
    return 0


def _odd(name, shown):
    from find.mask import host  # only here: a kit without that part writes its roles all the same
    at = host(name)
    return f"{f'a web address at {at}' if at else shown} in `let_in` is no name, so it lets nothing in; fix: name a plug-in, a skill or a tool server in .kit/kit.json, without `*`" \
        + (", and take the address out: git keeps that file, and a part of it may be a key" if at else "")


def depth(top):
    """Three levels of children, in the project's settings of the coding tool, committed."""
    if common.git("branch", "--show-current", cwd=top) != "main":
        common.refuse(f"{top} is not on main", f'cd "{common.home()}"')
    path = common.engine().deepen(DEPTH)
    if path and not Path(path).is_absolute():
        common.git("add", "--", path, cwd=top)
        if common.git("diff", "--cached", "--name-only", "--", path, cwd=top):  # else it says so already, and the coding tool has not read it yet
            common.git("commit", "-q", "-m", "Let a child start a child, three levels deep.", "--", path, cwd=top, permit=True)
    print(f"DEPTH {DEPTH}{f', written into {path}' if path else ' held already'}")
    return 0


def _shallow():
    """None: the coding tool does not answer, which the line on the models says too."""
    now = common.engine().depth()
    return common.engine().elsewhere() + ([] if now is None or now >= DEPTH else [
        f"the coding tool lets children start children {now} deep, and the pregroomer's helper is the {DEPTH}rd; fix: the coordinator runs kit roles depth"])


def check(top):
    roles = entries(top)
    for name, role in roles.items():
        says, more = _parts(top, name, role)
        kits, own = len("\n\n".join(says.values())) // 4, len(more) // 4  # the table of roles grows with the project: not counted
        if (limit := role.get("brief_tokens")) and kits > limit:
            print(f"kit: the brief of {name} has {kits} tokens, more than {limit}. A warning, no wall: `brief_tokens` in core/roles/roles.json moves only on the owner's word; never shorten a sentence for it", file=sys.stderr)
        if own > TOKENS:
            print(f"kit: .kit/briefs/{role.get('kind_of', name)}.md has {own} tokens, more than {TOKENS}: {name} reads them at each step. A warning, no wall: take out only what stands twice", file=sys.stderr)
    _files(top, roles)
    unseen = _models(top, roles)
    for line in _shallow():
        print(f"kit: {line}", file=sys.stderr)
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
    return _placed(top, _kinds(roles))


def _kinds(roles):
    """The table with each kind as a role of its own behind its plain one: the same but for the model and for when it is called. Who may
    start the one may start the other."""
    out = {}
    for name, role in roles.items():
        out[name] = {key: value for key, value in role.items() if key != "his"}
        for kind, says in role.get("kinds", {}).items():
            out[f"{name}-{kind}"] = {**{key: value for key, value in out[name].items() if key not in ("kinds", "when")},
                                     **{key: value for key, value in says.items() if key != "his"}, "kind_of": name}
    for role in out.values():
        role["may_spawn"] = [x for child in role.get("may_spawn", [])
                             for x in (child, *(f"{child}-{kind}" for kind in roles[child].get("kinds", {})))]
    return out


def _placed(top, roles):
    """`docs/` in the table means the folder where this project keeps its docs. One under `.work/` is in no commit."""
    if (at := common.docs(top=top) and common.docs_folder()) == "docs":
        return roles
    for role in roles.values():
        if "edit" in role:
            role["edit"] = list(dict.fromkeys(x.replace("docs/**", f"{at}/**") for x in role["edit"]))
        if commits := role["agent"].get("main_commit"):
            role["agent"] = {**role["agent"], "main_commit": [
                x if x != "docs/" else f"{at}/" for x in commits if x != "docs/" or not at.startswith(".work/")]}
    return roles


def models(top):
    """{name: {"id", "rank", "input", "price"}}: the kit's, with the project's own laid over them. A project's row without an `input`
    has that of its maker, `makers` in models.json."""
    out, own, makers = _kit("models"), _own(top, "models"), common.read(HERE / "models.json").get("makers", {})
    kits = {key: one.get("rank") for name, one in out.items() if isinstance(one, dict) for key in (name, one.get("id"))}
    for rows, where in ((dict(out), "roles/models.json of the kit"), (own, ".kit/kit.json")):
        bad = []
        for name, one in rows.items():
            if not (why := _shape(one, MODEL)):
                size = [n for start, n in makers.items() if one.get("id", "").rsplit("/", 1)[-1].startswith(start)]
                out[name] = one = {**out.get(name, {}), **({"input": size[0]} if size else {}), **one}
                why += ['needs an "id": <provider>/<id>'] * (not re.fullmatch(r"[^/\s]+/\S+", one.get("id", "")))
                why += ['needs a "rank"'] * ("rank" not in one)
                why += ["a project cannot set the rank of a model of the kit"] * (one.get("rank") != kits.get(name, kits.get(one.get("id"), one.get("rank"))))
            bad += [f"model {name}: {x}" for x in why]
        _refuse(bad, where)
    return out


def _kit(part):
    """`roles` or `models` of the kit itself."""
    path = HERE / f"{part}.json"
    rows = common.read(path)
    rows = rows.get(part) if isinstance(rows, dict) else None
    if not rows or not isinstance(rows, dict):
        common.refuse(f"{path} holds no {part}", "take the kit's own file: the coordinator runs kit deploy <the project's folder>")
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
        bad += ['"starts" is "asked" or not there'] * (entry.get("starts", "asked") != "asked")
        for kind, says in entry.get("kinds", {}).items():
            bad += [f"kind {kind}: {why}" for why in _shape(says, KIND)]
            bad += [f'a kind is small letters and digits, and not "other": {kind!r}'] * (not re.fullmatch("[a-z][a-z0-9]{0,19}", kind) or kind == "other")
            bad += [f"kind {kind}: needs a 'model'"] * (isinstance(says, dict) and "model" not in says)
        if (color := entry.get("color")) and not re.fullmatch("#[0-9a-fA-F]{6}", color):
            bad.append(f'"color" is #rrggbb, not {color!r}')
    return bad


def _ban(x):
    if isinstance(x, dict):
        fits = set(x) - {"but"} == {"shell", "why"} and _is([x["shell"], x["why"]], [str]) and _is(x.get("but", ["x"]), [str]) and x.get("but", True)
        return [y for one in [x["shell"], *x.get("but", [])] for y in _never(one)] if fits else [f'a ban of a command needs a "shell" and a "why", not {dict(x)}']
    if x in list(TOOLS):
        return []
    return [f"a ban on {x!r} does nothing: " + (f'"{MEANT[x]}" is its name' if x in list(MEANT) else
            f'a tool is one of {", ".join(sorted(TOOLS))}, a command {{"shell": "<words>", "why": "<reason>"}}')]


def _never(shell):
    """Why a ban can never fit a call, as `guard/bans.mjs` reads it: word by word, from the program on."""
    words = shell.split()
    if re.fullmatch(r"[*?]*", words[0]):
        return [f"the ban {shell!r} names no program: `*` there would shut everything"]
    odd = [w for w in words if "*" not in w and re.search(r"""[;|&<>()"'`]""", w)] + [words[0]] * bool(re.match(r"[*?]*-", words[0]))  # beside a `*` a sign may stand in a quoted word
    return [f"the ban {shell!r} can never fit, for {odd[0]!r}: write one command from its program on, without quotes or signs of the shell"] if odd else []


def _opens(name, over, kit, known):
    """What a project may not say of a role: the guards, the flow and the limits are the kit's."""
    if kit and "model" not in kit:
        return ["is the owner's own chat, a project sets nothing there"]
    if kit and "edit" in over:
        return ['a project cannot set "edit" of a role of the kit, it would shut its lane; take a tool from it with "deny". '
                f"Is it a role of the project's own, from before the kit had a `{name}`: give yours another name, in .kit/kit.json and as .kit/briefs/<name>.md, else its brief goes to the kit's"]
    odd = [f"agent.{key}" for key in over.get("agent", {})] or ["agent"] * ("agent" in over)
    if odd := odd + [key for key in over if key not in OPEN | {"agent"} | (set() if kit else OWN)]:
        return [f"a project cannot set {', '.join(odd)}: what the guards and the flow hold is the kit's"]
    if kit:
        rank = lambda x: known.get(x, {}).get("rank", 0)
        named = [(name, over)] + [(f"{name}-{kind}", says) for kind, says in over.get("kinds", {}).items()]
        return [f"{who}: {says['model']} is stronger than the kit's {kit['model']}: only the owner's word allows it, and on it the coordinator runs "
                f"`kit owner role {name} {says['model']}{f' --kind {who[len(name) + 1:]}' * (who != name)} --words \"<their words>\"`"
                for who, says in named if "his" not in says and rank(says.get("model")) > rank(kit["model"])]
    bad = [] if re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name) and name not in TAKEN else [
        "a role's name is small letters, digits and `-`, and none of the coding tool's own"]
    return bad + [f'"edit" of a project\'s own role is a list, of {SAID} or empty'] * (
        not isinstance(over.get("edit"), list) or not set(over["edit"]) <= PLACES)


def _faults(roles, known):
    """What is wrong with a whole table."""
    bad = [f"{name}: {why}" for name, role in roles.items() for why in _shape(role, KEYS) or _role(role, roles, known)]
    bad += [f"{name}-{kind}: a role has this name already" for name, role in roles.items() if isinstance(role, dict)
            for kind in role.get("kinds") or {} if f"{name}-{kind}" in roles]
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
    named = [role["model"], *(kind["model"] for kind in role.get("kinds", {}).values())]
    bad += [f"no model {name}" for name in named if name not in known]
    bad += ['a kind of the owner\'s first session does nothing'] * bool(role.get("default") and role.get("kinds"))
    bad += [f'"chat" needs an "edit", of {SAID} or empty'] * (role.get("chat", False) and not _writes_no_code(role))
    return bad + [f'"may_spawn" names {x}: a child edits {SAID} or nothing, and is no session that the flow starts'
                  for x in role.get("may_spawn", []) if not _writes_no_code(roles.get(x, {})) or roles[x].get("reviews") or roles[x].get("default")]


def _writes_no_code(role):
    return isinstance(role.get("edit"), list) and set(role["edit"]) <= PLACES


# The agent files

def entries(top):
    """{name: entry, with its `text`} of each role that gets an agent file. `starts_on`: its own model, for a chat opened by
    hand and for a child, which would run on the model of whoever starts it, the dearest one. `top_model` stays out of it:
    changing it touches no file of the project."""
    known, rows = models(top), table(top)
    return {name: {**role, "text": _text(top, name, role, rows), "starts_on": [known[role["model"]]["id"], role["effort"]]}
            for name, role in rows.items() if "model" in role}


def _text(top, name, role, rows):
    says, more = _parts(top, name, role)
    last = [says.pop(key) for key in ("helper-use", "shared") if key in says]
    out = [_where()] if common.place() else []
    out += [*says.values(), *([_starts(name, rows)] if role.get("default") else [])]
    out += [f"## In this project\n\n{more}" if says else more] if more else []
    out += last[:-1]
    if (edit := role.get("edit")) is not None:
        out.append(f"You may edit only {', '.join(f'`{x}`' for x in edit)}." if edit else "You edit no file.")
    return "\n\n".join([*out, last[-1]]) + "\n"


def _where():
    """A search in the folder where each chat begins finds nothing of the project, and "not found" would be believed."""
    return (f"The project lies in `{common.place().as_posix()}`. Your session starts in `{common.HIDDEN}/` inside it, which holds vibecode's own files alone: "
            "its plans and decisions (`docs/`), its records (`.work/`), its settings (`.kit/`). Name the project's own files, and look for them, by that full path.")


def _parts(top, name, role):
    """({what it is: a text of the kit}, the project's own text): what a prompt is made of beside what the table itself says."""
    name = role.get("kind_of", name)
    says, more = {}, _brief(top / f".kit/briefs/{name}.md")
    if name in _kit("roles"):
        says[name] = _brief(HERE / f"briefs/{name}.md") or common.refuse(f"no brief {name}.md", "write it in roles/briefs/ of the kit")
    elif not more:
        common.refuse(f"no brief {name}.md", "write it in .kit/briefs/")
    for path in role.get("with", []):
        says[path] = _brief(HERE.parent / path) or common.refuse(
            f"the kit has no {path}, which the prompt of {name} takes in", "take the kit's own file: the coordinator runs kit deploy <the project's folder>")
    for shared in (*["helper-use"] * ("helper" in role.get("may_spawn", [])), "shared"):
        says[shared] = _brief(HERE / f"briefs/{shared}.md") or common.refuse(f"no brief {shared}.md", "write it in roles/briefs/ of the kit")
    if parts := role.get("shared"):  # only its head and these parts of it
        head, *rest = re.split(r"\n+(?=### )", says["shared"])
        there = {x.splitlines()[0][4:].strip(): x for x in rest}
        for part in parts:
            there.get(part) or common.refuse(f'shared.md has no part "{part}", which the prompt of {name} takes in', "name it in roles.json as shared.md does")
        says["shared"] = "\n\n".join([head, *(there[x] for x in parts)])
    here = common.HERE.relative_to(common.root(common.HERE)).as_posix()
    return {key: text.replace("{here}", here).replace("{kit}", f"{here}/kit.py") for key, text in says.items()}, more


def _starts(name, rows):
    """The roles the coordinator hands work to, as each says itself when it is the one for it."""
    out = ["## The roles you may start", "", "| Role | When | What it hands in | How it starts |", "|---|---|---|---|"]
    for child, role in rows.items():
        named = child in rows[name].get("may_spawn", [])
        plain = role.get("kind_of")
        when = rows[plain or child].get("when", "")
        if "model" not in role or role.get("default") or not (named or when):
            continue
        how = "`subagent`" if named else "`kit spawn`"
        how += ", with a line `Asked:` (and `Row:`), `Round:` or `Ask:`" * (role.get("starts") == "asked")
        how += ", with a line `Kind: other` for what is of none of its kinds" * bool(role.get("kinds"))
        when = f"the part of `{plain}`'s work that is `{child[len(plain) + 1:]}`, on {role['model']}" if plain else when
        out.append(f"| {' | '.join(x.replace('|', '/').replace(chr(10), ' ') for x in (f'`{child}`', when, role.get('gives', ''), how))} |")
    return "\n".join(out)


def _brief(path):
    return (common.read(path) or "").strip()


def _made(top, roles):
    """{path: text} of what the engine writes for these roles. It writes with `common.write`, so nothing is written here."""
    out, write = {}, common.write
    common.write = lambda path, text: out.update({Path(path).relative_to(common.desk()).as_posix(): text})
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
        common.refuse(f"{path} is no UTF-8 text", "ask the owner before you move it away")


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
        common.refuse(f"top_model is {limit}, which is no model here", "ask the owner which model may be the strongest here; on their word the coordinator runs: kit owner set top_model <model> --words \"<their words>\"")
    bad, unseen = _faults_in(top, roles, known, [limit] if limit else [])
    if bad:
        common.refuse("; ".join(why for why, *_ in bad), "; ".join(dict.fromkeys(fix for _, fix, _ in bad)))
    return unseen


def settled(fits):
    """The coding tool's list of models once `fits` it, else as it stands still: it fills up after a folder was opened.
    None: there is no list."""
    ask = common.engine().models
    first = time.monotonic()
    live, since = ask(), time.monotonic()
    while live is not None and not fits(live) and time.monotonic() < min(since + STILL_S, first + MOST_S):
        time.sleep(1)
        if (now := ask()) != live:
            live, since = now, time.monotonic()
    return live


def _no_list():
    try:
        common.engine().refuse_from_temp()
    except common.Refused as why:
        return str(why)
    return "the coding tool gives no list of them"


def faults(roles, known, more=()):
    """What the coding tool's own list says against the models and efforts of these roles, and against the models `more`:
    ([(what, the fix, does a session with it fail)], [what could not be looked at])."""
    names = sorted({role["model"] for role in roles.values()} | {*more})
    live = settled(lambda live: not _against(roles, known, names, live))
    if live is None:
        return [], [f"models not checked: {_no_list()}"]
    mute = [name for name in names if (one := live.get(known[name]["id"])) and one.get("efforts") is None]
    return _against(roles, known, names, live), [f"efforts of {', '.join(mute)} not checked: the coding tool does not list them"] * bool(mute)


def _faults_in(top, roles, known, more=()):
    """`faults` of the settings in `top`. The coding tool answers for the main folder: a job that changes the size of a chat differs from it
    until its merge, so in a job's folder an input limit is only said."""
    bad, unseen = faults(roles, known, more)
    sizes = [why for why, _, fails in bad if not fails]
    if not sizes or top == common.home():
        return bad, unseen
    return [x for x in bad if x[2]], [*unseen, f"{'; '.join(sizes)}: the coding tool has the number of the main folder, so after the merge run kit roles check there"]


def near(asked, spare, effort, known, live):
    """(id, how many % more it counts) of what stands in for the model `asked`, which `live` does not have, or None. First itself
    under another name, then the nearest version of it, then the model `spare`: of its own provider, never a stronger one, and never
    dearer. At a provider of `subscription` in models.json the tokens are not paid one by one: there it may count so many times more."""
    table = common.read(HERE / "models.json")
    provider, _, name = known[asked]["id"].partition("/")
    listed = {x["id"]: x["price"] for x in table["older"]} | {x["id"].partition("/")[2]: x["price"] for x in known.values() if "price" in x}
    paid, times = _price(known[asked].get("price") or listed.get(name)), table["subscription"].get(provider)
    (words, version), rank, out = _kin(name), known[asked]["rank"], []
    for model, one in live.items():
        whose, _, tail = model.partition("/")
        real = one.get("real") or tail
        price = _price((listed.get(tail) or listed.get(real)) if times else one.get("price"))
        if whose != provider or not one.get("on") or effort not in (one["efforts"] or [effort]) or ("fast" in tail) != ("fast" in name) \
                or not paid or not price or any(x > y * (times or 1) for x, y in zip(price, paid)):  # nobody knows the price: dearer
            continue
        kin, new = _kin(real)
        if real == name:
            step = 0
        elif kin == words and new <= version:  # a newer one may be stronger
            step = 1
        elif spare in known and known[spare]["id"] == model and known[spare]["rank"] <= rank:
            step = 2
        else:
            continue
        more = max((round(100 * x / y) - 100 for x, y in zip(price, paid) if y), default=0)
        out.append((step, [-x for x in new] + [1], one["input"] != known[asked].get("input"), model, max(more, 0)))
    return min(out)[3:] if out else None


def _price(rows):
    """What a million tokens cost, (in, out) of the first row and the highest of all, or None."""
    rows = [(x.get("in", x.get("input")), x.get("out", x.get("output"))) for x in ([rows] if isinstance(rows, dict) else rows or [])]
    return None if not rows or any(None in x for x in rows) else (*rows[0], *map(max, zip(*rows)))


def _kin(name):
    """(the words of a model's name, its version). A size (`35B`) is a word, a date is neither."""
    words, version = [], []
    for part in re.findall(r"[a-z0-9]+", name.lower()):
        if found := re.fullmatch(r"([a-z]*?)v?(\d+)", part):
            words += [found[1]] * bool(found[1])
            version += [int(found[2])] * (len(found[2]) < 3)
        else:
            words.append(part)
    return words, version


def _against(roles, known, names, live):
    out = []
    for name in names:
        want = known[name]
        if want["id"] not in live:
            same = sorted(x for x in live if x.split("/", 1)[-1] == want["id"].split("/", 1)[-1])
            out.append((f"model {name}: the coding tool has no {want['id']}{', but ' + ' and '.join(same) if same else ''}",
                        f'in .kit/kit.json: "models": {{"{name}": {{"id": "<provider>/<id>"}}}}. Another provider may cost money, so the owner chooses it', True))
        elif (has := live[want["id"]]["input"]) != want.get("input"):
            out.append((f"model {name}: input limit {has}, models.json says {want.get('input')}",
                        "correct the number in one of the two places", False))
    for name, role in roles.items():
        efforts = live.get(known[role["model"]]["id"], {}).get("efforts")
        if efforts is not None and role["effort"] not in efforts:
            out.append((f"{name}: {role['model']} has no effort {role['effort']!r}, only {', '.join(efforts)}",
                        f'in .kit/kit.json: "roles": {{"{name}": {{"effort": "<one of them>"}}}}, then kit roles gen', True))
    return out
