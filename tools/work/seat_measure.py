"""One task's run in two seats, compared: a Claude Code session and a pi session (docs/workflow/pi.md, "Same task,
two seats"). Reads, and only reads, each session's JSONL and prints one row per session: prompts (the owner's
messages), model calls, tool calls, tool errors, and the cache-read share cacheRead / (input + cacheRead + cacheWrite)
over all its calls, the number that says the prompt cache worked.

Usage: python3 -I -X utf8 tools/work/seat_measure.py <session> [<session> ...] [--json]
- <session>: a `.jsonl` path, or an id: Claude Code's `<id>.jsonl` under $CLAUDE_CONFIG_DIR (else ~/.claude)/projects,
  else pi's `*<id>*.jsonl` under $PI_CODING_AGENT_DIR (else ~/.pi/agent)/sessions.
- The format is read from the lines: pi's entries are `{"type": "message", "message": {"role": ...}}`, Claude Code's
  `{"type": "user"|"assistant", "message": ...}`. Claude Code writes one line per content block; a call is counted once
  by its `message.id`. A pi seat on `claude-agent` (.pi/extensions/claude-sub.ts) leaves a Claude Code transcript too:
  its id is the one pi's session id maps to, so both seats can be read the same way.
- Exit 0; 2 when a session is not found or holds no model call.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}", file=sys.stderr)
    sys.exit(2)
import json
import os
import pathlib

FIELDS = ("prompts", "calls", "tools", "tool_errors", "input", "cache_read", "cache_write", "output")


def find(arg: str) -> pathlib.Path | None:
    p = pathlib.Path(arg).expanduser()
    if p.suffix == ".jsonl":
        return p if p.is_file() else None
    claude = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude") / "projects"
    pi = pathlib.Path(os.environ.get("PI_CODING_AGENT_DIR") or pathlib.Path.home() / ".pi" / "agent") / "sessions"
    for hit in [*sorted(claude.glob(f"*/{arg}.jsonl")), *sorted(pi.glob(f"**/*{arg}*.jsonl"))]:
        return hit
    return None


def blocks(content) -> list[dict]:
    return [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []


def measure(path: pathlib.Path) -> dict:
    n = dict.fromkeys(FIELDS, 0)
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get("message") if isinstance(e, dict) else None
        if not isinstance(m, dict):
            continue
        if e.get("type") == "message":  # pi
            role, content = m.get("role"), m.get("content")
            if role == "user":
                n["prompts"] += 1
            elif role == "toolResult":
                n["tool_errors"] += bool(m.get("isError"))
            elif role == "assistant":
                u = m.get("usage") or {}
                n["calls"] += 1
                n["tools"] += sum(c.get("type") == "toolCall" for c in blocks(content))
                for k, f in (("input", "input"), ("cacheRead", "cache_read"), ("cacheWrite", "cache_write"),
                             ("output", "output")):
                    n[f] += int(u.get(k) or 0)
        elif e.get("type") == "user" and not e.get("isMeta"):  # Claude Code
            content = m.get("content")
            results = [c for c in blocks(content) if c.get("type") == "tool_result"]
            n["tool_errors"] += sum(bool(c.get("is_error")) for c in results)
            n["prompts"] += not results and not e.get("isSidechain")
        elif e.get("type") == "assistant" and not e.get("isSidechain"):
            n["tools"] += sum(c.get("type") == "tool_use" for c in blocks(m.get("content")))
            key = str(m.get("id") or e.get("uuid"))
            if key in seen:
                continue
            seen.add(key)
            u = m.get("usage") or {}
            n["calls"] += 1
            for k, f in (("input_tokens", "input"), ("cache_read_input_tokens", "cache_read"),
                         ("cache_creation_input_tokens", "cache_write"), ("output_tokens", "output")):
                n[f] += int(u.get(k) or 0)
    sent = n["input"] + n["cache_read"] + n["cache_write"]
    n["cache_share"] = round(n["cache_read"] / sent, 3) if sent else 0.0
    return n


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if not args or any(a.startswith("--") for a in args):
        print(__doc__.split("\n\n")[1].splitlines()[0], file=sys.stderr)
        return 2
    rows, code = [], 0
    for a in args:
        p = find(a)
        r = measure(p) if p else None
        if not r or not r["calls"]:
            print(f"seat_measure: {a}: {'no model call in ' + str(p) if p else 'no such session'}", file=sys.stderr)
            code = 2
            continue
        rows.append({"session": a, "file": str(p), **r})
    if as_json:
        print(json.dumps(rows, indent=1))
    else:
        print("session".ljust(38), "prompts calls tools errors cache-read")
        for r in rows:
            print(r["session"][-38:].ljust(38), f"{r['prompts']:7} {r['calls']:5} {r['tools']:5} {r['tool_errors']:6} "
                  f"{r['cache_share']:10.1%}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
