"""The extras for this whole computer, outside every project: `vibecode addons`.

Usage: vibecode addons [list | install <name> | remove <name>]
- list: each one, is it in OpenCode's config folder, which version, what it does. "installed" says that its files are
  there: OpenCode loads them when it starts. `metrics` also says when it last ran.
- install: puts it there, or renews it as `vibecode update` does (copies.py: all of it or nothing, your changes kept).
  `metrics` also gets its timer, one for the computer: an OpenCode automation without a model, every 10 minutes.
- remove: moves it aside, never deletes; `metrics`: its timer goes too.
Your `opencode.jsonc` and `cli.json` are never edited: a line they need is printed.
Exit: 0 done; 1 nothing done, said why; 2 wrong call.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import hashlib, importlib.util, json, os, pathlib, re, shlex, subprocess

_spec = importlib.util.spec_from_file_location("where", pathlib.Path(__file__).with_name("home.py"))
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)
copies = where.load("copies")

ADDONS = {  # name: (its place in machine/ and in the config folder, what it does, what is left to do by hand)
    "news": ("plugins/news", "/todo: what waits on you, as a list with a count in the footer", ""),
    "now": ("plugins/now", "a pop-up by the command NAME in its tui.js: what waits on you, the links you were given, which chats work, wait or are quiet, live, without a model", ""),
    "pacer": ("plugins/pacer", "/pacer: the limits, and wake-ups of a busy chat go out as one call", "off until you type `/pacer`"),
    "prompt-polish": ("plugins/prompt-polish", "/polish: typos fixed and translated before the main model reads it",
                      "set POLISH_MODEL and ONLY_PROVIDERS at the top of its index.js"),
    "ctxpick": ("tui-plugins/ctxpick", "/ctxpick: keep or drop parts after a chat was shortened", ""),
    "coordinator": ("agents/coordinator.md", "a coordinator in any folder (Tab), also where no kit is", ""),
    "metrics": ("scripts/metrics", "the numbers for the charts, every 10 minutes, without a model", ""),
}
BY_OTHER_NAMES = {"todo": "news", "pins": "news", "polish": "prompt-polish", "limits": "pacer", "charts": "metrics"}
AUTO, TIMER, EVERY = "/api/experimental/automation", "vibecode metrics", "10 minutes"


class Refused(Exception):
    """Why nothing was done."""


def run(cmd: list, env=None) -> subprocess.CompletedProcess:
    """The one seam to OpenCode."""
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, env=env)


def api(method: str, path: str, body=None):
    try:
        oc_cli = where.load("oc_cli")
        cmd, env = oc_cli.api(exe) if (exe := oc_cli.opencode()) else ([], None)
    except SystemExit as e:
        raise Refused(str(e)) from None
    if not exe or exe.lower().endswith((".cmd", ".bat")):  # a batch file would lose the quotes of the body
        raise Refused(f"no OpenCode program to ask on PATH ({exe or 'none'})")
    try:
        done = run([*cmd, method, path, *([] if body is None else ["-d", json.dumps(body)])], env)
        out = json.loads(done.stdout.strip() or "{}")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise Refused(f"OpenCode does not answer: {e}") from None
    if done.returncode or not isinstance(out, dict) or "_tag" in out or "error" in out:  # an error may exit 0
        raise Refused(f"OpenCode does not take it: {(done.stdout + done.stderr).strip()[:300]}")
    return out.get("data")


def timers() -> list:
    """Every timer that runs a metrics.py, the owner's own too: a second one would count twice."""
    return [a for a in api("GET", AUTO) or [] if "metrics.py" in str((a.get("action") or {}).get("command"))]


def data_folder() -> pathlib.Path:
    """metrics.py's own."""
    xdg = pathlib.Path(os.environ.get("XDG_DATA_HOME") or "")
    return pathlib.Path(os.environ.get("METRICS_DATA") or
                        (xdg if xdg.root else pathlib.Path.home() / ".local" / "share") / "metrics")


