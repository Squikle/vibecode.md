"""The kit's new entries of `tools/work/roles.json`, which an upgrade never writes: a plan, or with --apply the adding.

Usage: python3 -I -X utf8 new_entries.py <project folder> [--apply]

- NEW: an entry the kit has and the project lacks, a word missing in a list of denies too. --apply adds these alone.
- SHOWN, never written: a value that differs, a list of allows, an allow, a whole role the project does not have.
Nothing of the project's is changed or removed. Afterwards: `tools/work/roles.py gen`, then `check`."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import pathlib

KIT = pathlib.Path(__file__).resolve().parents[1] / "templates" / "always" / "tools" / "work" / "roles.json"
TEXT = ("_doc", "_why", "when", "helper_block")  # words for a reader: a difference there is no rule
# Each gives a role more, with no "allow" in its name. `subagent_deny`: a role without one starts nobody but its `subagent`.
LEAVES = ("npx_tools", "subagent", "subagent_deny", "may_edit", "keep", "question", "websearch", "launchers", "shell_rules")


def allows(key: str, value) -> bool:
    """Whether a new entry gives a leave: a filled `...allow...` or one of LEAVES."""
    full = [k for k in value if not str(k).startswith("_")] if isinstance(value, (dict, list)) else value
    return ("allow" in key or key in LEAVES) and not key.endswith("_why") and bool(full)


def merge(mine: dict, kit: dict, at: str = "") -> tuple[dict, list[str], list[str]]:
    """(mine with the new entries, the NEW lines, the SHOWN lines)."""
    out, new, shown = dict(mine), [], []
    line = lambda path, value: f"{path} = {json.dumps(value, ensure_ascii=False)[:300]}"
    for key, value in kit.items():
        path = at + key
        if "{{" in json.dumps(value) and not isinstance(value, dict):  # a deploy's own answer, such as a model
            continue
        if key not in mine:
            if at == "roles.":
                shown.append(f"{path}: a role this project does not have")
            elif allows(key, value):
                shown.append(f"{line(path, value)}: a leave, not here")
            elif isinstance(value, dict) and ("{{" in json.dumps(value) or any(allows(k, v) for k, v in value.items())):
                got, more, seen = merge({}, value, path + ".")  # its limits come in alone, no leave and no unfilled `{{M_..}}`
                if more:
                    out[key] = got
                new += more
                shown += seen
            else:
                out[key] = value
                new.append(line(path, value))
        elif isinstance(value, dict) and isinstance(mine[key], dict):
            out[key], more, seen = merge(mine[key], value, path + ".")
            new += more
            shown += seen
        elif value == mine[key] or key.endswith(TEXT):
            continue
        elif isinstance(value, list) and isinstance(mine[key], list) and key.endswith("deny"):
            if more := [x for x in value if x not in mine[key]]:
                out[key] = mine[key] + more
                new.append(f"{line(path, more)}: added to the list")
        else:
            shown.append(f"{line(path, mine[key])}; the kit: {json.dumps(value, ensure_ascii=False)[:300]}")
    return out, new, shown


def main(argv: list[str]) -> int:
    where = [a for a in argv if a != "--apply"]
    if len(where) != 1 or where[0].startswith("-"):
        print(__doc__)
        return 2
    path = pathlib.Path(where[0]) / "tools" / "work" / "roles.json"
    out, new, shown = merge(json.loads(path.read_text(encoding="utf-8")), json.loads(KIT.read_text(encoding="utf-8")))
    for word, lines in (("NEW", new), ("SHOWN", shown)):
        print("\n".join(f"{word} {x}" for x in lines) or f"{word} none")
    if "--apply" in argv and new:
        path.write_bytes((json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"{len(new)} new, {'added' if '--apply' in argv else 'nothing written'}; {len(shown)} shown, never written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))