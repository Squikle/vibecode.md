"""vibecode: open this folder's chat with the kit deployed and the coordinator ready.

Usage: vibecode [--env opencode]   (the shims in bin/ run this file; Python 3.10 or later)
- Asks the project first (projects.py; `ask_project`): this folder is the default, then the others that have the kit;
  the rest runs as if typed in the picked one. No question with `--env`, without a terminal or with one row only.
- In a terminal the question is a menu under the start picture (start_art.py); `VIBECODE_ART=0`, a small window or
  a picture that fails: the plain question.
- Then OpenCode (missing, when its `--version` does not run: its install line): deploys or upgrades the kit, opens the
  chat idle: no prompt goes in its command line, so nothing is spent before the owner picks the model and types the
  printed line. A project whose older kit ran in another tool: its coordinator moves here, as by `switch`.
- A project on the new core (`.vibecode/tools/kit/manifest.json`, projects.py): OpenCode opens in `.vibecode`, with the
  coordinator's last chat (`--new`: a new one), and nothing else: no deploy, seat or handover; `switch` and `status` are refused with the command that fits.
- Its home is machine/command/, run by bin/start.py; what it needs of the older kit (where.OLD: `deploy.py`, the pi
  setup) it says is missing once that is gone.
- A folder with no kit (no `tools/work/kit.json` or `roles.json`): the new core goes in (setup_new.py), then OpenCode opens
  there. With `--env`, the older kit: `deploy.py --install <folder>`, then that env's chat with `/vibecode` (the setup
  interview); when that chat ends with the kit deployed, the coordinator's chat opens.
- A deployed folder: `deploy.py upgrade <folder> --apply` (files you edited are kept) when the record's kit version
  (`tools/work/kit.json` `version`) has the kit's major; another major, or none: the plan only, nothing written, and
  the line that applies it; no readable record: nothing run, that line with `<answers.json>`. Then the coordinator's chat:
  the seat's last one resumes (claude `--resume <session>`, OpenCode `--continue`, pi `-c`); `--new` starts one.
- Another env than the seat's: `switch` below.
Usage: vibecode switch <env> [--wait]   - refuses while this project's work runs (`live_work`), listing it by
  pid; `--wait` waits for it instead. Upgrades as the start does (the same stop across a major). Then writes `.work/seat-handover.md` (the checkpoint's state, the lanes with
  their env and session, open pins, the ledger's last 20 lines), moves the seat in `.work/seat.json` (the old env stays `lane_host` while lanes it started
  run), opens the new env's coordinator idle and prints the line that reads the handover. Lanes never move.
Usage: vibecode status         - the seat and the lanes each env hosts.
Usage: vibecode update [--check] [--auto on|off]  - the kit from GitHub and its copies outside projects
  (kit_update.py); `vibecode` checks once a day.
Usage: vibecode addons [list | install <name> | remove <name>]  - the extras for this whole computer (addons.py).
Usage: vibecode install  - once: a `vibecode` shim on PATH that runs this clone's bin/ shim.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, datetime, importlib.util, json, os, pathlib, re, shutil, subprocess, tempfile, time, uuid

ENVS = ("opencode", "claude", "pi")  # the last two: only read, in a project whose older kit was set up in them
OFFER = "opencode"  # what a chat opens in; `--env` and `switch` still take the others, and no text names them
INSTALL = {"opencode": "https://opencode.ai/docs/",  # kit README's Install block
           "claude": "https://code.claude.com/docs/en/setup",
           "pi": "npm install -g @earendil-works/pi-coding-agent (https://github.com/earendil-works/pi)"}
HERE = pathlib.Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("where", pathlib.Path(__file__).with_name("home.py"))
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)

DEPLOY = (where.OLD or where.TOP / "skills/vibecode") / "scripts/deploy.py"
RECORD = pathlib.Path("tools/work/kit.json")  # deploy.py's record: the kit's version, answers, shas
MODEL = {"opencode": "/models", "claude": "/model", "pi": "/model"}  # each chat's model picker
SEAT, HANDOVER = pathlib.Path(".work/seat.json"), pathlib.Path(".work/seat-handover.md")
NOW, LEDGER = pathlib.Path(".work/coordinator-now.md"), pathlib.Path(".work/coordinator.md")
LEDGER_TAIL = 20  # design.md "Switch while running"
LAYOUT = {  # env: (its role agents' folder, its commands' folder, its root context file); design.md "Per env"
    "opencode": (".opencode/agents", ".opencode/commands", "AGENTS.md"),
    "claude": (".claude/agents", ".claude/commands", "CLAUDE.md"),
    "pi": (None, ".pi/prompts", "AGENTS.md"),  # pi 1.10.0 has no agent files: roles_pi.py writes a prompt per role
}
SHOW = 8  # missing files named per env; the rest counted
PI_SETUP_MODEL = "sonnet"  # pi's setup chat, on the subscription (claude-sub.ts); $VIBECODE_PI_MODEL overrides it
PIN = re.compile(r"^📌 \[([a-z0-9._-]{1,40})\] (.*)$")


def module(path: pathlib.Path):
    """A module beside this file or of the kit's tools, by its path (isolated mode, `-I`, puts no folder on sys.path)."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def with_sign(env) -> dict:
    """`env` with the new core's sign as one more screen plugin of this OpenCode: the sign then stands in the tabs of core
    projects wherever OpenCode starts. OpenCode 2.6.6 lets this list replace the one in `cli.json`, so the owner's goes
    along; a file that is not plain JSON, or a value that is set already, is left alone, without the sign."""
    env, sign = dict(env), where.TOP / "core/view/mark"
    home = env.get("OPENCODE_CONFIG_DIR") or pathlib.Path(env.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "opencode"
    try:
        path = pathlib.Path(home) / "cli.json"
        his = json.loads(path.read_text(encoding="utf-8-sig")).get("plugins") or [] if path.is_file() else []
        if sign.is_dir() and "OPENCODE_CLI_CONFIG_CONTENT" not in env:
            env["OPENCODE_CLI_CONFIG_CONTENT"] = json.dumps({"plugins": [*his, sign.as_posix()]})
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return env


def run(cmd: list, cwd=None, capture=True) -> subprocess.CompletedProcess:
    """The one seam to the outside: every CLI check, deploy and launch goes through it (tests replace it). The exe is
    looked up first: npm's shims carry a file extension that a bare name does not start everywhere. OpenCode's through
    oc_cli.which(), as every kit tool: one of another major line than the running server is refused (exit 2)."""
    env, exe = cmd[0], shutil.which(cmd[0])
    if env == "opencode":
        oc_cli = module(HERE / "oc_cli.py")
        try:
            exe = oc_cli.which()
        except SystemExit as e:
            print(e, file=sys.stderr)
            return subprocess.CompletedProcess(cmd, 2, "", str(e))
    cmd = [exe or cmd[0], *cmd[1:]]
    if not capture:
        return subprocess.run(cmd, cwd=cwd, env=with_sign(os.environ) if env == "opencode" else None)
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def version_of(env: str) -> str | None:
    """The first line `<env> --version` prints, or None when it does not run: a missing CLI is never looked up."""
    try:
        r = run([env, "--version"])
    except OSError:
        return None
    out = (r.stdout or r.stderr).strip().splitlines()
    return out[0].strip() if r.returncode == 0 and out else None


def read_seat(folder: pathlib.Path) -> dict:
    """seat.json, or today's default: a missing or unreadable file is OpenCode's seat (design.md "Words")."""
    try:
        seat = json.loads((folder / SEAT).read_text(encoding="utf-8"))
        if seat.get("env") in ENVS:
            return {"env": seat["env"], "session": seat.get("session", ""), "since": seat.get("since", ""),
                    "lane_host": seat.get("lane_host", "")}
    except (OSError, ValueError, AttributeError):
        pass
    return {"env": "opencode", "session": "", "since": "", "lane_host": ""}


def default_env(folder: pathlib.Path, have: dict) -> str:
    if (folder / SEAT).is_file() and not projects().new_core(folder):  # there, a left-over of this kit
        return read_seat(folder)["env"]
    return next((e for e in ENVS if have.get(e)), ENVS[0])


def projects():
    return module(HERE / "projects.py")


def start_art():
    return module(HERE / "start_art.py")


def art_menus(folder: pathlib.Path):
    """The start screen's menus, its picture drawn; None: the plain questions."""
    try:
        return start_art().opening(folder)
    except Exception:  # the picture never stands in the way
        return None


def on_screen(menus, step: str, *args) -> tuple:
    """(True, the answer of the screen's menu `step`), or (False, None): the plain question is asked."""
    if menus and not menus.broken:
        try:
            return True, getattr(menus, step)(*args)
        except Exception:
            menus.broken = True
    return False, None


def project_rows(folder: pathlib.Path) -> list:
    """The projects to pick from, as data (projects.py's docstring), for whatever draws the question."""
    known = projects()
    rows = known.rows(known.core_root(folder) or folder, lambda f: known.new_core(f) or deployed(f),
                      lambda f: read_seat(f)["env"] if (f / SEAT).is_file() and not known.new_core(f) else "")
    rows = [r for r in rows if r["base"] is not False or not known.core_root(r["path"])]  # no set-up row inside one
    kit = os.path.realpath(HERE.parents[1])  # this clone comes last, so Enter never takes it by itself, but for who stands in it
    inside = os.path.join(os.path.realpath(folder), "").startswith(os.path.join(kit, ""))
    return rows if inside else sorted(rows, key=lambda r: os.path.realpath(r["path"]) == kit)


def ask_project(rows: list, ask=input) -> pathlib.Path | None:
    """A numbered pick; Enter takes the first row, but never one that is not reachable, not read yet or sets the kit up.
    A number is always a row's. A name two rows share, or no project, is refused: only its number sets the kit up."""
    known, up = projects(), [r for r in rows if r["base"] and r["reachable"]]
    cells = {id(r): (r["name"], r["kit"], r["branch"] or "-", r["env"] or "-", known.ago(r["used"])) for r in up}
    wide = [max((len(c[i]) for c in cells.values()), default=0) for i in range(5)]
    print("Which project?")
    is_cut = lambda r: r["name"].startswith("others in ")
    for i, r in enumerate(rows, 1):
        text = ("  ".join(x.ljust(w) for x, w in zip(cells[id(r)], wide)) if id(r) in cells else
                known.note(r) if r["base"] is False else f"{r['name']:<{wide[0]}}  {known.note(r)}")
        print(f"  {i}. {text}  {r['path']}" + ("  (this folder)" if r["here"] else ""))
    default = rows[0] if rows[0] in up else None
    answer = ask(f"Pick 1-{len(rows)} or a name" + (f" [{default['name']}]: " if default else ": ")).strip()
    if answer.isdecimal():
        hits = [r for i, r in enumerate(rows, 1) if str(i) == answer]
    elif answer:
        hits = [r for r in rows if r["name"].casefold() == answer.casefold()]
    else:
        hits = [default] if default else []
    hit = hits[0] if len(hits) == 1 else None
    by_name = hit and hit["base"] is False and not answer.isdecimal()
    if hit and hit["reachable"] and not by_name:
        return pathlib.Path(hit["path"])
    print(f"{len(hits)} projects named {answer!r}: pick its number" if hits and not hit else
          f"no project {answer!r}: to set vibecode up in {hit['path']}, type {rows.index(hit) + 1}" if by_name else
          f"the look into {hit['path']} was cut: run `vibecode` in the project itself" if hit and is_cut(hit) else
          f"{hit['path']} is not reachable: run `vibecode` again when it answers" if hit else
          f"no project {answer!r}" if answer else "nothing picked: type a number", file=sys.stderr)
    return None


def setup_new():
    """setup_new.py: the new core into a folder without a kit (tests replace it)."""
    return module(HERE / "setup_new.py")


def interactive() -> bool:
    return bool(sys.stdin and sys.stdout) and sys.stdin.isatty() and sys.stdout.isatty()


def pick_project(folder: pathlib.Path, ask=input, menus=None) -> pathlib.Path | None:
    """The folder to start in; None: refused, said. Another one than `folder` becomes this process's own, PWD too
    (a launch's `cwd` leaves PWD, which a CLI may read): each later step runs as if `vibecode` was typed there."""
    rows = project_rows(folder)
    if len(rows) < 2:
        return folder
    drawn, at = on_screen(menus, "project", rows)
    if not drawn:
        picked = ask_project(rows, ask)
    elif at is None:
        print("nothing started", file=sys.stderr)
        return None
    else:
        picked = pathlib.Path(rows[at]["path"])
    if picked and picked != folder:
        try:
            os.chdir(picked)
        except OSError as e:
            print(f"cannot open {picked}: {e}", file=sys.stderr)
            return None
        if "PWD" in os.environ:
            os.environ["PWD"] = str(picked)
        if drawn:
            menus.now_in(picked)
    return picked


def say_missing(env: str) -> None:
    print(f"{env} is missing (`{env} --version` does not run); get it: {INSTALL[env]}", file=sys.stderr)


def ask_env(have: dict, default: str, ask=input) -> str | None:
    """A numbered pick; Enter takes the default. A missing env picked prints how to get it and returns None."""
    for i, env in enumerate(ENVS, 1):
        print(f"  {i}. {env:<9} {have[env] or 'missing: ' + INSTALL[env]}")
    answer = ask(f"Pick 1-{len(ENVS)} or a name [{default}]: ").strip().lower() or default
    env = ENVS[int(answer) - 1] if answer.isdecimal() and 1 <= int(answer) <= len(ENVS) else answer
    if env not in ENVS:
        print(f"no env {answer!r}: one of {', '.join(ENVS)}", file=sys.stderr)
        return None
    if not have[env]:
        say_missing(env)
        return None
    return env


def ask_cli(have: dict, folder: pathlib.Path, ask=input, menus=None) -> str | None:
    """The CLI for `folder`, its own as the default: on the screen's menu, else the plain question."""
    default = default_env(folder, have)
    drawn, env = on_screen(menus, "cli", have, INSTALL, default, folder.name or str(folder))
    if not drawn:
        print(f"Which environment for {folder}?")
        return ask_env(have, default, ask)
    if not env:
        print("nothing started", file=sys.stderr)
    elif not have[env]:
        say_missing(env)
        return None
    return env


def deployed(folder: pathlib.Path) -> bool:
    """The kit is there: its record, or a pre-record deploy's tools/work/ (`deploy.py upgrade` names what it lacks)."""
    return (folder / "tools/work/kit.json").is_file() or (folder / "tools/work/roles.json").is_file()


def stranger(folder: pathlib.Path, ask=input) -> int:
    """0: a program may start in `folder`. The older kit has no wall around a project's own plug-ins and tool servers, and a file named like one of
    its own is quickly made, so the owner is asked once before anything starts in a folder that `vibecode` never opened like this on this computer:
    one of the new core was opened behind its wall, and a pull can take that away. The list lies in the home folder, where nothing comes with a project."""
    known = projects()
    try:
        have, walled = known.listed(walled=False), known.listed()
    except OSError:
        have, walled = {}, {}
    if os.path.normcase(os.path.realpath(folder)) in map(os.path.normcase, have):
        return 0
    if os.path.normcase(os.path.realpath(folder)) in map(os.path.normcase, walled) and known.core_home(folder) == folder:
        print("The last start here was behind vibecode's wall, and `.vibecode` is gone now, maybe by a pull.")
    print(f"{folder} has no wall of vibecode, and it was never opened like this on this computer: what the project brings (opencode.json, plug-ins, "
          "tool servers, scripts) can run programs or send your chats elsewhere.")
    try:
        yes = ask("Is it yours, or do you trust who made it? Open it? [y/N]: ").strip().lower() in ("y", "yes")
    except EOFError:
        yes = False
    if not yes:
        print("nothing was opened", file=sys.stderr)
        return 1
    known.remember(folder)
    return 0


def deploy_cmd(folder: pathlib.Path, env: str, upgrade: bool) -> list:
    """The deploy.py line for `env`; the one place `--env` goes, on an install only (OpenCode's without it): an upgrade
    takes the env from the record's answers, and `deploy.py upgrade` refuses the flag."""
    cmd = [sys.executable, "-I", "-X", "utf8", str(DEPLOY)]
    if upgrade:
        return cmd + ["upgrade", str(folder), "--apply"]
    return cmd + ["--install", str(folder)] + ([] if env == "opencode" else ["--env", env])


def no_older(folder) -> bool:
    """The older kit is gone from this copy: said, and nothing of a project is touched."""
    if DEPLOY.is_file():
        return False
    print(f"{folder} is for the older kit, and {where.NO_OLD}: {where.TOP / 'UPDATE.md'} moves a project to the new one",
          file=sys.stderr)
    return True


def deploy(folder: pathlib.Path, env: str, upgrade: bool) -> int:
    if no_older(folder):
        return 1
    r = run(deploy_cmd(folder, env, upgrade))
    print((r.stdout + r.stderr).rstrip())
    return r.returncode


def lacks(folder: pathlib.Path) -> dict:
    """Per env, the agents, commands and context file it lacks against the union every env's folders hold: a role one
    env has and another not is a gap a switch would hit."""
    def names(i):
        return {p.stem for env in ENVS if LAYOUT[env][i] for p in (folder / LAYOUT[env][i]).glob("*.md")}
    want = (names(0), names(1))
    out = {}
    for env, (agents, commands, context) in LAYOUT.items():
        miss = [f"{d}/{n}.md" for d, ns in ((agents, want[0]), (commands, want[1])) if d
                for n in sorted(ns) if not (folder / d / f"{n}.md").is_file()]
        out[env] = miss + ([] if (folder / context).is_file() else [context])
    return out


def gap_line(env: str, miss: list) -> str:
    more = f" and {len(miss) - SHOW} more" if len(miss) > SHOW else ""
    return f"{env} lacks {len(miss)}: " + ", ".join(miss[:SHOW]) + more


def hop(folder: pathlib.Path, env: str = "") -> str:
    """The command a chat opens on, as deploy.py's HAND-OFF picks it: solo (no lane brief) starts at the product lead;
    pi always at the coordinator, which hops the same chat to the product lead and back (role-model.ts's `hop`; the owner
    2026-12-18: the setup chat "becomes my chat with coordinator")."""
    if env == "pi":
        return "/coordinator"
    return "/coordinator" if (folder / "docs/workflow/lane-brief.md").is_file() else "/product"


def warn_gaps(folder: pathlib.Path, env: str, moving: bool) -> None:
    """What `env` lacks: each gap on a switch, on a start only when the command the chat opens on is not there; with
    that command missing, also the line that writes the env's files (an upgrade writes the record's env only)."""
    miss, command = lacks(folder)[env], hop(folder, env)
    dead = not (folder / LAYOUT[env][1] / f"{command[1:]}.md").is_file()
    if not miss or not (moving or dead):
        return
    print("WARN " + gap_line(env, miss) + f" (the deploy for {env} did not write them)")
    if dead and DEPLOY.is_file():
        cmd = deploy_cmd(folder, env, upgrade=True)
        cmd.insert(-1, "<answers.json>")
        print(f"  {command} does not work in {env} until they are there: save `answers` of {RECORD.as_posix()} as a"
              f" file with \"ENV\": \"{env}\" in it, put it for <answers.json> and run:\n  {shown(cmd)}")


def claude_chat(folder: pathlib.Path, session: str) -> bool:
    """Claude Code keeps the chat `session` of `folder` (measured: `~/.claude/projects/<the path, each character but
    a letter or a digit as ->/<session>.jsonl`; CLAUDE_CONFIG_DIR moves `~/.claude`)."""
    home = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
    name = re.sub(r"[^A-Za-z0-9]", "-", str(folder))
    return bool(session) and (home / "projects" / name / f"{session}.jsonl").is_file()


def resume_cmd(env: str, folder: pathlib.Path, session: str) -> tuple:
    """(argv, line) back into the seat's last chat. Measured flags: claude 2.1.317 `--resume <id>`, OpenCode 2.4.1
    `--continue`, pi 1.10.0 `-c` (`--approve`: launch_cmd)."""
    if env == "claude":
        return [env, "--resume", session], f"claude: resuming {session}"
    if env == "pi":
        return [env, "--approve", "-c"], "pi: continuing the last session (-c)"
    return [env, str(folder), "--continue"], "OpenCode: continuing the last session (--continue)"


def launch_cmd(env: str, folder: pathlib.Path, command: str, prompt: str = "", session: str = "") -> tuple:
    """(argv, the line to print first) for `env`'s chat in `folder`, idle: the argv carries no prompt, so nothing is
    spent before the owner picks the model and types `command` (`/vibecode` or a role's) and `prompt` himself.
    Measured: claude 2.1.317 `--agent`, `--session-id <uuid>`; OpenCode 2.4.1 has no agent start flag; pi 1.10.0 has
    no agent files (its roles are `.pi/prompts/<command>.md`). pi's `--approve` trusts the project's `.pi/` for this
    process only (running `vibecode` here is the consent; nothing goes to `~/.pi/agent/trust.json`). pi's setup chat
    starts on PI_SETUP_MODEL (no `.pi/settings.json` yet) with the editor on `/vibecode`: Enter starts it
    (skills/vibecode/pi-setup/index.ts)."""
    agent, text = command.lstrip("/"), " ".join(x for x in (command, prompt) if x)
    pick = f"pick the model ({MODEL[env]}), then type: {text}"
    if env == "claude":
        role = ["--agent", agent] if (folder / ".claude/agents" / f"{agent}.md").is_file() else []
        sid = ["--session-id", session] if session else []
        return [env, *role, *sid], f"claude: idle as {agent if role else 'default'}; {pick}"
    if env == "pi":
        if agent == "vibecode":
            model = os.environ.get("VIBECODE_PI_MODEL") or PI_SETUP_MODEL
            return [env, "--approve", "--provider", "claude-agent", "--model", model], (
                f"pi: the setup chat on {model}; press Enter (or type your idea): it asks about the project")
        return [env, "--approve"], f"pi: idle; {pick}"
    tab = f"press Tab to the `{agent}` agent, " if agent != "vibecode" else ""
    return [env, str(folder)], f"OpenCode: idle; {tab}{pick}"


def launch(env: str, folder: pathlib.Path, command: str, prompt: str = "", session: str = "", back=False) -> int:
    argv, line = resume_cmd(env, folder, session) if back else launch_cmd(env, folder, command, prompt, session)
    print(line)
    if deployed(folder):
        projects().remember(folder)
    return run(argv, cwd=str(folder), capture=False).returncode


def last_chat(home: pathlib.Path) -> str:
    """The coordinator chat that the kit named last (`.work/kit/now.json`), or "": what it says meanwhile stands there. In a copied or a
    moved project that file still names the chat of the folder it came from, and OpenCode would open that one."""
    try:
        now = json.loads((home / ".work/kit/now.json").read_text(encoding="utf-8"))
        return now["chat"] if re.fullmatch(r"ses_\w+", now["chat"], re.A) and os.path.samefile(now["folder"], home) else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def open_core(env: str, folder: pathlib.Path, new: bool = False) -> int:
    """A project on the new core: the CLI as it is, in its folder, with the coordinator's last chat. Not by `--continue`: the core
    starts its builders and reviewers as sessions of this folder, so it could open one of theirs."""
    projects().remember(folder, wall=projects().new_core(folder))
    home = projects().core_home(folder)
    chat = "" if new or env != "opencode" else last_chat(home)
    print("OpenCode: your last coordinator chat (a new one: vibecode --new)" if chat else
          "OpenCode: idle; this project runs the new core: talk to its `coordinator` agent (Tab switches agents)"
          if env == "opencode" else
          f"{env}: idle; this project runs the new core, whose coordinator is an OpenCode agent: a plain {env} chat")
    return run([env, str(home), *(["--session", chat] if chat else [])] if env == "opencode" else [env], cwd=str(home), capture=False).returncode


def setup_chat(env: str, folder: pathlib.Path) -> tuple:
    """The setup chat (`/vibecode`) in `folder`; (exit code, the folder the kit is in). pi's may deploy into another
    folder: its extension (pi-setup/index.ts) cleans its files here, writes {target, session} to `$VIBECODE_HANDOFF` and
    exits; that session goes on in the target, forked (pi 1.10.0 `--fork <path|id>`), as the coordinator (review3 N6)."""
    if env != "pi":
        return launch(env, folder, "/vibecode"), folder
    fd, name = tempfile.mkstemp(prefix="vibecode-handoff-", suffix=".json")
    os.close(fd)
    path = pathlib.Path(name)
    path.unlink()
    os.environ["VIBECODE_HANDOFF"] = name
    try:
        rc = launch(env, folder, "/vibecode")
        text = path.read_text(encoding="utf-8") if path.is_file() else "{}"
    finally:
        os.environ.pop("VIBECODE_HANDOFF", None)
        path.unlink(missing_ok=True)
    try:
        moved = json.loads(text)
    except ValueError:
        moved = {}
    to = pathlib.Path(moved.get("target") or folder) if isinstance(moved, dict) else folder
    if not isinstance(moved, dict) or not moved.get("session") or not deployed(to):
        return rc, folder
    print(f"pi: the setup deployed into {to}; the same chat goes on there (pi --fork)")
    projects().remember(to)
    return run([env, "--approve", "--fork", moved["session"]], cwd=str(to), capture=False).returncode, to


def lanes(folder: pathlib.Path) -> list:
    """The repository's worktrees but the main one, as (folder, branch, started): each lane works in one."""
    r = run(["git", "-C", str(folder), "worktree", "list", "--porcelain"])
    if r.returncode:
        return []
    found, cur = [], {}
    for line in r.stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            cur = {"path": line[9:]}
        elif line.startswith("branch "):
            cur["branch"] = line[7:].removeprefix("refs/heads/")
        elif not line and cur:
            found.append(cur)
            cur = {}
    if not found or not same_path(found[0]["path"], folder):
        return []
    out = []
    for wt in found[1:]:
        dot = pathlib.Path(wt["path"]) / ".git"  # its `.git` file is written once, by `git worktree add`
        when = datetime.datetime.fromtimestamp(dot.stat().st_mtime, datetime.timezone.utc) if dot.exists() else None
        out.append((wt["path"], wt.get("branch", "(detached)"), when))
    return out


def since_of(seat: dict):
    try:
        t = datetime.datetime.fromisoformat(seat["since"].replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    except (KeyError, ValueError):
        return None


def host_of(seat: dict, started, rec: dict | None = None) -> str:
    """The env `claude_lane.py`'s record names; else a lane started before the seat moved stays with `lane_host`,
    later ones are the seat's."""
    if rec and rec.get("env") in ENVS:
        return rec["env"]
    since = since_of(seat)
    old = seat["lane_host"] and since and started and started < since
    return seat["lane_host"] if old else seat["env"]


def lanes_with_records(folder: pathlib.Path) -> list:
    """`lanes()` rows, each with its `claude_lane.py` record (the last one for its folder) or {}."""
    recs = {norm(r.get("dir", "")): r for r in lane_records(folder)}
    return [(p, b, t, recs.get(norm(p), {})) for p, b, t in lanes(folder)]


def state_part(text: str) -> str:
    """The checkpoint's `## State` part (live sessions, machines, next moves), else nothing."""
    m = re.search(r"^## State\b.*?(?=^## |\Z)", text, re.M | re.S)
    return m.group(0).strip() if m else ""


def open_pins(ledger: str) -> list:
    """The last 📌 line per tag, minus the ones closed with `done`."""
    last = {}
    for line in ledger.splitlines():
        if m := PIN.match(line.strip()):
            last[m.group(1)] = line.strip()
    return [x for x in last.values() if PIN.match(x).group(2).strip() != "done"]


def handover_text(folder: pathlib.Path, old: dict, new_env: str, when: str) -> str:
    now = (folder / NOW).read_text(encoding="utf-8") if (folder / NOW).is_file() else ""
    ledger = (folder / LEDGER).read_text(encoding="utf-8") if (folder / LEDGER).is_file() else ""
    rows = [f"| `{b}` | `{p}` | {host_of(old, t, r)} | {t.isoformat(timespec='seconds') if t else '?'} | "
            + (f"`{s}` |" if (s := r.get("session")) else "- |") for p, b, t, r in lanes_with_records(folder)]
    tail = ledger.splitlines()[-LEDGER_TAIL:]
    return "\n".join([
        f"# Seat handover: {old['env']} to {new_env}, {when}",
        "",
        f"You take the coordinator's seat from {old['env']} (session `{old['session'] or 'unknown'}`). Lanes never",
        "move: each runs on in the env that started it until it ends; merge its READY by reading",
        "`.work/<id>/report.md`.",
        f"Then read `{NOW.as_posix()}` whole (it wins over the docs).",
        "",
        "## Lanes (each worktree but the main one; Env, Session: `claude_lane.py`'s record, else the seat's and -)", "",
        *(["| Branch | Folder | Env | Started | Session |", "|---|---|---|---|---|", *rows] if rows
          else ["none (no worktree)"]),
        "", f"## The checkpoint's state (`{NOW.as_posix()}`)", "",
        state_part(now) or ("no `## State` part" if now else "no checkpoint"),
        "", "## Open pins", "", *(open_pins(ledger) or ["none"]),
        "", f"## The ledger's last {LEDGER_TAIL} lines (`{LEDGER.as_posix()}`)", "",
        *(["```text", *tail, "```"] if tail else ["no ledger"]), ""])


def write_seat(folder: pathlib.Path, seat: dict) -> None:
    (folder / SEAT).parent.mkdir(parents=True, exist_ok=True)
    (folder / SEAT).write_text(json.dumps(seat, indent=2) + "\n", encoding="utf-8")


def stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def move_seat(folder: pathlib.Path, env: str, when: str) -> dict:
    """seat.json to `env`; the old env becomes `lane_host` when a lane it hosts still runs. Returns the old seat."""
    old = read_seat(folder)
    host = next((h for h in (host_of(old, t, r) for _, _, t, r in lanes_with_records(folder)) if h != env), "")
    session = str(uuid.uuid4()) if env == "claude" else ""  # claude takes it at start; the others' beat writes theirs
    write_seat(folder, {"env": env, "session": session, "since": when, "lane_host": host})
    return old


def first_prompt() -> str:
    return f"Then read `{HANDOVER.as_posix()}` first: you take the seat from another env."


BUSY = re.compile(r"gate\.py|suites\.py|unittest discover|kit_merge")  # a gate or a kit suites run (lesson 815's set)
WAIT_S = 30


def processes() -> list:
    """(pid, parent pid, command line) of each process the user may see, through the seam. A command line's line
    breaks become spaces (a multi-line shell command); a row that does not start with two numbers is skipped."""
    if os.name == "nt":
        r = run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)`t$($_.ParentProcessId)`t$($_.CommandLine -replace '\\r?\\n', ' ')\" }"])
    else:
        r = run(["ps", "-axo", "pid=,ppid=,command="])
    out = []
    for line in (r.stdout or "").splitlines():
        pid, ppid, cmd = (line.strip().split(None, 2) + ["", "", ""])[:3]  # tabs or spaces between the fields
        if pid.isdigit() and ppid.isdigit() and int(pid) not in (os.getpid(), os.getppid()):
            out.append((int(pid), int(ppid), cmd.strip()))
    return out


