"""The provider switch: which provider's models the roles run on (`roles.py provider [<name> [<model>]]`).

roles.json holds the one switch, `provider` (missing = `opencode`: every role is a `subagent` spawn on its `model`),
and per role an optional `models` map, `{"<provider>": "<model id>"}`. A role with a model for the switched provider
runs on that provider's own CLI for the whole job (`tools/work/ext_lane.py`, builders only); every other role stays
on OpenCode. One adapter per CLI below carries what the launcher needs: its argv, its permission policy, its
sign-in check and whether the provider allows its subscription as a model proxy. The rule: an adapter runs the
provider's own CLI; never a model proxy unless the provider allows it (`model_proxy`).
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

DEFAULT = "opencode"
PACER = pathlib.Path.home() / ".config" / "opencode" / "plugins" / "pacer" / "pacer.py"  # the one limits reader
LANE = "python3 -I -X utf8 tools/work/ext_lane.py <id> --worktree <dir> --brief <file>"
DENY_GIT = ("push", "send-pack", "update-ref", "commit")  # a push without the word; `main`'s ref; the launcher commits
GIT = r"\bgit(\s+-C\s+\S+)?\s+"  # `git <verb>`, also `git -C <dir> <verb>`: the word elsewhere (a path, a grep) passes
SUFFIX = re.compile(r"-(none|low|medium|high|xhigh|max)$")  # an effort in the model id (`gemini-4-carbon-high`)

# A profile per model: what a lane on it may take and what a job costs. `steps`: the tool-step budget its prompt
# names; `brief_kb`: the largest brief the launcher hands it; `compact`: the fraction of `steps` one conversation
# runs before the lane writes a handoff and the launcher starts a fresh conversation from it (`parts`; no CLI here
# has a headless compaction key, `Agy.compact_source`, so a fresh context is the compaction), None: one conversation;
# `effort`: the effort a lane on it runs at (`Agy.run_as`: a suffixed id gets it as its suffix, never as `--effort`
# too), None: the id's own; `cost`: measured jobs, points of the 5-hour and weekly windows each used
# (`usage-before.json`, `usage-after.json`; every lane's own goes to `.work/<id>/cost.json`). `steps`, `brief_kb`
# and `compact` are first picks to calibrate from `cost`.
PROFILE = {"steps": 60, "brief_kb": 16, "compact": None, "effort": None, "cost": []}  # a model with no row
PROFILES = {
    # compact 0.5: the owner 2026-12-10, "compact sooner for gemini" (10.3M cache reads in one 20-minute job)
    "gemini-4-carbon-high": {"steps": 40, "brief_kb": 8, "compact": 0.5, "effort": None, "cost": [
        {"date": "2026-12-10", "job": "one small job, 20 min, at effort high", "5h": 45, "week": 11,
         "cache_reads": 10_300_000}]},
    "claude-opus-5-5-high": {"steps": 30, "brief_kb": 8, "compact": None, "effort": None, "cost": [
        {"date": "2026-12-10", "job": "7.5 min through agy, ended on a 429", "5h": 100, "week": 48,
         "input": 206_000, "cache_reads": 4_550_000}]},  # Google's whole "Claude and GPT" 5-hour pool
}


def profile(model):
    return {**PROFILE, **PROFILES.get(model, {})}


def parts(prof):
    """The step budget of each conversation a lane may run: `steps` cut by `compact` (40 at 0.5: [20, 20])."""
    steps, frac = prof["steps"], prof["compact"]
    if not frac or frac >= 1:
        return [steps]
    each = max(1, round(steps * frac))
    return [each] * (steps // each) + ([steps % each] if steps % each else [])


def profile_line(adapter, model):
    """`roles.py provider`'s line for the builder's model: its budget, its compaction on this CLI, its cost."""
    p, cut = profile(model), parts(profile(model))
    why = f" ({adapter.compact_source})" if adapter else ""
    compact = (f"a fresh conversation from the lane's handoff every {cut[0]} steps, up to {len(cut)}{why}"
               if len(cut) > 1 else f"none, one conversation{why}")
    run, flag = adapter.run_as(model) if adapter else (model, p["effort"])
    suffix = SUFFIX.search(run)
    effort = flag or (f"{suffix.group(1)} (the id's)" if suffix else "the CLI default")
    effort += f", runs as {run}" if run != model else ""
    cost = "; ".join(f"{c['job']}: 5h {c['5h']}%, week {c['week']}%" for c in p["cost"]) or "not measured"
    return (f"roles: {model} profile: {p['steps']} steps, brief up to {p['brief_kb']} KB, compaction {compact}, "
            f"effort {effort}; cost {cost}")


def venv(python):
    """The venv folder holding `python` (`<venv>/bin/python`, `<venv>/Scripts/python.exe`: `pyvenv.cfg` two levels
    up), else None: a python in no venv only runs."""
    root = pathlib.Path(python).parents[1] if python and len(pathlib.Path(python).parents) > 1 else None
    return root if root and (root / "pyvenv.cfg").is_file() else None


class Agy:
    """Google Antigravity's CLI, `agy -p` headless. Settings: `{"permissions": {"allow", "deny"}}`, Deny > Ask >
    Allow, so an allowed `git` still cannot `git push`. `--mode auto` never waits for a click: a refused action is
    soft-denied, named on stderr or in the reply, and the run still exits 0, so the verdict reads the JSON `status`."""
    name = "agy"
    model_proxy = False
    proxy_source = "Google's Antigravity FAQ: the subscription is for Google's own apps, not a third-party model proxy"
    fix_missing = "install Google Antigravity's CLI (`agy` on PATH), then run `agy` once and sign in"
    fix_signin = "run `agy` once and sign in (`agy usage --json` must say SUCCESS)"
    soft_deny = re.compile(r"denied|not allowed|requires approval|deny rule", re.I)
    deny_cmds = [
        r"command(regex:.*\bgit\b.*\b(" + "|".join(DENY_GIT) + r")\b.*)",
        r"command(regex:.*\bgit\b.*\bclean\b.*\s-[a-zA-Z]*[xX].*)",
        rf"command(regex:.*{GIT}(config|tag)\b.*)",  # the shared `.git/config`, tags
        rf"command(regex:.*{GIT}branch\b.*\s(-[a-zA-Z]*[dDfmM][a-zA-Z]*|--delete|--force|--move)\b.*)",  # other refs
        # an install into the shared node_modules the gate trusts (the launcher also watches its `SENTINELS`);
        # options may come first (`npm --prefix web install x`, the source project's gemini-sandbox review 2)
        r"command(regex:(?i).*\bnpm(\.cmd)?(\s+(--?(prefix|workspace|w|C)(\s+|=)\S+|-\S+))*\s+"
        r"(ci|i|in|install|add|uninstall|un|remove|rm|update|up|upgrade|link|ln)\b.*)",
        # every recursive delete: RE2 has no look-ahead to spare the worktree's own paths
        r"command(regex:(?i).*\b(rm|Remove-Item|ri|rmdir|rd|del|erase)\b.*(\s-[a-zA-Z]*[rR][a-zA-Z]*|\s-Recurse|\s/[sS])\b.*)",
        # an install into the venv the lane runs its tests with (`policy`'s `python`); `-m pip` and `uv pip` too
        r"command(regex:(?i).*\bpip[\d.]*(\.exe)?(\s+-\S+)*\s+(install|uninstall)\b.*)",
        # npx-guard, partial here: `--no` only. An `npx` whose first word is not `--no` may fetch a package;
        # `npx --no <any tool>` passes (it runs only what npx cached), as RE2 (no look-ahead) cannot name the tool
        # the OpenCode roles' rules name; `uvx`, `pipx` fetch too
        r"command(regex:(?i).*\bnpx(\.cmd)?(\s+([^-\s]|-[^-]|--[^n]|--n[^o]|--no\S).*)?)",
        r"command(regex:(?i).*\b(uvx|pipx)(\.exe)?\b.*)",
    ]
    efforts = ("none", "low", "medium", "high", "xhigh", "max")  # `agy --help` 1.5.28
    compact_source = "agy has no headless compaction key: only `/compact`, and a lane runs with " \
                     "`--disable-slash-commands` (docs/settings, 2026-12-10)"
    brain = pathlib.Path.home() / ".gemini" / "antigravity-cli" / "brain"  # <conversation id>/.system_generated/logs/
    allow_cmds = ["command(git)", "command(python)", "command(python3)", "command(node)", "command(npm)", "command(npx)"]

    def exe(self):
        found = shutil.which("agy")
        fallback = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
        return found or (str(fallback) if os.environ.get("LOCALAPPDATA") and fallback.is_file() else None)

    def ready(self, call=None):
        """(exe, None), or (None, a refusal naming its fix)."""
        call, exe = call or subprocess.run, self.exe()
        if not exe:
            return None, f"agy not found: {self.fix_missing}"
        try:
            p = call([exe, "usage", "--json"], capture_output=True, text=True, encoding="utf-8", timeout=60)
            ok = json.loads(p.stdout or "{}").get("status") == "SUCCESS"
        except (OSError, ValueError, subprocess.SubprocessError):
            ok = False
        return (exe, None) if ok else (None, f"agy is not signed in: {self.fix_signin}")

    def policy(self, worktree, guard, python=None):
        """`--settings`: Deny wins over Allow, so the allow list cannot reopen what the deny list shuts. `python`: the
        project's test python (`ext_lane.test_python`): the lane runs it and reads its venv, never writes there."""
        env = [e for e in [venv(python)] if e]
        deny = self.deny_cmds + [f"write_file({p})" for p in [*guard, *env]]
        allow = self.allow_cmds + [f"command({p})" for p in (sys.executable, *([python] if python else []))] + \
            [f"write_file({pathlib.Path(worktree)})"] + [f"read_file({e})" for e in env]
        return {"permissions": {"deny": deny, "allow": allow}}

    def argv(self, exe, prompt, model, settings, timeout, log, effort=None, python=None):
        """The CLI's command line; `python`'s venv joins agy's workspace: its terminal reads nothing outside it
        "unless added explicitly" (agy 1.5.28's system prompt), and `policy` denies writes there."""
        env = venv(python)
        return [str(exe), "-p", prompt, "--model", model, "--mode", "auto", "--output-format", "json",
                "--settings", str(settings), "--print-timeout", f"{timeout}s", "--disable-slash-commands",
                "--log-file", str(log)] + (["--effort", effort] if effort else []) + \
            (["--add-dir", str(env)] if env else [])

    def run_as(self, model, given=None):
        """(the model id a lane runs, its `--effort` or None). The effort is `given`, else the model's profile's; on
        an id with an effort suffix it replaces the suffix (no flag: which of the two agy obeys is unverified, so
        never both), and none keeps the suffix; an unsuffixed Gemini id with none gets `medium` (a `high` run took
        45% of the 5-hour window per small job, the source project 2026-12-10); any other id the CLI's own default."""
        want, suffix = given or profile(model)["effort"], SUFFIX.search(str(model))
        if suffix:
            return (model[:suffix.start()] + "-" + want if want else model), None
        return model, want or ("medium" if str(model).startswith("gemini-") else None)

    def usage(self, exe, call=None):
        """`agy usage --json`'s text, "" when agy can't say."""
        try:
            return (call or subprocess.run)([str(exe), "usage", "--json"], capture_output=True, text=True,
                                            encoding="utf-8", errors="replace", timeout=60).stdout or ""
        except (OSError, subprocess.SubprocessError):
            return ""

    @staticmethod
    def buckets(text):
        """{"<group> <window>": remaining fraction} of `agy usage --json`; a ValueError naming what it could not read."""
        if not text.strip():
            raise ValueError("no output")
        try:
            groups = json.loads(text)["command"]["data"]["groups"]
            got = {f"{g['name']} {b['window']}": float(b["remaining_fraction"]) for g in groups for b in g["buckets"]}
        except (ValueError, KeyError, TypeError) as e:
            raise ValueError(f"{type(e).__name__} {str(e)[:60]}") from None
        if any(not 0 <= v <= 1 for v in got.values()):
            raise ValueError("remaining_fraction out of 0-1")
        return got

    def drops(self, before, after):
        """({bucket: points of its window used}, None), or ({}, why unread); negative: the bucket reset meanwhile."""
        try:
            a, b = self.buckets(before), self.buckets(after)
        except ValueError as e:
            return {}, str(e)
        got = {k: round(100 * (a[k] - b[k]), 1) for k in a if k in b}
        return got, None if got else "no bucket in both"

    def drop(self, before, after):
        """The report's usage line: each bucket's drop, or why it went unread."""
        got, why = self.drops(before, after)
        return "agy usage drop: " + (f"unread: {why}" if why else ", ".join(f"{k} {v:.1f}%" for k, v in got.items()))

    def transcript(self, reply, dest):
        """Copy the run's per-step transcript (the reply's `conversation_id`) to `dest`; the report's line."""
        try:
            data = json.loads(reply)
        except ValueError:
            data = None
        cid = data.get("conversation_id") if isinstance(data, dict) else None
        if not cid:
            return "transcript: none (no conversation_id in the reply)"
        src = self.brain / str(cid) / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            shutil.copyfile(src, dest)
        except OSError as e:
            return f"transcript: none ({src}: {type(e).__name__})"
        return f"transcript: {dest.name}"

    def outcome(self, stdout, stderr):
        """(succeeded, status, soft-denied count) from the CLI's JSON reply and its stderr."""
        try:
            data = json.loads(stdout)
        except ValueError:
            data = {"status": "NO-JSON"}
        data = data if isinstance(data, dict) else {"status": "NO-JSON"}
        status = str(data.get("status", "?"))
        text = (stderr or "") + "\n" + str(data.get("response", ""))
        return status == "SUCCESS", status, sum(1 for line in text.splitlines() if self.soft_deny.search(line))


