"""pi_sessions.py and its readers: pi's children from `.work/pi-children`, the live seat, and their tokens from pi's
session files, priced into `role_data.week_spend` beside (or without) the opencode database.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_pi_sessions.py`."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pi_sessions  # noqa: E402
import role_data  # noqa: E402
import role_gate  # noqa: E402

NOW_MS = int(time.time() * 1000)


def reply(model, ts, inp, out, read, write, cost=0.0):
    return {"type": "message", "message": {"role": "assistant", "provider": "claude-agent", "model": model,
            "timestamp": ts, "usage": {"input": inp, "output": out, "cacheRead": read, "cacheWrite": write,
                                       "cost": {"total": cost}}}}


class PiSessions(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.work, self.agent = self.t / ".work", self.t / "agent"
        kids = self.work / "pi-children"
        kids.mkdir(parents=True)
        for rid, role, upd, busy, outcome in (("c-old", "reviewer", NOW_MS - 9 * 86400000, False, "succeeded"),
                                              ("c-lane", "builder", NOW_MS - 60000, True, None),
                                              ("c-fail", "builder", NOW_MS - 30000, False, "failed, exit 1")):
            (kids / f"{rid}.json").write_text(json.dumps({"id": rid, "parent": "seat-1", "role": role, "title": rid,
                                                          "updated": upd, "busy": busy, "outcome": outcome}))
        (kids / "broken.json").write_text("{", encoding="utf-8")
        (self.work / "pi-inbox").mkdir()
        (self.work / "pi-inbox" / ".seat").write_text("seat-1", encoding="utf-8")
        folder = self.agent / "sessions" / "--project--"
        folder.mkdir(parents=True)
        for sid, lines in (("c-lane", [reply("haiku", NOW_MS - 120000, 1000000, 0, 0, 0),
                                       reply("haiku", NOW_MS - 30 * 86400000, 5000000, 0, 0, 0)]),  # last month's
                           ("seat-1", [reply("opus", NOW_MS - 60000, 0, 0, 0, 0, cost=2.5)])):
            (folder / f"2026-12-18T06-00-00-000Z_{sid}.jsonl").write_text(
                "\n".join(json.dumps(x) for x in [{"type": "session", "id": sid}, *lines]) + "\nnot json\n")

    def test_children_seat_and_spend(self):
        self.assertEqual([r[0] for r in pi_sessions.children(self.work, "seat-1")], ["c-fail", "c-lane", "c-old"])
        self.assertEqual(pi_sessions.children(self.work, "other"), [])
        self.assertEqual(pi_sessions.children(self.work, "seat-1")[1][2:], (NOW_MS - 60000, True, None))
        self.assertEqual(pi_sessions.seat(self.work), "seat-1")
        self.assertIsNone(pi_sessions.seat(self.work, time.time() + 3600))  # a dead seat
        since = NOW_MS - 7 * 86400000
        got = pi_sessions.spend(self.work, since, self.agent)
        self.assertEqual({k: v["role"] for k, v in got.items()}, {"c-lane": "builder", "seat-1": "coordinator"})
        self.assertEqual(got["c-lane"]["usage"], {("claude-agent", "haiku"): [0.0, 1000000, 0, 0, 0, 0]})

    def test_the_spawn_gate_knows_a_pi_child_on_resume(self):
        facts = role_gate.Facts(self.t / "none.db", self.t, None)  # no opencode database
        self.assertEqual((facts.parent("c-lane"), facts.role("c-lane")), ((True, "seat-1"), "builder"))
        self.assertIsNone(role_gate.r_resume_id(None, {"session": "c-lane"}, facts, {}))  # was: "no session … in the database"
        self.assertIsNone(pi_sessions.record(self.work, "../c-lane"))
        with self.assertRaises(role_gate.NoData):  # an id pi does not know: the database's question, as before
            facts.parent("ses_unknown")

    def test_week_spend_prices_pi_with_and_without_a_database(self):
        prices = role_data.load_prices()
        os.environ["PI_CODING_AGENT_DIR"] = str(self.agent)
        self.addCleanup(os.environ.pop, "PI_CODING_AGENT_DIR")
        got = role_data.week_spend(None, NOW_MS - 7 * 86400000, prices, self.work)
        rate = prices["models"][prices["aliases"]["haiku"]][0]["input"]
        self.assertEqual(got["builder"]["runs"], 1)
        self.assertAlmostEqual(got["builder"]["list"], rate)  # 1M input tokens at its list price
        self.assertEqual((got["coordinator"]["api"], got["coordinator"]["list"]), (2.5, 0.0))  # pi's own cost

    def native(self):
        """A pi session on a pi-native provider (its own tool calls), its role typed in it, compacted once."""
        at = NOW_MS - 50000
        es = [{"type": "session", "version": 3, "id": "p-nat", "timestamp": "2026-12-18T06:00:00.000Z", "cwd": "/p"},
              {"type": "model_change", "timestamp": "2026-12-18T06:00:01.000Z", "provider": "openai", "modelId": "gpt"},
              {"type": "custom", "customType": "role-seat", "data": {"role": "product"}},
              {"type": "message", "id": "u1", "message": {"role": "user", "content": [{"type": "text", "text": "You are the product lead"}]}},
              {"type": "message", "id": "a1", "message": {**reply("gpt", at, 10, 20, 30, 40)["message"], "provider": "openai",
                                                          "stopReason": "toolUse", "content": [
                  {"type": "text", "text": "checking"}, {"type": "toolCall", "id": "t1", "name": "bash", "arguments": {"command": "ls"}}]}},
              {"type": "message", "id": "r1", "message": {"role": "toolResult", "toolCallId": "t1", "isError": True,
                                                          "content": [{"type": "text", "text": "boom"}]}},
              {"type": "message", "id": "a2", "message": {**reply("gpt", at + 1, 4, 10, 500, 2)["message"], "usage": {
                  "input": 4, "output": 10, "cacheRead": 500, "cacheWrite": 2,  # claude-sub: the turn's two calls summed
                  "last": {"input": 1, "output": 6, "cacheRead": 300, "cacheWrite": 2}}}},
              {"type": "compaction", "id": "k1", "timestamp": "2026-12-18T06:00:05.000Z", "summary": "S", "tokensBefore": 9}]
        (self.agent / "sessions" / "--p--").mkdir()
        (self.agent / "sessions" / "--p--" / "x_p-nat.jsonl").write_text("\n".join(json.dumps(e) for e in es))
        claude = self.t / "claude" / "projects" / "-p"  # seat-1 runs on claude-sub: its tools are in Claude Code's transcript
        claude.mkdir(parents=True)
        (claude / f"{pi_sessions.uuid_of('seat-1')}.jsonl").write_text("\n".join(json.dumps(e) for e in (
            {"timestamp": "2026-12-18T06:00:00.000Z", "message": {"content": [
                {"type": "tool_use", "id": "cu1", "name": "Read", "input": {"file_path": "/p/a.md"}}]}},
            {"message": {"content": [{"type": "tool_result", "tool_use_id": "cu1", "content": "text of a"}]}})))

    def test_attach_puts_pi_in_the_opencode_tables(self):
        import sqlite3
        from unittest import mock
        self.native()
        oc = sqlite3.connect(":memory:")  # an opencode database: one session, its columns in its own order
        oc.execute("create table session_v2 (time_updated, id, agent, title, directory, parent_id, time_created, model, cost,"
                   " tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write, time_busy, time_idle)")
        oc.execute("insert into session_v2 (id, agent, time_updated) values ('ses_oc', 'helper', 1)")
        oc.execute("create table session_message (id, session_id, type, seq, time_created, time_updated, data)")
        oc.execute("create table session_part (message_id, session_id, ordinal, type, call_id, time_created, time_updated, data)")
        for con in (oc, sqlite3.connect(":memory:")):  # beside opencode's rows, and alone (only pi runs here)
            self.assertEqual(pi_sessions.attach(con, self.work, self.agent, self.t / "claude"), 3)
            ids = {r[0]: r[1:] for r in con.execute("select id, agent, parent_id, time_idle, tokens_cache_write from session_v2")}
            self.assertEqual(set(ids), {"c-lane", "seat-1", "p-nat"} | ({"ses_oc"} if con is oc else set()))
            self.assertEqual(ids["c-lane"][:3], ("builder", "seat-1", None))  # its record: busy
            self.assertEqual((ids["p-nat"][0], ids["p-nat"][3]), ("product", 42))  # the session: every call summed
            self.assertEqual(role_data.first_user(con, "p-nat"), "You are the product lead")
            tools = {json.loads(d)["id"]: json.loads(d) for (d,) in con.execute("select data from session_part where type = 'tool'")}
            self.assertEqual((tools["t1"]["name"], tools["t1"]["state"]["status"], tools["t1"]["state"]["error"]), ("bash", "error", "boom"))
            self.assertEqual((tools["cu1"]["name"], tools["cu1"]["state"]["input"]["filePath"], tools["cu1"]["state"]["status"]),
                             ("read", "/p/a.md", "completed"))
            kinds = [k for (k,) in con.execute("select type from session_message where session_id = 'p-nat' order by seq")]
            self.assertEqual(kinds, ["user", "assistant", "assistant", "compaction"])
            tok = {i: json.loads(d)["tokens"] for i, d in con.execute("select id, data from session_message where id like 'a_'")}
            self.assertEqual(tok["a1"], {"input": 10, "output": 20, "reasoning": 0, "cache": {"read": 30, "write": 40}})
            self.assertEqual(tok["a2"], {"input": 1, "output": 6, "reasoning": 0, "cache": {"read": 300, "write": 2}})
            if con is not oc:
                con.close()
        with mock.patch.object(role_data, "project_of", lambda *a, **k: "this"), \
                mock.patch.dict(os.environ, {"PI_CODING_AGENT_DIR": str(self.agent)}):  # pi's spend counts once
            got = role_data.week_spend(oc, NOW_MS - 7 * 86400000, role_data.load_prices(), self.work)
        oc.close()
        self.assertEqual((got["builder"]["runs"], got["coordinator"]["runs"], got["product"]["runs"]), (1, 1, 1))

    def test_claude_sub_read_counts_for_spawn_gate_even_after_pi_mcp_tool_call(self):
        """Finding 5: in a claude-agent pi session that already called a pi MCP tool (e.g. `hop`), Claude Code's `Read`
        (returning `<n>\\t<line>` or `<n>→<line>`, even with `api-request-blob` duplicates) must count for `start-read`."""
        import sqlite3
        import gate_coord
        proj = self.t / "proj"
        (proj / "docs/workflow").mkdir(parents=True)
        brief = proj / "docs/workflow/coordinator.md"
        brief.write_text("# Coord\nline 2\nline 3\n", encoding="utf-8")
        sid = "01a28ae2-4dd8-720d-93eb-210397a86da0"
        pi_dir = self.agent / "sessions" / "--proj--"
        pi_dir.mkdir(parents=True)
        es = [{"type": "session", "version": 3, "id": sid, "timestamp": "2026-12-18T20:40:16.601Z", "cwd": str(proj)},
              {"type": "model_change", "timestamp": "2026-12-18T20:40:16.798Z", "provider": "claude-agent", "modelId": "sonnet"},
              {"type": "custom", "customType": "role-seat", "data": {"role": "coordinator", "command": "coordinator"}},
              {"type": "message", "id": "a1", "message": {**reply("sonnet", NOW_MS - 30000, 10, 20, 30, 40)["message"],
                                                          "stopReason": "toolUse", "content": [
                  {"type": "toolCall", "id": "mcp_0_2", "name": "hop", "arguments": {"to": "product"}}]}}]
        (pi_dir / f"2026_{sid}.jsonl").write_text("\n".join(json.dumps(e) for e in es), encoding="utf-8")
        claude_dir = self.t / "claude" / "projects" / "-proj"
        claude_dir.mkdir(parents=True)
        transcript = [
            {"type": "assistant", "timestamp": "2026-12-18T21:00:10.635Z", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": str(brief)}}]}},
            {"type": "user", "timestamp": "2026-12-18T21:00:10.662Z", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1", "content": "1\t# Coord\n2\tline 2\n3\tline 3\n"}]}},
            {"type": "api-request-blob", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": str(brief)}}]}},
        ]
        (claude_dir / f"{pi_sessions.uuid_of(sid)}.jsonl").write_text(
            "\n".join(json.dumps(e) for e in transcript), encoding="utf-8")
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        pi_sessions.attach(con, self.work, self.agent, self.t / "claude")
        got = gate_coord.brief_read(con, sid, proj)
        self.assertIsNotNone(got[1], f"expected Read to count, got {got}")
        self.assertEqual(got[2:], [3, 3])
        self.assertIsNone(gate_coord.start_read(got, {}))

    def test_claude_sub_read_counts_after_hop_and_compaction_rotated_transcripts(self):
        """Finding 8: rotated Claude transcripts (`#n` after hop/model switch or divergence, `@ts` and `@ts#n` after
        compaction) with Claude Code's `     1→` Read format count for `start-read` and pass the spawn gate."""
        import sqlite3
        import gate_coord
        proj = self.t / "proj2"
        (proj / "docs/workflow").mkdir(parents=True)
        brief = proj / "docs/workflow/coordinator.md"
        brief.write_text("# Coord\nline 2\nline 3\n", encoding="utf-8")
        sid = "01a28b05-b867-72b6-9b55-edd21349196b"
        pi_dir = self.agent / "sessions" / "--proj2--"
        pi_dir.mkdir(parents=True)
        comp_iso = "2026-12-18T21:10:00.123Z"
        comp_ms = pi_sessions._ms(comp_iso)
        es = [{"type": "session", "version": 3, "id": sid, "timestamp": "2026-12-18T20:40:16.601Z", "cwd": str(proj)},
              {"type": "model_change", "timestamp": "2026-12-18T20:40:16.798Z", "provider": "claude-agent", "modelId": "sonnet"},
              {"type": "custom", "customType": "role-seat", "data": {"role": "coordinator", "command": "coordinator"}},
              {"type": "message", "id": "a1", "message": {**reply("sonnet", comp_ms - 5000, 10, 20, 30, 40)["message"],
                                                          "stopReason": "toolUse", "content": [
                  {"type": "toolCall", "id": "mcp_0_2", "name": "hop", "arguments": {"to": "product"}}]}}]
        pi_file = pi_dir / f"2026_{sid}.jsonl"
        pi_file.write_text("\n".join(json.dumps(e) for e in es), encoding="utf-8")
        claude_dir = self.t / "claude" / "projects" / "-proj2"
        claude_dir.mkdir(parents=True)
        # Prime _parsed cache before rotated `#1` transcript appears (after hop)
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        pi_sessions.attach(con, self.work, self.agent, self.t / "claude")
        self.assertIsNone(gate_coord.brief_read(con, sid, proj)[1])
        # After hop, Claude Code writes Read (`     1→` format) into rotated `#1` transcript
        read_out = "     1→# Coord\n     2→line 2\n     3→line 3\n"
        rot1 = [
            {"type": "assistant", "timestamp": "2026-12-18T21:05:10.635Z", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_rot1", "name": "Read", "input": {"file_path": str(brief)}}]}},
            {"type": "user", "timestamp": "2026-12-18T21:05:10.662Z", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_rot1", "content": read_out}]}},
        ]
        (claude_dir / f"{pi_sessions.uuid_of(f'{sid}#1')}.jsonl").write_text(
            "\n".join(json.dumps(e) for e in rot1), encoding="utf-8")
        pi_sessions.attach(con, self.work, self.agent, self.t / "claude")
        got = gate_coord.brief_read(con, sid, proj)
        self.assertIsNotNone(got[1], f"expected rotated #1 Read to count, got {got}")
        self.assertEqual(got[2:], [3, 3])
        self.assertIsNone(gate_coord.start_read(got, {}))
        # After compaction + another hop rotation (`@ts#1`), prior Read is before compaction; new Read in `@ts#1` passes
        es.append({"type": "compaction", "id": "c1", "timestamp": comp_iso, "summary": "S", "tokensBefore": 99})
        pi_file.write_text("\n".join(json.dumps(e) for e in es), encoding="utf-8")
        pi_sessions.attach(con, self.work, self.agent, self.t / "claude")
        self.assertIsNone(gate_coord.brief_read(con, sid, proj)[1])
        rot2 = [
            {"type": "assistant", "timestamp": "2026-12-18T21:11:10.000Z", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_rot2", "name": "Read", "input": {"file_path": str(brief)}}]}},
            {"type": "user", "timestamp": "2026-12-18T21:11:10.050Z", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_rot2", "content": read_out}]}},
        ]
        (claude_dir / f"{pi_sessions.uuid_of(f'{sid}@{comp_ms}#1')}.jsonl").write_text(
            "\n".join(json.dumps(e) for e in rot2), encoding="utf-8")
        pi_sessions.attach(con, self.work, self.agent, self.t / "claude")
        got2 = gate_coord.brief_read(con, sid, proj)
        self.assertIsNotNone(got2[1], f"expected compacted+rotated @ts#1 Read to count, got {got2}")
        self.assertEqual(got2[2:], [3, 3])
        self.assertIsNone(gate_coord.start_read(got2, {}))

    def test_start_read_of_a_pi_coordinator_beside_an_opencode_db(self):
        """The owner's case (weather-dashboard, 2026-12-18): a pi coordinator, this machine's opencode.db present and
        lacking it, reads the brief after a compaction. Through claude-sub the Read is in the Claude session seeded
        `<sid>@<compaction ms>`; pi's own `read` returns lines without numbers (nested-rules.ts adds parts after)."""
        import sqlite3
        from unittest import mock
        proj = self.t / "proj3"
        (proj / "docs/workflow").mkdir(parents=True)
        brief = proj / "docs/workflow/coordinator.md"
        brief.write_text("# Coord\nline 2\nline 3\n", encoding="utf-8")
        db = self.t / "xdg" / "opencode" / "opencode.db"
        db.parent.mkdir(parents=True)
        oc = sqlite3.connect(db)
        for table, cols in pi_sessions.TABLES.items():
            oc.execute(f"create table {table} ({', '.join(cols)})")
        oc.execute("insert into session_v2 (id, agent, time_updated) values ('ses_oc', 'helper', 1)")
        oc.commit()
        oc.close()
        comp_iso = "2026-12-18T21:10:00.123Z"
        comp_ms = pi_sessions._ms(comp_iso)
        whole, two = "# Coord\nline 2\nline 3", "# Coord\nline 2\n\n[1 more lines in file. Use offset=3 to continue.]"
        refused = "no read of docs/workflow/coordinator.md since its last compaction"
        cases = (  # name, provider, pi's own read after the compaction (arguments, text), Claude's Read (seed, time), want
            ("claude-sub Read in the post-compaction Claude session", "claude-agent", None,
             (f"@{comp_ms}", "2026-12-18T21:11:00.000Z"), None),
            ("pi's own read, whole", "openai", ({"path": "docs/workflow/coordinator.md"}, whole), None, None),
            ("pi's own read, 2 of 3 lines", "openai", ({"path": str(brief), "limit": 2}, two), None, "only 2 of the 3 lines"),
            ("a Claude Read before the compaction only", "claude-agent", None, ("", "2026-12-18T21:05:00.000Z"), refused),
            ("no read", "claude-agent", None, None, refused))
        for i, (name, prov, own, claude_read, want) in enumerate(cases):
            with self.subTest(name):
                sid = f"0000000{i}-0000-4000-a000-000000000000"
                content = [{"type": "toolCall", "id": "r1", "name": "read", "arguments": own[0]}] if own else []
                es = [{"type": "session", "version": 3, "id": sid, "timestamp": "2026-12-18T21:00:00.000Z", "cwd": str(proj)},
                      {"type": "model_change", "timestamp": "2026-12-18T21:00:00.100Z", "provider": prov, "modelId": "m"},
                      {"type": "custom", "customType": "role-seat", "data": {"role": "coordinator"}},
                      {"type": "message", "id": "u1", "message": {"role": "user", "timestamp": comp_ms - 9000, "content": "go"}},
                      {"type": "compaction", "id": "k1", "timestamp": comp_iso, "summary": "S", "tokensBefore": 9},
                      {"type": "message", "id": "a1", "message": {**reply("m", comp_ms + 60000, 1, 1, 0, 0)["message"],
                                                                  "provider": prov, "stopReason": "toolUse", "content": content}}]
                if own:
                    es.append({"type": "message", "id": "t1", "message": {"role": "toolResult", "toolCallId": "r1", "content": [
                        {"type": "text", "text": own[1]}, {"type": "text", "text": "Rules of docs/AGENTS.md:\nx\ny\nz"}]}})
                pi_dir = self.agent / "sessions" / f"--proj3-{i}--"
                pi_dir.mkdir(parents=True)
                (pi_dir / f"2026_{sid}.jsonl").write_text("\n".join(json.dumps(e) for e in es), encoding="utf-8")
                if claude_read:
                    seed, at = claude_read
                    cdir = self.t / "claude" / "projects" / "-proj3"
                    cdir.mkdir(parents=True, exist_ok=True)
                    (cdir / f"{pi_sessions.uuid_of(sid + seed)}.jsonl").write_text("\n".join(json.dumps(e) for e in (
                        {"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": [
                            {"type": "tool_use", "id": f"toolu_{i}", "name": "Read", "input": {"file_path": str(brief)}}]}},
                        {"type": "user", "timestamp": at, "message": {"role": "user", "content": [
                            {"type": "tool_result", "tool_use_id": f"toolu_{i}", "content": "1\t# Coord\n2\tline 2\n3\tline 3\n"}]}})),
                        encoding="utf-8")
                env = {"XDG_DATA_HOME": str(self.t / "xdg"), "PI_CODING_AGENT_DIR": str(self.agent),
                       "CLAUDE_CONFIG_DIR": str(self.t / "claude")}
                with mock.patch.dict(os.environ, env), mock.patch.object(role_data, "_WORK", []):
                    facts = role_gate.Facts(db, proj, None)
                    try:
                        got = role_gate.r_start_read(None, {"caller": sid}, facts, {})
                    finally:
                        if facts._db is not None:
                            facts._db.close()
                if want is None:
                    self.assertIsNone(got)
                else:
                    self.assertIn(want, (got or ("",))[0])


if __name__ == "__main__":
    unittest.main()
