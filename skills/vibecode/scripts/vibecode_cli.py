"""vibecode: open this folder's chat with the kit deployed and the coordinator ready.

Usage: vibecode [--env opencode|claude|pi]   (the shims in bin/ run this file; Python 3.10 or later)
- Asks the env (default: `.work/seat.json`'s, else the first installed: a CLI whose `--version` does not run is
  missing and is offered with its install line), deploys or upgrades the kit for it, launches its chat.
- A folder with no kit (no `tools/work/`): `deploy.py --install <folder>`, then the env's chat with `/vibecode` (the
  setup interview); when that chat ends with the kit deployed, the coordinator's chat opens.
- A deployed folder: `deploy.py upgrade <folder> --apply` (files you edited are kept), then the coordinator's chat.
- Another env than the seat's: `switch` below.
Usage: vibecode switch <env>   - writes `.work/seat-handover.md` (the checkpoint's state, running lanes, open pins, the
  ledger's last 20 lines), moves the seat in `.work/seat.json` (the old env stays `lane_host` while lanes it started
  run), launches the new env's coordinator with a first prompt that reads the handover. Lanes never move.
Usage: vibecode status         - the seat and the lanes each env hosts.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, datetime, json, os, pathlib, re, shutil, subprocess, uuid

ENVS = ("opencode", "claude", "pi")
INSTALL = {"opencode": "https://opencode.ai/docs/",  # kit README's Install block
           "claude": "https://code.claude.com/docs/en/setup",
           "pi": "npm install -g @mariozechner/pi-coding-agent (https://github.com/badlogic/pi-mono)"}
DEPLOY = pathlib.Path(__file__).resolve().parent / "deploy.py"
SEAT, HANDOVER = pathlib.Path(".work/seat.json"), pathlib.Path(".work/seat-handover.md")
NOW, LEDGER = pathlib.Path(".work/coordinator-now.md"), pathlib.Path(".work/coordinator.md")
LEDGER_TAIL = 20  # design.md "Switch while running"
LAYOUT = {  # env: (its role agents' folder, its commands' folder, its root context file); design.md "Per env"
    "opencode": (".opencode/agents", ".opencode/commands", "AGENTS.md"),
    "claude": (".claude/agents", ".claude/commands", "CLAUDE.md"),
    "pi": (None, ".pi/prompts", "AGENTS.md"),  # UNVERIFIED until the pi deploy lands: pi 0.73.1 has no agent files
}
SHOW = 8  # missing files named per env; the rest counted
PIN = re.compile(r"^📌 \[([a-z0-9._-]{1,40})\] (.*)$")


def run(cmd: list, cwd=None, capture=True) -> subprocess.CompletedProcess:
    """The one seam to the outside: every CLI check, deploy and launch goes through it (tests replace it). The exe is
    looked up first: npm's shims carry a file extension that a bare name does not start everywhere."""
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    if not capture:
        return subprocess.run(cmd, cwd=cwd)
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
    if (folder / SEAT).is_file():
        return read_seat(folder)["env"]
    return next((e for e in ENVS if have.get(e)), ENVS[0])


def ask_env(have: dict, default: str, ask=input) -> str | None:
    """A numbered pick; Enter takes the default. A missing env picked prints how to get it and returns None."""
    for i, env in enumerate(ENVS, 1):
        print(f"  {i}. {env:<9} {have[env] or 'missing: ' + INSTALL[env]}")
    answer = ask(f"Pick 1-{len(ENVS)} or a name [{default}]: ").strip().lower() or default
    env = ENVS[int(answer) - 1] if answer.isdigit() and 1 <= int(answer) <= len(ENVS) else answer
    if env not in ENVS:
        print(f"no env {answer!r}: one of {', '.join(ENVS)}", file=sys.stderr)
        return None
    if not have[env]:
        print(f"{env} is missing (`{env} --version` does not run); get it: {INSTALL[env]}", file=sys.stderr)
        return None
    return env


def deployed(folder: pathlib.Path) -> bool:
    """The kit is there: its record, or a pre-record deploy's tools/work/ (`deploy.py upgrade` names what it lacks)."""
    return (folder / "tools/work/kit.json").is_file() or (folder / "tools/work/roles.json").is_file()


