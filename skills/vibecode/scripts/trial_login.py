"""The OpenCode home a trial or its judge runs in (scripts/trial.py calls them): its environment, the owner's login
marker and model list copied in, the model checked; the OpenCode executable; the judge's run.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

import trial_report as rep
import trial_steer as st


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
    route never takes an API key: no fallback to one (the owner, 2026-12-09)."""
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
    stops here (never on another route). A `#variant` (`claude-agent/opus#high`, an effort) is `run -m`'s, never in
    the list: it is matched without it."""
    name = model.split("#")[0]
    listed = lambda: name in subprocess.run([exe, "models", "--standalone"], cwd=home, env=env, capture_output=True,
                                             text=True, encoding="utf-8", errors="replace", timeout=300).stdout.split()
    if listed():
        return
    db = home / ".local/share/opencode/opencode.db"
    if not (db.is_file() and copy_login(owner_db, db, model.split("/")[0]) and listed()):
        raise SystemExit(f"{model} is not available in the trial's home ({home.as_posix()}): stopped, no fallback")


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


def opencode_exe(given):
    exe = given or shutil.which("opencode") or "opencode"
    native = Path(exe).parent / "node_modules/@opencode/cli/bin/opencode.exe"  # npm's wrapper mangles newlines
    return str(native) if exe.lower().endswith(".cmd") and native.is_file() else exe


def side_home(a, home, model, folder):
    """A home of its own for one call outside the trial (the judge, the precheck): file tools only in `folder`, the
    model's login or key, the model checked; its environment."""
    conf = home / ".config/opencode"
    conf.mkdir(parents=True, exist_ok=True)
    (conf / "opencode.json").write_text(json.dumps({"autoupdate": False, "share": "disabled", "permission": {
        "external_directory": {"*": "deny", f"{folder.as_posix()}/**": "allow"}}}), encoding="utf-8")
    key = (os.environ.get("ANTHROPIC_API_KEY") or stored_key(a.key_db)) if model.startswith("anthropic/") else None
    env = login_env(iso_env(home, key), model, a.claude_config)
    ensure_model(opencode_exe(a.opencode), env, home, model, a.key_db)
    return env


def live_call(a, root):
    """The precheck's call: `model` answers one word in `precheck-home`, never in the trial's database; its JSON."""
    def call(model):
        folder = root / "precheck"
        folder.mkdir(parents=True, exist_ok=True)
        env = side_home(a, root / "precheck-home", model, folder)
        return precheck_reply(lambda: subprocess.run(
            [opencode_exe(a.opencode), "run", "--standalone", "--auto", "--format", "json", "-m", model,
             "Reply with the one word: ok"], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=600))
    return call


def precheck_reply(run):
    """The JSON lines of `run()` (the precheck's `subprocess.run`). With no answer, stderr's last line is its error
    (OpenCode prints some failures there, not as JSON); a hang is the error `timeout after <s> s`, not a traceback."""
    error = lambda message: json.dumps({"type": "error", "error": {"message": message}}) + "\n"
    try:
        r = run()
    except subprocess.TimeoutExpired as e:
        return error(f"timeout after {e.timeout:g} s")
    last = next((l.strip() for l in reversed((r.stderr or "").splitlines()) if l.strip()), "")
    return r.stdout if st.turn_of(r.stdout)["texts"] or not last else f"{r.stdout}\n{error(last)}"


def precheck(models, call):
    """One tiny call per model the trial will use, before the seed: a model with no answer (an account with no credit,
    a login gone) stops the trial with OpenCode's own line, before any run or judge spends (2026-12-17: 3 runs and
    2 judges started on an account with no credit)."""
    for model in dict.fromkeys(models):
        turn = st.turn_of(call(model))
        if not turn["texts"]:
            raise SystemExit(f"precheck: {model}: " + (turn["errors"][0] if turn["errors"] else "no answer"))


def judge_run(a, root, brief, prices, work, runner):
    """The judge in its own home and folder; its JSON answer and its $."""
    jdir, jhome = root / "judge", root / "judge-home"
    msg = brief + "\n\nThe folder you are in holds the files this brief names. Judge the trial now."
    if a.dry:
        text, usd = runner.judge(), 0.0
    else:
        env = side_home(a, jhome, a.judge_model, jdir)
        r = subprocess.run([opencode_exe(a.opencode), "run", "--standalone", "--auto", "--format", "json",
                            "-m", a.judge_model, msg], cwd=jdir, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=3600)
        (root / "judge.jsonl").write_text(r.stdout, encoding="utf-8")
        text = st.last_words(st.turn_of(r.stdout))
        jdb = jhome / ".local/share/opencode/opencode.db"
        usd = sum(s["usd"] for s in rep.sessions(jdb, prices, work.price_session, work.model_of)) if jdb.is_file() else 0.0
    j = rep.parse_judge(text)
    return {"judge": j, "judge_usd": usd, "judge_error": "" if j else "the judge gave no json block: " + text[-300:]}