def norm(path: str) -> str:
    """A path as `git worktree list` (`C:/x`) and a Windows command line (`C:\\x`) both match it."""
    return path.replace("\\", "/").casefold().rstrip("/")


def same_path(a: str | pathlib.Path, b: str | pathlib.Path) -> bool:
    """Two paths name the same folder, across slash styles, case and symlinks."""
    return norm(str(a)) == norm(str(b)) or norm(str(pathlib.Path(a).resolve())) == norm(str(pathlib.Path(b).resolve()))


def names(cmd: str, path: str) -> bool:
    """`cmd` names `path` or a file in it; not a sibling folder whose name starts the same."""
    return bool(path) and re.search(r"(?<![^\s\"'=;,(])" + re.escape(norm(path)) + r"(?![^/\s\"';,)])", norm(cmd)) is not None


def lane_records(folder: pathlib.Path) -> list:
    """`tools/work/claude_lane.py`'s lane records (`.work/lanes/<id>.json`: id, env, dir, session, pid)."""
    out = []
    for rec in sorted((folder / ".work" / "lanes").glob("*.json")):
        try:
            r = json.loads(rec.read_text(encoding="utf-8")) if not rec.name.endswith(".spec.json") else None
        except (OSError, ValueError):
            continue
        out += [{"id": rec.stem, **r}] if isinstance(r, dict) else []
    return out


