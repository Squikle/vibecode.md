"""The owner's reply rules on a machine whose global rules lack them: the tracked docs/workflow/owner-profile.md, loaded
from its machine-local, gitignored copy .opencode/owner-profile.md (.opencode/opencode.json `instructions`).

Usage: python3 -I -X utf8 tools/work/owner_profile.py sync

- Reads, and only reads, the machine-wide rules files OpenCode puts in every session (measured on 2.4.5): the config
  folder's AGENTS.md ($OPENCODE_CONFIG_DIR, which replaces the folder; else $XDG_CONFIG_HOME/opencode; else
  ~/.config/opencode), else ~/.claude/CLAUDE.md (not with OPENCODE_DISABLE_CLAUDE_CODE or
  OPENCODE_DISABLE_CLAUDE_CODE_PROMPT set); and each file an `instructions` entry names in that folder's opencode.json
  and opencode.jsonc, the $OPENCODE_CONFIG file and the $OPENCODE_CONFIG_CONTENT JSON (`~/`: the home; a relative
  entry: the project's; a glob expands; a URL is never fetched; config.json is never loaded).
- Two of MARKERS across them: the machine has the rules, so the copy is removed and nothing loads twice. Else the
  tracked text is copied there. It writes no other file; deploy.py, `deploy.py upgrade --apply` and the coordinator's
  start call it; tools/work/machine_check.py reads the same files.
- A pi seat (`.pi/extensions/nested-rules.ts`) gets the same copy as `.pi/APPEND_SYSTEM.md`, removed where pi's agent
  folder ($PI_CODING_AGENT_DIR, else ~/.pi/agent; only read) holds the rules: `sync_pi`, a second line.
- Prints one line (a config with no `instructions` entry for the copy adds a WARN); exit 0, or 2 with no tracked text.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import glob, json, os, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = "docs/workflow/owner-profile.md"
COPY = ".opencode/owner-profile.md"
CONFIG = ".opencode/opencode.json"
PI_COPY = ".pi/APPEND_SYSTEM.md"
PI_MARK = ".pi/extensions/nested-rules.ts"  # roles_pi.on's mark: pi is deployed here
MARKERS = ("Off your words:", "Line 1 = the answer", "📌 [tag]")  # 2 of 3 across the machine's rules: it holds them
STRING = r'"(?:[^"\\]|\\.)*"'
COMMENT = re.compile(STRING + r"|//[^\n]*|/\*.*?\*/", re.S)  # a string first, so a `//` inside one stays
TRAILING = re.compile(STRING + r"|,(?=\s*[}\]])")


def config_dir() -> pathlib.Path:
    """The global config folder: OPENCODE_CONFIG_DIR replaces ~/.config/opencode (measured: neither its AGENTS.md
    nor its opencode.json loads then)."""
    env = os.environ
    if env.get("OPENCODE_CONFIG_DIR"):
        return pathlib.Path(env["OPENCODE_CONFIG_DIR"]).expanduser()
    return (pathlib.Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else pathlib.Path.home() / ".config"
            ) / "opencode"


def global_rules() -> pathlib.Path | None:
    """The global rules file OpenCode would load, or None."""
    paths, env = [config_dir() / "AGENTS.md"], os.environ
    if not (env.get("OPENCODE_DISABLE_CLAUDE_CODE") or env.get("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT")):
        paths.append(pathlib.Path.home() / ".claude" / "CLAUDE.md")
    return next((p for p in paths if p.is_file()), None)


def read(path: pathlib.Path) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:  # the owner's file: read, never written
        return f.read()


def jsonc(text: str):
    """A JSON-with-comments document (opencode.jsonc): its comments and trailing commas dropped, strings kept."""
    keep = lambda m: m[0] if m[0].startswith('"') else ""  # noqa: E731
    return json.loads(TRAILING.sub(keep, COMMENT.sub(keep, text)))


def config_docs() -> list[tuple[str, str, bool]]:
    """(where, text, injected) of each machine-wide config: the config folder's opencode.json and opencode.jsonc, then
    the two the environment injects (a work tool's launcher may set them): the OPENCODE_CONFIG file and the
    OPENCODE_CONFIG_CONTENT JSON."""
    env, folder = os.environ, config_dir()
    docs = [(p.as_posix(), read(p), False) for p in (folder / "opencode.json", folder / "opencode.jsonc") if p.is_file()]
    file = pathlib.Path(env["OPENCODE_CONFIG"]).expanduser() if env.get("OPENCODE_CONFIG") else None
    docs += [(file.as_posix(), read(file), True)] if file and file.is_file() else []
    return docs + ([("OPENCODE_CONFIG_CONTENT", env["OPENCODE_CONFIG_CONTENT"], True)]
                   if env.get("OPENCODE_CONFIG_CONTENT") else [])


def instruction_files(root: pathlib.Path, docs=None) -> list[pathlib.Path]:
    """Each existing file the `instructions` of `docs` (default: every machine-wide config) name, in order; a config it
    cannot parse adds none."""
    out = []
    for _, text, _ in config_docs() if docs is None else docs:
        try:
            entries = jsonc(text).get("instructions", [])
        except (ValueError, AttributeError):
            continue
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, str) or e.startswith(("http://", "https://")):
                continue
            p = pathlib.Path(e).expanduser()
            p = p if p.is_absolute() else pathlib.Path(root) / p
            hits = sorted(map(pathlib.Path, glob.glob(str(p), recursive=True))) if any(c in e for c in "*?[") else [p]
            out += [h for h in hits if h.is_file() and h not in out]
    return out


def machine_rules(root: pathlib.Path = ROOT) -> list[pathlib.Path]:
    """Every machine-wide rules file a session in `root` loads, once each (a link and its target are one), the
    project's own copy left out."""
    g, seen, out = global_rules(), {(pathlib.Path(root) / COPY).resolve()}, []
    for p in ([g] if g else []) + instruction_files(root):
        if p.resolve() not in seen:
            seen.add(p.resolve())
            out.append(p)
    return out


def holders(paths: list[pathlib.Path]) -> list[pathlib.Path]:
    """The files holding a marker, when 2 of MARKERS are found across them (the machine has the rules); else []."""
    found = {p: {m for m in MARKERS if m in read(p)} for p in paths}
    return [p for p, ms in found.items() if ms] if len(set().union(*found.values())) >= 2 else []


def listed(root: pathlib.Path) -> bool:
    try:
        return COPY in json.loads((root / CONFIG).read_text(encoding="utf-8")).get("instructions", [])
    except (OSError, ValueError, AttributeError):
        return False


def sync(root: pathlib.Path = ROOT) -> tuple[int, str]:
    src, dst, rules = root / SOURCE, root / COPY, machine_rules(root)
    held = holders(rules)
    names = lambda ps: ", ".join(p.as_posix() for p in ps)  # noqa: E731
    if held:
        had = dst.is_file()
        if had:
            dst.unlink()
        return 0, (f"owner profile off ({names(held)} {'has' if len(held) == 1 else 'have'} the rules): {COPY} "
                   + ("removed" if had else "absent"))
    if not src.is_file():
        return 2, f"owner profile: no {SOURCE} to copy"
    text = src.read_bytes()
    same = dst.is_file() and dst.read_bytes() == text
    if not same:
        dst.parent.mkdir(exist_ok=True)
        dst.write_bytes(text)
    why = f"{names(rules)} {'lacks' if len(rules) == 1 else 'lack'} the rules" if rules else "no machine-wide rules file"
    line = f"owner profile on ({why}): {COPY} " + ("current" if same else f"written ({len(text)} B)")
    if not listed(root):
        line += f"; WARN {CONFIG} has no \"instructions\": [\"{COPY}\"], so it does not load: add it"
    return 0, line


def pi_rules() -> list[pathlib.Path]:
    """pi's machine-wide rules files: its agent folder's ($PI_CODING_AGENT_DIR, else ~/.pi/agent) context files and
    APPEND_SYSTEM.md (pi's configuration.md); pi reads nothing of OpenCode's or ~/.claude."""
    env = os.environ
    agent = pathlib.Path(env["PI_CODING_AGENT_DIR"]).expanduser() if env.get("PI_CODING_AGENT_DIR") else \
        pathlib.Path.home() / ".pi" / "agent"
    names = ("AGENTS.override.md", "AGENTS.md", "AGENTS.MD", "CLAUDE.md", "CLAUDE.MD", "APPEND_SYSTEM.md")
    return list({(agent / n).resolve(): agent / n for n in names if (agent / n).is_file()}.values())


def sync_pi(root: pathlib.Path = ROOT) -> str:
    """The pi seat's line, "" where pi is not deployed: the rules as PI_COPY (pi appends a trusted project's
    `.pi/APPEND_SYSTEM.md` to its system prompt; it replaces the agent folder's), removed where pi's own rules hold
    them. A PI_COPY with no marker is the owner's own: kept, with a WARN."""
    if not (root / PI_MARK).is_file():
        return ""
    src, dst, rules = root / SOURCE, root / PI_COPY, pi_rules()
    held, had = holders(rules), dst.is_file()
    if had and not any(m in read(dst) for m in MARKERS):
        return f"owner profile (pi): WARN {PI_COPY} is not the kit's copy, so it stays; the rules do not reach pi"
    if held:
        if had:
            dst.unlink()
        return f"owner profile (pi) off ({', '.join(p.as_posix() for p in held)} hold the rules): {PI_COPY} " + \
            ("removed" if had else "absent")
    text = src.read_bytes()
    same = had and dst.read_bytes() == text
    if not same:
        dst.write_bytes(text)
    return f"owner profile (pi) on (pi's agent folder lacks the rules): {PI_COPY} " + \
        ("current" if same else f"written ({len(text)} B)")


if __name__ == "__main__":
    if sys.argv[1:] != ["sync"]:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        sys.exit(2)
    code, out = sync()
    pi = sync_pi() if code == 0 else ""
    out += f"\n{pi}" if pi else ""
    print(out)
    sys.exit(code)
