"""The whole way in a real browser: a copy of a small app is started, looked at and ended. Its page with one fault of each kind
shows exactly these, the same page without them shows none; what cannot be judged is said, and nothing outlives a run. It needs a Playwright, which the kit does not have: name a folder
whose `node_modules` holds one in PICTURES_PLAYWRIGHT."""
import contextlib
import http.server
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import common
import selftest
from pictures import run

THERE = os.environ.get("PICTURES_PLAYWRIGHT", "")
PAGE = """<!doctype html><meta charset="utf-8"><title>sample</title><style>
:root { --quick: 100ms; --slow: 200ms; --out: cubic-bezier(0.23, 1, 0.32, 1); }
body { margin: 0; font: 16px/24px sans-serif; color: #222; background: #fff; }
button { position: relative; display: block; width: 200px; height: 32px; margin: 8px; border: 0; background: #eee; color: #222; font: inherit; cursor: pointer;
  transition: background-color var(--quick) var(--out); }
button:hover { background: #ddd; }
.list { margin: 8px; width: 300px } .list div { height: 24px } .late { height: 40px }
.menu { position: absolute; left: 400px; top: 40px; width: 300px; transform-origin: 25%% 0; background: #fff; border: 1px solid #888; animation: in var(--slow) var(--out); }
@keyframes in { from { opacity: 0; transform: translateY(8px) scale(0.8); } }
.note { margin: 8px; color: #333; width: 300px }
.card { position: absolute; left: 640px; top: 8px; width: 240px } .card button { width: auto; height: 28px; margin: 0; padding: 0 10px }
.head, .row, .btns, .foot { display: flex; align-items: center; gap: 8px; margin-bottom: 12px } .btns { flex-wrap: wrap }
kbd { border: 1px solid #888; padding: 0 4px } svg { width: 16px; height: 16px; flex: none; fill: none; stroke: #333; stroke-width: 2 }
.bell { position: relative } .bell b { position: absolute; left: 4px; top: -6px; padding: 0 4px; font: 10px/14px sans-serif; background: #222; color: #fff }
.find { position: relative } .find svg { position: absolute; left: 6px; top: 6px } .find input { box-sizing: border-box; width: 160px; height: 28px; padding-left: 28px; font: inherit }
.agent { position: relative; height: 24px; margin-bottom: 12px } .agent button { position: absolute; right: 0; top: 0; height: 24px; visibility: hidden } .agent:hover button { visibility: visible }
.heads { position: absolute; left: 400px; top: 300px } .heads button { width: auto }
.mini { position: absolute; left: 400px; top: 420px; display: flex; gap: 6px; transform: scale(0.5); transform-origin: 0 0 }
.few { height: 72px; overflow-y: auto; margin-bottom: 12px } .few div { height: 24px }
%s</style>
<body><button class="open">Open</button><button class="save">Save</button><div class="list"><div>One</div><div>Two</div><div>Three</div></div><p class="note">A quiet note</p>
<div class="card"><div class="head"><kbd>esc</kbd><svg class="x"><path d="M3 3L13 13M13 3L3 13"/></svg><span class="bell"><svg><circle cx="8" cy="8" r="6"/></svg><b>3</b></span></div>
<div class="row"><b>Builder</b><svg class="ring"><circle cx="8" cy="8" r="7"/></svg><span>repairs it</span></div>
<div class="find"><svg><circle cx="8" cy="8" r="5"/></svg><input value="find"></div><br>
<div class="agent"><span>Clean up, paused</span><button>Resume</button></div>
<div class="few"><div>Monday</div><div>Tuesday</div><div>Wednesday</div></div>
<div class="btns"><button>Open it</button><button>Later</button><button>Send</button></div><div class="foot"></div></div>
<div class="heads"><button>In work, 4</button><button>Done</button></div><div class="mini"><b>The week</b><span>38 percent</span></div>
<script>
document.querySelector(".open").onclick = () => { const m = document.createElement("div"); m.className = "menu"; m.textContent = "First entry"; document.body.append(m); };
addEventListener("keydown", (e) => { if (e.key === "Escape") document.querySelector(".menu")?.remove(); });
%s</script>"""
FAULTS = {  # what is wrong, as style and as script
    "overlap": (".note { position: absolute; left: 0; top: 92px }", ""),
    "jump": (".save:hover { margin-bottom: 14px }", ""),
    "jump and fade": (".save:hover { left: 6px }", ""),
    "load": ("", 'setTimeout(() => { const d = document.createElement("div"); d.className = "late"; document.body.prepend(d); }, 500);'),
    "blink": ("", 'document.querySelector(".save").onmouseenter = () => { const l = document.querySelector(".list"), h = l.innerHTML; l.innerHTML = ""; setTimeout(() => { l.innerHTML = h; }, 60); };'),
    "linear": (".save { transition: background-color var(--slow) linear }", ""),
    "a row jumps": (".list div:hover { position: relative; left: 8px }", ""),
    "contrast": (".note { color: #bbb }", ""),
    "sign on a key": (".x { margin-left: -26px }", ""),
    "button on a row": (".agent button { right: 90px }", ""),
    "stuck": (".row { gap: 1px }", ""),
    "faded": (".few { height: 60px; mask-image: linear-gradient(#000 calc(100% - 20px), transparent) }", ""),
    "cut": (".few { height: 60px }", ""),
    "wrapped alone": (".btns { width: 150px }", ""),
    "put alone": ("", 'document.querySelector(".foot").innerHTML = "<button>To the newest</button>";')}