def timer_on(config: pathlib.Path) -> str:
    call = [sys.executable, "-I", "-X", "utf8", str(config / "scripts/metrics/metrics.py"), "--page", str(data_folder() / "metrics.md")]
    line = shlex.join(call)
    if os.name == "nt":  # as `_line` of core/engine/opencode.py: PowerShell and Git's bash both read it
        call = [x.replace("\\", "/") for x in call]
        line = "& " + " ".join("'" + x.replace("'", "''") + "'" for x in call)
        if not re.search('[$`"\u201c-\u201f]', line):
            plain = re.fullmatch(r"[\w./:-]+", call[0], re.A)
            line = " ".join([call[0], *(f'"{x}"' for x in call[1:])]) if plain else f'powershell -NoProfile -NonInteractive -Command "{line}"'
    if there := timers():
        if there[0].get("name") == TIMER and (there[0].get("action") or {}).get("command") != line:
            api("PATCH", f"{AUTO}/{there[0]['id']}", {"action": {"type": "shell", "command": line}})
            return "its timer is there already, with an older line: that one is renewed"
        return f"its timer is there already (`{there[0].get('name')}`): left as it is"
    sid = "ses_kit" + hashlib.sha256(f"{config.as_posix()}|metrics".encode()).hexdigest()[:24]
    api("POST", "/api/session", {"id": sid, "title": TIMER, "location": {"directory": str(config)},
                                 "metadata": {"kit": {"role": "timer"}},
                                 "permissions": [{"action": "shell", "resource": "*", "effect": "allow"}]})
    api("PATCH", f"/api/session/{sid}", {"archived": True})  # an automation lives in a session; so it stays out of the list
    api("POST", AUTO, {"name": TIMER, "sessionID": sid, "trigger": {"type": "every", "every": EVERY},
                       "action": {"type": "shell", "command": line}})
    return f"its timer runs it every 10 minutes while OpenCode runs; the page: {data_folder() / 'metrics.md'}"


def timer_off() -> str:
    gone, his = 0, []
    for one in timers():
        if one.get("name") == TIMER:
            api("DELETE", f"{AUTO}/{one['id']}")
            gone += 1
        else:
            his.append(str(one.get("name")))
    return (f"its timer is {'gone' if gone else 'not there'}"
            + (f"; not made by this command and still on: {', '.join(his)}" if his else ""))


def last_run() -> str:
    try:
        return "last ran " + (data_folder() / "metrics.log").read_text(encoding="utf-8").splitlines()[-1][:16]
    except (OSError, IndexError):
        return "never ran"


def listed(config: pathlib.Path, name: str) -> tuple:
    """Of `cli.json`: is the add-on's place in it, and the other folder it loads the add-on from. A file this cannot read: neither."""
    try:
        every = [p for p in json.loads((config / "cli.json").read_text(encoding="utf-8-sig")).get("plugins") or [] if isinstance(p, str)]
    except (OSError, ValueError, AttributeError, TypeError):
        return False, ""
    at = lambda p: os.path.normcase(os.path.realpath(config / os.path.expanduser(p)))
    others = [p for p in every if at(p) != at(ADDONS[name][0])]
    return len(others) < len(every), next((p for p in others if pathlib.PurePath(p.rstrip("/\\")).name == name), "")


def version(clone, commit="HEAD") -> str:
    return next((v[0] for p in ("machine/command/VERSION", "skills/vibecode/VERSION")
                 if (v := copies.lines(clone, "show", f"{commit}:{p}"))), "?")


def state(clone, config: pathlib.Path, name: str) -> str:
    """What is installed under this name, in words."""
    place = ADDONS[name][0]
    root, (_, other) = config / place, listed(config, name)
    if not os.path.lexists(root):
        return f"OpenCode loads yours, from {other}" if other else "not installed"
    if copies.his_link(root):
        return f"yours: a link to {os.path.realpath(root)}"
    if not copies.tracked(clone, f"machine/{place}"):
        return "installed; which version, only a clone can say"
    rows = copies.plan(clone, f"machine/{place}", root)
    if mine := copies.changed(root, rows):
        return f"installed; {copies.CHANGED} {mine}"
    if not [r for r in rows if r[0] != "EDITED"]:
        return f"installed, the newest ({version(clone)})"
    hist, came = copies.history(clone, f"machine/{place}"), []
    for f in [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file()]:
        blobs = hist.get("" if f == root else f.relative_to(root).as_posix(), {})
        came += [c[-1] for blob in copies.start.blobs(f.read_bytes()) if (c := blobs.get(blob))]
    if not came:
        return "installed, an older one"
    commit, date = max(came, key=lambda c: c[1])
    return f"installed, an older one ({version(clone, commit)}, {date}): `vibecode addons install {name}`"


