"""order.py over a backlog written here: `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "order.py"
BACKLOG = """# Backlog: open batches, in order

**Tiers:** speed last.

| # | Batch | What | Status | Waits on | Same files as | Spec |
|---|---|---|---|---|---|---|
| 1 | `alpha` First | a | ready to build | nothing | none | `docs/specs/alpha.md` |
| 2 | `beta` Second | b | ready to build | nothing | none | `docs/specs/beta.md` |
| 3  | `gamma` Third | c | needs grooming | `beta` | none | `docs/specs/gamma.md` |
| 4 | `delta` Fourth | d | ready to build | nothing | none | `docs/specs/delta.md` |

Text after the table stays.
"""


class Order(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        self.backlog = self.root / "docs/BACKLOG.md"
        self.backlog.write_bytes(BACKLOG.replace("\n", "\r\n").encode())    # a CRLF file stays CRLF
        self.log = self.root / "docs/log/order.md"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *args):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "--root", str(self.root), *args],
                              capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout + done.stderr

    def ids(self):
        return re.findall(r"^\| (\d+) \| `(\w+)`", self.backlog.read_bytes().decode(), re.M)

    def test_check_warns_on_a_wait_for_a_built_row(self):
        """A `Waits on` cell naming a row whose spec is in docs/specs/done/: a WARN, never a red; a cell that starts
        `nothing` waits on nothing, whatever it names after."""
        done = self.root / "docs/specs/done"
        for cell, built, warned in (("`beta`", "beta", True), ("`beta`", "alpha", False),
                                    ("nothing (was `beta`)", "beta", False)):
            with self.subTest(cell=cell, built=built):
                self.backlog.write_text(BACKLOG.replace("needs grooming | `beta` |", f"needs grooming | {cell} |"),
                                        encoding="utf-8")
                for f in done.glob("*.md") if done.is_dir() else ():
                    f.unlink()
                done.mkdir(parents=True, exist_ok=True)
                (done / f"{built}.md").write_text("# done\n", encoding="utf-8")
                rc, out = self.run_tool("check")
                self.assertEqual(rc, 0, out)
                want = "WARN `gamma` waits on `beta`, built (docs/specs/done/beta.md): take it out of the Waits on cell"
                self.assertEqual(want in out, warned, out)

    def test_top_moves_stamps_renumbers_and_logs(self):
        rc, out = self.run_tool("word", 'Do "delta" first, then gamma', "--rows", "delta,gamma", "--top")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ids(), [("1", "delta"), ("2", "gamma"), ("3", "alpha"), ("4", "beta")])
        raw = self.backlog.read_bytes().decode()
        self.assertNotIn("\n\n", raw.replace("\r\n", "\r"))                      # no LF-only line crept in
        self.assertIn("| 1 | `delta` Fourth | d | ready to build (owner ", raw)
        self.assertIn("| 4 | `beta` Second | b | ready to build | nothing | none | `docs/specs/beta.md` |", raw)
        self.assertTrue(raw.endswith("Text after the table stays.\r\n"))
        line = self.log.read_text(encoding="utf-8").splitlines()[-1]
        self.assertRegex(line, r"^- \d{4}-\d\d-\d\d \d\d:\d\d WORD rows=delta,gamma move=top "
                               r"quote=\"Do 'delta' first, then gamma\"$")
        self.assertIn("-| 4 | `delta`", out)                                       # the diff is printed
        rc, out = self.run_tool("check")
        self.assertEqual(rc, 0, out)
        self.assertIn("order check: 0 red (4 rows, 2 rows with a word)", out)

    def test_after_hold_needs_status_drop(self):
        self.assertEqual(self.run_tool("word", "alpha after delta", "--rows", "alpha", "--after", "delta")[0], 0)
        self.assertEqual([i for _, i in self.ids()], ["beta", "gamma", "delta", "alpha"])
        self.assertEqual(self.run_tool("word", "beta: rethink the export", "--rows", "beta",
                                       "--needs", "product: CSV or JSON?")[0], 0)
        raw = self.backlog.read_bytes().decode()
        self.assertIn("| `beta` Second | b | held, needs product: CSV or JSON? (owner ", raw)
        self.assertIn('was="ready to build" needs="product: CSV or JSON?"', self.log.read_text(encoding="utf-8"))
        self.assertEqual(self.run_tool("check")[0], 0)
        self.assertEqual(self.run_tool("word", "beta is fine now", "--rows", "beta", "--status", "ready to build")[0], 0)
        self.assertIn("| `beta` Second | b | ready to build (owner ", self.backlog.read_bytes().decode())
        self.assertEqual(self.run_tool("word", "never gamma", "--rows", "gamma", "--drop")[0], 0)
        self.assertEqual([i for _, i in self.ids()], ["beta", "delta", "alpha"])
        rc, out = self.run_tool("check")
        self.assertEqual(rc, 0, out)

    def test_check_finds_a_row_moved_against_the_word(self):
        self.run_tool("word", "delta first", "--rows", "delta", "--top")
        self.run_tool("word", "alpha after beta", "--rows", "alpha", "--after", "beta")
        raw = self.backlog.read_bytes().decode()
        rows = [ln for ln in raw.split("\r\n") if ln.startswith("| ") and "`" in ln]
        new = raw.replace(rows[0], "| 1 | `epsilon` New | e | ready to build | nothing | none | |\r\n"
                          + rows[0].replace("| 1 |", "| 2 |", 1))                 # another session adds a row on top
        new = new.replace("| 2 | `beta`", "| 3 | `beta`").replace("| 3 | `alpha`", "| 4 | `alpha`")
        new = new.replace("| 4 | `gamma`", "| 5 | `gamma`")
        self.backlog.write_bytes(new.encode())
        rc, out = self.run_tool("check")
        self.assertEqual(rc, 1, out)
        self.assertIn("RED  `delta` came first by the owner's word, now under unstamped `epsilon`", out)
        self.backlog.write_bytes(BACKLOG.replace("| 3  | `gamma`", "| 7 | `gamma`").encode())   # a hand edit
        rc, out = self.run_tool("check")
        self.assertIn("RED  `alpha` goes after `beta` by the owner's word, now on the wrong side", out)
        self.assertIn("RED  `delta` came first by the owner's word, now under unstamped `alpha`", out)
        self.assertIn("RED  the # column is not 1..n in order: `#` is the build position", out)

    def test_check_finds_a_row_under_a_later_tier(self):
        """The owner's ask in tier 2 sat under tier 3's rows and was built last (trial split-2-c)."""
        tiers = ("**Tiers:**\n\n- **Tier 1, core:** `alpha`, `beta`.\n- **Tier 2, every use:** `delta` (owner, an ask)."
                 "\n- **Tier 3, upkeep:** `gamma`, `docs/VISION.md`.\n- **After v1:** `epsilon`.\n")
        for order, red in ((("alpha", "beta", "gamma", "delta"), "`delta` (Tier 2, every use) is under `gamma` (Tier 3"),
                           (("alpha", "delta", "beta", "gamma"), "`beta` (Tier 1, core) is under `delta` (Tier 2"),
                           (("alpha", "beta", "delta", "gamma"), None)):
            with self.subTest(order=order):
                body = [ln for ln in BACKLOG.split("\n") if re.match(r"\| \d+ +\| `", ln)]
                rows = {re.search(r"`(\w+)`", ln).group(1): ln.split("|", 2)[2] for ln in body}
                moved = "\n".join(f"| {n} |{rows[i]}" for n, i in enumerate(order, 1))
                text = BACKLOG.replace("**Tiers:** speed last.\n", tiers).replace("\n".join(body), moved)
                self.backlog.write_text(text, encoding="utf-8")
                rc, out = self.run_tool("check")
                self.assertEqual(rc, 1 if red else 0, out)
                if red:
                    self.assertIn(f"RED  {red}", out)
        with self.subTest(word="a tier 3 row on top by the owner's word"):    # the owner's word beats the tiers
            self.backlog.write_text(BACKLOG.replace("**Tiers:** speed last.\n", tiers), encoding="utf-8")
            self.assertEqual(self.run_tool("word", "gamma first", "--rows", "gamma", "--top")[0], 0)
            rc, out = self.run_tool("check")
            self.assertEqual(rc, 0, out)

    def test_refuses_without_writing(self):
        before = self.backlog.read_bytes()
        rc, out = self.run_tool("word", "x", "--rows", "alpha,nope", "--top")
        self.assertEqual(rc, 1, out)
        self.assertIn("`nope` (0x)", out)
        rc, out = self.run_tool("word", "x", "--rows", "alpha", "--after", "alpha")
        self.assertEqual(rc, 2, out)
        rc, out = self.run_tool("word", "x", "--rows", "alpha", "--top", "--hold")
        self.assertEqual(rc, 2, out)                                                # one move at a time
        rc, out = self.run_tool("word", "x", "--rows", "alpha", "--top", "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("would log:", out)
        rc, out = self.run_tool("word", "x", "--rows", "alpha", "--tpo")
        self.assertEqual(rc, 2, out)
        self.assertEqual(self.backlog.read_bytes(), before)
        self.assertFalse(self.log.exists())

    def test_the_row_ledger_hands_out_each_name_once_and_check_finds_a_row_without_one(self):
        led = self.root / "work/row-numbers.md"
        res = lambda *a: self.run_tool("reserve", *a, "--ledger", str(led))  # noqa: E731
        rc, out = res("epsilon", "--by", "product")
        self.assertEqual((rc, "no row ledger" in out), (1, True), out)            # no ledger: no number, no file
        self.assertFalse(led.exists())
        rc, out = self.run_tool("check")
        self.assertEqual(rc, 0, out)
        self.assertIn("ledger not read: no row ledger", out)                       # none found: one line, no red
        rc, out = res("--start", "10")
        self.assertEqual(rc, 0, out)
        self.assertEqual(re.findall(r"^\| (\d+) \| `(\w+)` \| start", led.read_text(encoding="utf-8"), re.M),
                         [("10", "alpha"), ("11", "beta"), ("12", "gamma"), ("13", "delta")])
        self.assertEqual(res("--start", "20")[0], 1)                                # never started twice
        for args, want in ((("epsilon", "--by", "product"), (0, "14")), (("epsilon", "--by", "product"), (0, "14")),
                           (("zeta", "--by", "coordinator", "--note", "from the owner"), (0, "15"))):
            rc, out = res(*args)
            self.assertEqual((rc, out.split()[0]), want, args)
            self.assertIn("its `#` cell is its place in the table: `order.py renumber`", out)  # an id, not a `#`
        before = led.read_bytes()
        rc, out = res("epsilon", "--by", "coordinator")
        self.assertEqual((rc, "`epsilon` is taken by product" in out), (1, True), out)  # two sessions, one name
        for args, code in ((("bad|name", "--by", "x"), 1), (("eta",), 2), (("eta", "--start", "3"), 2)):
            self.assertEqual(res(*args)[0], code, args)
        self.assertEqual(led.read_bytes(), before)
        rc, out = self.run_tool("check", "--ledger", str(led))
        self.assertEqual(rc, 0, out)
        self.assertIn("ledger check: 0 red (numbers from 10 on", out)
        raw = self.backlog.read_bytes().decode()
        self.backlog.write_bytes(raw.replace("| 4 | `delta`", "| 5 | `theta` Fifth | e | ready | nothing | none | - |"
                                             "\r\n| 4 | `delta`").encode())
        with led.open("a", encoding="utf-8") as f:
            f.write("| 16 | `alpha` | product | x | |\nnot a ledger line\n")
        rc, out = self.run_tool("check", "--ledger", str(led))
        self.assertEqual(rc, 1, out)
        self.assertIn("RED  `theta`: no line in the ledger", out)
        self.assertIn("RED  `alpha`: the ledger gives it 2 numbers (10, 16)", out)
        self.assertIn("WARN ledger line ", out)
        self.assertIn("never a `reserve` number (`order.py renumber` sets it)", out)  # `theta` sits at 4 with # 5
        self.assertEqual(self.run_tool("renumber")[0], 0)
        rc, out = self.run_tool("check", "--ledger", str(led))
        self.assertNotIn("the # column", out)
        self.assertIn("| 4 | `theta` Fifth |", self.backlog.read_bytes().decode())


if __name__ == "__main__":
    unittest.main()