BLIND = {  # a page that cannot be judged, or not all of it: how the run ends, and a word of what it says
    "": (2, "nothing to look at"),
    "<iframe srcdoc='<p>in</p>'></iframe>": (2, "only a frame"),
    "<p>Hello</p><iframe id=one srcdoc='<p>in</p>'></iframe>": (3, "iframe#one"),
    "<p>Hello</p><p id=two style='height:40px'></p><script>two.attachShadow({mode:'open'}).innerHTML='x'</script>": (3, "p#two"),
    "<p>Hello</p><canvas id=c width=200 height=90></canvas>": (3, "canvas#c"),
    "<button>a</button><button>b</button><button>c</button><button style='position:absolute;top:2000px'>d</button>": (3, "1 like others, past --each: button 'c' at"),
    "<button>a</button><button style='position:absolute;top:2000px'>d</button>": (3, "1 out of view: button 'd' at"),
    "<p>Hello</p><script>setTimeout(() => { for (;;); }, 300)</script>": (2, "not done after 9 s")}


LINES = "<div class=long style='height:500px;width:300px;overflow-y:auto;font:16px/24px sans-serif'>%s</div>"


def lines(n, bad):
    """So many lines in a box that shows 20 of them; in line `bad` one word lies on another."""
    return LINES % "".join(f"<div style='position:relative'>line {i}" + ("<b style='position:absolute;left:4px'>upon</b>" if i == bad else "") + "</div>" for i in range(n))


PILE = """<style>body { font: 16px/24px sans-serif } p { margin: 0 } button { height: 28px } svg { position: absolute; top: 0; width: 16px; height: 16px; fill: none; stroke: #333 }
.low { width: 200px; background: #cde } .up { width: 90px; margin-top: -14px; position: relative } .under { position: relative; width: 300px } .under i { position: absolute; left: 60px; top: 0; width: 90px; height: 24px; background: #38f }
.bar { position: relative; height: 30px; margin-top: 20px } .bell { position: absolute; left: 0; top: 0 } .bell b { position: absolute; left: 4px; top: -3px; padding: 0 4px; font: 10px/14px sans-serif; background: #222; color: #fff }
.gear { left: 14px } .off .bell b { left: 18px } .tile { width: 300px; height: 64px; border: 1px solid #888 }</style>
<p class=low>what is the plan</p><p class=up>You 11:46</p><p class=under>The plan of this week and more<i></i></p><details><summary>More</summary><p>Shut words</p></details><p>After it</p>
%s<div><div class=tile><button>Open it</button> <button>Later</button></div><button>Add a tile</button></div>""" % "".join(
    f"<div class='bar {off}'><span class=bell><svg><circle cx=8 cy=8 r=3 /></svg><b>3</b></span><svg class=gear><circle cx=8 cy=6 r=5 /></svg></div>" for off in ("", "off"))
