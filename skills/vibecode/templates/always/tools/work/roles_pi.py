"""The registry's pi writer (`roles.py gen` and `check` call `files` where `on`): in a project deployed for pi
(`deploy.py --env pi`, its mark `.pi/extensions/nested-rules.ts`), a prompt template `.pi/prompts/<name>.md` per
OpenCode command, and `.pi/settings.json`'s startup model from the registry model of the role the owner types first
(the coordinator's where `docs/workflow/lane-brief.md` is, else the product lead's). Where each OpenCode file is in pi: docs/workflow/pi.md.

pi has no agent files and no per-command model: a template carries the role's whole body (the OpenCode agent file's
body, generated from the same registry) and then the command's own text, so `/coordinator` typed in pi makes that
session the coordinator (`.pi/extensions/role-model.ts` switches it to the role's model). A role agent with no command
of its own gets `.pi/prompts/<role>.md`, its body alone, so every OpenCode agent file has its pi twin; a child started
by `.pi/extensions/subagent.ts` runs as `/<role>`.
"""
import json
import pathlib

PI = ".pi"
MARK = pathlib.Path(PI, "extensions", "nested-rules.ts")
THINKING = ("off", "minimal", "low", "medium", "high", "xhigh", "max")  # pi's `defaultThinkingLevel` values
SEAT = ("coordinator", "product")  # whose model pi starts on: the coordinator's where lanes run, else the product lead's
LANES = pathlib.Path("docs", "workflow", "lane-brief.md")


def on(root):
    return (pathlib.Path(root) / MARK).is_file()


def split(text):
    """(head lines, body) of a markdown file with a `---` frontmatter; no frontmatter: ([], text)."""
    if not text.startswith("---\n"):
        return [], text
    head, sep, body = text[4:].partition("\n---\n")
    return (head.splitlines(), body) if sep else ([], text)


def described(head):
    """The `description:` line of a frontmatter, its value as a `"..."` string: pi reads frontmatter as strict YAML and
    skips a whole prompt whose plain value holds `: ` (`Builder (a lane): builds ...`), which OpenCode accepts."""
    out = []
    for l in head:
        if l.startswith("description:") and not (v := l[len("description:"):].strip()).startswith('"'):
            l = "description: " + json.dumps(v, ensure_ascii=False)
        out += [l] if l.startswith("description:") else []
    return out


# pi's last word to the coordinator, whose shared brief says to open a new session (the kit-pi-all-green Owner try: a
# haiku coordinator told the owner to open one, though role-model.ts's HOP_RULE says to hop)
HOP_LINE = ("pi: this chat is the owner's only one. Where this brief says to open a new session or to type `/<role> "
            "<words>`, tell the owner what that role will do and call the `hop` tool once they say go.")


def prompt(header, command, role_body, last=""):
    """A pi prompt template: the command's `description`, the role's body, the command's text (the coordinator's
    names `.work/seat-handover.md`, which `vibecode switch <env>` writes), then `last`."""
    head, body = split(command)
    desc = described(head)
    parts = [p.strip("\n") for p in (role_body, body, last) if p.strip()]
    return "\n".join(["---", header, *desc, "---", "\n\n".join(parts), ""])


def settings(root, here):
    """`.pi/settings.json` with `defaultProvider`/`defaultModel` (and `defaultThinkingLevel` when the registry's effort
    is one of pi's) from the seat role's model; its other keys kept. An unfilled `{{...}}` model writes no model keys."""
    p = pathlib.Path(root) / PI / "settings.json"
    cfg = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    seat = SEAT if (pathlib.Path(root) / LANES).is_file() else SEAT[::-1]  # deploy.py's hand-off: the role typed first
    r = next((here[n] for n in seat if n in here), None)
    if r and "{{" not in r["model"] and "/" in r["model"]:
        cfg["defaultProvider"], cfg["defaultModel"] = r["model"].split("#", 1)[0].split("/", 1)
        if r.get("effort") in THINKING:
            cfg["defaultThinkingLevel"] = r["effort"]
    return json.dumps(cfg, indent=2) + "\n"


def files(reg, root, here, want, opencode_dir, header):
    """{path: text} of `.pi/`, from `want` (roles.expected's OpenCode files) and the OpenCode commands on disk; `here`:
    the registry's roles this checkout has."""
    root = pathlib.Path(root)
    out = {root / PI / "settings.json": settings(root, here)}
    body = {}
    for name, r in here.items():
        agent = opencode_dir / "agents" / f"{name}.md"
        if r["agent"].get("file") and agent in want:
            body[name] = split(want[agent])[1]
    owners = {c: name for name, r in here.items() for c in r.get("commands", [])}
    cmds = {p for p in want if p.parent == opencode_dir / "commands"} | set((opencode_dir / "commands").glob("*.md"))
    for p in sorted(cmds):
        out[root / PI / "prompts" / p.name] = prompt(header, want.get(p) or p.read_text(encoding="utf-8"),
                                                    body.get(owners.get(p.stem), ""),
                                                    HOP_LINE if p.stem == "coordinator" else "")
    for name, text in body.items():
        if not any(owners.get(p.stem) == name for p in cmds) and (q := root / PI / "prompts" / f"{name}.md") not in out:
            desc = described(split(want[opencode_dir / "agents" / f"{name}.md"])[0])
            out[q] = "\n".join(["---", header, *desc, "---", text.strip("\n"), ""])
    return out
