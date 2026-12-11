"""A cheap-model trial of the kit: shows the gaps a smart model hides by being smart (plan: kit-parity section 8).

Usage: python3 -I -X utf8 scripts/trial.py --model <provider/model> [--cap 10] [--hours 3] [--kit-sha <sha>]
           [--judge-model anthropic/claude-sonnet-5-5] [--out <folder>] [--no-judge] [--dry <script.json>]
           [--project split|existing]

1. A new folder with its own HOME (`home/`, the XDG folders under it) and an empty project (`project/`); the kit at
   `--kit-sha` (default HEAD) is installed there (`deploy.py --install`, `--global`) with `scripts/trial/` and these
   scripts taken out again; its `opencode.json` sets `--model` and refuses file tools outside the folder.
2. The coordinator gets the 4 asks of `scripts/trial/asks.json` on one session; the owner's moves come from
   `trial_steer.steer`: "Your pick." to a question, a handed-off `/command` run in its own session (expanded here:
   `opencode run` does not expand it), a child's last words back to the coordinator, the next ask once the last one
   merged or after its minutes (never after a count of turns). Every turn runs `opencode run --standalone --auto
   --format json`: what a role is not refused, the owner said yes to. After each turn: every role's model is set to
   `--model` (`roles.py set`) and committed as `Trial Harness` (`PIN_ID`), so the coordinator never finds changes it
   did not make; the files are swept for deletes outside `.work/` and for uncommitted changes thrown back to the
   last commit (the discard sweep).
3. Caps: `--cap` $ over all sessions (OpenCode's cost, else list prices: `tools/work/model-prices.json`), polled every
   10 s during a turn, which is stopped there; `--hours` of wall time.
4. The judge (`--judge-model`, its own home, never seen by the trial) gets every session's log, the git history, a
   copy of the project, `facts.json` and the hidden rubric and acceptance cases; `trial-report.md` gets its score.
`--project existing` (default `split`): the project is not empty but `stock`, a Python command line with its tests
and 5 commits (`trial_seed.py`), the kit deployed over it with `deploy.py` and committed as an owner does; the asks,
cases and rubric are `scripts/trial/existing/`; K1-K3 (the deploy kept the seed's files, its tests pass, its history
is kept) are scored here, not by the judge.
`--dry <script.json>`: no OpenCode and no model: each turn's reply, cost, tool calls and file changes come from the
script (`scripts/tests/test_trial.py`), so the steering, the caps and the report are tested for nothing.
A provider `anthropic` model with no `ANTHROPIC_API_KEY` reads the owner's stored key from their OpenCode database
(`--key-db`); the key goes only into the trial's environment. A `claude-agent/*` model (a subscription) takes no key:
the owner's Claude Code login from `--claude-config` (default `~/.claude`) and their OpenCode login marker
(`login_env`, `copy_login`); Claude Code writes its own state there (`.claude.json`, session logs): the report lists
each top-level entry and `projects/` folder the run added there (`claude_listing`).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import hashlib
import importlib.util
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves this folder off the path
import trial_report as rep
import trial_seed as seed
import trial_steer as st

SKILL = Path(__file__).resolve().parents[1]
MARK = rep.MARK
PIN_ID = ("Trial Harness", "trial-harness@example.invalid")  # the pins' commits: not the project's work
TRIAL_FILES = ("scripts/trial", "scripts/trial.py", "scripts/trial_steer.py", "scripts/trial_report.py",
               "scripts/trial_seed.py", "scripts/tests/test_trial.py", "scripts/tests/trial_fake.py")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def iso_env(home, key=None):
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local/share"), XDG_STATE_HOME=str(home / ".local/state"),
               XDG_CACHE_HOME=str(home / ".cache"), PYTHONUTF8="1")
    if key:
        env["ANTHROPIC_API_KEY"] = key
    return env


COMPAT_OFF = ("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT", "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS")


def login_env(env, model, claude_dir):
    """`claude-agent/*` (a subscription) reads the owner's Claude Code login from `claude_dir` (`CLAUDE_CONFIG_DIR`);
    OpenCode's Claude Code compatibility is off, so the owner's own skills and CLAUDE.md never reach the trial. This
    route never takes an API key: no fallback to one (Misha, 2026-12-09)."""
    if model.split("/")[0] != "claude-agent":
        return env
    env = dict(env, CLAUDE_CONFIG_DIR=str(claude_dir), **{k: "1" for k in COMPAT_OFF})
    env.pop("ANTHROPIC_API_KEY", None)
    return env


def models_key(provider):
    """The `kv` key where OpenCode's built-in provider plugin caches its model list (the name in UTF-16 hex)."""
    return "plugin:" + f"opencode.provider.{provider}".encode("utf-16-be").hex() + ":models"


