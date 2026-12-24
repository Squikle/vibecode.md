"""The role registry's CLI: every role's mode, model, effort, budget and value metric live in
`tools/work/roles.json`, and everything that names them is generated from it, so nothing is edited twice.

python3 -I -X utf8 tools/work/roles.py show [--no-db]          one screen: each role, its mode, model, budget, spend
python3 -I -X utf8 tools/work/roles.py may <role> [--asked]    exit 0 (may spawn) or 1 with the reason: the role is
    off, or on-request without --asked (the owner or the product lead asked for it); the coordinator runs it before
    every spawn and asks the owner on a 1. A spent week's budget: with `budget_mode` `warn` (until `warn_until`, when
    set) it prints `over budget: <role> $X of $Y/week`, logs it to the main tree's
    `.work/telemetry/budget.log` and exits 0; with `block` it exits 1. Under the answer: `agent: <name>` (what a fresh
    spawn takes; a resume keeps its own), and a warning when the role's provider failed on credits in the last 24 h.
    It also exits 1, naming the fix, when the role's agent cannot start in this tree (spawn_check.py: its agent file
    missing, or the coordinator kit not `main`'s). Last: the owner's words held for the role (`word`) and the
    lessons of its spawn with their `Lessons:` line, which a coordinator's prompt carries (tools/work/lessons.py)
python3 -I -X utf8 tools/work/roles.py word [<role> model=<provider/id> [kind=<word>] "<their words>" | drop <n> "<words>"]
    holds an owner's word that has a machine home (tools/work/owner_words.py): the spawn gate refuses a spawn off it,
    and the `set` line that makes it the registry's own is printed for the owner
python3 -I -X utf8 tools/work/roles.py ctx [--session <id>]   this session's context ($OPENCODE_SESSION_ID) against its
    role's ceiling and retire (`budget.retire`): exit 1 with the line `ctx: RETIRE: ...` past the retire
    (tools/work/role_ctx.py; the plugin `.opencode/plugins/ctx-guard.js` runs it), else 0
python3 -I -X utf8 tools/work/roles.py gate --agent <a> [--session <id>] [--caller <id>] [--model <m>] --prompt-file <f>
    what every `subagent` call passes (the plugin `.opencode/plugins/spawn-gate.js` runs it): exit 1 with one line
    `gate: <why>; fix: <what>` on a refusal; its rules and log: tools/work/role_gate.py; `gate --stats`: 7 days
python3 -I -X utf8 tools/work/roles.py budget warn|block [--until YYYY-MM-DD]   switches that mode
python3 -I -X utf8 tools/work/roles.py set <role> key=value ...  edits the registry, then regenerates; keys: mode
    (on|on-request|off), model (provider/id, no #variant), alt.<name> (a variant's provider/id: `show` prints it),
    effort, when, color (#rrggbb), budget.run, budget.week, budget.cap_resume (true|false: `gate` refuses a resume over budget.run in 7 days), budget.ctx and budget.retire (tokens: role_ctx.py), value.<n>.threshold
python3 -I -X utf8 tools/work/roles.py add <name> --from <role>   a new role copied from <role>, then gen: its agent
    block (the permissions), its brief `docs/workflow/<name>.md` (the source's first brief here, to edit; its one brief:
    the copy's description and command name it for each of the source's) and its command `/<name>`.
    Never wider than the source: no name-bound grant (`protect.may_edit`, another role's `subagent` list), mode
    `on-request` (`set <name> mode=on` widens it), a seed budget, no colour; `from` names the source, whose own
    spawn-gate rules hold for it (role_gate.kind). The coordinator is not copied: its guards are bound to its name
python3 -I -X utf8 tools/work/roles.py remove <name>   an added role (one with `from`), its agent and command files
    (`.claude/`, `.pi/` too); its brief stays, the owner's text. A kit role is switched off: `set <name> mode=off`
python3 -I -X utf8 tools/work/roles.py gen      writes what the registry drives: `.opencode/agents/<role>.md`
    (model unless its `agent.pin_model` is false, colour, tools, permissions; the kit's own `dot-opencode/`),
    `tools/work/helper.md` and the head of each
    command it lists (`model:`; `agent: <role>` when the role has an agent file; a `mode: subagent` role's also
    `subtask: true`: a child session); where `.claude/settings.json` names tools/work/claude_hook, also
    `.claude/agents/<role>.md` and `.claude/commands/<name>.md` (tools/work/role_envs.py); where
    `.pi/extensions/nested-rules.ts` is, pi's prompt templates and model (tools/work/roles_pi.py)
python3 -I -X utf8 tools/work/roles.py check    exit 1 on any drift between the registry and those files
python3 -I -X utf8 tools/work/roles.py provider [<name> [<model>]]   which provider the builders run on, and every
    set-up provider's limits; a name switches (`opencode`, the default, or a CLI adapter in tools/work/provider.py)
A role is in this checkout when one of its `briefs` is (none listed: always); gen and check skip the rest.

Spend is this week's (Monday 00:00 local; only the requests made since then), this project's sessions only, paid API $
and a subscription's tokens at list prices apart (tools/work/role_data.py `week_spend`).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import copy
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import role_data  # noqa: E402
import lessons  # noqa: E402
import owner_words  # noqa: E402
import coord_denies  # noqa: E402
import provider  # noqa: E402
import role_ctx  # noqa: E402
import role_envs  # noqa: E402
import role_gate  # noqa: E402
import roles_pi  # noqa: E402
import spawn_check  # noqa: E402

ROOT = HERE.parents[1]
REGISTRY = HERE / "roles.json"
MODES = ("on", "on-request", "off")
# A lane or reviewer is itself a child session; OpenCode refuses its `helper` call past this nesting
# (`experimental.subagent_depth`, default 1: "Subagent depth limit reached"). An owner's deeper one stays.
SUBAGENT_DEPTH = 2
HEADER = "# generated by tools/work/roles.py gen from tools/work/roles.json: edit there, then gen"
# Every body's first lines (role_head), in code so an upgrade brings them (roles.json is the project's): the system
# prompt is what a compaction keeps, and a project measured role sessions that skipped their brief, followed machine-wide
# rules over it and searched `find /` (test_role_registry).
HEAD_TITLE = "## This role, every turn"  # machine_check.py's role-scope block names it
HEAD_BRIEF = ("- **Your brief first:** read `{brief}` before any other step, then the start reads its first lines name;"
              " after a compaction, read it again.")
HEAD_RULES = ("- **For role work, this project's `AGENTS.md` and your brief win over a machine-wide rules file** (a global"
              " `AGENTS.md` or `CLAUDE.md`, a config's `instructions`) on how to work: spawning (the helper rule stands),"
              " tools, lookups, the reply's shape, git. A machine-wide \"no subagents\", \"memory first\", code-index"
              " tools, question-tool or pin-line rule does not apply here; a memory hit is a lead, never a source."
              " Security, credential and policy rules, the work tool's own rules, plugins and skills, and honesty still"
              " hold.")
HEAD_ROOTS = ("- **Search under named roots:** list or search only the folders your task names (this tree, the main tree,"
              " a path in your prompt), never the filesystem root (`find /`).")
HEAD_SCRATCH = " Scratch files (a script you run, its data, a report) go under the main tree's `.work/<task>/`."
SCRATCH = (".work/*", "*/.work/*")  # run state any writing role may edit (AGENTS.md), here or the main tree's
SCRATCH_WHY = "run state: a scratch script, its data or a report (a librarian's scan script was refused)"
ROOT_SEARCH = (("find /", "search under the roots the task names, never the filesystem root (an architect ran it)"),)


def load(path=REGISTRY):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def save(reg, path=REGISTRY):
    pathlib.Path(path).write_text(json.dumps(reg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def rule(action, resource, effect, why=""):
    line = f"  - {{action: {json.dumps(action)}, resource: {json.dumps(resource)}, effect: {effect}}}"
    return line + (f"  # {why}" if why else "")


def git_rules(verbs, why, effect="deny"):
    """A deny: each verb as a session types it, `git <v> ...` and `git -C <path> <v> ...`, each plain and with text
    before it (`* git ...`, `shell_note`). Anchored at `git`, so `digit` never hits. An allow holds a `*` only last
    (`git <v> *`, `git <v>`): a leading `*` lets a program run before it, a `-C *` any verb (`git -C . tag log`)."""
    forms = ("git {v} *", "git {v}", "* git {v} *", "* git {v}",
             "git -C * {v} *", "git -C * {v}", "* git -C * {v} *", "* git -C * {v}")
    pats = [f.format(v=v) for v in verbs for f in (forms[:2] if effect == "allow" else forms)]
    return [rule("shell", p, effect, why if i == 0 else "") for i, p in enumerate(pats)]


def word_rules(words, effect="deny", inside=True):
    """A command word as a whole word (each subcommand of a chain is checked alone: measured): `<w> *`, `<w>`, and
    for a deny with `inside` also with text before it (`* <w> *`, `* <w>`): `del` refuses `del x`, not `rg -n storeModel`.
    An allow is only the first two (the command starts with its program, `shell_note`, so `hostname rg` is refused)."""
    out = []
    for w in words:
        word, why = (w, "") if isinstance(w, str) else w
        forms = (f"{word} *", word) + (() if effect == "allow" or not inside else (f"* {word} *", f"* {word}"))
        out += [rule("shell", f, effect, why if i == 0 else "") for i, f in enumerate(forms)]
    return out


def npx_rules(reg, on):
    """`npx-guard` (test_role_npx): only `npx --no <tool>` of roles.json `npx_tools` (each in a `package.json`), also
    after text (`VAR=1 `, `--cmd "`), one npx a subcommand; first of the denies, so later ones win."""
    ts = [t for t in reg.get("npx_tools", {}) if not t.startswith("_")]
    why = f"npx-guard: only npx --no {'|'.join(ts) or '<a tool in roles.json npx_tools>'}"
    form = lambda w: [f"{a}{w}{z}" for a in ("", "* ", '*"', "*'") for z in (" *", "")] if on else []  # whole words
    deny = [rule("shell", f, "deny", why if i == 0 else "") for i, f in enumerate(form("npx"))]
    return deny + [rule("shell", f, "allow") for t in ts for f in form(f"npx --no {t}")] + [
        rule("shell", f, "deny") for f in form("npx *npx*") + form("npx.cmd")]


CHANGE_VERBS = ("add", "remove")  # change the roles as `set` does; from the code, so an upgrade brings their denies


def guarded_shell(prot):
    """`protect.shell` (the project's), plus each `roles.py set` pattern with every CHANGE_VERBS verb in its place."""
    pats = list(prot.get("shell", []))
    return pats + [q for p in pats if p.endswith("roles.py set") for v in CHANGE_VERBS
                   if (q := p[:-len("set")] + v) not in pats]


def agent_rules(reg, name, a):
    rules = [rule(act, "*", "deny", why) for act, why in reg["common_deny"] if act not in a.get("keep", [])]
    kept = "kept: allowed, so a global agent of the same name cannot deny it"  # roles.json `agent.keep`
    rules += [rule(act, "*", "allow", kept if i == 0 else "") for i, act in enumerate(a.get("keep", []))]
    # `agent.ask`: after the keep allows, so the last match asks (a forced worktree removal waits for the owner)
    rules += [rule(act, "*", "ask", a.get("ask_why", "") if i == 0 else "") for i, act in enumerate(a.get("ask", []))]
    if not a.get("websearch", False):
        rules.append(rule("websearch", "*", "deny", "outside facts come from a role with websearch"))
    if not a.get("webfetch", True):
        rules.append(rule("webfetch", "*", "deny"))
    if not a.get("question", False):
        rules += [rule(act, res, eff, why) for act, res, eff, why in reg["unattended"]]
    logins = json.loads((HERE / "login_files.json").read_text(encoding="utf-8"))  # every role, the coordinator too
    rules += [rule("read", p, eff, "login files and keys" if i == 0 else "") for eff in ("deny", "allow")
              for i, p in enumerate(logins[eff])]
    sub = a.get("subagent", [])
    if "subagent_deny" in a:  # a role that spawns every other one (the coordinator): only these denied
        rules += [rule("subagent", s, "deny", a.get("subagent_why", "") if i == 0 else "")
                  for i, s in enumerate(a["subagent_deny"])]
    else:
        rules.append(rule("subagent", "*", "deny", a.get("subagent_why", "")))
    rules += [rule("subagent", s, "allow", "hand a big read to a cheaper model" if s == "helper" else "")
              for s in sub]
    edit, why = a.get("edit", "any"), a.get("edit_why", "")
    if edit == "none":
        rules.append(rule("edit", "*", "deny", why))
    elif isinstance(edit, dict) and "only" in edit:
        rules += [rule("edit", "*", "deny", why)] + [rule("edit", p, "allow") for p in edit["only"]]
        rules += [rule("edit", p, "allow", SCRATCH_WHY if i == 0 else "")
                  for i, p in enumerate(p for p in SCRATCH if p not in edit["only"])]
        rules.append(rule("edit", "*..*", "deny", "no climbing out of an allowed folder"))
    elif isinstance(edit, dict):
        rules += [rule("edit", p, "deny", why if i == 0 else "") for i, p in enumerate(edit["deny"])]
    prot = reg.get("protect", {})
    guarded = name not in prot.get("may_edit", [])
    denies = coord_denies.rules(name, a, git_rules, word_rules)  # first: every deny after it beats its allows
    denies += npx_rules(reg, a.get("npx")) + git_rules(a.get("git_deny", []), a.get("git_why", ""))  # npx's allows first
    denies += word_rules(a.get("word_deny", [])) + word_rules(ROOT_SEARCH)
    denies += [rule("shell", r[0], r[2] if r[2:] else "deny", r[1]) for r in a.get("shell_rules", [])]  # a 3rd: allow
    denies += (word_rules(guarded_shell(prot)) if guarded else []) + coord_denies.last(name, rule)  # last: its own policy
    if a.get("shell_allow"):  # an allowlist: the docs advise it over deny patterns for a read-only role
        rules.append(rule("shell", "*", "deny", "an allowlist: only these commands"))
        rules += git_rules(a.get("git_allow", []), "", "allow")
        rules += word_rules(a["shell_allow"], "allow")
        rules += denies + allowlist_rules(reg, a, denies)
    else:
        rules += denies
    if guarded:  # last, so it wins over an `only` allow such as `*.md`
        rules += [rule("edit", p, "deny", prot.get("_doc", "") if i == 0 else "") for i, p in enumerate(prot["edit"])]
    return rules


def allowlist_rules(reg, a, denies):
    """After an allowlist's denies (roles.json `allowlist`): every interpreter denied, then the role's tools behind a
    launcher, then the denies again and any interpreter in front of a launcher, so the last match never lets one by."""
    al, have = reg["allowlist"], {w if isinstance(w, str) else w[0] for w in a.get("word_deny", [])}
    words = [w for w in al["interpreters"] if w not in have]
    out = word_rules([(words[0], "an allowlist: no program runs behind an allowed word")]
                     + words[1:]) if words else []
    tools = [f"{ln} {t}" for t in a.get("tool_allow", []) for ln in al["launchers"]]
    if tools:
        out += tool_rules(al, tools, denies)
    env = [f"*=* {w} *" for w in [*a["shell_allow"], "git"]]  # bash: `GIT_PAGER=x git log`, `RIPGREP_CONFIG_PATH=x rg`
    return out + [rule("shell", p, "deny", al["arg_why"] if i == 0 else "") for i, p in enumerate(al["arg_deny"] + env)]


def tool_rules(al, tools, denies):
    out = word_rules([(tools[0], "its tools, only behind a launcher: no -m, -c or other script")] + tools[1:], "allow")
    again = [d.split("  #")[0] for d in denies]
    out += [again[0] + "  # every deny again: the allows above would win"] + again[1:] if again else []
    front = [f.format(w=w) for w in al["interpreters"] for f in ("{w} * python3 *", "* {w} * python3 *")]
    return out + [rule("shell", p, "deny", "no interpreter in front of a launcher" if i == 0 else "")
                  for i, p in enumerate(front)]


def body_of(reg, a):
    b = a.get("body", [])
    return reg["helper_block"] if b == "helper_block" else b


def role_head(r, root=ROOT):
    """The body's first lines: the role's brief (the first of its `briefs` in this checkout; none: no line), this
    project's rules over machine-wide ones, the roots it searches and, for a role that writes, where scratch goes."""
    brief = next((b for b in r.get("briefs", []) if (pathlib.Path(root) / b).is_file()), None)
    scratch = HEAD_SCRATCH if r["agent"].get("edit", "any") != "none" else ""
    return [HEAD_TITLE, *([HEAD_BRIEF.format(brief=brief)] if brief else []), HEAD_RULES,
            HEAD_ROOTS + scratch, ""]


def agent_file(reg, name, r, root=ROOT):
    a = r["agent"]
    color = [f"color: {json.dumps(r['color'])}"] if r.get("color") else []  # the role's colour in opencode's UI
    # `pin_model: false`: no model line, the session keeps the model it was opened on; `model` still feeds show/costs
    model = [f"model: {model_line(r)}"] if a.get("pin_model", True) else []
    lines = ["---", HEADER, f"description: {json.dumps(a['description'])}", f"mode: {a['mode']}",
             *model, *color, "permissions:"] + agent_rules(reg, name, a) + ["---", ""]
    # `core`: a tracked file appended whole (the coordinator's `docs/workflow/coordinator-core.md`): the system prompt
    # is never compacted, so its rules hold every turn; core-keep.js copies it into each compaction summary besides
    core = ["", (root / a["core"]).read_text(encoding="utf-8").strip()] if a.get("core") else []
    body = role_head(r, root) + reg.get("body_common", []) + body_of(reg, a) + core  # the shared parts first
    return "\n".join(lines + body + ([""] if body else []))


def config_dir(root):
    """The folder the registry writes: `.opencode/` in a project, `dot-opencode/` where one is (the kit keeps it
    un-dotted so OpenCode never loads its templates as config: deploy.py), never a stray `.opencode/` beside it."""
    kit = pathlib.Path(root) / "dot-opencode"
    return kit if kit.is_dir() else pathlib.Path(root) / ".opencode"


def general_config(root):
    """`opencode.json` in `config_dir(root)` with the built-in `general` agent's skills list off (a session spawned without a role's
    agent runs as it); its other keys kept. A `general.md` would also set an empty
    prompt (`opencode debug agents`), this sets the one rule. `experimental.subagent_depth` at least SUBAGENT_DEPTH, so
    a child session can still call `helper`. A top-level `subagent_depth` moves in: `@opencode/cli` ignores it, and
    `opencode-ai` lowers the experimental key to it but keeps a top-level one over it."""
    p = config_dir(root) / "opencode.json"
    cfg = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    cfg.setdefault("agent", {})["general"] = {"permission": {"skill": {"*": "deny"}}}
    if not isinstance(cfg.get("experimental"), dict):
        cfg["experimental"] = {}
    depths = [d for d in (cfg.pop("subagent_depth", None), cfg["experimental"].get("subagent_depth"))
              if type(d) is int]
    cfg["experimental"]["subagent_depth"] = max([SUBAGENT_DEPTH, *depths])
    return json.dumps(cfg, indent=2) + "\n"


def helper_doc(reg):
    return "\n".join(["<!-- generated by tools/work/roles.py gen from roles.json `helper_block`: edit there -->",
                      ""] + reg["helper_block"] + [""])


def model_line(r):
    """The model as opencode takes it: `provider/id`, plus `#<effort>` when the registry sets one."""
    return r["model"] + (f"#{r['effort']}" if r.get("effort") else "")


def short(r):
    return model_line(r).split("/", 1)[-1]


def with_command_head(text, name, r):
    """A command's `model:` line, and `agent: <role>` when the role has an agent file (its colour and permissions);
    a `mode: subagent` role's command also gets `subtask: true`, so
    opencode runs it as a child session and the caller keeps its own model (`/ask` had switched a coordinator's own
    session to the small model). A primary role's command makes the session it is typed in that role: no subtask."""
    text = re.sub(r"(?m)^model: .*$", lambda _: f"model: {model_line(r)}", text, count=1)
    if not r["agent"].get("file"):
        return text
    _, head, body = text.split("---\n", 2)
    lines = [l for l in head.splitlines() if not l.startswith(("agent:", "subtask:"))]
    at = next((i for i, l in enumerate(lines) if l.startswith("model:")), len(lines))
    lines[at:at] = [f"agent: {name}"] + (["subtask: true"] if r["agent"].get("mode") == "subagent" else [])
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def present(root, r):
    """A role is in this checkout when one of its `briefs` is (a solo checkout has no lanes); none: always. None of its
    `unless` may be: solo's `build` (the `/builder` command) is out where lanes are, so one command has one role."""
    if any((root / b).is_file() for b in r.get("unless", [])):
        return False
    return not r.get("briefs") or any((root / b).is_file() for b in r["briefs"])


def expected(reg, root=ROOT):
    """{path: text} of everything the registry drives, as it should be."""
    want = {root / "tools" / "work" / "helper.md": helper_doc(reg)}
    want[config_dir(root) / "opencode.json"] = general_config(root)
    agents = config_dir(root) / "agents"
    here = {name: r for name, r in reg["roles"].items() if present(root, r)}
    for name, r in here.items():
        if r["agent"].get("file"):
            want[agents / f"{name}.md"] = agent_file(reg, name, r, root)
        for c in r.get("commands", []):
            p = config_dir(root) / "commands" / f"{c}.md"
            if p in want or p.is_file():  # a command this checkout's setup did not ship is not drift
                want[p] = with_command_head(want.get(p) or p.read_text(encoding="utf-8"), name, r)
    want.update(role_envs.extra(reg, root, here, want, config_dir(root), HEADER))  # `.claude/`, `.pi/`: role_envs.py
    return want


SPAWN = re.compile(r"\brole `([a-z][a-z-]*)`")  # "a researcher (role `researcher`)": docs name a role, never its model


def unknown_spawns(reg, root=ROOT):
    """A doc naming role `<x>` spawns that role: one the registry lacks runs as `general`, with no permissions,
    budget or telemetry."""
    bad = []
    for p in sorted([*root.glob("docs/**/*.md"), *config_dir(root).glob("**/*.md")]):
        for m in SPAWN.finditer(p.read_text(encoding="utf-8")):
            if m[1] not in reg["roles"]:
                bad.append(f"{p.relative_to(root).as_posix()}: role `{m[1]}` is not in the registry")
    return bad


def drift(reg, root=ROOT):
    bad = [str(p.relative_to(root)).replace("\\", "/") for p, t in expected(reg, root).items()
           if not p.is_file() or p.read_text(encoding="utf-8") != t]
    agents = config_dir(root) / "agents"
    known = {f"{n}.md" for n, r in reg["roles"].items() if r["agent"].get("file") and present(root, r)}
    bad += [f"{agents.parent.name}/agents/{p.name} (not in the registry)" for p in agents.glob("*.md") if p.name not in known]
    return bad + unknown_spawns(reg, root)


def gen(reg, root=ROOT):
    for p, t in expected(reg, root).items():
        if not p.is_file() or p.read_text(encoding="utf-8") != t:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, encoding="utf-8", newline="\n")
            print("wrote", str(p.relative_to(root)).replace("\\", "/"))
    return 0


