"""`kit tally` over an invented project: a small database of the coding tool, a git history and records in `.work/`."""
import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import common
import selftest
from engine import opencode
from tally import cli, cost, eta, live, prices, read, reviews, value
from tally.merges import merges

NOW = int(time.time())
MIN, HOUR = 60, 3600
OPUS, HAIKU, NEW = "claude-agent/claude-opus-5-6", "claude-agent/haiku", "claude-agent/brand-new"



def setUpModule():
    global EMPTY
    EMPTY = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    unittest.addModuleCleanup(EMPTY.cleanup)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=EMPTY.name, check=True)


class World(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        self.main, self.other = self.top / "pro ject", self.top / "other"
        for at in (self.main, self.other):
            shutil.copytree(EMPTY.name, at)
        os.chdir(self.main)
        (self.top / "data/opencode").mkdir(parents=True)
        self.db = sqlite3.connect(self.top / "data/opencode/opencode.db")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table session_v2 (id, parent_id, directory, title, metadata, agent, time_created, time_updated, time_busy, time_idle,
                tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write);
            create table session_message (id, session_id, type, seq, time_created, time_updated, data);
            create table session_part (message_id, session_id, ordinal, type, time_created, time_updated, data);""")
        self.names = mock.Mock(side_effect=common.Refused("no server", "none"))  # no test asks a real one
        self.busy = mock.Mock(side_effect=common.Refused("no server", "none"))
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.top / "data")}), mock.patch.object(opencode, "_api", self.names),
                      mock.patch.object(opencode, "sessions", self.busy)):
            patch.start()
            self.addCleanup(patch.stop)
        live._kept.clear()
        live._place.clear()
        live._late.clear()
        self.seq = 0

    def chat(self, sid, role="builder", age=2 * HOUR, parent=None, folder=None, busy=None, totals=(0,) * 5, title=None):
        """`busy`: seconds since its turn began, for one that runs."""
        self.db.execute("insert into session_v2 values (?,?,?,?,null,?,?,?,?,?,?,?,?,?,?)", (
            sid, parent, str(folder or self.main), title or f"The {sid}", role, (NOW - age) * 1000, NOW * 1000,
            (NOW - (busy or HOUR)) * 1000, None if busy else NOW * 1000, *totals))
        self.db.commit()

    def step(self, sid, age=HOUR, model=OPUS, tokens=(1000, 100, 0, 0, 0), kind="assistant", **more):
        """A request, `age` seconds ago. `tokens`: in, out, thinking, read from the cache, written to it; None: cut off."""
        self.seq += 1
        provider, _, name = model.partition("/")
        data = {"model": {"providerID": provider, "id": name}, **more}
        if tokens:
            data |= {"cost": 0, "tokens": {"input": tokens[0], "output": tokens[1], "reasoning": tokens[2], "cache": {"read": tokens[3], "write": tokens[4]}}}
            data |= more
        at = (NOW - age) * 1000
        self.db.execute("insert into session_message values (?,?,?,?,?,?,?)", (f"m{self.seq}", sid, kind, self.seq, at, at, json.dumps(data)))
        self.db.commit()

    def ask(self, sid, text, age):
        self.step(sid, age, tokens=None, kind="user", text=text)

    def tool(self, sid, name, age, took=1, status="completed", error=None, **given):
        state = {"status": status, "input": given, "metadata": {"exit": given.pop("exit", None)}, "error": error}
        self.db.execute("insert into session_part values (?,?,0,'tool',?,?,?)", (
            "m1", sid, (NOW - age) * 1000, (NOW - age + took) * 1000, json.dumps({"name": name, "state": state})))
        self.db.commit()

    def history(self, *jobs):
        """`main` of merges [(name, hours ago, hours of work)], the oldest first."""
        out, n = [], 1
        who = lambda at: f"committer T <t@example.com> {int(at)} +0000\n"  # noqa: E731
        first = NOW - 1000 * HOUR
        out.append(f"commit refs/heads/main\nmark :1\n{who(first)}data 1\nx\n")
        tip = 1
        for name, ago, took in jobs:
            end = NOW - ago * HOUR
            subject = name if " " in name else f"Merge {name}: What it does"
            body = "a\n" * 3
            out.append(f"commit refs/heads/work\nmark :{n + 500_000}\n{who(end - took * HOUR)}data 1\nw\nfrom :{tip}\n"
                       f"commit refs/heads/work\nmark :{n + 1}\n{who(end - took * HOUR / 2)}data 1\ny\nfrom :{n + 500_000}\n"
                       f"M 100644 inline {n}.py\ndata {len(body)}\n{body}\nM 100644 inline {n}.md\ndata {len(body)}\n{body}\n")
            out.append(f"commit refs/heads/main\nmark :{n + 2}\n{who(end)}data {len(subject)}\n{subject}\nfrom :{tip}\nmerge :{n + 1}\n"
                       f"M 100644 inline {n}.py\ndata {len(body)}\n{body}\nM 100644 inline {n}.md\ndata {len(body)}\n{body}\n")
            n += 2
            tip = n
        subprocess.run(["git", "fast-import", "--quiet", "--force"], cwd=self.main, input="".join(out).encode(), check=True)
        eta._kept[:] = None, []

    def put(self, name, what):
        path = self.main / ".work" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((what if isinstance(what, str) else json.dumps(what)).encode())

    def tally(self, *argv, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = cli.main(["tally", *argv], now=NOW)
        self.assertEqual(got, code, out.getvalue())
        return re.sub(r" +", " ", out.getvalue())

    def refused(self, *argv):
        with self.assertRaises(common.Refused) as no:
            self.tally(*argv)
        return str(no.exception)


class Money(World):
    def test_each_request_is_priced_by_its_own_size(self):
        """By hand, Haiku: 1,000 in + 98,000 read + 200 out = 0.00118 $; 1,000 + 100,000 + 200 at the higher price = 0.006 $."""
        self.chat("a", "helper")
        self.step("a", model=HAIKU, tokens=(1000, 150, 50, 98_000, 0))
        self.step("a", model=HAIKU, tokens=(1000, 150, 50, 100_000, 0))
        with common.engine().database() as db:
            one = read.spend(db, {"a"}, prices.Prices())["a"]
        self.assertAlmostEqual(one.usd, 0.00118 + 0.006, 9)
        self.assertEqual((one.steps, one.tokens), (2, [2000, 400, 198_000, 0]))

    def test_the_price_of_a_model(self):
        """What has no price is None, never 0; what the provider billed counts before the list."""
        self.names.side_effect = None
        self.names.return_value = [{"providerID": "claude-agent", "id": "mine", "modelID": "claude-opus-5-6"},
                                   {"providerID": "claude-agent", "id": "odd", "modelID": "odd"}]
        p, million = prices.Prices(), (1_000_000, 0, 0, 0)
        for model, paid, want in ((OPUS, 0, 4), ("anthropic/claude-opus-5-6", 0, 4), ("anthropic/claude-opus-5-6", 3, 3), ("local/any", 0, 0),
                                  ("claude-agent/mine", 0, 4), (NEW, 0, None), (NEW, 2, 2), ("claude-agent/odd", 0, None), ("no model", 0, None)):
            with self.subTest(model=model, paid=paid):
                got = p.cost(model, NOW * 1000, million, paid)
                self.assertEqual(got if got is None else sum(got), want)
        self.assertEqual(self.names.call_count, 1)

    def test_a_name_that_now_means_another_model(self):
        """Old requests keep the old meaning; for the time before the first look it is said that it is taken as true."""
        at = NOW * 1000
        self.put("kit/tally-names.json", {"first": NOW - 9 * 86400, "answered": NOW - 4 * 86400, "asked": NOW - 2 * 86400, "names": {"claude-agent/mine": [[0, "claude-sonnet-5-6"]]}})
        prices.Prices().look()  # no answer: it is no look
        p = prices.Prices()
        self.assertEqual(p.known["answered"], NOW - 4 * 86400)
        p.known["asked"] = 0
        self.names.side_effect = None
        self.names.return_value = [{"providerID": "claude-agent", "id": "mine", "modelID": "claude-opus-5-6"}]
        self.assertEqual(p.real("claude-agent/mine", (time.time() + 60) * 1000), "claude-opus-5-6")
        self.assertEqual(p.real("claude-agent/mine", at - 86_400_000), "claude-sonnet-5-6")
        for days_ago, note in ((5, None), (3, "between "), (1, "between "), (20, "before ")):  # the last answer is four days old
            with self.subTest(days_ago):
                p.trust.clear()
                p.steps("claude-agent/mine", at - days_ago * 86_400_000)
                said = "\n".join(read.notes(read.Sum(), p))
                self.assertIn(f"mine as claude-sonnet-5-6 {note}" if note else "", said)
                self.assertEqual(bool(said), bool(note))

    def test_a_price_of_the_projects_own(self):
        """By the kit's name of the model, or for a new one. A kind of tokens without a price: the request has none."""
        (self.main / ".kit").mkdir()
        (self.main / ".kit/kit.json").write_text(json.dumps({"models": {
            "opus-5.6": {"price": {"in": 100, "out": 100, "read": 100, "write": 100}}, "new": {"id": NEW, "rank": 1, "price": {"in": 7}}}}), encoding="utf-8")
        p = prices.Prices(ask=False)
        for model, tokens, want in ((OPUS, (0, 0, 1_000_000, 0), 100), (NEW, (1_000_000, 0, 0, 0), 7), (NEW, (1_000_000, 0, 1, 0), None)):
            with self.subTest(model=model, tokens=tokens):
                got = p.cost(model, 0, tokens)
                self.assertEqual(got and sum(got), want)
        (self.main / ".kit/kit.json").write_text(json.dumps({"models": {"new": {"id": NEW, "rank": 1, "price": {"in": "7"}}}}), encoding="utf-8")
        self.assertIn("without quotes", self.refused("cost"))


class Cost(World):
    def setUp(self):
        super().setUp()
        self.chat("a", age=50 * HOUR, totals=(250_000, 0, 0, 0, 0))
        self.ask("a", "First job", 49 * HOUR)
        self.step("a", 48 * HOUR, tokens=(500_000, 0, 0, 0, 0))
        self.ask("a", "Second job", 3 * HOUR)
        self.step("a", 2 * HOUR, tokens=(250_000, 0, 0, 0, 0))
        self.step("a", HOUR, tokens=(250_000, 0, 0, 0, 0), kind="compaction")
        self.chat("kid", "reviewer", parent="a", totals=(1_000_000, 0, 0, 0, 0))
        self.step("kid", tokens=(1_000_000, 0, 0, 0, 0))
        self.chat("far", folder=self.other)
        self.step("far", tokens=(1_000_000, 0, 0, 0, 0))

    def test_by_role(self):
        """Only the window's requests, only this project's; a compaction costs and is no step."""
        said = self.tally("cost", "--since", "1d")
        self.assertIn("2 chats, 2 steps, 1 compactions, $6.00", said)
        self.assertIn("| builder | 1 | $2.00 | 33% | $2.000 | 1 |", said)
        self.assertIn("| reviewer | 1 | $4.00 | 67% |", said)
        self.assertIn("compactions, $3.00;", self.tally("cost", "--since", "3d", "--until", "90m").splitlines()[0])

    def test_what_is_missing_stands_beside_the_sum(self):
        self.step("a", model=NEW)
        self.step("a", tokens=None)
        for sid, role, model in (("b", "designer", NEW), ("c", "librarian", None)):
            self.chat(sid, role)
            self.step(sid, **({"model": model} if model else {"tokens": None}))
        said = self.tally("cost", "--since", "1d")
        for line in (f"NO PRICE: 2 requests on {NEW}", "NO TOKEN COUNT: 2 requests", "| builder | 1 | >= $2.00, 2 missing |", "| designer | 1 | unknown, 1 missing |",
                     "| librarian | 1 | unknown, 1 missing |", "compactions, >= $6.00, 4 missing", "| >= $0.667 | 3 |"):
            self.assertIn(line, said)
        self.assertNotIn("| $0.0", said)

    def test_one_role_one_model_the_weeks(self):
        self.step("a", model=HAIKU, tokens=(100_000, 0, 0, 0, 0))
        self.assertRegex(self.tally("cost", "--role", "reviewer"), r"The kid kid \| \$4\.00")
        self.assertIn("no chat of ghost", self.tally("cost", "--role", "ghost"))
        self.assertIn(f"| {HAIKU} | 1 | $0.01 |", self.tally("cost", "--model"))
        self.assertRegex(self.tally("cost", "--model", "haiku"), r"1 chats, 1 steps, 0 compactions, \$0\.01")
        self.assertRegex(self.tally("cost", "--weeks"), r"\| Role (\| \d{4}-W\d\d )+\|")

    def test_the_middle_of_a_roles_last_chats(self):
        """Of whole chats, whatever a chat of it had cut off; none with a model nobody knows the price of."""
        for n, size in enumerate((250_000, 500_000)):
            self.chat(f"more{n}", "reviewer")
            self.step(f"more{n}", tokens=(size, 0, 0, 0, 0))
        self.chat("odd", "reviewer")
        self.step("odd", model="x/nobody-knows", tokens=(9, 0, 0, 0, 0))
        self.assertEqual((cost.middle("reviewer"), cost.middle("reviewer", last=2), cost.middle("architect")), ((2.0, 3), (2.0, 1), None))

    def test_the_jobs_of_one_chat(self):
        self.assertRegex(self.tally("cost", "--session", "a"), r"2 jobs, \$4\.00; what its children cost: --tree\n(.*\n)+.*First job")
        said = self.tally("cost", "--session", "a", "--tree")
        self.assertRegex(said, r"2 jobs, \$8\.00, with 1 children")
        self.assertRegex(said, r"\$6\.00 \| 1 \| 0 \| 1, \$4\.00 \| Second job")

    def test_what_the_coding_tool_counted_and_no_message_holds(self):
        self.assertNotIn("NOT IN", self.tally("cost", "--since", "1d"))
        self.db.execute("update session_v2 set tokens_input = 2000000 where id = 'kid'")
        self.db.commit()
        for argv in (("cost", "--since", "1d"), ("since", "1d")):
            self.assertIn("NOT IN THE MESSAGES: 1.0M tokens of 1 chats", self.tally(*argv))
        for argv in ("days", "value"):
            self.assertIn("NOT IN THE MESSAGES: ", self.tally(argv))
        self.assertNotIn("NOT IN", self.tally("cost", "--since", "1d", "--until", "90m"))  # it went on after that

    def test_a_database_that_it_does_not_know(self):
        self.db.execute("drop table session_message")
        for argv in ("cost", "now", "days", "value", "since 1d"):
            with self.subTest(argv):
                self.chat(argv, busy=MIN)
                self.assertIn("no such table: session_message", self.refused(*argv.split()))
        self.assertRaises(common.Refused, live.live)

    def test_a_token_count_that_is_none(self):
        """Other names: no count. No numbers at all: a refusal. A database that is held: try again."""
        change = lambda what: self.db.execute("update session_message set data = json_set(data, '$.tokens', json(?)) where session_id = 'kid'", (what,)) and self.db.commit()  # noqa: E731
        change('{"prompt": 5, "output": 7}')
        self.assertIn("| reviewer | 1 | unknown, 1 missing |", self.tally("cost"))
        for what in ("7", '{"input": "7", "output": 1}', '{"input": 7, "output": 1, "cache": 3}'):
            with self.subTest(what):
                change(what)
                self.assertIn("a token count that is none", self.refused("cost"))
        with mock.patch.object(opencode, "database", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertIn("try again", self.refused("cost"))

    def test_since_the_limit_began(self):
        self.assertIn("no answer of the last day names a limit", self.refused("since"))
        end = NOW + 2 * HOUR
        self.step("a", MIN, native={"rateLimit": {"unifiedWindows": {"seven_day": {"resetsAt": NOW + 86400}, "five_hour": {"resetsAt": end, "utilization": 0.4}}}})
        said = self.tally("since")
        self.assertIn(f"since {read.when((end - 5 * HOUR) * 1000)}, when the five-hour limit began; 40% of it is used", said)
        self.assertRegex(said, r"builder: The a \| 2 \| 501,000 \|")
        self.assertRegex(self.tally("since", "1d", "kid"), r"ALL 1 \| 1 \| 1,000,000 \| 0 \| 0 \| 0 \| \$4\.00")

    def test_what_makes_no_sense_is_refused(self):
        for argv in ("cost --tree", "cost --session a --role b", "cost --weeks --model", "cost --role b --model",
                     "cost --since soon", "cost --session ghost", "cost --top 0", "eta", "days 0", "nonsense"):
            with self.subTest(argv):
                self.assertIn("fix:", self.refused(*argv.split()))
        self.assertIn("kit tally eta", self.tally("--help"))
        self.assertIn("kit tally eta", self.tally())


class Live(World):
    def test_another_coding_tool_has_no_record(self):
        """That is a refusal, neither a crash nor "nobody is at work"."""
        with mock.patch.object(common, "engine", return_value=object()):
            for argv in (["now"], ["cost"], ["days"], ["value"], ["since"]):
                with self.subTest(argv), self.assertRaisesRegex(common.Refused, "keeps no record"):
                    cli.main(["tally", *argv], now=NOW)
            self.assertIsNone(live.live())  # the page leaves its lines out

    def test_who_is_at_work(self):
        self.chat("a", "builder", busy=30 * MIN)
        self.step("a", 25 * MIN, tokens=(0, 0, 0, 500_000, 0))
        self.step("a", MIN, tokens=(1000, 0, 0, 98_000, 1000))
        self.step("a", 1, tokens=None)  # the one that runs
        self.chat("b", "designer", busy=10 * MIN)
        self.step("b", MIN, model=NEW)
        self.chat("idle")
        self.chat("far", folder=self.other, busy=MIN)
        self.chat("kid", "helper", parent="b", folder=self.top if selftest.loose(self.top) else self.main, busy=MIN)  # in no repository: its parent's
        a, b, kid = live.live()
        self.assertEqual({k: a[k] for k in ("role", "topic", "context", "limit", "usd", "cached", "sure")},
                         {"role": "builder", "topic": "The a", "context": 100_000, "limit": common.CONTEXT, "usd": 0.1286,
                          "cached": 598_000, "sure": True})
        self.assertEqual(a["since"], opencode._iso((NOW - 30 * MIN) * 1000))
        self.assertEqual((b["usd"], b["money"], b["unpriced"]), (None, "unknown, 1 missing", [NEW]))
        self.assertEqual((kid["id"], kid["context"], kid["usd"], kid["money"], kid["cached"]), ("kid", None, None, "unknown", None))  # its first request runs
        said = self.tally("now")
        self.assertIn("| builder | The a | 30 min | 100k of 350k | $0.13 | 598k |", said)
        self.assertIn(f"NO PRICE: {NEW}", said)
        self.assertIn("| builder | 2 | >= $0.13, 1 missing |", self.tally("cost"))  # the one that runs

    def test_a_request_without_tokens_is_missing(self):
        self.chat("a", busy=10 * MIN)
        self.step("a", 5 * MIN, tokens=None)
        self.step("a", MIN)
        one = live.live()[0]
        self.assertEqual((one["usd"], one["money"], one["least"]), (None, ">= $0.01, 1 missing", 0.006))

    def test_a_price_that_is_known_later(self):
        self.chat("a", busy=10 * MIN)
        self.step("a", MIN, model="claude-agent/mine", tokens=(1_000_000, 0, 0, 0, 0))
        self.assertIsNone(live.live()[0]["usd"])
        live._late["names"]["runs"].join(9)  # it writes the file too
        self.put("kit/tally-names.json", {"first": 1, "asked": NOW + 60, "names": {"claude-agent/mine": [[0, "claude-opus-5-6"]]}})
        self.assertEqual([(x["usd"], x["trust"]) for x in live.live()], [(4, [])])
        prices.names_file().unlink()
        live._kept.clear()
        self.names.side_effect, self.names.return_value = None, [{"providerID": "claude-agent", "id": "mine", "modelID": "claude-opus-5-6"}]
        said = self.tally("now")
        self.assertIn("PRICE ON TRUST: mine as claude-opus-5-6", said)
        self.assertEqual(live.live()[0]["trust"], ["mine as claude-opus-5-6"])  # nothing new was read: it is still so
        self.assertIn("| $4.00 |", said)  # a command may wait for the name, the window not

    def test_only_what_is_new_is_read(self):
        self.chat("a", busy=MIN)
        self.step("a", 50)
        self.step("a", 40, tokens=None)
        live.live()
        with mock.patch.object(live, "requests", wraps=read.requests) as asked:
            self.db.execute("update session_message set data = (select data from session_message where id = 'm1') where id = 'm2'")
            self.db.commit()
            self.step("a", 1, tokens=(200_000, 0, 0, 0, 0), kind="compaction")
            one = live.live()[0]
        self.assertEqual(asked.call_args.kwargs["after"], 1)
        self.assertEqual((one["usd"], one["context"]), (0.812, None))  # 2 * 0.006 + 0.8: the first read must not count twice
        self.db.execute("update session_v2 set time_idle = time_busy + 1")
        self.db.commit()
        self.assertEqual((live.live(), live._kept), ([], {}))
        self.assertIn("nobody is at work", self.tally("now"))

    def test_a_silent_one_may_have_ended(self):
        """A restart leaves its turn open for good: the coding tool is asked, at most once a minute."""
        self.chat("a", busy=HOUR)
        self.step("a", 30 * MIN)
        for said, want in ((None, [False]), ([], []), ([{"id": "a", "busy": True}], [True])):
            with self.subTest(said):
                live._late.clear()
                self.busy.reset_mock()
                self.busy.side_effect = common.Refused("no server", "none") if said is None else None
                self.busy.return_value = said
                self.assertEqual([x["sure"] for x in live.live(wait=9) + live.live(wait=9)], want * 2)
                self.assertEqual(self.busy.call_count, 1)
        live._late["busy"]["answer"] = {"a"}, time.time() - 6 * MIN
        self.assertFalse(live.live()[0]["sure"])  # an old yes is none
        live._late.clear()
        self.busy.side_effect = common.Refused("no server", "none")
        self.assertIn("silent for 30 min, the coding tool does not answer: may have ended", self.tally("now"))

    def test_the_window_never_waits(self):
        """The question runs beside it; until it is answered the last answer counts, unless the chat has moved since."""
        self.chat("a", busy=HOUR)
        self.step("a", 30 * MIN)
        go = threading.Event()
        self.addCleanup(go.set)
        self.busy.side_effect = lambda _: go.wait(20) and []
        began = time.monotonic()
        self.assertEqual([(x["sure"], x["asked"]) for x in live.live() + live.live()], [(False, None)] * 2)
        self.assertLess(time.monotonic() - began, 5)
        go.set()
        self.assertEqual(live.live(wait=9), [])
        with mock.patch.object(live, "SILENT_S", -99):
            self.step("a", int(NOW - time.time()) - 5)  # a sign of life after that answer
            one, = live.live()
        self.assertEqual((one["sure"], one["asked"] is None), (False, False))


class Eta(World):
    def test_from_ten_merges_on(self):
        jobs = [(f"job-{n}", 100 - n, n + 1) for n in range(9)]
        self.history(*jobs)
        self.assertEqual(eta.eta(["next"]), [{"id": "next", "low": None, "high": None, "from": "9 merges measured, 10 needed"}])
        self.assertIn("next: no estimate, 9 merges measured", self.tally("eta", "next"))
        self.history(*jobs, ("Merge branch 'main' into x", 80, 90), ("job-9", 50, 10), ("late", 5, 7))
        next_, late, early = eta.eta(["next", "late", "job-3"])
        self.assertEqual((late["low"], late["high"], late["took"]), (2.8, 8.2, 7.0))  # of 1 to 10 hours
        self.assertEqual((next_["low"], next_["high"], next_["from"]),
                         (3.0, 8.0, "any job here, its size is not known; 4 of 10 lay outside; the last 11 merges, first commit to merge"))
        self.assertEqual((early["low"], early["took"]), (None, 4.0))
        self.assertIn("late: a job here takes 2.8 to 8.2 h, its size is not known; 4 of 10 lay outside (the last 10 merges, first commit to merge); "
                      "it took 7.0 h", self.tally("eta", "late"))

    def test_the_kits_own_records_count_once_there_are_ten(self):
        self.history(*((f"job-{n}", 100 - n, 1) for n in range(10)))
        for one in merges():
            self.assertIsNone(one["kit"])
            at = lambda s: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(s))  # noqa: E731
            self.put(f"{one['id']}/merged.json", {"head": "h", "merge": one["sha"], "at": at(one["at"])})
            self.put(f"{one['id']}/batch.json", {"id": one["id"], "title": "t", "branch": "b", "base": None, "tree": None, "touch": [], "at": at(one["at"] - 3 * HOUR)})
        self.put("next/batch.json", {"id": "next", "title": "t", "branch": "b", "base": None, "tree": "x", "touch": [], "at": at(NOW - 2 * HOUR)})
        eta._kept[:] = None, []
        row = eta.eta(["next"])[0]
        self.assertEqual((row["low"], row["high"], row["from"]), (3.0, 3.0, "any job here, its size is not known; 4 of 10 lay outside; the last 10 merges, asked for to merge"))
        self.assertIn("it began 2.0 h ago", self.tally("eta", "next"))

    def test_several_are_not_summed(self):
        self.history(*((f"job-{n}", 100 - n, 2) for n in range(12)))
        self.assertEqual([x.partition(":")[0] for x in self.tally("eta", "a", "b", "job-3").strip().splitlines()], ["a", "b", "job-3"])

    def test_nothing_merged_yet(self):
        eta._kept[:] = None, []
        self.assertEqual(merges(), [])
        for argv, word in (("eta x", "no estimate, 0 merges measured"), ("days", "| merges | 0 "), ("value", ": 0 merges")):
            with self.subTest(argv):
                self.assertIn(word, self.tally(*argv.split()))


class Judged(World):
    TEXT = "# Review: `{}` \nVerdict: {}\n1. **must fix** [spec-gap] a\n2. **minor** [no-test] b\n3. major [drift] c\n"

    def test_what_a_review_says(self):
        self.put("one/review-1.md", self.TEXT.format("one", "CHANGES NEEDED"))
        self.put("one/review-1.json", {"n": 1, "head": "h", "verdict": "ready", "at": "2026-01-02T03:04:05"})
        self.put("one/review.md", self.TEXT.format("one", "CHANGES NEEDED"))  # what the reviewer wrote: `kit review` kept it as review-1
        self.put("old/review-2.md", self.TEXT.format("job-x", "CHANGES NEEDED"))
        self.put("old/review-3.md", self.TEXT.format("job-x", "GREEN WITH NOTES"))
        self.put("old/reviewer-brief.md", self.TEXT.format("job-x", "GREEN"))
        self.assertEqual(len(reviews.reviews()), 3)
        got = {(r["job"], r["yes"]): r for r in reviews.reviews()}
        self.assertEqual(set(got), {("one", True), ("job-x", False), ("job-x", True)})  # the record before the words
        self.assertEqual(got["job-x", True]["tags"], [("must fix", "spec-gap"), ("minor", "no-test"), ("major", "drift")])
        self.assertEqual(got["job-x", True]["weights"], ["must fix", "minor", "major"])
        self.assertEqual(reviews.rounds(got.values())["job-x"][1], 1)

    def test_the_verdict(self):
        """Too little, too near the line, no source or no price: unknown."""
        gap, a_run = "[spec-gap] of the causes", "$ a run"
        for name, line, usd, runs, seen, want in (
                ("good", {"week": 9, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100), "keep"), ("good, dear", {"week": 4, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100), "trim"),
                ("bad", {"week": 9, "good": {gap: {"most": .22}}}, 5, 2, (.6, 100), "trim"), ("bad, dear", {"week": 4, "good": {gap: {"most": .22}}}, 5, 2, (.6, 100), "may go"),
                ("few", {"week": 4, "good": {gap: {"most": .22}}}, 5, 2, (.6, 14), "unknown"), ("near", {"week": 4, "good": {gap: {"most": .22}}}, 5, 2, (.25, 20), "unknown"),
                ("none", {"week": 4, "good": {gap: {"most": .22}}}, 5, 2, (None, 0), "unknown"), ("no run", {"week": 4, "good": {gap: {"most": .22}}}, 0, 0, (.05, 100), "unknown"),
                ("no source", {"week": 4, "good": {"luck": {"most": 1}}}, 5, 2, (.05, 100), "unknown"), ("no line", {}, 5, 2, (.05, 100), "unknown"),
                ("one of 9 missing", {"week": 9, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100, 9), "unknown"), ("40 of 3000, far from its week", {"week": 9, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100, 40, 3000), "keep"), ("40 of 3000, near its week", {"week": 5.01, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100, 40, 3000), "unknown"),
                ("one of 999", {"week": 9, "good": {gap: {"most": .22}}}, 5, 2, (.05, 100, 999), "keep"),
                ("a run", {"week": 9, "good": {a_run: {"most": 1}}}, 6, 3, (.05, 100), "trim"), ("a run, near", {"week": 9, "good": {a_run: {"most": 2}}}, 6, 3, (.05, 100, 40, 3000), "unknown"),
                 ("no price", {"week": 9, "good": {gap: {"most": .22}}}, None, 2, (.05, 100), "unknown")):
            with self.subTest(name):
                one = read.Sum()
                one.parts = [usd or 1.0, 0, 0, 0]
                one.unpriced.update({NEW: 1} if usd is None else {})
                one.untold, one.steps = seen[2:] if seen[3:] else (len(seen) - 2, seen[2] if seen[2:] else 0)
                self.assertEqual(value._judge(line, one, runs, {gap: seen[:2]})[1], want)

    def test_the_week_in_a_table(self):
        self.history(("job-x", 0, 1))
        self.chat("a", "helper", age=0)
        for _ in range(3):
            self.step("a", 0, tokens=(1_000_000, 0, 0, 0, 0))
        self.tool("a", "write", 0, path="x.md", content="1. **major** a\ntext\n- [no-test] b")
        self.tool("a", "shell", 0, command="git commit -m x")
        said = self.tally("value")
        self.assertRegex(said, r"\| helper \| 1 \| \$12 \| 240% of \$5 \| .*only 1 \| 1 files, 2 findings, 1 commits \| \*\*unknown\*\*")
        self.assertNotIn("nothing measures it", said)

    def test_the_money_of_another_project(self):
        """Each request counts where the chat was at work then; what nobody can place makes a range, and a verdict only when both ends agree."""
        week = max(NOW - int(time.mktime((*time.localtime(NOW)[:2], time.localtime(NOW)[2] - time.localtime(NOW)[6], 0, 0, 0, 0, 0, -1))), 60)
        self.history(*((f"old-{n}", week / HOUR + 1 + n / 9, 1) for n in range(5, -1, -1)), *((f"job-{n}", 0, 1) for n in range(5)))
        self.chat("a", "coordinator", age=0)
        for ago, given in ((40, {"path": str(self.main / "a.py")}), (20, {"command": f"git -C '{self.top / 'other-wt' / 'gone'}' status"})):  # a removed lane
            self.tool("a", "shell", ago, **given)
            self.tool("a", "read", ago - 1, path=str(self.main / ".work/x/report.md"))  # says nothing: every job reports there
            self.step("a", ago - 5, tokens=(10_000_000, 0, 0, 0, 0))
        self.assertIn(" | 53% of $150 |", self.tally("value"))
        self.assertIn("$ a merge: $8.00, without $40.00 for other projects, line 10, of 5 |", self.tally("value"))
        self.assertRegex(self.tally("days", "1"), r"\$ a merge \| \$8, without \$40 for other projects \|")
        self.chat("b", "coordinator", age=0)
        self.step("b", 3, tokens=(1_250_000, 0, 0, 0, 0))  # names nothing
        self.assertIn("$ a merge: $8.00 to $9.00, without $40.00 for other projects, line 10, of 5 |", self.tally("value"))
        self.assertIn("**keep**", self.tally("value"))
        self.tool("b", "shell", 9, command=f"diff '{self.main / 'a.py'}' {self.other / 'b.py'} https://example.com/x")
        self.step("b", 2, tokens=(50_000_000, 0, 0, 0, 0))
        self.assertRegex(self.tally("value"), r"\$8\.00 to \$49\.00, without \$40\.00 for other projects, line 10, of 5 \|.*unknown")  # only the two ends differ
        self.step("b", 1, tokens=None)
        self.assertIn(" | >= 190% of $150 |", self.tally("value"))
        self.assertRegex(self.tally("value"), r"\$8\.00 to >= \$49\.00, without \$40\.00 for other projects, line 10, of 5; over one request in ten is missing.*unknown")

    def test_where_a_request_was_at_work(self):
        gone, broken = self.top / f"{self.main.name}-wt" / "gone", self.top / f"{self.main.name}-wt" / "broken"
        broken.mkdir(parents=True)
        (broken / ".git").write_text("gitdir: /nowhere")  # a lane that git has forgotten
        (self.top / ".-wt").mkdir()
        own, other = self.main / "a.py", self.other / "b.py"
        for n, (calls, want) in enumerate((
                ([(9, {"path": str(own)})], "own"), ([(9, {"command": f"cat '{gone}/x y.py'"})], "own"), ([(9, {"workdir": str(broken)})], "own"),
                *([([(9, {"path": f"{self.main}/../nothing/x"})], "unclear"), ([(9, {"path": f"{self.top}/.-wt/x"})], "unclear")] if selftest.loose(self.top) else []),
                ([(9, {"path": str(own)}), (8, {"path": str(other)})], "other"), ([(9, {"path": str(own)}), (3, {"path": str(other)})], "own"),
                ([(3, {"path": str(own)})], "own"), ([(8, {"command": "ls"}), (3, {"path": str(own)})], "unclear"),  # what it did before that call nobody knows
                ([(9 * HOUR, {"path": str(own)}), (3, {"path": str(other)})], "own"),  # from before the window
                ([(9, {"command": f"diff '{own}' {other}"})], "unclear"), ([(9, {"command": f"curl https://example.com{own.as_posix()[2:]}"})], "unclear"))):
            with self.subTest(calls=calls):
                self.chat(f"c{n}")
                for age, given in calls:
                    self.tool(f"c{n}", "shell", age, **given)
                with read.database() as db:
                    where = read.placed(db, {f"c{n}": {"folder": str(self.main)}})
                self.assertEqual(where(read.Request(f"c{n}", (NOW - 5) * 1000, 0, True, OPUS, None, 0)), want)
        common.run(["git", "init", "-q", "-b", "main", ".vibecode"], 60)
        forgotten = self.main / ".vibecode/jobs/broken"
        shutil.copytree(broken, forgotten)
        for path in (broken, forgotten):  # with a hidden folder: a lane of the older kit, and one of this kit
            with self.subTest(path=path):
                self.assertEqual(read._whose(path, common.home(), {}), "own")


class Days(World):
    def test_side_by_side(self):
        noon = time.mktime((*time.localtime(NOW)[:3], 0, 0, 0, 0, 0, -1)) - 12 * HOUR  # yesterday
        ago = lambda minutes: int(NOW - noon - minutes * MIN)  # noqa: E731
        self.history(("job-x", ago(5) / HOUR, 1))
        self.chat("a", age=3 * 86400)
        self.step("a", ago(0), tokens=(1_000_000, 0, 0, 0, 0))
        self.step("a", ago(12 * 60), tokens=(250_000, 0, 0, 0, 0))  # at midnight: of today
        self.step("a", ago(12 * 60) + 1, tokens=(1_000_000, 0, 0, 0, 0))
        self.tool("a", "write", ago(20), took=0, path="a.py", content="x")
        self.tool("a", "read", ago(0), took=60)
        self.tool("a", "read", ago(2), took=60, offset=3)  # the minute between counts: 3 in all
        self.tool("a", "shell", ago(10), took=600, command="wait")  # it waits
        self.tool("a", "shell", ago(30), took=60, command="git grep x", exit=1)
        self.tool("a", "shell", ago(40), took=60, command="tests", exit=1)
        self.tool("a", "subagent", ago(50), took=60, status="error", error={"type": "permission.rejected"})
        self.tool("a", "subagent", ago(60), took=60, sessionID="k")
        self.put("ci/abc.json", {"sha": "s", "at": noon, "verdict": "GREEN", "seconds": 600})
        self.put("ci/abc/result.json", {"sha": "s", "at": noon, "verdict": "GREEN", "seconds": 600})
        self.put("ci/half.json", '{"sha": ')
        self.put("ci/list.json", "[1]")
        cells = [[y.strip() for y in x.split("|")] for x in self.tally("days", "2").splitlines() if x.startswith("|")]
        rows = {x[1]: x[2] for x in cells}
        for name, want in {"$": "$8.00", "$ a step": "$4.000", "read a step": "1.0M", "merges": "1", "$ a merge": "$4 to $8", "lines changed, no .md": "3",
                           "hours at work, all agents": "0.1", "tool calls": "8", "of them failed": "2, 25%", "no permission": "1", "files read whole": "50%",
                           "children: new, sent on, failed": "0, 1, 1", "gate runs": "1", "they said": "GREEN 1", "minutes of a run, middle": "10",
                           "reviews": "0", "ask for changes": "-"}.items():
            with self.subTest(name):
                self.assertEqual(rows[name], want)
        self.assertEqual(rows["$ an hour at work"], "$68.57")  # 7 minutes
        self.assertEqual(cells[2][3], "$1.00")


if __name__ == "__main__":
    unittest.main()