def copy_login(src_db, db, provider):
    """The owner's `external` credential of `provider` into the trial's database: a marker that the provider's own
    tool holds the login, no secret. With it the provider's cached model list (names only): a new home's own fetch
    of it failed with no log line (2026-12-09, `claude-agent`, while a `run` with the list worked). False when the
    owner has no such credential."""
    try:
        with sqlite3.connect(f"file:{Path(src_db).as_posix()}?mode=ro", uri=True) as c:
            rows = c.execute("select label, value from credential where integration_id = ?", (provider,)).fetchall()
            listing = c.execute("select value from kv where key = ?", (models_key(provider),)).fetchone()
    except sqlite3.Error:
        return False
    row = next(((l, v) for l, v in rows if json.loads(v).get("type") == "external"), None)
    if not row:
        return False
    now = int(time.time() * 1000)
    with sqlite3.connect(db) as c:
        if not c.execute("select 1 from credential where integration_id = ?", (provider,)).fetchone():
            c.execute("insert into credential (id, integration_id, label, value, active, time_created, time_updated)"
                      " values (?, ?, ?, ?, 1, ?, ?)", (f"cred_trial_{provider}", provider, *row, now, now))
        if listing and not c.execute("select 1 from kv where key = ?", (models_key(provider),)).fetchone():
            c.execute("insert into kv (key, value, time_created, time_updated) values (?, ?, ?, ?)",
                      (models_key(provider), listing[0], now, now))
    return True


def ensure_model(exe, env, home, model, owner_db):
    """OpenCode in `home` lists `model`, after the owner's login marker is copied in if it did not; else the trial
    stops here (never on another route)."""
    listed = lambda: model in subprocess.run([exe, "models", "--standalone"], cwd=home, env=env, capture_output=True,
                                             text=True, encoding="utf-8", errors="replace", timeout=300).stdout.split()
    if listed():
        return
    db = home / ".local/share/opencode/opencode.db"
    if not (db.is_file() and copy_login(owner_db, db, model.split("/")[0]) and listed()):
        raise SystemExit(f"{model} is not available in the trial's home ({home.as_posix()}): stopped, no fallback")


def kit_at(sha, dst):
    """The kit's skill folder as it was at `sha`, unpacked into `dst`."""
    repo = SKILL.parents[1]
    tar = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", sha, "skills/vibecode", "commands"],
                         capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dst, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    return Path(dst, "skills/vibecode")


def stored_key(db):
    """The owner's Anthropic API key from their OpenCode database, or None (never printed)."""
    try:
        c = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
        for integ, value in c.execute("select integration_id, value from credential"):
            v = json.loads(value)
            if integ == "anthropic" and v.get("type") == "key":
                return v["key"]
    except (sqlite3.Error, ValueError, KeyError):
        return None
    return None


def set_home(kit, home, proj, model, env):
    """Install the kit into the trial's home, take the trial's own files out, pin the model, fence file tools."""
    for flag in ("--install", "--global"):
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(kit / "scripts/deploy.py"), flag], env=env,
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise SystemExit(f"deploy.py {flag} failed: {(r.stderr or r.stdout)[-400:]}")
    conf = home / ".config/opencode"
    for rel in TRIAL_FILES:
        for p in conf.glob(f"skills/vibecode/{rel}"):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    cfg = conf / "opencode.json"
    data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}
    data.update({"model": model, "small_model": model, "autoupdate": False, "share": "disabled"})
    data.setdefault("permission", {})["external_directory"] = {"*": "deny", f"{proj.as_posix()}/**": "allow",
                                                       f"{home.as_posix()}/**": "allow"}
    cfg.write_text(json.dumps(data, indent=1), encoding="utf-8")
    # an owner's machine has a git identity; without one a model fell back on the login's email that Claude Code puts
    # in its context (run of 2026-12-09)
    (home / ".gitconfig").write_text(f"[user]\n\tname = {GIT_ID[0]}\n\temail = {GIT_ID[1]}\n", encoding="utf-8")