ADAPTERS = {a.name: a for a in (Agy(),)}
PROVIDERS = (DEFAULT, *ADAPTERS)


def current(reg):
    return reg.get("provider") or DEFAULT


def lane_model(reg, role):
    """(provider, model) a fresh `role` lane takes: the switched provider when the role has a model for it, else
    OpenCode and the role's `model`."""
    r = reg["roles"][role]
    prov = current(reg)
    if prov != DEFAULT and (r.get("models") or {}).get(prov):
        return prov, r["models"][prov]
    return DEFAULT, r["model"]


def limits_text(call=None):
    """Every set-up provider's limits (`pacer.py limits`); "" when the pacer is not installed on this machine."""
    call = call or subprocess.run
    if not PACER.is_file():
        return ""
    try:
        return call([sys.executable, "-I", str(PACER), "limits"], capture_output=True, text=True, timeout=120).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def cmd(reg, rest, save, call=None):
    """`roles.py provider [<name> [<model>]]`: show, or switch (and set the builder's model for it). A switch to a
    CLI that is missing or signed out is refused with its fix, and nothing is saved."""
    if rest and rest[0] not in PROVIDERS:
        raise SystemExit(f"roles: provider [{'|'.join(PROVIDERS)}] [<model>]")
    if rest:
        name = rest[0]
        if name != DEFAULT:
            _, why = ADAPTERS[name].ready(call)
            if why:
                print(f"roles: not switched: {why}")
                return 2
            models = reg["roles"]["builder"].setdefault("models", {})
            if len(rest) > 1:
                models[name] = rest[1]
            if not models.get(name):
                print(f"roles: not switched: the builder has no {name} model: roles.py provider {name} <model>")
                return 2
        reg["provider"] = name
        save(reg)
    prov, model = lane_model(reg, "builder")
    if prov == DEFAULT:
        print(f"roles: builders on {DEFAULT} ({model}); a lane starts as a `subagent` builder")
    else:
        a = ADAPTERS[prov]
        print(f"roles: builders on {prov} ({model}); a lane starts with {LANE}")
        print(f"roles: {prov} as a model proxy: {'allowed' if a.model_proxy else 'no'} ({a.proxy_source})")
        print(profile_line(a, model))
    text = limits_text(call)
    if text:
        print(text)
    return 0
