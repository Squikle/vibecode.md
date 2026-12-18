"""A fake `opencode run` for `trial.py --dry <script.json>`: no model, no cost, the same database tables OpenCode 2.4.1
writes (`session_v2`, `session_message`, `session_part`: only the columns the trial reads).

The script: {"turns": [turn, ...], "judge": "<the judge's reply>"}. A turn: "text" (the reply), "cost" ($ of this
turn), "minutes" (the fake clock moves on, default 1), "agent" (default: the one asked; none leaves it empty, as OpenCode does for its default agent), "tools":
[{"name", "status", "input", "error"}], "deploy" (answers: `deploy.py <project> <answers>` runs), "files"
({path: text} written), "delete" ([path]), "git" ([[args]] run in the project), "error" (an OpenCode error after the turn's "tools", no reply),
"model" (the session's `provider/id`, default `fake/fake-1`). After the last turn every run returns the error "dry
script ended". The judge "RAISE" makes the judge step fail. "precheck": {model: error or how} (`Fake.precheck`).
"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import trial_login as login  # trial.py put the scripts' folder on the path

SKILL = Path(__file__).resolve().parents[2]
SCHEMA = """
create table if not exists session_v2 (id text primary key, parent_id text, agent text, model text, cost real,
  tokens_input int, tokens_output int, tokens_reasoning int, tokens_cache_read int, tokens_cache_write int, title text,
  time_created int);
create table if not exists session_message (id text, session_id text, type text, seq int, data text);
create table if not exists session_part (message_id text, session_id text, ordinal int, type text, time_created int,
  data text);
"""


class Fake:
    def __init__(self, script, proj, db, home):
        self.s = json.loads(Path(script).read_text(encoding="utf-8"))
        self.proj, self.db, self.home, self.i, self.clock, self.seq = Path(proj), Path(db), Path(home), 0, 0.0, 0
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db) as c:
            c.executescript(SCHEMA)
        self.calls = []  # (agent, session, message): what the trial sent, for the tests

    def now(self):
        return self.clock

    def judge(self):
        if self.s.get("judge") == "RAISE":
            raise RuntimeError("the judge step failed (dry script)")
        return self.s.get("judge", "")

    def precheck(self, model):
        """`login.precheck`'s call, through `login.precheck_reply` as a live one: "ok", or the script's `precheck`
        {model: how}: OpenCode's error ("" for no output), {"stderr": text} (no JSON, its failure on stderr),
        {"timeout": s} (a hang), {"cost": $} (an answer, its session in `precheck-home/`'s database)."""
        how = self.s.get("precheck", {}).get(model)
        how = {} if how is None else how if isinstance(how, dict) else {"error": how}
        if how.get("cost"):
            db = self.home.parent / "precheck-home/.local/share/opencode/opencode.db"
            db.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(db) as c:
                c.executescript(SCHEMA)
            self.record(f"ses_precheck{self.seq:03d}", "", "Reply with the one word: ok", how, db)

        def run():
            if "timeout" in how:
                raise subprocess.TimeoutExpired("opencode", how["timeout"])
            out = "" if set(how) - {"cost"} else json.dumps({"type": "text", "part": {"text": "ok"}}) + "\n"
            if how.get("error"):
                out = json.dumps({"type": "error", "error": {"message": how["error"]}}) + "\n"
            return subprocess.CompletedProcess([], 0, out, how.get("stderr", ""))
        return login.precheck_reply(run)

    def run(self, agent, session, message, poll):
        self.calls.append((agent, session, message))
        Path(self.db.parent, "calls.json").write_text(json.dumps(self.calls, indent=1), encoding="utf-8")
        if self.i >= len(self.s["turns"]):
            return json.dumps({"type": "error", "error": {"message": "dry script ended"}}) + "\n", ""
        t, self.i = self.s["turns"][self.i], self.i + 1
        self.clock += 60 * t.get("minutes", 1)
        sid = session or f"ses_fake{self.i:03d}"
        lines = [{"type": "tool_use", "sessionID": sid, "part": {"tool": x["name"], "state": {
            "status": x.get("status", "completed"), "input": x.get("input", {}), "error": x.get("error")}}}
            for x in t.get("tools", [])]
        if t.get("error"):
            self.record(sid, t.get("agent") or agent, message, dict(t, text=""))  # OpenCode keeps the session
            lines.append({"type": "error", "sessionID": sid, "error": {"message": t["error"]}})
            return "".join(json.dumps(x) + "\n" for x in lines), ""
        self.effects(t)
        self.record(sid, t.get("agent") or agent, message, t)
        lines += [{"type": "text", "sessionID": sid, "part": {"text": t.get("text", "")}},
                  {"type": "step_finish", "sessionID": sid, "part": {"cost": t.get("cost", 0), "tokens": {}}}]
        return "".join(json.dumps(x) + "\n" for x in lines), poll()

    def effects(self, t):
        if "deploy" in t:
            ans = self.proj.parent / "answers.json"
            ans.write_text(json.dumps(t["deploy"]), encoding="utf-8")
            subprocess.run([sys.executable, "-I", "-X", "utf8", str(SKILL / "scripts/deploy.py"), str(self.proj),
                            str(ans), "--no-vault"], capture_output=True, check=True)
        for rel, text in t.get("files", {}).items():
            Path(self.proj, rel).parent.mkdir(parents=True, exist_ok=True)
            Path(self.proj, rel).write_text(text, encoding="utf-8")
        for rel in t.get("delete", []):
            Path(self.proj, rel).unlink()
        for args in t.get("git", []):
            subprocess.run(["git", "-C", str(self.proj), *args], capture_output=True, check=True)

    def record(self, sid, agent, message, t, db=None):
        self.seq += 1
        with sqlite3.connect(db or self.db) as c:
            have = c.execute("select cost from session_v2 where id = ?", (sid,)).fetchone()
            if have:
                c.execute("update session_v2 set cost = cost + ? where id = ?", (t.get("cost", 0), sid))
            else:
                c.execute("insert into session_v2 values (?,?,?,?,?,0,0,0,0,0,?,?)", (
                    sid, t.get("parent", ""), agent, json.dumps(dict(zip(("providerID", "id"),
                                                                     t.get("model", "fake/fake-1").split("/", 1)))),
                    t.get("cost", 0), agent, self.seq))
            u, m = f"msg{self.seq}u", f"msg{self.seq}a"
            c.execute("insert into session_message values (?,?,?,?,?)", (u, sid, "user", 2 * self.seq,
                                                                         json.dumps({"text": message})))
            c.execute("insert into session_message values (?,?,?,?,?)", (m, sid, "assistant", 2 * self.seq + 1,
                                                                         json.dumps({"agent": agent, "model": {"id": "fake-1"}})))
            for n, x in enumerate(t.get("tools", [])):
                c.execute("insert into session_part values (?,?,?,?,?,?)", (m, sid, n, "tool", self.seq, json.dumps(
                    {"type": "tool", "name": x["name"], "state": {"status": x.get("status", "completed"),
                                                                  "input": x.get("input", {}), "error": x.get("error")}})))
            c.execute("insert into session_part values (?,?,?,?,?,?)", (m, sid, 99, "text", self.seq,
                                                                        json.dumps({"type": "text", "text": t.get("text", "")})))