def deploy_cmd(folder: pathlib.Path, env: str, upgrade: bool) -> list:
    """The deploy.py line for `env`; the one place `--env` goes. OpenCode is today's deploy, without the flag."""
    cmd = [sys.executable, "-I", "-X", "utf8", str(DEPLOY)]
    cmd += ["upgrade", str(folder), "--apply"] if upgrade else ["--install", str(folder)]
    return cmd + ([] if env == "opencode" else ["--env", env])


def deploy(folder: pathlib.Path, env: str, upgrade: bool) -> int:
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


def hop(folder: pathlib.Path) -> str:
    """The coordinator's command, as deploy.py's HAND-OFF picks it: solo (no lane brief) starts at the product lead."""
    return "/coordinator" if (folder / "docs/workflow/lane-brief.md").is_file() else "/product"


def launch_cmd(env: str, folder: pathlib.Path, command: str, prompt: str = "", session: str = "") -> tuple:
    """(argv, the line to print first) for `env`'s chat in `folder` starting at `command` (`/vibecode` or a role's)
    with an optional first prompt. Measured: claude 2.1.317 `--agent`, `--session-id <uuid>`, a positional prompt;
    OpenCode 2.4.1 has no agent start flag (`--prompt` unmeasured); pi 0.73.1 `pi [messages...]`, `.pi/prompts/`."""
    agent, text = command.lstrip("/"), " ".join(x for x in (command, prompt) if x)
    if env == "claude":
        role = ["--agent", agent] if (folder / ".claude/agents" / f"{agent}.md").is_file() else []
        sid = ["--session-id", session] if session else []
        return ["claude", *role, *sid, text], f"claude: starting as {agent or 'default'}"
    if env == "pi":
        if (folder / ".pi/prompts" / f"{agent}.md").is_file():
            return ["pi", text], f"pi: starting with {command}"
        return ["pi"], f"pi: no .pi/prompts/{agent}.md here; type: {text}"
    tab = f"press Tab to the `{agent}` agent, then " if agent != "vibecode" else ""
    return ["opencode", str(folder)], f"OpenCode: {tab}type: {text}"


def launch(env: str, folder: pathlib.Path, command: str, prompt: str = "", session: str = "") -> int:
    argv, line = launch_cmd(env, folder, command, prompt, session)
    print(line)
    return run(argv, cwd=str(folder), capture=False).returncode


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