def live_work(folder: pathlib.Path) -> list:
    """This project's work that must end before the seat moves, one line each: a lane recorded by
    `tools/work/claude_lane.py` whose pid runs; a process whose command line names a lane's worktree; a gate or a kit
    suites run (BUSY) whose command line, or a parent's, names this folder or one of its worktrees. Another project's
    run never counts. Neither Win32_Process nor ps gives a process's folder, so a run started with relative paths from
    a shell whose command line names no folder of the project is not seen; nor is a lane inside an OpenCode server,
    which has no process of its own."""
    procs = processes()
    cmds, parent = {p: c for p, _, c in procs}, {p: pp for p, pp, _ in procs}
    found, seen = [], set()
    for r in lane_records(folder):
        if r.get("pid") in cmds:
            seen.add(r["pid"])
            found.append(f"lane {r['id']}: pid {r['pid']} in {r.get('dir', '?')}")
    trees = [p for p, _, _ in lanes(folder)]

    def ours(pid: int) -> bool:
        for _ in range(16):  # up the parent chain: the shell that started a gate names the folder it ran in
            if pid not in cmds:
                return False
            if any(names(cmds[pid], t) for t in [str(folder), *trees]):
                return True
            pid = parent[pid]
        return False

    for pid, _, cmd in procs:
        tree = next((t for t in trees if names(cmd, t)), None)
        if pid in seen:
            continue
        if tree:
            found.append(f"lane process: pid {pid} in {tree}: {cmd[:100]}")
        elif BUSY.search(cmd) and ours(pid):
            found.append(f"gate or suites: pid {pid}: {cmd[:100]}")
    return found


