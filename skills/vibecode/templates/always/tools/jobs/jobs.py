"""The machine's background jobs from the checked-in manifest `tools/jobs/jobs.json`, as opencode automations.
Python only, so Windows and macOS run the same commands.

python3 -I -X utf8 tools/jobs/jobs.py list               each job and the command its automation runs
python3 -I -X utf8 tools/jobs/jobs.py sync [--apply]     what to create, replace or delete so the live `<prefix>*`
    automations (jobs.json `prefix`) match the manifest; without --apply it only prints the `opencode api` calls.
    With --apply it makes them through the server's `experimental.automation.create` / `.delete` (`opencode api`, the
    background service), then runs once each job it created with no beat yet (`first run: ...`; the dry run prints
    that line only). Every job belongs to the `<prefix>jobs` session: no model runs in it, it may run only the jobs'
    commands, and it is found or created here. A shell or code automation needs a session and pauses when that session
    is removed, so a job created in a coordinator session dies with it; never create one in-session.
python3 -I -X utf8 tools/jobs/jobs.py run <job>          runs one job now (what the automation calls); an exit code
    in the job's `alert_exit` (jobs.json; role-telemetry's 1: a NEW flag) prints an ALERT line and exits 0, so the
    automation reads as fired, not failed; any other non-zero exit is passed on. An ALERT is also appended to the
    main tree's `.work/jobs/alerts.md` (the coordinator's start read) and, with the team tools, pushed to the
    coordinator session (`tools/work/coord-beat.py`'s rule) as a one-shot prompt automation; a `"push": false` job
    only pins. A quiet run sends nothing, so it costs no model tokens. With the team tools each run also beats
    `tools/work/alive.py`'s heartbeat.

Run `sync` from the checkout the jobs should run from (the main tree, or the worktree that holds `main`):
its path goes into each command. The outputs go to the main tree's `.work` (`{work}`).

jobs.json's `prefix` "auto" is `<folder>-<6 hex of its path>:` (prefix_of), so two projects of one name never share
automations. Every `sync` also deletes a kit job's automation whose folder is gone (`stale`). A pi seat (this checkout
has `.pi/extensions/jobs.ts`) runs the jobs in its coordinator's pi chat instead: `sync` deletes this project's
automations and makes none, and an ALERT goes into `.work/pi-inbox/` (the owner's pi try 2026-12-18: `sync --apply` made
4 machine-wide `demo:*` automations that outlived the project).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MANIFEST = HERE / "jobs.json"
ALERTS = "jobs/alerts.md"  # under the main tree's .work
BEATS = pathlib.Path("watch") / "alive"  # alive.py's ALIVE, under the main tree's .work
MIN_OPENCODE = "2.4.1"  # the first with `opencode api` and experimental.automation.create; README Install names it
UPDATE_OPENCODE = "curl -fsSL https://opencode.ai/v2/install | bash"  # OpenCode's README, its installer
CHECKED = []  # the `opencode` whose version passed: checked once per run
sys.path.insert(0, str(ROOT / "tools" / "work"))  # `python3 -I` leaves it off
import oc_cli  # noqa: E402
from role_data import main_work  # noqa: E402  (the one reading of "the main tree's .work")
try:
    import alive  # noqa: E402  (each run's heartbeat; the team tools' file, so a solo deploy has none)
except ImportError:
    alive = None


def load(path=MANIFEST):
    man = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return {**man, "prefix": prefix_of(man["prefix"], pathlib.Path(path).resolve().parents[2])}


def prefix_of(prefix, root):
    """`auto`: the folder's name and the first 6 hex of its path's sha256 (lower-cased, `/`), e.g. `demo-3fa2c1:`."""
    if prefix != "auto":
        return prefix
    path = str(pathlib.Path(root).resolve()).replace("\\", "/").lower()
    name = re.sub(r"[^a-z0-9.-]+", "-", pathlib.Path(root).resolve().name.lower()).strip("-") or "project"
    return f"{name}-{hashlib.sha256(path.encode('utf-8')).hexdigest()[:6]}:"


def pi_seat(root=ROOT):
    """A pi seat runs the jobs in its coordinator's chat (`.pi/extensions/jobs.ts`), never as OpenCode automations."""
    return (pathlib.Path(root) / ".pi" / "extensions" / "jobs.ts").is_file()


def session_title(prefix):
    return prefix + "jobs"


def alert_prefix(prefix):
    """The one-shot pushes' names: outside the manifest's prefix, so a sync never deletes a pending push."""
    return prefix.rstrip(":") + "-alert:"


def jobs_here(man, platform=sys.platform):
    """The jobs for this platform whose script this checkout has (a solo deploy has no team script)."""
    return [j for j in man["jobs"] if (not j.get("os") or platform in j["os"]) and (ROOT / j["run"][0]).is_file()]


