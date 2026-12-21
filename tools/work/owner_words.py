"""The owner's words that have a machine home: a model for a role, or for one kind of a role's work ("visuals on the mid
model"). Held only in prose, such a word was ignored the same day; held here, the spawn gate's `owner-word` rule
refuses a spawn off it, and the registry line that makes it the agent's own is printed for the owner (the coordinator
may not run `roles.py set`: `roles.json` `protect`).

python3 -I -X utf8 tools/work/roles.py word                     the words held, numbered
python3 -I -X utf8 tools/work/roles.py word <role> model=<provider/id> [kind=<word>] "<their words, verbatim>"
python3 -I -X utf8 tools/work/roles.py word drop <n> "<their words that take it back>"
The owner's `roles.py set <role> model=<id>` (or `alt.<kind>=<id>`) settles the word for that role and kind: it is
dropped, and roles.json is the one source of that model from then on (`settle`).

Held in the main tree's `.work/owner-words.json`, written only by this tool. A word for a role and kind the owner
already gave replaces it (their latest word wins). A word with a kind splits the role: each fresh spawn of it names
its kind on a line `Kind: <word>` and runs on that kind's model (a kind no word names, such as `Kind: other`: the
registry's model). A word with no kind holds each fresh spawn of the role to its model (passed as `model`, or the
registry's once the owner ran the printed `roles.py set` line). A resume is judged only when it passes a `model`.
"""
import json
import pathlib
import re
import time

FILE = "owner-words.json"
KIND = re.compile(r"(?m)^[ \t]*Kind:[ \t]*([a-z][a-z-]*)[ \t]*\r?$")
WORD = re.compile(r"[a-z][a-z-]*")
USAGE = ('roles: word [<role> model=<provider/id> [kind=<word>] "<their words>" | drop <n> "<their words>"]')


def base_model(m):
    return (m or "").split("#")[0].strip().lower()