def parse_value(v):
    if v in ("true", "false"):  # budget.cap_resume
        return v == "true"
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return v


def with_provider(reg, model_id):
    """A bare model id under the one provider the registry's roles run on (`claude-agent/<id>` on a pi seat); several
    providers: refused, naming each, since a guess would route a role to the wrong bill."""
    have = sorted({str(r.get("model", "")).split("/", 1)[0] for r in reg["roles"].values()
                   if "/" in str(r.get("model", "")) and "{{" not in str(r.get("model", ""))})
    if len(have) != 1:
        raise SystemExit(f"roles: model {model_id!r} has no provider: write it as <provider>/{model_id}"
                         + (f" ({' or '.join(have)} here)" if have else ""))
    print(f"roles: model {model_id!r} has no provider: set as {have[0]}/{model_id}, the provider every role runs on")
    return f"{have[0]}/{model_id}"


def set_keys(reg, role, pairs):
    r = reg["roles"].get(role)
    if r is None:
        raise SystemExit(f"roles: no role {role!r} (roles.py show)")
    for pair in pairs:
        key, eq, val = pair.partition("=")
        if not eq:
            raise SystemExit(f"roles: {pair!r}: want key=value")
        if key == "mode" and val not in MODES:
            raise SystemExit(f"roles: mode must be one of {', '.join(MODES)}")
        if key.split(".")[0] in ("model", "alt") and "/" not in val and "#" not in val and val:
            val = with_provider(reg, val)  # a bare id (the owner's pi try 2026-12-18: refused, set again by hand)
        if key.split(".")[0] in ("model", "alt") and ("/" not in val or "#" in val):  # alt.<name>: roles.json `alt`
            raise SystemExit("roles: model is provider/id, no #variant (that is `effort`): provider/model")
        if key == "color" and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            raise SystemExit("roles: color is a six-digit hex, e.g. #f5c518")
        node, parts = r, key.split(".")
        if parts[0] not in ("mode", "model", "alt", "effort", "when", "color", "budget", "value"):
            raise SystemExit(f"roles: {key}: not a key set can change")
        for k in parts[:-1]:
            node = node[int(k)] if isinstance(node, list) else node.setdefault(k, {})
        last = parts[-1]
        if parts[0] == "budget":
            r["budget"].pop("seed", None)  # the owner's own number now
        if isinstance(node, list):
            node[int(last)] = parse_value(val)
        else:
            node[last] = parse_value(val) if parts[0] in ("budget", "value") else val
    return reg


