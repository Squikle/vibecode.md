"""The coordinator's shell denies that come from the kit's code, not from a project's `roles.json`: an upgrade keeps
the project's registry, so a deny written there never reaches a project deployed before it. `roles.py gen` puts them
first among the shell rules of the `coordinator` agent, so every deny after them still wins over a project's allow.
- No spawn from the shell: `opencode run` has no spawn gate, no role and no log; spawns go through the subagent tool.
- Nothing outward: a push, a merge request or issue write (`glab`, `gh`). The owner sends it: on their ask for one send
  the coordinator prints the exact command for them to run.
- A project's own send clients are denied the same way: `coordinator.agent.outward_deny` in its `roles.json`,
  each a command's first words (`tickets create`, `chat * --confirm`).
- The project's own sends run anyway: `coordinator.agent.outward_allow` in its `roles.json`, each a command's first
  words (`glab mr comment 12`), allowed with any argument after them (docs/workflow/tools.md, "The coordinator").
Each line was broken at least once while it was only text in a coordinator's brief (a project, 2026-12).
"""
ROLE = "coordinator"
SPAWN = ("opencode run", "opencode * run")  # `opencode --model x run`: an option before the verb
SPAWN_WHY = ("spawn with the subagent tool only, a role agent with `model` set: a shell `opencode run` passes no spawn "
             "gate and has no role or log (a project's coordinator, 2026-12)")
PUSH = ("push",)
OUTWARD = (*(f"glab {at}mr {v}" for v in ("create", "merge", "comment", "note") for at in ("", "* ")),
           *(f"gh {at}issue {v}" for v in ("create", "comment", "edit", "close") for at in ("", "* ")))
OUTWARD_WHY = ("nothing outward without the owner: they run the send; on their ask print the exact command "
               "(`roles.json` `outward_allow`: this project's own sends)")


# its own policy: the registry, the agent files and plugins, the config, the guards (a `\\` reads as `/`)
SELF = ("roles.json", ".opencode/", "opencode.json", "role_gate.py", "gate_coord.py", "coord_denies.py", "git_argv.mjs")
SELF_WHY = ("only the owner edits what sets the coordinator's own policy (the registry and its `outward_allow`, the "
            "agent files, `opencode.json`, the guards): the edit tool's deny (`protect.edit`) has a shell twin here; "
            "read it with the read tool (docs/workflow/tools.md, \"The coordinator\")")
# the spawn gate's entry points: the coordinator runs `roles.py may|show`, so only a write naming it is refused
ENTRY = ("tools/work/roles.py", "tools/work/gate_coord.py")
WRITES = ("*>*{}*", "*sed *{}*", "*perl *{}*", "*tee *{}*", "*cp *{}*", "*mv *{}*", "*-c *{}*")  # sed, perl: any flags
SELF_RULES = (*(f"*{p}*" for p in SELF),  # any call naming one, wherever it stands (a redirect, `sed -i`, `cp`, `-c`)
              *(w.format("roles.py") for w in WRITES))


def last(name, rule):
    """The coordinator's shell denies of a call naming its own policy's files, after every other shell rule so no
    allow (`outward_allow`, a role's own) lets one by. A script can still write one: review catches that."""
    if name != ROLE:
        return []
    edits = [rule("edit", f, "deny") for p in ENTRY for f in (p, f"*/{p}")]
    return [rule("shell", p, "deny", SELF_WHY if i == 0 else "") for i, p in enumerate(SELF_RULES)] + edits


def rules(name, a, git_rules, word_rules):
    """The shell rules for role `name` (agent `a`): the denies (the kit's, then the project's
    `outward_deny`), then its `outward_allow` (none: no rule)."""
    if name != ROLE:
        return []
    out = word_rules([(SPAWN[0], SPAWN_WHY), *SPAWN[1:]])
    out += git_rules(PUSH, OUTWARD_WHY) + word_rules([*OUTWARD, *a.get("outward_deny", [])])
    allow = a.get("outward_allow", [])
    return out + (word_rules([(allow[0], "this project's own sends"), *allow[1:]], "allow") if allow else [])
