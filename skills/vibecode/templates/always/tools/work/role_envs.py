"""The other work tools' files, written by `roles.py gen` from the same registry as `.opencode/`: one writer per env,
on only where its marker is in the tree, so a project deployed for OpenCode alone gets none of them (`ENVS`).

claude (Claude Code): on when `.claude/settings.json` names `tools/work/claude_hook` (its launcher, or the `.py`
    in a file an older kit wrote; `deploy.py --env claude` writes it). `.claude/agents/<role>.md`: frontmatter `name`, `description` and `model` (`claude_model`); the body
    is the OpenCode agent's whole, so a role reads the same rules in either tool. `.claude/commands/<name>.md`: each
    `.opencode/commands/<name>.md`, its head cut to `description`, `argument-hint` and a primary role's `model`; a
    subagent role's command hands its text to that subagent, a primary role's names its agent file. OpenCode's
    `permissions:` have no twin here: the spawn gate and the coordinator's state after a compaction are the hooks in
    `.claude/settings.json` (tools/work/claude_hook.py).
pi: `pi_files`, the seam its writer fills; off until then.
"""
import json
import pathlib

CLAUDE_MARK = pathlib.Path(".claude", "settings.json")
CLAUDE_HOOK = "tools/work/claude_hook"
ALIASES = ("opus", "sonnet", "haiku")  # what Claude Code takes besides a full `claude-...` id and `inherit`


def claude_model(model):
    """A registry `provider/id[#effort]` as Claude Code takes it: a `claude-...` id as it is, an id naming a family by
    its alias (`claude-agent/haiku#low`: `haiku`), anything else (another vendor, an unfilled `{{M_...}}`): `inherit`,
    the caller's model."""
    mid = str(model or "").split("/", 1)[-1].split("#", 1)[0].strip()
    if mid.startswith("claude-"):
        return mid
    return next((a for a in ALIASES if a in mid.lower()), "inherit")


def split_head(text):
    """(head lines, body) of a `---` fronted file; no head: ([], text)."""
    if not text.startswith("---\n"):
        return [], text
    head, sep, body = text[4:].partition("\n---\n")
    return (head.splitlines(), body) if sep else ([], text)


def claude_on(root):
    p = pathlib.Path(root) / CLAUDE_MARK
    return p.is_file() and CLAUDE_HOOK in p.read_text(encoding="utf-8", errors="replace")


def claude_agent(header, name, r, opencode_text):
    _, body = split_head(opencode_text)
    head = ["---", header, f"name: {name}", f"description: {json.dumps(r['agent']['description'])}",
            f"model: {claude_model(r.get('model'))}", "---"]
    return "\n".join(head) + "\n" + body


def claude_command(name, text, owner):
    """`owner`: (role, its registry entry) whose `commands` list this one, or None."""
    head, body = split_head(text)
    keep = [l for l in head if l.startswith(("description:", "argument-hint:"))]
    role, r = owner or (None, None)
    agent = r and r["agent"].get("file")
    if agent and r["agent"].get("mode") == "subagent":  # opencode's `subtask: true`: a child session, the caller's model
        body = (f"Run this as the `{role}` subagent (the subagent tool, `subagent_type: {role}`): pass it the text below"
                f" with the arguments filled in, then answer with what it returns.\n\n" + body)
    else:
        model = next((claude_model(l.split(":", 1)[1].strip()) for l in head if l.startswith("model:")), "inherit")
        keep += [f"model: {model}"] if model != "inherit" else []
        if agent:  # opencode's `agent: <role>`: the session takes the role
            body = (f"This session takes the `{role}` role: unless it was started with `claude --agent {role}`, read"
                    f" `.claude/agents/{role}.md` below its head first and follow it.\n\n" + body)
    return "---\n" + "\n".join(keep) + "\n---\n" + body


def claude_files(reg, root, here, want, opencode_dir, header):
    """{path: text} of `.claude/`: an agent per role agent of this checkout, a command per OpenCode command."""
    root, out = pathlib.Path(root), {}
    for name, r in here.items():
        src = opencode_dir / "agents" / f"{name}.md"
        if r["agent"].get("file") and src in want:
            out[root / ".claude" / "agents" / f"{name}.md"] = claude_agent(header, name, r, want[src])
    owners = {c: (name, r) for name, r in here.items() for c in r.get("commands", [])}
    cmds = {p for p in want if p.parent == opencode_dir / "commands"} | set((opencode_dir / "commands").glob("*.md"))
    for p in sorted(cmds):
        text = want.get(p) or p.read_text(encoding="utf-8")
        out[root / ".claude" / "commands" / p.name] = claude_command(p.stem, text, owners.get(p.stem))
    return out


def pi_files(reg, root, here, want, opencode_dir, header):
    """The pi writer's seam: {path: text} of pi's files; none until it lands (its marker in `ENVS` is off)."""
    return {}


# (env, on(root), writer): roles.expected adds each env's files where its marker is in the tree.
ENVS = (("claude", claude_on, claude_files), ("pi", lambda root: False, pi_files))


def extra(reg, root, here, want, opencode_dir, header):
    out = {}
    for _, on, writer in ENVS:
        if on(root):
            out.update(writer(reg, root, here, want, opencode_dir, header))
    return out