def show(clone, config: pathlib.Path) -> int:
    print(f"In {config.as_posix()}:")
    for name, (_, does, _) in ADDONS.items():
        now = state(clone, config, name)
        print(f"  {name:<14} {now}" + (f"; {last_run()}" if name == "metrics" else "") + f"\n  {'':<14} {does}")
    print("\"installed\" says that the files are there; OpenCode loads them when it starts.\n"
          f"By hand, if you want them: {(where.TOP / 'machine/reply-style.md').as_posix()} (how every chat answers you) and\n"
          f"{(where.TOP / 'machine/opencode.snippet.jsonc').as_posix()} (when a chat is shortened).")
    return 0


def install(clone, config: pathlib.Path, name: str) -> int:
    place, _, by_hand = ADDONS[name]
    root, src = config / place, clone / "machine" / place
    here, other = listed(config, name)
    if other:
        raise Refused(f"OpenCode loads {name} from {other} already, and would then have it twice")
    if not os.path.lexists(root):
        with copies.alone(config):
            why = copies.switch(config, root, lambda new: copies.fresh(src, new))
        said = f"installed in {root.as_posix()}"
    elif copies.tracked(clone, f"machine/{place}"):
        rows, why = copies.renew(clone, config, root, ((f"machine/{place}", ""),), True)
        said = f"{root.as_posix()}: " + ("renewed" if any(r[0] != "EDITED" for r in rows) else "the newest already")
    else:
        why, said = "", f"{root.as_posix()} is there already; only a clone can say whether it is the newest"
    if why:
        raise Refused(f"{root.as_posix()} stays as it is: {why}")
    print(f"{name}: {said}")
    if name == "ctxpick" and not here:
        print(f"add to \"plugins\" in {(config / 'cli.json').as_posix()} (never edited for you): {json.dumps(root.as_posix())}")
    if by_hand:
        print(by_hand)
    if name == "metrics":
        try:
            print(timer_on(config))
        except Refused as e:
            print(f"but its timer is not set: {e}\nstart OpenCode, then `vibecode addons install metrics` again", file=sys.stderr)
            return 1
    else:
        print("restart OpenCode, then its window, to load it")
    return 0


def remove(config: pathlib.Path, name: str) -> int:
    root, (here, other) = config / ADDONS[name][0], listed(config, name)
    if not os.path.lexists(root):
        raise Refused(f"{name} is not installed" + (f"; OpenCode loads yours, from {other}" if other else ""))
    if copies.his_link(root):
        raise Refused(f"{root.as_posix()} is a link to {os.path.realpath(root)}, which is yours: take the link away yourself")
    if name == "metrics":
        print(timer_off())  # first: a timer without its program fails every 10 minutes
    if name == "ctxpick" and here:
        print(f"take its line out of \"plugins\" in {(config / 'cli.json').as_posix()} (never edited for you)")
    with copies.alone(config):
        try:
            to = copies.aside(config, root)
        except OSError as e:
            raise Refused(f"{name} is in use ({e.strerror}): end OpenCode, then the same again") from None
    print(f"{name}: moved to {to.as_posix()}; moving it back brings it back. Restart OpenCode, then its window")
    return 0


def main(argv: list, config=None) -> int:
    act, rest = (argv[0], argv[1:]) if argv else ("list", [])
    config, name = pathlib.Path(config or where.config()), BY_OTHER_NAMES.get(*rest[:1] * 2) if len(rest) == 1 else None
    if act in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if act == "list" and not rest:
        return show(where.TOP, config)
    if act not in ("install", "remove") or name not in ADDONS:
        print(f"usage: vibecode addons [list | install <name> | remove <name>]; names: {', '.join(ADDONS)}", file=sys.stderr)
        return 2
    try:
        print("".join(f"{line}\n" for line in copies.put_back(config)), end="")
        return install(where.TOP, config, name) if act == "install" else remove(config, name)
    except (Refused, OSError) as e:
        print(f"nothing done: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