def quoted(path, platform=sys.platform):
    p = str(path).replace("\\", "/")
    if " " not in p:
        return p
    return f'& "{p}"' if platform == "win32" else f'"{p}"'


def quoted_arg(path):
    p = str(path).replace("\\", "/")
    return f'"{p}"' if " " in p else p


def command(job, root=ROOT, python=None, platform=sys.platform):
    py = quoted(python or sys.executable, platform)
    return f"{py} -I -X utf8 {quoted_arg(root / 'tools' / 'jobs' / 'jobs.py')} run {job['name']}"


def desired(man, root=ROOT, python=None, platform=sys.platform, session=None):
    want = {man["prefix"] + j["name"]: {"name": man["prefix"] + j["name"], "trigger": {"type": "every", "every": j["every"]},
                                        "action": {"type": "shell", "command": command(j, root, python, platform)},
                                        "directory": str(root).replace("\\", "/")}
            for j in jobs_here(man, platform)}
    for body in want.values():
        if session:
            body["sessionID"] = session
    return want


def session_body(commands, prefix):
    """The jobs' own session: everything denied but the jobs' exact commands, so it can never run a model's tools."""
    return {"title": session_title(prefix), "permissions": [{"action": "*", "resource": "*", "effect": "deny"}] +
            [{"action": "shell", "resource": c, "effect": "allow"} for c in sorted(commands)]}


def find_session(sessions, body):
    """The newest jobs session allowed exactly these commands (sessions come newest first); None: make one."""
    return next((s["id"] for s in sessions if s.get("title") == body["title"] and s.get("permissions") == body["permissions"]),
                None)


def plan(want, live, prefix):
    """(create, delete): bodies to create, ids to delete; a changed job, or one in another session, is a delete plus a
    create; a fired push and the twin a half-done apply left are deleted."""
    create, delete = [], []
    ours = {}
    for a in live:
        if a.get("name", "").startswith(prefix) and a.get("status") != "done":
            ours.setdefault(a["name"], []).append(a)
    for name, body in want.items():
        same = [a for a in ours.get(name, []) if a.get("trigger", {}).get("every") == body["trigger"]["every"] and
                a.get("action", {}).get("command") == body["action"]["command"] and a.get("sessionID") == body.get("sessionID")]
        delete += [a["id"] for a in ours.get(name, []) if a is not (same or [None])[0]]
        if not same:
            create.append(body)
    delete += [a["id"] for n, have in ours.items() if n not in want for a in have]
    delete += [a["id"] for a in live if a.get("name", "").startswith(alert_prefix(prefix)) and a.get("status") == "done"]
    return create, delete + [i for i in stale(live) if i not in delete]


KIT_JOB = re.compile(r'-I -X utf8 "?(?P<root>.+?)/tools/jobs/jobs\.py"? run [\w.-]+')


def stale(live):
    """The ids of kit jobs' automations (`<python> -I -X utf8 <root>/tools/jobs/jobs.py run <job>`, in `<root>`) whose
    folder is gone: a deleted project's jobs, any prefix. Another tool's automation is never touched."""
    out = []
    for a in live:
        found = KIT_JOB.search(str((a.get("action") or {}).get("command", "")))
        folder = str(a.get("directory") or "")
        if found and folder and found["root"].rstrip("/") == folder.rstrip("/") and not pathlib.Path(folder).is_dir():
            out.append(a["id"])
    return out


def opencode():
    exe = oc_cli.which()  # refused when of another major line than the server
    if exe and exe.lower().endswith(".cmd"):  # npm's shim: call the binary, so a JSON body keeps its quotes
        real = pathlib.Path(exe).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        exe = str(real) if real.is_file() else exe
    return exe


class OldOpenCode(SystemExit):
    """`opencode` is older than MIN_OPENCODE or its version is unreadable: one line, never its help text."""


