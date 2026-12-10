"""The owner's reply rules on a machine whose global rules lack them: the tracked docs/workflow/owner-profile.md, loaded
from its machine-local, gitignored copy .opencode/owner-profile.md (.opencode/opencode.json `instructions`).

Usage: python3 -I -X utf8 tools/work/owner_profile.py sync

- Reads, and only reads, the one global rules file OpenCode loads: $XDG_CONFIG_HOME/opencode/AGENTS.md (no
  XDG_CONFIG_HOME: ~/.config/opencode/AGENTS.md), else ~/.claude/CLAUDE.md (not with OPENCODE_DISABLE_CLAUDE_CODE or
  OPENCODE_DISABLE_CLAUDE_CODE_PROMPT set).
- Two of MARKERS there: the global has the rules, so the copy is removed and nothing loads twice. Else the tracked text
  is copied there. It writes no other file; deploy.py, `deploy.py upgrade --apply` and the coordinator's start call it.
- Prints one line (a config with no `instructions` entry for the copy adds a WARN); exit 0, or 2 with no tracked text.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json, os, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = "docs/workflow/owner-profile.md"
COPY = ".opencode/owner-profile.md"
CONFIG = ".opencode/opencode.json"
MARKERS = ("Off your words:", "Line 1 = the answer", "📌 [tag]")  # 2 of 3 in the global: it holds the rules


def global_rules() -> pathlib.Path | None:
    """The global rules file OpenCode would load, or None."""
    home, env = pathlib.Path.home(), os.environ
    cfg = pathlib.Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else home / ".config"
    paths = [cfg / "opencode" / "AGENTS.md"]
    if not (env.get("OPENCODE_DISABLE_CLAUDE_CODE") or env.get("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT")):
        paths.append(home / ".claude" / "CLAUDE.md")
    return next((p for p in paths if p.is_file()), None)


def has_rules(path: pathlib.Path | None) -> bool:
    if path is None:
        return False
    with open(path, "r", encoding="utf-8", errors="replace") as f:  # the owner's file: read, never written
        text = f.read()
    return sum(m in text for m in MARKERS) >= 2


def listed(root: pathlib.Path) -> bool:
    try:
        return COPY in json.loads((root / CONFIG).read_text(encoding="utf-8")).get("instructions", [])
    except (OSError, ValueError, AttributeError):
        return False


def sync(root: pathlib.Path = ROOT) -> tuple[int, str]:
    src, dst, rules = root / SOURCE, root / COPY, global_rules()
    where = rules.as_posix() if rules else "no global rules file"
    if has_rules(rules):
        had = dst.is_file()
        if had:
            dst.unlink()
        return 0, f"owner profile off ({where} has the rules): {COPY} " + ("removed" if had else "absent")
    if not src.is_file():
        return 2, f"owner profile: no {SOURCE} to copy"
    text = src.read_bytes()
    same = dst.is_file() and dst.read_bytes() == text
    if not same:
        dst.parent.mkdir(exist_ok=True)
        dst.write_bytes(text)
    why = f"{where} lacks the rules" if rules else where
    line = f"owner profile on ({why}): {COPY} " + ("current" if same else f"written ({len(text)} B)")
    if not listed(root):
        line += f"; WARN {CONFIG} has no \"instructions\": [\"{COPY}\"], so it does not load: add it"
    return 0, line


if __name__ == "__main__":
    if sys.argv[1:] != ["sync"]:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        sys.exit(2)
    code, out = sync()
    print(out)
    sys.exit(code)
