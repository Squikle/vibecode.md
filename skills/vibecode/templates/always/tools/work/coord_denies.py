"""The coordinator's shell denies that come from the kit's code, not from a project's `roles.json`: an upgrade keeps
the project's registry, so a deny written there never reaches a project deployed before it. `roles.py gen` puts them
first among the shell rules of the `coordinator` agent, so every deny after them still wins over a project's allow.
- No spawn from the shell: `opencode run` has no spawn gate, no role and no log; spawns go through the subagent tool.
- Nothing outward: no push, and of `glab` and `gh` only their reads run (`READS`: view, list, diff, status); every
  other call of either is denied, so a write verb no list names (`glab mr update`, `gh pr create`) is one too, and so
  is `api` (a glob cannot tell a GET from `-f`, `--input` or `-iXPOST`). Each is denied only where a subcommand starts
  (the line's start, or after `&&`, `||`, `;`, `|`): a glob cannot tell a wrapper (`time gh`) from quoted text
  (`git commit -m "fix gh x"`), so a wrapped call (`time`, `env`, `sudo`, `xargs`, `sh -c`, `$(...)`) is not denied.
  The owner sends: on their ask for one send the coordinator prints the exact command for them to run.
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
OUTWARD = ("glab", "gh")  # denied whole, then their READS allowed: a write no list names is denied too
READS = (*(f"glab {v}" for v in ("mr view", "mr show", "mr list", "mr diff", "issue view", "issue show", "issue list",
                                 "ci list", "ci status", "repo view", "auth status")),
         *(f"gh {v}" for v in ("pr view", "pr list", "pr diff", "pr status", "pr checks", "issue view", "issue list",
                               "issue status", "run view", "run list", "repo view", "auth status", "status")))
READS_WHY = "of `glab` and `gh` only their reads run (coord_denies.py READS); the owner runs a write"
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
    """The shell rules for role `name` (agent `a`): the kit's denies, the reads of `glab` and `gh` (an allow: only at
    the command's start), the project's `outward_deny`, then its `outward_allow` (none: no rule)."""
    if name != ROLE:
        return []
    out = word_rules([(SPAWN[0], SPAWN_WHY), *SPAWN[1:]])
    out += git_rules(PUSH, OUTWARD_WHY)
    out += word_rules([(OUTWARD[0], READS_WHY), *OUTWARD[1:]], inside=False) + word_rules(READS, "allow")
    out += word_rules(a.get("outward_deny", []))
    allow = a.get("outward_allow", [])
    return out + (word_rules([(allow[0], "this project's own sends"), *allow[1:]], "allow") if allow else [])