def hold(folder: pathlib.Path, wait: bool) -> int:
    """0 when no work runs; else lists it and refuses (1), or with `wait` checks every WAIT_S seconds until none."""
    while found := live_work(folder):
        print(f"{len(found)} still running:\n" + "\n".join(f"  {x}" for x in found), file=sys.stderr)
        if not wait:
            print("the seat moves when no work runs: let it end, or run `vibecode switch <env> --wait`",
                  file=sys.stderr)
            return 1
        time.sleep(WAIT_S)
    return 0


def start_text_gap(folder: pathlib.Path, env: str) -> str:
    """'' when the target env's coordinator start text names the handover; else the files it read."""
    agents, commands, context = LAYOUT[env]
    files = [folder / d / "coordinator.md" for d in (agents, commands) if d] + [folder / context]
    if any(f.is_file() and HANDOVER.as_posix() in f.read_text(encoding="utf-8", errors="replace") for f in files):
        return ""
    return ", ".join(f.relative_to(folder).as_posix() for f in files)


def switch(folder: pathlib.Path, env: str) -> int:
    if not deployed(folder):
        print(f"no kit in {folder}: run `vibecode` here first", file=sys.stderr)
        return 2
    old, when = read_seat(folder), stamp()
    (folder / HANDOVER).parent.mkdir(parents=True, exist_ok=True)
    (folder / HANDOVER).write_text(handover_text(folder, old, env, when), encoding="utf-8")
    move_seat(folder, env, when)
    seat = read_seat(folder)
    warn_gaps(folder, env, moving=True)
    print(f"seat: {old['env']} to {env}" + (f"; {seat['lane_host']} stays lane_host of the worktrees started in it"
                                           " (a lane that runs again runs there)" if seat["lane_host"] else "")
          + f"; handover: {HANDOVER.as_posix()}")
    ledger = (folder / LEDGER).read_text(encoding="utf-8") if (folder / LEDGER).is_file() else ""
    print(f"open pins: {len(open_pins(ledger))} (the ledger's 📌 lines, which every env's coordinator reads)")
    if gap := start_text_gap(folder, env):
        print(f"WARN {env}'s start text ({gap}) does not name {HANDOVER.as_posix()}: type the line below")
    return launch(env, folder, hop(folder, env), first_prompt(), seat["session"])