OWN = ("tools/work/roles.json", ".opencode", ".claude", ".pi", "opencode.json")  # what set, add, remove write


def dirty(root):
    """The paths under OWN that differ from HEAD, or None off `main` (a lane commits its own batch) or before the first
    commit."""
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    if git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != "main" or git("rev-parse", "-q", "--verify", "HEAD").returncode:
        return None
    out = git("status", "--porcelain", "-z", "-uall", "--", *OWN).stdout
    return {e[3:] for e in out.split("\0") if len(e) > 3}


def commit_own(root, before, what):
    """On `main`, the files this call changed go into one commit, by path (the owner's pi try 2026-12-18: the main guard
    refused the coordinator's hand commit of roles.json and its agent files); one already changed before is the
    owner's, left as it is."""
    import subprocess
    after = dirty(root) if before is not None else None
    mine = sorted((after or set()) - before) if after is not None else []
    if not mine:
        return
    done = subprocess.run(["git", "-C", str(root), "add", "-A", "--", *mine], capture_output=True, text=True)
    if not done.returncode:
        done = subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", f"Run roles.py {what}.", "--", *mine],
                              capture_output=True, text=True)
    print(f"roles: committed {len(mine)} file(s) on main: roles.py {what}" if not done.returncode else
          f"roles: commit failed ({(done.stderr or done.stdout).strip()[-200:]}): commit {' '.join(mine)} by path")