INKS = """<style>body { font: 16px/24px sans-serif } .made::before { content: 'Three jobs'; color: #eee } .field, .within { color: #ddd } .shine { background: linear-gradient(#eee, #ddd); background-clip: text; -webkit-text-fill-color: transparent }
.pale { position: relative; width: 300px; color: #ccc } code { position: absolute; left: 60px; top: 26px; width: 180px; height: 20px; background: #cde; color: #222 }</style>
<p class=made></p><input class=field value="My project"><select class=field><option value="">All of them</option></select><svg width=300 height=70><text class=drawn y=20 fill=#e4e4e4>Drawn</text>
<foreignObject y=30 width=300 height=30><div class=within>In a drawing</div></foreignObject></svg><p class=shine>A gradient</p>
<p class=pale>pale words that go over three whole lines of this small box and end here at last, and then some<code>code</code></p><details><summary>More</summary><p style="color:#ddd">Shut words</p></details>"""
PRESSED = """<button class=a>Open</button><button class=b>Delete</button><button class=c>Window</button><script>const on = (s, f) => { document.querySelector(s).onclick = f; };
on('.a', () => document.body.insertAdjacentHTML('beforeend', '<div><button class=in>Inner</button><iframe id=late></iframe></div>')); on('.b', () => confirm('Really?')); on('.c', () => open('about:blank'));</script>"""
UNDER = """<style>.row { width: 400px; height: 30px; cursor: pointer } .row:hover { background: #eef } .row i, .row .css { display: none } .row:hover i, .row:hover .css { display: inline } button:hover { position: relative; left: 9px }</style>
<div class=row>First job <i>since noon</i></div><div class=row>Second job <button class=css>Pause</button></div><div class="row made">Third job </div>
<script>const r = document.querySelector('.made'); r.onmouseenter = () => r.insertAdjacentHTML('beforeend', '<button class=js>Stop</button>'); r.onmouseleave = () => r.querySelector('button').remove();</script>"""
SHUT = """<style>.t::before { content: 'New one'; color: #eee }</style><button onclick="document.querySelector('#a').style.display = 'none'">Other tab</button>
<div id=a><p class=t>job</p><p class=far style='position:absolute;top:2000px'>Far down</p></div><div style='display:none'><p class=t>other</p></div>"""