def status(folder: pathlib.Path) -> int:
    seat = read_seat(folder)
    print(f"seat: {seat['env']}" + (f" session {seat['session']}" if seat["session"] else "")
          + (f" since {seat['since']}" if seat["since"] else "") + ("" if (folder / SEAT).is_file() else
                                                                     " (no .work/seat.json: the default)"))
    by = {}
    for p, b, t, r in lanes_with_records(folder):
        by.setdefault(host_of(seat, t, r), []).append(f"{b} ({p})")
    for env in ENVS:
        if env in by or env in (seat["env"], seat["lane_host"]):
            role = "seat" if env == seat["env"] else "lane_host" if env == seat["lane_host"] else "lanes"
            mine = by.get(env, [])
            print(f"{env} [{role}]: {len(mine) or 'no'} lanes" + "".join(f"\n  {x}" for x in mine))
    if deployed(folder):
        for env, miss in lacks(folder).items():
            print(gap_line(env, miss) if miss else f"{env}: every agent, command and context file")
    return 0


def start(folder: pathlib.Path, env_flag: str | None, ask=input, new: bool = False) -> int:
    core = projects().core_root(folder)
    env = env_flag or OFFER
    if not version_of(env):
        say_missing(env)
        return 1
    if not env_flag and not core and not deployed(folder):
        if rc := setup_new().set_up(run, folder, ask):
            return rc
        light = module(HERE.parent / "light/light.py")
        if light.state(folder)[0] == "ours":  # a card of `vibecode light`: the full kit's coordinator is told of it
            light.main([str(folder), "--grow"])
        if rc := setup_new().opens(run, folder):  # an empty folder was not asked about, and settings may lie above it
            return rc
        return open_core("opencode", folder)
    if core:  # before any look at this kit's own files: the new core wins
        if not projects().new_core(core) and (rc := stranger(core, ask)):  # it only may be one: OpenCode opens in the project itself, with no wall
            return rc
        new_kit = setup_new()
        if rc := new_kit.opens(run, core):  # first: all that comes now runs what lies there
            return rc
        if new_kit.unfinished(run, core) and (ref := new_kit.release(run)) and (rc := new_kit.write(run, core, ref)):
            return rc
        return open_core(env, core, new)
    if rc := stranger(folder, ask):  # before git, the upgrade and the chat
        return rc
    fresh = not deployed(folder)
    if fresh:
        if rc := deploy(folder, env, upgrade=False):
            return rc
        rc, folder = setup_chat(env, folder)
        if not deployed(folder):
            print(f"the setup chat ended with no kit deployed: run `vibecode --env {env}` here again to go on")
            return 0
        if env == "pi":  # its setup chat went on as the coordinator's role (pi-setup/index.ts): no second chat
            move_seat(folder, env, stamp())
            return rc
    else:
        if env != read_seat(folder)["env"] and (rc := hold(folder, False)):  # refused before any deploy
            return rc
        start_upgrade(folder, env)
    seat = read_seat(folder)
    if not fresh and env != seat["env"]:  # a running project: its coordinator moves, with the handover
        return switch(folder, env)
    if not fresh:
        warn_gaps(folder, env, moving=False)
    had = (folder / SEAT).is_file() and not new
    back = had and (claude_chat(folder, seat["session"]) if env == "claude" else not fresh)
    if not back and (env != seat["env"] or not had or env == "claude"):  # a fresh claude chat takes a new id
        move_seat(folder, env, stamp())
    return launch(env, folder, hop(folder, env), "", read_seat(folder)["session"], back)