def too_old(exe):
    """None when `exe --version` is MIN_OPENCODE or later (its first three numbers: `v2.4.1`, `2.5.0-beta.1`), else
    the line that stops: the version found or `unreadable`, the minimum, the update command. A copy stands in the
    skill's `scripts/kit_install.py` (a deployed tool cannot import it); a kit test keeps the minimums equal."""
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=30)
        found = re.search(r"(\d+)\.(\d+)\.(\d+)", out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        found = None
    if found and tuple(map(int, found.groups())) >= tuple(map(int, MIN_OPENCODE.split("."))):
        return None
    return (f"found OpenCode {found.group(0) if found else 'unreadable'}, the kit needs {MIN_OPENCODE} or later;"
            f" update it: {UPDATE_OPENCODE}")


def api(*args):
    exe = opencode()
    if not exe:
        raise SystemExit("jobs: no `opencode` on PATH; run the printed calls where it is")
    if exe not in CHECKED:
        line = too_old(exe)
        if line:
            raise OldOpenCode(f"jobs: {line}")
        CHECKED.append(exe)
    out = subprocess.run([exe, "api", *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if out.returncode:
        raise SystemExit(f"jobs: opencode api {args[0]}: {(out.stderr or out.stdout).strip()[:300]}")
    return out.stdout


def data(text):
    return json.JSONDecoder().raw_decode(text[text.find("{"):])[0].get("data", [])


def live_automations():
    return data(api("experimental.automation.list"))


def jobs_session(commands, apply, prefix):
    """The jobs session's id: the live one allowed exactly `commands`, else a new one (`--apply`), else a placeholder
    for the dry run."""
    body = session_body(commands, prefix)
    try:
        found = find_session(data(api("session.list", "--param", f"search={body['title']}", "--param", "limit=20")), body)
    except SystemExit as e:
        if apply:  # a blind create would start one more jobs session per apply
            raise SystemExit(f"{e}\njobs: refusing --apply without the live sessions") from None
        if not isinstance(e, OldOpenCode):  # sync() printed an old OpenCode's line already
            print(f"{e} -> treating the jobs session as missing")
        found = None
    if found:
        return found
    print(f"session: {body['title']} holds the background jobs only: no model runs in it, it is no second coordinator")
    print(f"session: opencode api session.create -d '{json.dumps(body)}'")
    return data(api("session.create", "-d", json.dumps(body)))["id"] if apply else f"<the new {body['title']} session>"


def sync(man, apply, root=ROOT, work=None):
    """The plan's calls (made with `apply`), then each job it creates with no beat yet in `<work>/watch/alive/` run
    once, so none waits a whole interval for its first run (a dry run prints its `first run:` line); the first failed
    run's exit code, else 0."""
    if "{{" in man["prefix"]:
        raise SystemExit(f"jobs: {MANIFEST.name}'s prefix is still {man['prefix']!r}; set it to your project's name and "
                         "a colon (\"myapp:\"), the automations' names start with it")
    try:  # both lists before anything is made
        live = live_automations()
    except SystemExit as e:
        if pi_seat(root):  # nothing of OpenCode's to clean
            print(f"{e} -> a pi seat: no automation to delete; the jobs run in the coordinator's pi chat")
            return 0
        if apply:  # a blind create would run every job twice; an old OpenCode's line stands alone
            raise (e if isinstance(e, OldOpenCode) else SystemExit(f"{e}\njobs: refusing --apply without the live"
                                                                    " automations")) from None
        print(f"{e} -> treating every job as missing")
        live = []
    if pi_seat(root):
        print("jobs: a pi seat: the jobs run in the coordinator's pi chat (.pi/extensions/jobs.ts), as no automation")
        want = {}
    else:
        session = jobs_session([b["action"]["command"] for b in desired(man, root).values()], apply, man["prefix"])
        want = desired(man, root, session=session)
    create, delete = plan(want, live, man["prefix"])
    names = {a["id"]: a.get("name") for a in live}
    made = set()

    def retire(ids):
        for i in ids:
            print(f"delete: opencode api experimental.automation.delete --param automationID={i}")
            if apply:
                api("experimental.automation.delete", "--param", f"automationID={i}")

    for body in create:  # creates first: a refused one keeps every old job whose new copy doesn't exist yet
        print(f"create: opencode api experimental.automation.create -d '{json.dumps(body)}'")
        if apply:
            try:
                api("experimental.automation.create", "-d", json.dumps(body))
            except SystemExit:
                retire([i for i in delete if names.get(i) in made])  # a job made already must not run twice
                raise
        made.add(body["name"])
    retire(delete)
    if not create and not delete:
        print("jobs: the live automations match the manifest")
    elif not apply:
        print("jobs: dry run; --apply makes these calls")
    work, rc = pathlib.Path(work or main_work(root)), 0
    for name in [b["name"][len(man["prefix"]):] for b in create]:
        if not (work / BEATS / name).exists():  # a replaced job's beat holds; a new one has none
            print(f"first run: python3 -I -X utf8 {quoted_arg(root / 'tools' / 'jobs' / 'jobs.py')} run {name}")
            got = run(man, name, root, work) if apply else 0
            rc = rc or got
    return rc


def coordinator():
    """The live coordinator session by `tools/work/coord-beat.py`'s rule (no `--parent`: the id its last knowing beat
    wrote, else the newest "coordinator" title, each updated within 6 hours), or None; None too without the team
    tools' coord-beat.py."""
    path = ROOT / "tools" / "work" / "coord-beat.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("coord_beat", path)
    beat = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(beat)
    os.environ.pop("OPENCODE_SESSION_ID", None)  # the jobs session's own id is no coordinator
    return beat.pick_parent(None, beat.top_sessions(), beat.opencode_db(), beat.main_work())


def push_prompt(name, text, prefix=""):
    """A one-shot prompt automation to the coordinator (no session of its own, so nothing ties it to this one); the
    coordinator's id, or None when there is none or the server refuses."""
    try:
        sid = coordinator()
        if not sid:
            return None
        api("experimental.automation.create", "-d", json.dumps({
            "name": alert_prefix(prefix) + name, "trigger": {"type": "at", "at": "in 1 minute"},
            "action": {"type": "prompt", "prompt": text, "to": {"session": sid}}}))
        return sid
    except (SystemExit, OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"jobs: no push ({e})")
        return None


def pi_push(work):
    """A pi seat's push: the alert as a file in `<work>/pi-inbox/`, which `.pi/extensions/inbox.ts` sends into the
    coordinator's chat (a closed one gets it when it opens); the inbox's name, or None when it cannot be written."""
    def push(name, text):
        box = pathlib.Path(work) / "pi-inbox"
        try:
            box.mkdir(parents=True, exist_ok=True)
            (box / f"{int(time.time() * 1000)}-{name}.md").write_text(text, encoding="utf-8")
            return "pi-inbox"
        except OSError as e:
            print(f"jobs: no push ({e})")
            return None
    return push


def alert_part(text, cap=200):
    """One part of an ALERT line, pushed to a model: a secret-named env var's value masked, at most `cap` chars."""
    for key, val in os.environ.items():
        if len(val) >= 8 and any(w in key.upper() for w in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            text = text.replace(val, "***")
    return text if len(text) <= cap else text[:cap - 3] + "..."


def alarm(name, out, work, push, err="", code=1):
    """Pin the alert in `<work>/jobs/alerts.md` and push it to the coordinator (`push` None: a `"push": false` job, pin
    only); the push ends with the count of pins not marked done, so none is left unread. Returns the pinned line.
    A crash adds its exception's last line, and a line is never empty (a blank pin hides a crashing job)."""
    news = [line.strip() for line in out.splitlines() if "NEW" in line][:3] or out.strip().splitlines()[:1]
    news += err.strip().splitlines()[-1:] if "Traceback" in err or not news else []
    news = [alert_part(p) for p in news] or [f"exit {code}, no output: see its log"]
    pin = pathlib.Path(work) / ALERTS
    line = f"{time.strftime('%Y-%m-%d %H:%M')} ALERT {name}: {' | '.join(news)}"
    pin.parent.mkdir(parents=True, exist_ok=True)
    with pin.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    if push is None:
        print(f"ALERT {name}: pinned, not pushed (the job's push is false)")
        return line
    open_ = sum(" ALERT " in ln and not ln.startswith("done ") for ln in pin.read_text(encoding="utf-8").splitlines())
    to = push(name, f"[jobs] {line}\nPinned in {str(pin).replace(chr(92), '/')}; the job's full output is its log. Act on it, "
                    f"then mark the pin line done (`done ` before it). {open_} pins not marked done.")
    print(f"ALERT {name}: pinned; " + (f"pushed to {to[-8:]}" if to else "no coordinator session, pin only"))
    return line


def run(man, name, root=ROOT, work=None, push=None):
    job = next((j for j in man["jobs"] if j["name"] == name), None)
    if not job:
        raise SystemExit(f"jobs: no job {name!r} in {MANIFEST}")
    work = str(work or main_work(root)).replace("\\", "/")
    args = [a.replace("{work}", work).replace("{root}", str(root).replace("\\", "/")) for a in job["run"]]
    script = root / args[0]
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), *args[1:]], cwd=root, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    alert = job.get("alert_exit", [])
    if done.returncode in alert:
        print(f"ALERT {name}: exit {done.returncode} (see its log)")
        pusher = push or (pi_push(work) if pi_seat(root) else lambda n, text: push_prompt(n, text, man["prefix"]))
        alarm(name, done.stdout, work, pusher if job.get("push", True) else None, done.stderr or "", done.returncode)
    tail = (done.stdout.strip().splitlines() or [""])[:3] + (done.stderr.strip().splitlines()[-5:] if done.stderr else [])
    print("\n".join(tail))
    if alive:
        alive.beat(work, name)  # the scheduler ran it: alive.py reads a missing or stale beat as the job off
    return 0 if done.returncode in [0] + alert else done.returncode


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("list", "sync", "run"):
        print(__doc__)
        return 2
    man = load()
    if argv[0] == "list":
        for j in jobs_here(man):
            print(f"{man['prefix']}{j['name']}  every {j['every']}  {command(j)}")
        return 0
    if argv[0] == "sync":
        return sync(man, "--apply" in argv)
    if len(argv) < 2:
        raise SystemExit("jobs: run <job>")
    return run(man, argv[1])


if __name__ == "__main__":
    sys.exit(main())