ALL = {  # looked at whole, or what is left has a name: the page, the run, how it ends, words of its answer
    "a scroll that opened at its end": (lines(75, 38) + "<script>document.querySelector('.long').scrollTop = 1e6</script>", ["overlap", "--paths", "scroll"], 0, ["S1 text on text div.long div / div.long b"]),
    "a very long one": (lines(200, 170), ["overlap", "--paths", "rest,scroll"], 3, ["2800 px left after 6 half views: div.long", "out of view: 'line"]),
    "one that nobody scrolls": (lines(75, 38), ["overlap", "--paths", "rest"], 3, ["55 out of view: 'line 2"]),
    "pale words far down": ("<p>Hello</p><p class=far style='position:absolute;top:3000px;color:#ccc'>pale</p>", ["contrast"], 3, ['"texts": "1 out of view: \'pale\' p.far"']),
    "a menu that is shut": ("<p>Hello</p><div style='display:none'><p>One</p><p style='margin-top:-30px'>Two</p></div>", ["overlap", "--paths", "rest"], 0, ["what opens only by a press was not opened", "covered in the page: 2 lines of text"]),
    "a line that shows less than half": ("<div style='height:33px;overflow:hidden;font:16px/24px sans-serif'><div>One</div><div class=cut>Two</div></div>", ["overlap", "--paths", "rest"], 0, ["S2 clipped div.cut"]),
    "a tile that lets the mouse through": ("<p>Hello</p><p class=pale style='color:#ccc;pointer-events:none'>pale</p>", ["contrast"], 0, ["S1 low contrast p.pale"]),
    "a scroll that shifts the column": (lines(40, 99) + "<script>const l = document.querySelector('.long'); l.onscroll = () => { l.style.marginLeft = l.scrollTop > 9 ? '6px' : ''; }</script>", ["jitter", "--paths", "scroll"], 0, ["S1 jump x div.long"]),
    "it changes while nobody points at it": ("<style>p:not(:hover) { color: #222 }</style><p>Hello</p>", ["overlap", "--paths", "hover"], 0, ['"findings": 0']),
    "a style sheet that nobody can read": ("<link rel=stylesheet href='http://localhost:%s/css'><p>Hello</p>", ["overlap", "--paths", "hover"], 3, ["1 by a rule that cannot be read: http://localhost:"]),
    "what lies on what": (PILE, ["overlap", "--paths", "rest"], 0, ['"findings": 2', "S1 text on text p.low / p.up", "S1 sign on text svg.gear / span.bell b", "covered in the page: 2 lines of text"]),
    "words that are no plain text": (INKS, ["contrast"], 3, ['"findings": 6', "text.drawn", "div.within", "input.field", "select.field", "p.pale", "p.shine", "1 written by a style: ", "p.made::before", "covered in the page: 1 texts"]),
    "pictures out of view": ("<style>img { flex: none; width: 200px; height: 90px }</style><p>Hello</p><div class=row style='display:flex;width:300px;overflow-x:auto'><img><img></div><img style='position:absolute;top:2000px'>",
                             ["overlap", "--paths", "rest"], 3, ["1 not scrolled, `--paths scroll` does it: html", "1 sideways, which no way does: div.row"]),
    "what comes only by a press": (PRESSED, ["overlap", "--paths", "press"], 3, ["1 there only after a press: button.in 'Inner'", "asked by the browser, answered no: confirm 'Really?'", "a window that the page opened", "in a frame: iframe#late"]),
    "what comes only under the mouse": (UNDER, ["jitter", "--paths", "hover"], 0, ["S1 jump x button.css", "S1 jump x button.js"]),
    "one of two that a style writes is shut": (SHUT, ["contrast"], 3, ["1 written by a style: ", "p.t::before", "1 out of view: 'Far down' p.far"]),
    "there at first, and shut by a press": (SHUT, ["overlap", "--paths", "rest,press"], 3, ["1 written by a style: ", "1 out of view: 'Far down' p.far"]),
    "pale words under a clear veil": ("<p style='color:#ccc'>pale words</p><div style='position:fixed;inset:0;background:oklch(0 0 0 / 0.1)'></div>", ["contrast"], 0, ['"findings": 1', "S1 low contrast"]),
    "a scroll that shifts nothing": (lines(40, 99), ["jitter", "--paths", "scroll"], 0, ['"findings": 0'])}