NAME = re.compile(r"[a-z][a-z-]*")  # SPAWN's shape: a doc names the role as role `<name>`
OPENCODE_AGENTS = ("general", "plan", "explore")  # opencode's own agents: an agent file of that name would shadow one


def refuse(why, fix):
    return SystemExit(f"roles: {why}; fix: {fix}")


def add(reg, name, src, root=ROOT):
    """`add <name> --from <src>` into `reg` (saved and generated by the caller): the files it wrote, brief and command,
    which `present` and `expected` read. Refuses before writing anything."""
    roles_, cfg = reg["roles"], config_dir(root)
    if not NAME.fullmatch(name):
        raise refuse(f"{name!r}: a name is lowercase letters and dashes, a letter first", "for example `security-review`")
    if name in roles_:
        raise refuse(f"{name} is a role already", f"pick another name, or `roles.py remove {name}` first (an added role)")
    if name in role_data.ALIASES:
        raise refuse(f"{name} stands for {role_data.ALIASES[name]} in the spend counts (role_data.ALIASES)",
                     "pick another name")
    if name in OPENCODE_AGENTS:
        raise refuse(f"{name} is opencode's own agent", "pick another name")
    s = roles_.get(src)
    if s is None:
        raise refuse(f"no role {src!r} to copy", "`roles.py show` lists them")
    if src == coord_denies.ROLE:
        raise refuse("the coordinator's guards are bound to its name (coord_denies.py, the spawn gate)",
                     "copy another role: a project has one coordinator")
    if not s["agent"].get("file"):
        raise refuse(f"{src} has no agent file to copy", "copy one of " + ", ".join(
            n for n, r in roles_.items() if r["agent"].get("file") and n != coord_denies.ROLE))
    brief_rel = f"docs/workflow/{name}.md"
    brief, command = root / brief_rel, cfg / "commands" / f"{name}.md"
    if clash := next((p for p in (brief, cfg / "agents" / f"{name}.md", command) if p.exists()), None):
        raise refuse(f"{clash.relative_to(root).as_posix()} exists", "pick another name, or move that file away")
    r = copy.deepcopy(s)
    for key in ("color", "spend_as", "unless"):
        r.pop(key, None)
    r.update(mode="on-request", briefs=[], commands=[], **{"from": s.get("from", src)})
    r["budget"]["seed"] = True
    src_brief = next((b for b in s.get("briefs", []) if (root / b).is_file()), None)
    # the copy reads its one brief: every brief of the source its texts name becomes it (`product`'s 2nd, PLANNING.md)
    olds = sorted(s.get("briefs", []), key=len, reverse=True) if src_brief else []

    def swap(t):
        for b in olds:
            t = t.replace(b, brief_rel)
        return t
    r["agent"]["description"] = swap(r["agent"]["description"])
    wrote = []
    if src_brief:
        brief.parent.mkdir(parents=True, exist_ok=True)
        brief.write_text((root / src_brief).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        r["briefs"], wrote = [brief_rel], [brief]
    src_cmd = next((cfg / "commands" / f"{c}.md" for c in s.get("commands", [])
                    if (cfg / "commands" / f"{c}.md").is_file()), None)
    if src_cmd:  # gen sets its head (`agent: <name>`, the model)
        command.write_text(swap(src_cmd.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        r["commands"], wrote = [name], wrote + [command]
    roles_[name] = r
    return wrote


def remove(reg, name, root=ROOT):
    """`remove <name>` from `reg` (saved by the caller): the files only it drove, deleted; its kept brief, or None."""
    r = reg["roles"].get(name)
    if r is None:
        raise refuse(f"no role {name!r}", "`roles.py show` lists them")
    if "from" not in r:
        raise refuse(f"{name} is the kit's role: an upgrade brings it back", f"`roles.py set {name} mode=off`")
    forced = copy.deepcopy(reg)  # its files, also when the owner deleted its brief first (`present` reads the briefs)
    forced["roles"][name].update(briefs=[], unless=[])
    before = expected(forced, root)
    del reg["roles"][name]
    after = expected(reg, root)
    gone = [p for p in before if p not in after and p.is_file()]
    for p in gone:
        p.unlink()
    return gone, next((b for b in r.get("briefs", []) if (root / b).is_file()), None)


def spend_now(db_path=None):
    """{role: {"runs", "api", "list"}} this week (this project's sessions only, role_data.week_spend: pi's too), or None
    without a database and with no pi session."""
    try:
        db = role_data.connect(db_path)
    except SystemExit:
        return role_data.week_spend(None) or None
    return role_data.week_spend(db)


def show(reg, spend, root=ROOT):
    rows = ["| Role | Mode | Model | $/run | $/week | Runs | API $ | Subscription at list $ | When |",
            "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for name, r in ((n, r) for n, r in reg["roles"].items() if present(root, r)):  # solo's `build` or team's `builder`
        s = (spend or {}).get(r.get("spend_as", name), {"runs": 0, "api": 0.0, "list": 0.0})
        week = "- | - | -" if spend is None else f"{s['runs']} | {s['api']:.0f} | {s['list']:.0f}"
        alt = "".join(f"; {k}: {v.split('/', 1)[-1]}" for k, v in r.get("alt", {}).items())  # roles.json `alt`
        rows.append(f"| {name} | {r['mode']} | {short(r)}{alt} | {r['budget']['run']:g} | {r['budget']['week']:g}{' seed' if r['budget'].get('seed') else ''} | {week} | "
                    f"{r['when'][:50]} |")
    return "\n".join(rows + ["", f"Budgets: {reg.get('budget_mode', 'block')} until {reg.get('warn_until', '-')} "
                             "(warn: an overspend is printed and logged, never refused)."])


def budget_log(line, root=ROOT):
    """Appends an overspend to the main tree's `.work/telemetry/budget.log` (machine-local)."""
    p = role_data.main_work(root) / "telemetry" / "budget.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M')} {line}\n")


def may(reg, role, asked, spend, log=budget_log):
    r = reg["roles"].get(role)
    if r is None:
        return 2, f"no role {role!r} in tools/work/roles.json"
    if r["mode"] == "off":
        return 1, f"{role} is off (roles.py set {role} mode=on to turn it on)"
    if r["mode"] == "on-request" and not asked:
        return 1, f"{role} is on-request: spawn it only when the owner or the product lead asked (then pass --asked)"
    seed = (" (its budget is uncalibrated: the kit's seed; after ~10 sessions of your own `roles.py show`, then"
            f" `roles.py set {role} budget.week=<$>`)") if r["budget"].get("seed") else ""
    if spend is None:
        return 0, f"{role} may run (no database: its budget was not checked)" + seed
    s = spend.get(r.get("spend_as", role), {"runs": 0, "api": 0.0, "list": 0.0})  # roles.json `spend_as`
    usd, cap = s["api"] + s["list"], r["budget"]["week"]
    if usd >= cap:
        line = (f"over budget: {role} ${usd:.2f} of ${cap:g}/week (API ${s['api']:.2f}, list ${s['list']:.2f},"
                f" {s['runs']} runs)" + seed)
        if reg.get("budget_mode", "block") == "block":
            return 1, line + ": ask the owner before another"
        log(line)
        late = time.strftime("%Y-%m-%d") > reg.get("warn_until", "9999")
        return 0, line + (" (warn only; the warn period is over: propose caps)" if late else " (warn only)")
    return 0, f"{role} may run: ${usd:.2f} of ${cap:g} this week, {s['runs']} runs, ~${r['budget']['run']:g} a run" + seed


def credit_now(provider, db_path=None):
    """When `provider`'s API last failed on credits (role_data.credit_out), or None (none, or no database)."""
    try:
        db = role_data.connect(db_path)
    except SystemExit:
        return None
    return role_data.credit_out(db, provider)


def notes(r, role, credit):
    """What `may` adds under its answer: the agent a fresh spawn takes (a resume keeps the session's own, so resume an
    older one under the agent its ledger line names) and the role's provider after a credit failure (one such error
    fails every session on that provider at once)."""
    out = [f"agent: {role}" if r["agent"].get("file") else "agent: general (no project agent file)"]
    if credit:
        out.append(f"warning: the API failed on credits at {time.strftime('%Y-%m-%d %H:%M', time.localtime(credit / 1000))}"
                   f" and {role} runs on {r['model']}: route it to another provider (roles.py set {role} model=...)")
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    db = None
    if "--db" in argv:
        i = argv.index("--db")
        db = argv[i + 1]
        del argv[i:i + 2]
    reg_path = REGISTRY
    if "--registry" in argv:
        i = argv.index("--registry")
        reg_path = pathlib.Path(argv[i + 1])
        del argv[i:i + 2]
    root = reg_path.resolve().parents[2] if reg_path != REGISTRY else ROOT
    if not argv or argv[0] not in ("show", "may", "gate", "set", "add", "remove", "gen", "check", "budget", "provider",
                                   "word", "ctx"):
        print(__doc__)
        return 2
    if argv[0] == "gate":  # a registry it cannot read is an ERROR that lets the call through (role_gate.run)
        return role_gate.run(reg_path, argv[1:], db, root, lambda *a: may(*a, log=lambda line: budget_log(line, root)))
    reg = load(reg_path)
    cmd, rest = argv[0], argv[1:]
    if cmd in ("set", "add", "remove", "budget", "provider") and reg_path == REGISTRY:
        before = dirty(root)
        try:
            return run(reg, reg_path, root, db, cmd, rest)
        finally:
            commit_own(root, before, " ".join([cmd, *rest]))
    return run(reg, reg_path, root, db, cmd, rest)


def run(reg, reg_path, root, db, cmd, rest):
    if cmd == "gen":
        return gen(reg, root)
    if cmd == "check":
        bad = drift(reg, root)
        print("\n".join(f"drift: {b} (roles.py gen)" for b in bad) or "roles: the files match the registry")
        return 1 if bad else 0
    if cmd == "budget":
        if not rest or rest[0] not in ("warn", "block"):
            raise SystemExit("roles: budget warn|block [--until YYYY-MM-DD]")
        reg["budget_mode"] = rest[0]
        if "--until" in rest:
            reg["warn_until"] = rest[rest.index("--until") + 1]
        save(reg, reg_path)
        print(f"roles: budgets {reg['budget_mode']} (until {reg.get('warn_until', '-')})")
        return 0
    if cmd == "provider":
        return provider.cmd(reg, rest, lambda r: save(r, reg_path))
    if cmd in ("word", "ctx"):
        code, out = owner_words.cli(reg, rest, role_data.main_work(root)) if cmd == "word" else role_ctx.cli(reg, rest, db)
        print("\n".join(out) if cmd == "word" else out, file=sys.stderr if code == 2 else sys.stdout)
        return code
    if cmd == "set":
        if len(rest) < 2:
            raise SystemExit("roles: set <role> key=value ...")
        save(set_keys(reg, rest[0], rest[1:]), reg_path)
        return gen(reg, root)
    if cmd == "add":
        if len(rest) != 3 or rest[1] != "--from":
            raise refuse("add <name> --from <role>", "name the role to copy: `roles.py add security-review --from reviewer`")
        wrote = add(reg, rest[0], rest[2], root)
        save(reg, reg_path)
        print("\n".join(f"wrote {p.relative_to(root).as_posix()}" for p in wrote
                        if p.parent != config_dir(root) / "commands"))  # `gen` says the command (it sets its head)
        gen(reg, root)
        print(f"roles: {rest[0]} added from {rest[2]}, on-request (`roles.py set {rest[0]} mode=on` widens it);"
              f" edit its brief{': ' + reg['roles'][rest[0]]['briefs'][0] if reg['roles'][rest[0]]['briefs'] else ''}")
        return 0
    if cmd == "remove":
        if len(rest) != 1:
            raise refuse("remove <name>", "name one role: `roles.py remove security-review`")
        gone, brief = remove(reg, rest[0], root)
        save(reg, reg_path)
        print("\n".join(f"removed {p.relative_to(root).as_posix()}" for p in gone))
        gen(reg, root)
        print(f"roles: {rest[0]} removed" + (f"; its brief {brief} is kept (your text): delete it when unused" if brief else ""))
        return 0
    if cmd == "show":
        print(show(reg, None if "--no-db" in rest else spend_now(db), root))
        held = owner_words.load(role_data.main_work(root))
        print("\n".join(["Owner words (roles.py word; the spawn gate holds each):", *map(owner_words.text, held)]
                        if held else []), end="\n" if held else "")
        return 0
    if not rest:
        raise SystemExit("roles: may <role> [--asked]")
    code, why = may(reg, rest[0], "--asked" in rest, spend_now(db), lambda line: budget_log(line, root))
    bad = spawn_check.problems(root, rest[0] if reg["roles"][rest[0]]["agent"].get("file") else None) if code == 0 else []
    if bad:
        code, why = 1, "\n".join([f"cannot spawn {rest[0]} here: {b}" for b in bad] + [f"fix: {spawn_check.fix(root)}"])
    print(why)
    if code != 2:
        r = reg["roles"][rest[0]]
        print("\n".join(notes(r, rest[0], credit_now(r["model"].split("/")[0], db))
                        + owner_words.notes(role_data.main_work(root), rest[0])))
        print(lessons.for_text(root, "spawn", rest[0]))  # read at the spawn they govern; a prompt names their ids
    return code


if __name__ == "__main__":
    sys.exit(main())