def shim_dir(path: str, home: pathlib.Path) -> tuple:
    """(the shim's folder, PATH has it): `~/.local/bin` or `~/bin` when PATH has it, else the first writable PATH
    folder in `home` (not an app package's), else `~/.local/bin`, which a PATH line then adds."""
    key = lambda d: os.path.normcase(os.path.abspath(d))
    on = [pathlib.Path(d) for d in path.split(os.pathsep) if d and os.path.isdir(d) and os.access(d, os.W_OK)]
    for want in (home / ".local" / "bin", home / "bin"):
        if key(want) in map(key, on):
            return want, True
    mine = [d for d in on if key(d).startswith(key(home) + os.sep) and "WindowsApps" not in d.parts]
    return (mine[0], True) if mine else (home / ".local" / "bin", False)


def install(home=None, path=None) -> int:
    """Writes the `vibecode` shim: a fresh terminal then runs `vibecode` in any folder, and `git pull` in the clone
    upgrades what it runs. Refuses to overwrite a file that is not a vibecode shim."""
    home = pathlib.Path(home or pathlib.Path.home())
    folder, on_path = shim_dir(os.environ.get("PATH", "") if path is None else path, home)
    bin_dir = where.TOP / "bin"
    nt = os.name == "nt"
    # Windows: cmd's `.cmd`, and an extensionless one for Git Bash, where Claude Code's shell finds no `.cmd` by its
    # bare name (the kit-pi-all-green Owner try: the coordinator's `vibecode update --check` said no `vibecode`)
    shims = ([("vibecode.cmd", f'@echo off\r\nrem vibecode shim\r\ncall "{bin_dir / "vibecode.cmd"}" %*\r\n'),
              ("vibecode", f'#!/bin/sh\n# vibecode shim\nexec "{(bin_dir / "vibecode.cmd").as_posix()}" "$@"\n')]
             if nt else [("vibecode", f'#!/bin/sh\n# vibecode shim\nexec "{bin_dir / "vibecode"}" "$@"\n')])
    for name, _ in shims:
        shim = folder / name
        if shim.is_file() and "vibecode shim" not in shim.read_text(encoding="utf-8", errors="replace"):
            print(f"{shim} is there and is no vibecode shim: left as it is", file=sys.stderr)
            return 1
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in shims:
        (folder / name).write_bytes(text.encode("utf-8"))
        if not name.endswith(".cmd"):
            (folder / name).chmod(0o755)
    shim = folder / shims[0][0]
    print(f"vibecode: {shim} runs {bin_dir}")
    print("open a new terminal, then type `vibecode` in any folder" if on_path else
          f"{folder} is not on PATH: add it (README, Start here), then open a new terminal")
    return 0