class Site(http.server.ThreadingHTTPServer):
    """A small server that counts who asks it."""
    daemon_threads = True

    def __init__(self, answer):
        site = self
        self.asked, self.last = 0, 0.0

        class Answer(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                site.asked, site.last = site.asked + 1, time.monotonic()
                code, head, body = answer(self.path)
                self.send_response(code)
                for key, value in {"Content-Type": "text/html", "Content-Length": str(len(body)), **head}.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                """Quiet."""
        super().__init__(("127.0.0.1", 0), Answer)
        self.port, self.url = self.server_address[1], f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()


def folder():
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


@selftest.by_itself  # its copies all have one port
@unittest.skipIf(not THERE or not shutil.which("node") or not (common.HERE / "walk" / "walk_copy.py").is_file(), "no Playwright named in PICTURES_PLAYWRIGHT, or no walk/walk_copy.py")
class Browser(unittest.TestCase):
    def place(self, top):
        return run.Place(top, top / ".kit" / "app.json", top / ".kit" / "looks.json", top / ".work" / "pictures")

    def look(self, top, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(run.main([*argv, "--browser", THERE, "--viewports", "900x600", "--each", "9"], self.place(top)), 0, said.getvalue())
        out = Path(json.loads(said.getvalue())["run"])
        self.assertTrue((out / "sheet.png").is_file())
        return {(f["what"], f["key"]) for f in json.loads((out / "look.json").read_text(encoding="utf-8"))["findings"]}

    def app(self, box, style="", script=""):
        top = Path(box)
        (top / ".kit").mkdir()
        (top / "index.html").write_text(PAGE % (style, script), encoding="utf-8")
        up = f'"{sys.executable}" -m http.server {{port}} --bind 127.0.0.1'
        (top / ".kit" / "app.json").write_text(json.dumps({"second": {"up": up, "port": 18431}}), encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(top)], check=True)
        return top

    def test_a_clean_page_gives_nothing_and_its_copy_is_gone(self):
        with folder() as box:
            top = self.app(box)
            for argv in (["overlap", "--paths", "rest,hover,press"], ["jitter", "--paths", "load,rest,hover,press"], ["motion", "press"], ["contrast"]):
                with self.subTest(argv=argv):
                    self.assertEqual(self.look(top, *argv), set())
            self.assertEqual(sorted(p.name for p in (top / ".work/pictures").glob("copy*")), ["copy.log"])
            with socket.socket() as s:
                self.assertNotEqual(s.connect_ex(("127.0.0.1", 18431)), 0)

    def test_each_fault_is_found_by_its_lens(self):
        for fault, argv, found in (
                (("overlap", "sign on a key", "stuck", "faded", "wrapped alone"), ["overlap", "--paths", "rest"], {
                    ("text on text", "div.list div / p.note"), ("sign on text", "svg.x / div.head kbd"), ("stuck together", "div.row b | svg.ring"), ("stuck together", "svg.ring | div.row span"),
                    ("last line faded", "div.few"), ("button alone in its line", "div.btns button")}),
                (("button on a row", "cut", "put alone"), ["overlap", "--paths", "hover"], {("button on text", "div.agent button / div.agent span"), ("last line cut", "div.few"), ("button alone in its line", "div.foot button")}),
                (("jump", "a row jumps"), ["jitter", "--paths", "hover"], {("jump y", "div.list"), ("jump x", "div")}),
                ("jump and fade", ["jitter", "--paths", "hover"], {("jump x", "button.save")}),
                ("load", ["jitter", "--paths", "load"], {("jump y", "button.open")}),
                ("blink", ["jitter", "--paths", "hover"], {("blink", "div.list")}),
                ("linear", ["motion", "hover"], {("linear outside a loop", "linear")}),
                ("contrast", ["contrast"], {("low contrast", "p.note")})):
            with self.subTest(fault), folder() as box:
                got = self.look(self.app(box, *("".join(FAULTS[f][n] for f in ([fault] if isinstance(fault, str) else fault)) for n in (0, 1))), *argv)
                self.assertLessEqual(found, got)
                if argv[0] == "overlap":
                    self.assertEqual(got, found)
                self.assertLessEqual({what for what, _ in got}, {what for what, _ in found} | ({"jump y", "there and back y"} if fault == "blink" else set()))

    def test_what_cannot_be_judged_is_said_and_never_counts_as_clean(self):
        with folder() as box, Site(lambda path: (404, {}, "gone") if path == "/none" else (200, {}, list(BLIND)[int(path[1:])])) as site:
            for at, (end, word) in [*((str(n), v) for n, v in enumerate(BLIND.values())), ("none", (2, "nothing answers"))]:
                with self.subTest(at=at, word=word), contextlib.redirect_stdout(io.StringIO()) as said:
                    began = time.monotonic()
                    try:
                        code = run.main(["overlap", "--paths", "hover", "--each", "2", "--limit", "9", "--url", f"{site.url}/{at}", "--browser", THERE], self.place(Path(box)))
                    except run.Wrong as e:
                        code = 2
                        print(e)
                    self.assertEqual(code, end, said.getvalue()), self.assertIn(word, said.getvalue()), self.assertLess(time.monotonic() - began, 40)

    def test_all_is_looked_at_or_what_is_left_is_named(self):
        with folder() as box, Site(lambda path: (200, {"Content-Type": "text/css"}, "p:hover { color: red }") if path == "/css" else
                                       (200, {}, "<!doctype html><body>" + list(ALL.values())[int(path[1:])][0].replace("localhost:%s", "localhost:" + site.url.rpartition(":")[2]))) as site:
            for at, (name, (_, argv, end, words)) in enumerate(ALL.items()):
                with self.subTest(name), contextlib.redirect_stdout(io.StringIO()) as said:
                    code = run.main([*argv, "--url", f"{site.url}/{at}", "--viewports", "900x600", "--browser", THERE], self.place(Path(box)))
                    self.assertEqual(code, end, said.getvalue())
                    for word in words:
                        self.assertIn(word, said.getvalue())

    def test_each_state_has_a_picture_of_its_own(self):
        with folder() as box, Site(lambda path: (200, {}, "<p>Hello</p>")) as site, contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(run.main(["shot", "key:/", "key:?", "--url", site.url, "--browser", THERE], self.place(Path(box))), 0)
            out = Path(json.loads(said.getvalue())["run"])
            shots = json.loads((out / "look.json").read_text(encoding="utf-8"))["shots"]
            self.assertEqual(([s["recipe"] for s in shots], len({s["png"] for s in shots}), all((out / s["png"]).is_file() for s in shots)), (["key:/", "key:?"], 2, True))

    def test_no_way_leads_to_the_owner_s_app(self):
        with Site(lambda path: (200, {}, "<p>The owner's own</p>")) as own:
            ways = {"/moved": (302, {"Location": own.url}, ""), "/frame": (200, {}, f"<p>Hello</p><iframe src='{own.url}'></iframe>"),
                    "/script": (200, {}, f"<p>Hello</p><script>fetch('{own.url.replace('127.0.0.1', 'localhost')}').catch(() => 0); location = '{own.url}'</script>")}
            with folder() as box, Site(ways.get) as site:
                (Path(box) / ".kit").mkdir()
                (Path(box) / ".kit" / "app.json").write_text(json.dumps({"url": own.url}), encoding="utf-8")
                for path in ways:
                    with self.subTest(path), contextlib.redirect_stdout(io.StringIO()):
                        try:
                            self.assertEqual(run.main(["shot", "--url", site.url + path, "--browser", THERE], self.place(Path(box))), 3)
                        except run.Wrong as e:
                            self.assertIn("never looked at", e.why), self.assertNotEqual(path, "/frame")
                        self.assertEqual(own.asked, 0)

    def test_a_copy_s_page_reaches_its_own_port_and_no_other_server_here(self):
        with Site(lambda path: (200, {"Access-Control-Allow-Origin": "*"}, "his data")) as other, folder() as box:
            script = "".join(f"fetch('http://{host}:{other.port}/').catch(() => 0);" for host in ("127.0.0.1", "localhost", "a.localhost")) + "fetch('/index.html').then(() => { document.querySelector('.note').textContent = 'It came'; });"
            top = self.app(box, script=script)
            ways = {"wait": "document.querySelector('.note').textContent == 'It came'", "overlap": {"seen": ["snap:rest"]}}
            (top / ".kit" / "looks.json").write_text(json.dumps(ways), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(run.main(["overlap", "--paths", "seen", "--browser", THERE], self.place(top)), 3)
            self.assertEqual(other.asked, 0), self.assertIn(f":{other.port}", said.getvalue())

    def test_a_killed_run_leaves_no_browser(self):
        page = "<button>a</button><script>setInterval(() => fetch('/x'), 100)</script>"
        with folder() as box, Site(lambda path: (200, {}, page)) as site:
            top = Path(box)
            (top / ".kit").mkdir()
            (top / ".kit" / "looks.json").write_text('{"overlap": {"long": ["wait:60000"]}}', encoding="utf-8")
            job = subprocess.Popen([sys.executable, "-X", "utf8", run.__file__, "overlap", "--paths", "long", "--url", site.url, "--browser", THERE, "--top", box, "--settings", str(top / "none"),
                                    "--looks", str(top / ".kit" / "looks.json"), "--out", str(top / "out")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until = time.monotonic() + 60
            while site.asked < 40 and time.monotonic() < until:
                time.sleep(0.1)
            self.assertGreaterEqual(site.asked, 40), self.assertIsNone(job.poll())
            job.kill(), job.wait()
            time.sleep(5)
            self.assertGreater(time.monotonic() - site.last, 2)


if __name__ == "__main__":
    unittest.main()