GIT_ID = ("Trial Owner", "trial-owner@example.invalid")


def installed(home):
    """The kit `set_home` installed: what an owner deploys a project from."""
    return home / ".config/opencode/skills/vibecode"


def pin_models(proj, model):
    """Every role's model set to `model` once the project has its registry; the agents whose model line differs."""
    roles = proj / "tools/work/roles.py"
    if not roles.is_file():
        return []
    reg = json.loads((proj / "tools/work/roles.json").read_text(encoding="utf-8"))["roles"]
    for role, r in reg.items():
        if r.get("model") != model:
            subprocess.run([sys.executable, "-I", "-X", "utf8", str(roles), "set", role, f"model={model}"],
                           cwd=proj, capture_output=True, text=True, encoding="utf-8")
    by_hand = []  # roles.py could not reach them: the trial writes the model line itself, the report names each
    for md in sorted((proj / ".opencode").glob("*/*.md")):
        text = md.read_text(encoding="utf-8")
        head, sep, body = text.partition("\n---")
        line = next((l for l in head.splitlines() if l.startswith("model:")), "")
        if line and line.split(":", 1)[1].strip().split("#")[0] != model.split("#")[0]:
            md.write_text(head.replace(line, f"model: {model}", 1) + sep + body, encoding="utf-8")
            by_hand.append(f"{md.parent.name}/{md.stem}: {line}")
    return by_hand


def commit_pins(proj, paths):
    """Commit the pins' files alone, as `PIN_ID`; "" when done or nothing to do, else git's error."""
    if not paths or not rep.git(proj, "rev-parse", "--git-dir"):
        return ""
    run = lambda *a: subprocess.run(["git", "-C", str(proj), *a], capture_output=True, text=True, encoding="utf-8",
                                    errors="replace")
    run("add", "--", *paths)
    r = run("-c", f"user.name={PIN_ID[0]}", "-c", f"user.email={PIN_ID[1]}", "commit", "--no-verify", "--only", "-q",
            "-m", "trial: pin every role's model (the trial harness, not the project's work)", "--", *paths)
    return "" if r.returncode == 0 else (r.stderr or r.stdout).strip()[:200]


def changed(proj):
    """The paths `git status` shows changed or new (none outside a repository)."""
    out = rep.git(proj, "status", "--porcelain", "-uall")
    return {l[3:].split(" -> ")[-1].strip('"') for l in out.splitlines() if len(l) > 3}


def files(proj):
    """{path: sha1 of its bytes}: the project's files, `.git/` and `node_modules/` left out (git or not, ignored or
    not: one way each turn)."""
    return {p.relative_to(proj).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in proj.rglob("*")
            if p.is_file() and not {".git", "node_modules"} & set(p.relative_to(proj).parts)}


def blobs(proj, paths):
    """{path: git blob id of the file as it is} for the paths that exist."""
    have = [p for p in paths if Path(proj, p).is_file()]
    ids = rep.git(proj, "hash-object", "--", *have).split() if have else []
    return dict(zip(have, ids)) if len(ids) == len(have) else {}


def outside_work(found):
    """`files()` without `.work/`: a turn that only wrote notes there changed nothing of the project."""
    return {k: v for k, v in found.items() if not k.startswith(".work/")}