def update_notice() -> None:
    """The kit's daily update check (kit_update.notice) before a chat opens; quiet when it ran today."""
    try:
        module(HERE / "kit_update.py").notice()
    except (OSError, subprocess.SubprocessError) as e:
        print(f"kit: update check skipped: {e}")


def major(version) -> str | None:
    """`2` of `2.3.0` (or `v2.3.0`); None for anything else."""
    m = re.match(r"v?(\d+)\.", version.strip()) if isinstance(version, str) else None
    return m[1] if m else None


def kit_version() -> str:
    return (HERE / "VERSION").read_text(encoding="utf-8").strip()


def record(folder: pathlib.Path) -> dict | None:
    """The project's record as `deploy.py upgrade` reads it (an object with its answers); None when it is missing or
    unreadable: the upgrade then needs the answers file."""
    try:
        rec = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and isinstance(rec.get("answers"), dict) else None


def shown(cmd: list) -> str:
    """`cmd` as a line to paste in this OS's usual shell (projects.py)."""
    return projects().shown(cmd)


def start_upgrade(folder: pathlib.Path, env: str) -> None:
    """The upgrade before a start or a switch: applied when the record's version has the kit's major; across a major
    (either way), deploy.py's plan only (it writes nothing), then the one line that applies it; with no readable
    record, no plan (it needs the answers file), the line with `<answers.json>` in it. The chat opens either way, on
    the project's files as they are (the owner 2026-12-21: shows, asks before a jump)."""
    if no_older(folder):
        return
    rec, kit = record(folder), kit_version()
    have = rec.get("version") if rec and isinstance(rec.get("version"), str) else None
    if major(have) is not None and major(have) == major(kit):
        return upgrade(folder, env)
    cmd = deploy_cmd(folder, env, upgrade=True)
    if rec is None:
        cmd.insert(-1, "<answers.json>")
        print(f"STOP this project's kit version is unknown ({RECORD} is missing or unreadable), kit {kit}: nothing"
              " written, the chat opens on the files as they are. To upgrade, put the project's answers file (the one"
              f" its deploy took) for <answers.json> and run:\n  {shown(cmd)}")
        return
    r = run(cmd[:-1])
    print((r.stdout + r.stderr).rstrip())
    was = f"another major version than this project's ({have})" if have else "this project's kit version is unknown"
    print(f"STOP kit {kit}: {was}; nothing written, the chat opens on the files as they are. To apply the plan above,"
          f" run:\n  {shown(cmd)}")