def host_of(seat: dict, started) -> str:
    """A lane started before the seat moved stays with `lane_host`; later ones are the seat's."""
    since = since_of(seat)
    old = seat["lane_host"] and since and started and started < since
    return seat["lane_host"] if old else seat["env"]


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
    rows = [f"| `{b}` | `{p}` | {host_of(old, t)} | {t.isoformat(timespec='seconds') if t else '?'} |"
            for p, b, t in lanes(folder)]
    tail = ledger.splitlines()[-LEDGER_TAIL:]
    return "\n".join([
        f"# Seat handover: {old['env']} to {new_env}, {when}",
        "",
        f"You take the coordinator's seat from {old['env']} (session `{old['session'] or 'unknown'}`). Lanes never",
        "move: each runs on in the env that started it until it ends; merge its READY by reading",
        "`.work/<id>/report.md`.",
        f"Then read `{NOW.as_posix()}` whole (it wins over the docs).",
        "",
        "## Running lanes", "",
        *(["| Branch | Folder | Env | Started |", "|---|---|---|---|", *rows] if rows else ["none (no worktree)"]),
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
    host = next((h for h in (host_of(old, t) for _, _, t in lanes(folder)) if h != env), "")
    session = str(uuid.uuid4()) if env == "claude" else ""  # claude takes it at start; the others' beat writes theirs
    write_seat(folder, {"env": env, "session": session, "since": when, "lane_host": host})
    return old


def first_prompt() -> str:
    return (f"Then read `{HANDOVER.as_posix()}` first: you take the seat from another env; its lanes stay there "
            "until they end.")


def switch(folder: pathlib.Path, env: str) -> int:
    if not deployed(folder):
        print(f"no kit in {folder}: run `vibecode` here first", file=sys.stderr)
        return 2
    old, when = read_seat(folder), stamp()
    (folder / HANDOVER).parent.mkdir(parents=True, exist_ok=True)
    (folder / HANDOVER).write_text(handover_text(folder, old, env, when), encoding="utf-8")
    move_seat(folder, env, when)
    seat = read_seat(folder)
    if miss := lacks(folder)[env]:
        print("WARN " + gap_line(env, miss) + f" (the deploy for {env} did not write them)")
    print(f"seat: {old['env']} to {env}" + (f"; {seat['lane_host']} keeps hosting its lanes: leave it open"
                                           if seat["lane_host"] else "") + f"; handover: {HANDOVER.as_posix()}")
    return launch(env, folder, hop(folder), first_prompt(), seat["session"])


def status(folder: pathlib.Path) -> int:
    seat = read_seat(folder)
    print(f"seat: {seat['env']}" + (f" session {seat['session']}" if seat["session"] else "")
          + (f" since {seat['since']}" if seat["since"] else "") + ("" if (folder / SEAT).is_file() else
                                                                     " (no .work/seat.json: the default)"))
    found = lanes(folder)
    by = {}
    for p, b, t in found:
        by.setdefault(host_of(seat, t), []).append(f"{b} ({p})")
    for env in ENVS:
        if env in by or env in (seat["env"], seat["lane_host"]):
            role = "seat" if env == seat["env"] else "lane_host" if env == seat["lane_host"] else "lanes"
            mine = by.get(env, [])
            print(f"{env} [{role}]: {len(mine) or 'no'} lanes" + "".join(f"\n  {x}" for x in mine))
    if deployed(folder):
        for env, miss in lacks(folder).items():
            print(gap_line(env, miss) if miss else f"{env}: every agent, command and context file")
    return 0


def start(folder: pathlib.Path, env_flag: str | None, ask=input) -> int:
    have = {e: version_of(e) for e in ENVS}
    if not any(have.values()):
        print("no env runs here; get one:\n" + "\n".join(f"  {e}: {INSTALL[e]}" for e in ENVS), file=sys.stderr)
        return 1
    if env_flag:
        env = env_flag if have[env_flag] else None
        if not env:
            print(f"{env_flag} is missing; get it: {INSTALL[env_flag]}", file=sys.stderr)
    else:
        print(f"Which environment for {folder}?")
        env = ask_env(have, default_env(folder, have), ask)
    if not env:
        return 1
    fresh = not deployed(folder)
    if fresh:
        if rc := deploy(folder, env, upgrade=False):
            return rc
        launch(env, folder, "/vibecode")
        if not deployed(folder):
            print("the setup chat ended with no kit deployed: run `vibecode` here again to go on")
            return 0
    else:
        upgrade(folder, env)
    seat = read_seat(folder)
    if not fresh and env != seat["env"]:  # a running project: its coordinator moves, with the handover
        return switch(folder, env)
    if env != seat["env"] or not (folder / SEAT).is_file():
        move_seat(folder, env, stamp())
    return launch(env, folder, hop(folder), "", read_seat(folder)["session"])


def upgrade(folder: pathlib.Path, env: str) -> None:
    if rc := deploy(folder, env, upgrade=True):
        print(f"WARN the upgrade stopped (exit {rc}); opening the chat on what is there")


def main(argv: list) -> int:
    p = argparse.ArgumentParser(prog="vibecode", description=__doc__.split("\n")[0])
    p.add_argument("--env", choices=ENVS, help="skip the question")
    sub = p.add_subparsers(dest="verb")
    sw = sub.add_parser("switch", help="move the coordinator's seat to another env")
    sw.add_argument("env", choices=ENVS)
    sub.add_parser("status", help="the seat and the lanes each env hosts")
    a = p.parse_args(argv)
    folder = pathlib.Path.cwd().resolve()
    if a.verb == "switch":
        if a.env == read_seat(folder)["env"]:
            print(f"the seat is {a.env} already" + ("" if (folder / SEAT).is_file() else " (the default)"))
            return 0
        if not version_of(a.env):
            print(f"{a.env} is missing; get it: {INSTALL[a.env]}", file=sys.stderr)
            return 1
        if deployed(folder):
            upgrade(folder, a.env)  # the new env's agents and commands, before its chat opens
        return switch(folder, a.env)
    if a.verb == "status":
        return status(folder)
    return start(folder, a.env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