def load(work):
    try:
        got = json.loads((pathlib.Path(work) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [w for w in got if isinstance(w, dict) and w.get("role") and w.get("model")] if isinstance(got, list) else []


def save(work, words):
    p = pathlib.Path(work) / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(words, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def of_role(work, role):
    return [w for w in load(work) if w["role"] == role]


def kind_of(prompt):
    m = KIND.search(prompt or "")
    return m[1] if m else None


def text(w):
    return f"#{w['n']} {w['role']}{' kind ' + w['kind'] if w.get('kind') else ''}: {w['model']} \"{w['words']}\""


def owner_line(w):
    key = f"alt.{w['kind']}" if w.get("kind") else "model"
    return f"python3 -I -X utf8 tools/work/roles.py set {w['role']} {key}={w['model']}"


def notes(work, role):
    """What `roles.py may <role>` adds: each word that holds this role's spawns."""
    return [f"owner word {text(w)}: pass `model={w['model']}`" + (f" and a line `Kind: {w['kind']}`" if w.get("kind")
            else "") for w in of_role(work, role)]


def put(reg, work, rest, now=None):
    """`word <role> model=<id> [kind=<k>] "<words>"`: holds it; returns the lines to print. ValueError on a bad one."""
    role, pairs, said = rest[0], dict(p.partition("=")[::2] for p in rest[1:-1]), rest[-1].strip()
    if role not in reg["roles"]:
        raise ValueError(f"no role {role!r} (roles.py show)")
    if set(pairs) - {"model", "kind"} or "/" not in pairs.get("model", ""):
        raise ValueError(USAGE)
    if pairs.get("kind") and not WORD.fullmatch(pairs["kind"]):
        raise ValueError("a kind is one lowercase word, e.g. kind=visual")
    if not said or said.startswith("<") or "=" in said.split()[0]:
        raise ValueError("the last argument is the owner's words, verbatim")
    words, kind = load(work), pairs.get("kind") or None
    old = [w for w in words if w["role"] == role and (w.get("kind") or None) == kind]
    w = {"n": 1 + max((x["n"] for x in words), default=0), "role": role, "model": pairs["model"], "kind": kind,
         "words": said, "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(now))}
    save(work, [x for x in words if x not in old] + [w])
    cur = reg["roles"][role].get("model") or "unset"
    gate = (f"fresh {role} spawns with a line `Kind: {kind}` must pass `model={w['model']}`" if kind
            else f"fresh {role} spawns must pass `model={w['model']}`")
    return [f"word {text(w)}" + (f" (replaces #{old[0]['n']})" if old else ""),
            f"held for the spawn gate ({gate}); roles.json still lists {cur} until the owner runs:",
            f"  {owner_line(w)}"]


def drop(work, n, said):
    words = load(work)
    if not said.strip() or said.strip().startswith("<"):
        raise ValueError("drop needs the owner's words that take it back")
    keep = [w for w in words if str(w["n"]) != str(n)]
    if len(keep) == len(words):
        raise ValueError(f"no word #{n} (roles.py word)")
    save(work, keep)
    return [f"word #{n} dropped on the owner's words \"{said.strip()}\""]


def settle(work, role, pairs):
    """`roles.py set <role> model=<id>` or `alt.<kind>=<id>` (the owner's own registry write, newer than any word): the
    word it supersedes is dropped, so roles.json is the one source of that model and no stale word refuses the
    owner's later choice. Returns the lines to print."""
    keys = {k: v for k, _eq, v in (p.partition("=") for p in pairs)}
    kinds = {None if k == "model" else k[4:] for k in keys if k == "model" or k.startswith("alt.")}
    words = load(work)
    gone = [w for w in words if w["role"] == role and (w.get("kind") or None) in kinds]
    if gone:
        save(work, [w for w in words if w not in gone])
    return [f"word {text(w)} settled: roles.json holds {role}'s model now" for w in gone]


def cli(reg, rest, work, now=None):
    """`roles.py word ...`: (exit code, lines)."""
    try:
        if not rest:
            return 0, [text(w) for w in load(work)] or ["no owner words held"]
        if rest[0] == "drop" and len(rest) == 3:
            return 0, drop(work, rest[1], rest[2])
        if len(rest) >= 3 and rest[0] != "drop":
            return 0, put(reg, work, rest, now)
        raise ValueError(USAGE)
    except ValueError as e:
        return 2, [f"roles: {e}"]


def r_owner_word(reg, c, facts, seen):
    """A spawn of a role the owner gave a model runs on it: a fresh spawn on the call's `model` or the registry's; a
    resume with none keeps its session's (OpenCode: not judged), a pi child's its recorded one, else the registry's
    (review3 N1). A role split by kind needs the prompt's `Kind:` line first."""
    role = (facts.role(c["session"]) if c["session"] else None) or c["agent"]
    model = c.get("model")
    if c["session"] and not model and (model := facts.child_model(c["session"])) is None:
        return None
    words = facts.words(role)
    if not words:
        return None
    kinds = {w["kind"]: w for w in words if w.get("kind")}
    kind = kind_of(c["prompt"])
    if kinds and not kind:
        seen.update(kinds=sorted(kinds), kind=None)
        return (f"the owner split {role} by kind of work ("
                + "; ".join(f"{k}: {w['model']}" for k, w in sorted(kinds.items())) + ") and the prompt names no kind",
                f"a line `Kind: <{'|'.join(sorted(kinds))}|other>` and that kind's model (`model=<id>`); "
                "`roles.py word` quotes the owner")
    w = kinds.get(kind) or next((x for x in words if not x.get("kind")), None)
    if not w:
        return None
    got = base_model(model or reg["roles"].get(role, {}).get("model"))
    seen["word"] = {"n": w["n"], "want": base_model(w["model"]), "got": got, "kind": kind}
    if got == base_model(w["model"]):
        return None
    return (f"{role} on {got or 'no model'}, but the owner said {w['model']}{' for ' + kind if kind else ''}: "
            f"\"{w['words']}\"", f"pass `model={w['model']}`" + ("" if kind else
                                                                  f"; the owner makes it the agent's own: `{owner_line(w)}`"))


def j_word(agent, kind, f):
    if "kinds" in f:
        return f.get("kind") is None
    return f["word"]["want"] != f["word"]["got"] if "word" in f else None