def upgrade(folder: pathlib.Path, env: str) -> None:
    if rc := deploy(folder, env, upgrade=True):
        print(f"WARN the upgrade stopped (exit {rc}); opening the chat on what is there")


def main(argv: list) -> int:
    p = argparse.ArgumentParser(prog="vibecode", description=__doc__.split("\n")[0])
    p.add_argument("--env", choices=ENVS, metavar=OFFER, help="skip the questions: this folder")
    p.add_argument("--new", action="store_true", help="a new coordinator chat, not the seat's last one")
    sub = p.add_subparsers(dest="verb")
    sw = sub.add_parser("switch", help="bring a coordinator that worked in another tool over")
    sw.add_argument("env", choices=ENVS, metavar=OFFER)
    sw.add_argument("--wait", action="store_true", help="wait for running lanes, gates and suites, not refuse")
    sub.add_parser("status", help="the seat and the lanes each env hosts")
    sub.add_parser("update", help="the kit from GitHub and its copies outside projects: update --help")
    sub.add_parser("install", help="once: put `vibecode` on PATH (a shim in ~/.local/bin or a PATH folder of yours)")
    sub.add_parser("addons", help="the extras for this whole computer: list, install, remove")
    sub.add_parser("light", help="try it in a small project: one hidden card for each new chat there: light --help")
    if argv[:1] == ["light"]:
        return module(HERE.parent / "light/light.py").main(argv[1:])
    if argv[:1] == ["addons"]:
        return module(HERE / "addons.py").main(argv[1:])
    if argv[:1] == ["update"]:  # its own flags: kit_update.main
        return module(HERE / "kit_update.py").main(argv[1:], pathlib.Path.cwd().resolve())
    a = p.parse_args(argv)
    if a.verb == "install":
        return install()
    folder = pathlib.Path.cwd().resolve()
    if a.verb in ("switch", "status") and (core := projects().core_root(folder)):
        print(projects().core_says(core), file=sys.stderr)
        return 1
    if a.verb in ("switch", "status") and deployed(folder) and (rc := stranger(folder)):
        return rc
    if a.verb == "switch":
        if a.env == read_seat(folder)["env"]:
            print(f"the seat is {a.env} already" + ("" if (folder / SEAT).is_file() else " (the default)"))
            return 0
        if not version_of(a.env):
            print(f"{a.env} is missing; get it: {INSTALL[a.env]}", file=sys.stderr)
            return 1
        if rc := hold(folder, a.wait):
            return rc
        if deployed(folder):
            start_upgrade(folder, a.env)  # before its chat opens; across a major, a plan and its line only
        return switch(folder, a.env)
    if a.verb == "status":
        return status(folder)
    menus = None
    if not a.env and interactive():
        menus = art_menus(folder)
        if not (folder := pick_project(folder, menus=menus)):
            return 1
    update_notice()
    return start(folder, a.env, new=a.new)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
