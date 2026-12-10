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
        # every recursive delete: RE2 has no look-ahead to spare the worktree's own paths
        r"command(regex:(?i).*\b(rm|Remove-Item|ri|rmdir|rd|del|erase)\b.*(\s-[a-zA-Z]*[rR][a-zA-Z]*|\s-Recurse|\s/[sS])\b.*)",
    ]
    efforts = ("none", "low", "medium", "high", "xhigh", "max")  # `agy --help` 1.5.28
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

    def policy(self, worktree, guard):
        """`--settings`: Deny wins over Allow, so the allow list cannot reopen what the deny list shuts."""
        deny = self.deny_cmds + [f"write_file({p})" for p in guard]
        allow = self.allow_cmds + [f"command({sys.executable})", f"write_file({pathlib.Path(worktree)})"]
        return {"permissions": {"deny": deny, "allow": allow}}

    def argv(self, exe, prompt, model, settings, timeout, log, effort=None):
        return [str(exe), "-p", prompt, "--model", model, "--mode", "auto", "--output-format", "json",
                "--settings", str(settings), "--print-timeout", f"{timeout}s", "--disable-slash-commands",
                "--log-file", str(log)] + (["--effort", effort] if effort else [])

    def effort(self, model):
        """`medium` for a Gemini model (a `high` run took 45% of the 5-hour window per small job, EnIde
        2026-12-10), else the CLI's own default."""
        return "medium" if str(model).startswith("gemini-") else None

    def usage(self, exe, call=None):
        """`agy usage --json`'s text, "" when agy can't say."""
        try:
            return (call or subprocess.run)([str(exe), "usage", "--json"], capture_output=True, text=True,
                                            encoding="utf-8", errors="replace", timeout=60).stdout or ""
        except (OSError, subprocess.SubprocessError):
            return ""

    @staticmethod
    def buckets(text):
        """{"<group> <window>": remaining fraction} of `agy usage --json`, {} when unreadable."""
        try:
            groups = json.loads(text)["command"]["data"]["groups"]
            return {f"{g['name']} {b['window']}": float(b["remaining_fraction"]) for g in groups for b in g["buckets"]}
        except (ValueError, KeyError, TypeError):
            return {}

    def drop(self, before, after):
        """The report's usage line: each bucket's drop in points of its window (negative: it reset meanwhile)."""
        a, b = self.buckets(before), self.buckets(after)
        said = [f"{k} {100 * (a[k] - b[k]):.1f}%" for k in a if k in b]
        return "agy usage drop: " + (", ".join(said) if said else "unread")

    def transcript(self, reply, dest):
        """Copy the run's per-step transcript (the reply's `conversation_id`) to `dest`; False when none."""
        try:
            data = json.loads(reply)
        except ValueError:
            return False
        cid = data.get("conversation_id") if isinstance(data, dict) else None
        src = self.brain / str(cid) / ".system_generated" / "logs" / "transcript.jsonl"
        if not cid or not src.is_file():
            return False
        shutil.copyfile(src, dest)
        return True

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
    text = limits_text(call)
    if text:
        print(text)
    return 0
