"""`kit walk` with a real browser, by hand: a small shop with a right and a broken step, step files that only look as if all went
well, walks that would have gone to the owner's running app or his second server, one killed in the middle.

  python -I -X utf8 core/walk/tests/by_hand.py <a node_modules folder that holds @playwright/test>

It works in a folder of its own with free ports, and prints what it saw. Exit 0 when all of it was as it should be."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import test_walk as world  # noqa: E402 - it puts the kit on the path
import walk_copy  # noqa: E402
import walk_report  # noqa: E402

SHOP = """import http.server, os, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open(sys.argv[1], "a") as f: f.write(sys.argv[2] + " " + self.path + "\\n")
        if self.path == "/away" and os.path.exists("away"):
            self.send_response(302); self.send_header("Location", open("away").read()); self.end_headers(); return
        if self.path == "/two":
            self.send_response(302); self.send_header("Location", f"http://localhost:{sys.argv[3]}/"); self.end_headers(); return
        self.send_response(200); self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(b"<h1>Shop</h1><button onclick=\\"this.nextSibling.textContent='1 in the basket'\\">Buy</button><p>empty</p>")
    def log_message(self, *a): pass
if len(sys.argv) > 3:
    import threading
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[3])), H).serve_forever, daemon=True).start()
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), H).serve_forever()
"""
CONFIG = "module.exports = { testDir: 'try', use: { baseURL: process.env.WALK_URL, screenshot: 'only-on-failure' }, expect: { timeout: 2000 } };\n"
STEPS = """const { test, expect } = require(%s);
test('buy something', async ({ page }) => {
  await test.step('open the shop', async () => { await page.goto('/'); await expect(page.locator('h1')).toHaveText('Shop'); });
  await test.step('press Buy', async () => { await page.getByRole('button').click(); await expect(page.locator('p')).toHaveText('1 in the basket'); });
  await test.step('go to the till', async () => { await expect(page.getByText('Pay now')).toBeVisible(); });
});
test('the shop has a name', async ({ page }) => { await page.goto('/'); await expect(page.locator('h1')).toBeVisible(); });
"""
AWAY = "const { test, expect } = require(%s);\ntest('see the shop', async ({ page }) => { await page.goto(%s); await expect(page.locator('h1')).toHaveText('Shop'); });\n"
ASKS = "const { test, expect } = require(%s);\ntest('the page asks', async ({ page }) => { await page.goto('/'); await expect(page.locator('h1')).toBeVisible(); await page.evaluate((x) => fetch(x).catch(() => 0), %s); });\n"
# What only looks as if all went well, and some right ones that look odd: (its text, the verdict, what is said). SEE looks at the page, BAD fails.
SEE, BAD = "await expect(page.locator('h1')).toBeVisible();", "await expect(page.getByText('Pay now')).toBeVisible();"
IN = lambda body: "test('a', async ({ page }) => { await page.goto('/'); %s });" % body
STEP = lambda body, name="ask": "await test.step('%s', async (step) => { %s });" % (name, body)
LOOKS = {"a step that is skipped": (IN(STEP(SEE, "open") + STEP("step.skip(true, 'no model');")), "PARTLY", "walked, but for: a › ask (skipped by the step file itself)"),
         "a step that is not skipped": (IN(STEP("step.skip(false, 'no model');" + SEE)), "PASS", ""),
         "test.step.skip": (IN(SEE + "await test.step.skip('ask', async () => {});"), "PARTLY", "a › ask"),
         "test.fail": (IN("test.fail(); " + STEP(BAD)), "FAIL", 'a › ask: "Pay now" is not on the page'),
         "an error that the file catches": (IN(STEP(SEE + "try { " + STEP("throw new Error('no');") + " } catch {}", "open")), "FAIL", "a › open › ask: no"),
         "one that is repeated": (IN("for (const n of [1, 2]) try { " + STEP(SEE + "if (n < 2) throw new Error('no');") + " } catch {}"), "PASS", ""),
         "test.only": (IN(SEE).replace("test(", "test.only(", 1) + "\ntest('b', async ({ page }) => { await page.goto('/'); });", "UNJUDGED", "b: it is in the file"),
         "no page at all": (IN(SEE) + "\ntest('b', async () => { expect(1).toBe(1); });", "UNJUDGED", "b: nobody saw its browser at the copy"),
         "only Node asks": ("test('a', async ({ request }) => { expect((await request.get('/')).ok()).toBe(true); });", "UNJUDGED", "a: nobody saw its browser at the copy"),
         "the copy's own second port": (IN("await page.goto('/two'); " + SEE), "PASS", ""),
         "tests side by side": ("test.describe.configure({ mode: 'parallel' });\n" + "\n".join(IN(SEE + "await page.waitForTimeout(3000);").replace("'a'", f"'{x}'") for x in "ab"), "UNJUDGED", "side by side"),
         # a pass needs a check in each step, and none that failed
         "a check swallowed in a step": (IN(STEP("try { " + BAD + " } catch {}")), "FAIL", 'a › ask: "Pay now" is not on the page'),
         "a check swallowed without a step": (IN("try { " + BAD + " } catch (e) { console.log(e.message); }"), "FAIL", 'a: "Pay now" is not on the page'),
         "a check not waited for, and swallowed": (IN(STEP(BAD.replace("await ", "").replace(";", ".catch(() => {});"))), "", "a › ask"),
         "steps from an empty list": (IN(SEE + "for (const s of []) await test.step(s.name, s.go);"), "UNJUDGED", "it makes a step from a list"),
         "a step with nothing in it": (IN(STEP(SEE, "open") + STEP("")), "UNJUDGED", "a › ask: step 2 checks nothing"),
         "an expect that asks nothing": (IN(STEP("expect(await page.getByText('Pay now').isVisible());")), "UNJUDGED", "step 1 checks nothing"),
         "a click only if it is there": (IN(STEP("if (await page.getByText('Pay now').isVisible()) await page.getByText('Pay now').click();")), "UNJUDGED", "step 1 checks nothing"),
         "a click that failed, swallowed": (IN(STEP("await page.getByText('Pay now').click({ timeout: 800 }).catch(() => {});")), "UNJUDGED", "step 1 checks nothing"),
         "expect.poll": (IN("let n = 0;" + STEP("await expect.poll(() => ++n).toBe(3);")), "PASS", ""),
         "toPass": (IN("let n = 0;" + STEP("await expect(async () => { n++; await expect(page.getByText(n < 2 ? 'Pay now' : 'Shop')).toBeVisible({ timeout: 300 }); }).toPass();")), "PASS", ""),
         "a hint closed if it is there": (IN(STEP("await page.getByText('Hint').click({ timeout: 300 }).catch(() => {}); await expect(page.getByText('Hint')).toBeHidden();")), "PASS", ""),
         "steps side by side": (IN("await Promise.all([" + ", ".join("test.step('%s', async () => { %s })" % (x, SEE) for x in "bc") + "]);"), "PASS", "")}
HANGS = "const { test } = require(%s);\ntest('waits', async ({ page }) => { test.setTimeout(0); await page.goto('/'); await page.waitForTimeout(600000); });\n"


def browsers(turns):
    """The browsers that run now with a profile in the copy's folder below `turns`; on macOS and Linux it is in the system's, so there all of a test runner."""
    if walk_copy.WIN:
        said = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object ExecutablePath -like '*ms-playwright*' | Where-Object CommandLine -like '*--user-data-dir=" + str(turns) + "*' | ForEach-Object ProcessId"], capture_output=True, text=True).stdout
    else:
        said = "\n".join(x for x in subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, text=True).stdout.splitlines() if "ms-playwright" in x)
    return {x.split()[0] for x in said.splitlines() if x.split()}


def main(modules):
    runner = Path(modules).resolve() / "@playwright" / "test"
    top, turns, wrong = Path(tempfile.mkdtemp()).resolve(), Path(tempfile.mkdtemp()).resolve(), []
    own, api, port, seen = world.free_port(), world.free_port(), world.free_port(), turns / "seen"

    def put(path, text):
        (top / path).parent.mkdir(parents=True, exist_ok=True), (top / path).write_bytes(text.encode())

    def check(what, ok):
        print(f"{'ok ' if ok else 'BAD'} {what}", flush=True)
        wrong.extend([what] * (not ok))
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=top, check=True, capture_output=True)
    put("shop.py", SHOP), put("playwright.config.js", CONFIG), put("try/shop.try.spec.js", STEPS % json.dumps(str(runner))), put(".gitignore", ".work/\n")
    put(".kit/app.json", json.dumps({"up": "x", "url": f"http://127.0.0.1:{own}", "second": {"up": f'{world.PY} shop.py "{seen}" {{port}} {{port2}}', "port": port}, "walks": "try",
                                     "walk": f'node "{runner / "cli.js"}" test {{spec}} --output {{out}} --reporter=line,json'}))
    git("init", "-q", "-b", "main"), git("add", "-A"), git("commit", "-q", "-m", "one")
    owner = subprocess.Popen([sys.executable, "-I", "shop.py", str(seen), str(own), str(api)], cwd=top, **world.ALONE)
    call = [sys.executable, "-I", "-X", "utf8", str(HERE.parent / "walk.py"), "run", "--top", str(top), "--settings", str(top / ".kit/app.json"), "--out", str(top / ".work/job"), "--turns", str(turns), "--name", "job"]
    asked = lambda: seen.read_text().count(f"{own} ") if seen.exists() else 0
    gone = lambda: not walk_copy.taken(port) and not [p for p in (turns / "copies").glob("*") if p.is_dir()]
    try:
        began = time.monotonic()
        done = subprocess.run(call, capture_output=True, text=True, encoding="utf-8")
        print(done.stderr + done.stdout + f"({time.monotonic() - began:.1f} s, exit {done.returncode})")
        v = walk_copy.read(top / ".work/job/walk.json")
        check("two steps and the second test ok, the third step broken", [r["ok"] for r in v["steps"]] == [True, True, False, True])
        bad = next(r for r in v["steps"] if r["ok"] is False)
        check("the broken one is named with its reason and place", "go to the till" in bad["step"] and bad["error"] == '"Pay now" is not on the page' and bad["where"] == "try/shop.try.spec.js:5")
        check("its picture is one", Path(bad.get("picture", ".none")).is_file() and Path(bad["picture"]).read_bytes()[1:4] == b"PNG")
        check("the copy is gone", gone())
        his, name = f"http://localhost:{own}", json.dumps(str(runner))
        for n, (text, *_) in enumerate(LOOKS.values()):
            put(f"try/look{n}.try.spec.js", f"const {{ test, expect }} = require({name});\n{text}\n")
        (top / "try/shop.try.spec.js").unlink(), git("add", "-A"), git("commit", "-q", "-m", "looks")
        subprocess.run(call, capture_output=True)
        v = walk_copy.read(top / ".work/job/walk.json")
        for n, (what, (_, verdict, said)) in enumerate(LOOKS.items()):
            rows = [r for r in v["steps"] if r["file"] == f"try/look{n}.try.spec.js"]
            check(f"{what}: {walk_report.verdict(rows)} {walk_report.why(rows)}", (walk_report.verdict(rows) == verdict or not verdict and walk_report.verdict(rows) != "PASS") and said in walk_report.why(rows))
            (top / f"try/look{n}.try.spec.js").unlink()
        check("all of them together are no pass", v["verdict"] == "FAIL")
        for what, files, *port_ in (("the runner's settings name his app", {"playwright.config.js": CONFIG.replace("process.env.WALK_URL", f"'{his}'"), "try/shop.try.spec.js": AWAY % (name, "'/'")}),
                            ("a page asks his second server", {"try/shop.try.spec.js": ASKS % (name, f"'http://localhost:{api}/'")}, api),
                            ("by its name with a dot", {"try/shop.try.spec.js": ASKS % (name, f"'http://localhost.:{api}/'")}, api),
                            ("by its old number in a new one", {"try/shop.try.spec.js": ASKS % (name, f"'http://[::ffff:127.0.0.1]:{api}/'")}, api),
                            ("by its number", {"try/shop.try.spec.js": ASKS % (name, f"'http://127.0.0.1:{api}/'")}, api),
                            ("at the new kind of address", {"try/shop.try.spec.js": ASKS % (name, f"'http://[::1]:{api}/'")}, api),
                            ("a helper names it", {"try/helper.js": f"exports.at = '{his}/';\n", "try/shop.try.spec.js": AWAY % (name, "require('./helper.js').at")}),
                            ("the copy sends the browser on to it", {"away": his + "/", "try/shop.try.spec.js": AWAY % (name, "'/away'")})):
            put("playwright.config.js", CONFIG)
            for path, text in files.items():
                put(path, text)
            git("add", "-A"), git("commit", "-q", "-m", what)
            had = asked()
            done = subprocess.run(call, capture_output=True, text=True, encoding="utf-8")
            print(done.stdout.splitlines()[0])
            v = walk_copy.read(top / ".work/job/walk.json")
            check(f"{what}: red, and it was asked for nothing", (done.returncode, v["verdict"]) == (1, "FAIL") and (f"it went to port {api} on this machine, which is not the copy's" if port_ else "went to the owner's own app") in v["why"] and asked() == had and gone())
        put("playwright.config.js", CONFIG)
        put("try/shop.try.spec.js", HANGS % json.dumps(str(runner)))
        before = browsers(turns)
        proc = subprocess.Popen(call, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **world.ALONE)
        check("a browser walks", bool(walk_copy.until(lambda: browsers(turns) - before, 60)))
        mine = browsers(turns) - before
        proc.kill(), proc.wait()
        check("killed in the middle: the copy is gone, and on Windows its browser's profile with it", bool(walk_copy.until(gone, 60)))
        check("and its browser too", bool(walk_copy.until(lambda: not browsers(turns) & mine, 30)))
        check("the owner's app runs on, and nobody asked it for anything", owner.poll() is None and walk_copy.taken(own) and f"{own} " not in seen.read_text())
    finally:
        walk_copy.stop(owner.pid, walk_copy.born(owner.pid)), owner.wait()
        walk_copy.tidy(turns / "copies"), walk_copy.remove(turns)
        if not wrong:
            walk_copy.remove(top)
    print("ALL AS IT SHOULD BE" if not wrong else f"{len(wrong)} WRONG, see {top}")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]) if len(sys.argv) == 2 and os.path.isdir(sys.argv[1]) else print(__doc__) or 2)