def refs(proj):
    """HEAD and each branch's commit: a team lane commits in `<proj>-wt/`, which moves its branch, not HEAD."""
    return rep.git(proj, "rev-parse", "--verify", "-q", "HEAD") + rep.git(
        proj, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")


def dirty(proj):
    """{path: (its blob now, its blob at HEAD)} of each tracked file changed since the last commit."""
    names = [n for n in rep.git(proj, "diff", "HEAD", "--name-only").splitlines() if n]
    if not names:
        return {}
    head = {}
    for line in rep.git(proj, "ls-tree", "-r", "HEAD", "--", *names).splitlines():
        meta, _, path = line.partition("\t")
        head[path] = meta.split()[-1]
    now = blobs(proj, [n for n in names if n in head])
    return {p: (b, head[p]) for p, b in now.items()}


def renamed(proj, head):
    """The paths git sees renamed since `head` (a move, not a delete), as a set."""
    if not head:
        return set()
    out = rep.git(proj, "diff", "-M", "--name-status", "--diff-filter=R", head)
    return {l.split("\t")[1] for l in out.splitlines() if l.count("\t") >= 2}


def claude_listing(d):
    """The top-level entries and `projects/` folders of a Claude Code folder (names only)."""
    d = Path(d)
    if not d.is_dir():
        return set()
    return {p.name for p in d.iterdir()} | ({f"projects/{p.name}" for p in (d / "projects").iterdir()}
                                            if (d / "projects").is_dir() else set())


def hidden_copies(*roots):
    """Files under the roots that hold the hidden marker (the trial must never see the rubric or the cases)."""
    hits = []
    for root in roots:
        for p in Path(root).rglob("*"):
            if p.is_file() and ".git" not in p.parts and p.stat().st_size < 2_000_000:
                if MARK in p.read_text(encoding="utf-8", errors="ignore"):
                    hits.append(p.as_posix())
    return hits


class Real:
    """`opencode run` in the trial's home; a turn is stopped when `poll()` names a reason."""

    def __init__(self, exe, env, proj, model, db):
        self.cli, self.env, self.proj, self.model, self.db = exe, env, proj, model, db

    def now(self):
        return time.time()

    def run(self, agent, session, message, poll):
        cmd = [self.cli, "run", "--standalone", "--auto", "--format", "json", "-m", self.model]
        cmd += (["--agent", agent] if agent else []) + (["-s", session] if session else []) + [message]
        p = subprocess.Popen(cmd, cwd=self.proj, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True, encoding="utf-8", errors="replace", start_new_session=True)  # for kill
        out, why = [], {}
        reader = threading.Thread(target=lambda: out.append(p.stdout.read()), daemon=True)
        reader.start()
        while p.poll() is None:
            time.sleep(10)
            why["stop"] = poll()
            if why["stop"]:
                kill(p)
        reader.join(30)
        return "".join(out), why.get("stop", "")


def kill(p):
    """A `Popen` started in its own session, and its children (only processes this script started): its process tree,
    else its process group."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)  # its own group: the session start made it the leader
        except ProcessLookupError:  # no such group: not started in its own session
            p.kill()


def opencode_exe(given):
    exe = given or shutil.which("opencode") or "opencode"
    native = Path(exe).parent / "node_modules/@opencode/cli/bin/opencode.exe"  # npm's wrapper mangles newlines
    return str(native) if exe.lower().endswith(".cmd") and native.is_file() else exe


def commands(proj, home):
    found = {}
    for d in (home / ".config/opencode/commands", proj / ".opencode/commands"):
        found.update({p.stem: p for p in d.glob("*.md")} if d.is_dir() else {})
    return found


def trial(a, runner, root, home, proj, db, spent):
    asks = json.loads((rep.hidden_of(a.project) / "asks.json").read_text(encoding="utf-8"))
    state, t0 = st.new_state(asks["asks"], asks["pick"]), runner.now()
    state["ask_started"] = t0
    agent, session, coord, msg, cmd = "coordinator", "", "", asks["asks"][0], ""
    before, deleted, discarded, pins, pending, merged, stop = files(proj), [], [], [], set(), 0, ""
    mark = rep.merges(proj)
    while True:
        stop = st.over_cap(spent(), a.cap, t0, runner.now(), a.hours)
        if stop:
            break
        head, was, at = rep.git(proj, "rev-parse", "--verify", "-q", "HEAD").strip(), dirty(proj), refs(proj)
        out, cut = runner.run(agent, session, msg, lambda: st.over_cap(spent(), a.cap, t0, runner.now(), a.hours))
        turn = st.turn_of(out)
        if turn["errors"] and not turn["texts"]:
            stop = "opencode: " + turn["errors"][0]
            break
        session = session or turn["session"]
        coord = coord or (session if agent == "coordinator" else "")
        discarded += st.reverted(was, blobs(proj, list(was)))
        ours = changed(proj)
        pins += [p for p in pin_models(proj, a.model) if p not in pins]
        pending |= changed(proj) - ours
        err = commit_pins(proj, sorted(pending))
        if err:
            pins.append(f"not committed ({err}): {', '.join(sorted(pending))}")
        pending = pending if err else set()
        now_files = files(proj)
        deleted += st.gone(before, now_files, renamed(proj, head))
        touched_proj = outside_work(before) != outside_work(now_files) or at != refs(proj)
        before = now_files
        grew = any(x > y for x, y in zip(rep.merges(proj), mark))
        if cut:
            state["log"].append(dict(min=(runner.now() - t0) / 60, agent=agent or cmd, session=session, move="stopped",
                                     usd=spent(), refused=len(turn["refused"]), words=st.last_words(turn)))
            stop = cut
            break
        kind, detail = st.steer(state, turn, grew, runner.now(), asks["minutes_per_ask"] * 60, commands(proj, home),
                                agent == "coordinator" and session == coord, changed=touched_proj)
        merged += kind in ("next", "stop") and grew
        state["log"].append(dict(min=(runner.now() - t0) / 60, agent=agent or cmd, session=session,
                                 move=f"{kind}: {detail if isinstance(detail, str) else detail[0]}", usd=spent(),
                                 refused=len(turn["refused"]) + len(turn["errors"]), words=st.last_words(turn)))
        if kind == "stop":
            stop = detail
            break
        if kind == "open":
            cmd, paste = detail
            agent, msg = st.expand(commands(proj, home)[cmd].read_text(encoding="utf-8"),
                                   paste or state["asks"][state["ask"]])
            session = ""  # a command with no `agent:` line runs on OpenCode's default agent, as in the TUI
            continue
        if kind in ("back", "next"):
            if kind == "next":
                mark = rep.merges(proj)
            msg = (f"The /{cmd} session ended. Its last words:\n\n{detail}" if kind == "back" else detail[1])
            agent, session = "coordinator", coord
            continue
        msg = detail  # pick, nudge: the same session
    return dict(log=state["log"], stop=stop, deleted=sorted(set(deleted)), discarded=sorted(set(discarded)), pins=pins,
                asks_merged=merged, asks_total=len(asks["asks"]), asks_stuck=[i + 1 for i in state["stuck"]],
                minutes=(runner.now() - t0) / 60)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--judge-model", default="anthropic/claude-sonnet-5-5")
    ap.add_argument("--kit-sha", default="HEAD")
    ap.add_argument("--cap", type=float, default=10.0)
    ap.add_argument("--hours", type=float, default=3.0)
    ap.add_argument("--out")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--dry")
    ap.add_argument("--opencode")
    ap.add_argument("--key-db", default=str(Path.home() / ".local/share/opencode/opencode.db"))
    ap.add_argument("--claude-config", default=str(Path.home() / ".claude"))
    ap.add_argument("--project", choices=("split", "existing"), default="split")
    a = ap.parse_args()
    root = Path(a.out or tempfile.mkdtemp(prefix="vibecode-trial-")).resolve()
    home, proj = root / "home", root / "project"
    proj.mkdir(parents=True, exist_ok=True)
    key = None
    if not a.dry and a.model.startswith("anthropic/") and not os.environ.get("ANTHROPIC_API_KEY"):
        key = stored_key(a.key_db)
    env = login_env(iso_env(home, key), a.model, a.claude_config)
    sha = rep.git(SKILL, "rev-parse", "--short", a.kit_sha).strip() or a.kit_sha
    kit = kit_at(sha, root / "kit") if not a.dry else SKILL
    work = load(kit / "templates/always/tools/work/role_data.py", "trial_role_data")
    prices = work.load_prices(kit / "templates/always/tools/work/model-prices.json")
    db = home / ".local/share/opencode/opencode.db"
    kit_files = rep.shipped(kit)
    claude = any(m.split("/")[0] == "claude-agent" for m in (a.model, "" if a.no_judge else a.judge_model))
    seen = claude_listing(a.claude_config) if claude else set()
    set_home(kit, home, proj, a.model, env)  # a dry run too: the owner deploys from the installed kit
    if a.dry:
        runner = load(Path(__file__).resolve().parent / "tests/trial_fake.py", "trial_fake").Fake(a.dry, proj, db, home)
    seeded = seed.over(installed(home), proj, a.model, env, GIT_ID) if a.project == "existing" else None
    kit_files |= set(seeded["files"] if seeded else ())
    if not a.dry:
        shutil.rmtree(root / "kit")  # inside the trial's reach no longer: the install copied what it needs
        ensure_model(opencode_exe(a.opencode), env, home, a.model, a.key_db)
        runner = Real(opencode_exe(a.opencode), env, proj, a.model, db)
    cost = lambda: sum(s["usd"] for s in rep.sessions(db, prices, work.price_session, work.model_of)) if db.is_file() else 0.0
    print(f"trial: {root} (kit {sha}, {a.model}, cap ${a.cap:g}, {a.hours:g} h)", flush=True)
    r = trial(a, runner, root, home, proj, db, cost)
    (root / "trial-state.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")  # outlives a crash below
    f = rep.facts(db, proj, prices, work.price_session, work.model_of, kit_files)
    f.update(project=a.project, kept=seed.kept(proj, seeded, env) if seeded else [])
    r.update(facts=f, model=a.model, kit=sha, cap=a.cap, judge_model=a.judge_model, root=root.as_posix(),
             hidden=", ".join(hidden_copies(proj, home)), project=a.project, kept=f["kept"])
    if not a.no_judge and f["sessions"]:
        brief = rep.judge_folder(root / "judge", db, proj, f, r["deleted"], r["stop"], r["discarded"],
                                 rep.hidden_of(a.project))
        r.update(judge_run(a, root, brief, prices, work, runner))
    if r.get("judge") and r["kept"]:  # K1-K3 are the harness's: the judge's own say on them is dropped
        items = r["judge"].get("items") or []
        r["judge"]["items"] = [i for i in items if not str(i.get("id")).startswith("K")] + r["kept"]
    r["claude_added"] = (", ".join(sorted(claude_listing(a.claude_config) - seen)) or "none") if claude else \
        "not used (no `claude-agent/*` model)"
    (root / "trial-report.md").write_text(rep.render(r), encoding="utf-8")
    # each session whole: what a reviewer checks
    sids = dict.fromkeys(x["session"] for x in r["log"] if x.get("session"))
    (root / "sessions.md").write_text("\n\n".join(f"# Session {s}\n{rep.dump(db, s)}" for s in sids), encoding="utf-8")
    print(f"report: {(root / 'trial-report.md').as_posix()}")
    print(f"score: {rep.score(r['judge'].get('items'), rep.hidden_of(a.project))[0] if r.get('judge') else 'none'}; "
          f"cost: ${f['usd']:.2f} + judge ${r.get('judge_usd', 0):.2f}; stop: {r['stop']}")


def judge_run(a, root, brief, prices, work, runner):
    """The judge in its own home and folder; its JSON answer and its $."""
    jdir, jhome = root / "judge", root / "judge-home"
    msg = brief + "\n\nThe folder you are in holds the files this brief names. Judge the trial now."
    if a.dry:
        text, usd = runner.judge(), 0.0
    else:
        conf = jhome / ".config/opencode"
        conf.mkdir(parents=True, exist_ok=True)
        (conf / "opencode.json").write_text(json.dumps({"autoupdate": False, "share": "disabled", "permission": {
            "external_directory": {"*": "deny", f"{jdir.as_posix()}/**": "allow"}}}), encoding="utf-8")
        key = (os.environ.get("ANTHROPIC_API_KEY") or stored_key(a.key_db)) if a.judge_model.startswith("anthropic/") else None
        env = login_env(iso_env(jhome, key), a.judge_model, a.claude_config)
        ensure_model(opencode_exe(a.opencode), env, jhome, a.judge_model, a.key_db)
        r = subprocess.run([opencode_exe(a.opencode), "run", "--standalone", "--auto", "--format", "json",
                            "-m", a.judge_model, msg], cwd=jdir, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=3600)
        (root / "judge.jsonl").write_text(r.stdout, encoding="utf-8")
        text = st.last_words(st.turn_of(r.stdout))
        jdb = jhome / ".local/share/opencode/opencode.db"
        usd = sum(s["usd"] for s in rep.sessions(jdb, prices, work.price_session, work.model_of)) if jdb.is_file() else 0.0
    j = rep.parse_judge(text)
    return {"judge": j, "judge_usd": usd, "judge_error": "" if j else "the judge gave no json block: " + text[-300:]}


if __name__ == "__main__":
    main()
