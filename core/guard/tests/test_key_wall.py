"""`key-wall.js` through node, on made-up secrets only: what is a secret variable, what of a text is hidden and what is
left alone, `# needs NAME`, the login files, an OpenCode file cleaned in place, and that it fails shut. Node has no
`bun:sqlite`: that is the fail-shut case; one test gives it a stand-in, and there the wall stands whole."""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
PLACES = [WORK / "key-wall.js", WORK.parents[1] / ".opencode/plugins/key-wall.js", WORK.parents[1] / "dot-opencode/plugins/key-wall.js"]
PLUGIN = next((p for p in PLACES if p.is_file()), PLACES[1])
NODE = shutil.which("node")
A, B, C = "q7Rt2" + "LmZ9xWv4KpD8" + "sHy3NcB6", "hf_" + "Zx81" * 6 + "QwErTy", "Hunter" + "-77"
O = "Vb5n" + "M2kL9jHg4fDs" + "7aQwErT3yU8i"  # known to nobody
RUN = """import { readFileSync, writeFileSync } from "node:fs"
import { pathToFileURL } from "node:url"
const m = await import(pathToFileURL(process.argv[2])), q = JSON.parse(readFileSync(0, "utf8")), wall = m.build(q.vars), hooks = {}, out = {}
const tool = async (name, e) => { try { await hooks[name](e); return e } catch (x) { return x.message } }
const domain = (d) => ({ hook: async (n, f) => { hooks[`${d}.${n}`] = f } })
const from = performance.now()  // a page of empty lines may not stop OpenCode: one thread serves every chat
for (const t of ["\\n".repeat(200000), "password" + "\\n".repeat(200000), "a REG_SZ b" + " ".repeat(200000) + "c"]) m.hide(t, wall)
out.ms = performance.now() - from
out.far = m.isSecret("A_PASSWORD", q.far)
out.secret = q.secret.map(([n, v]) => m.isSecret(n, v))
out.hide = q.hide.map((t) => m.hide(t, wall))
out.deep = q.deep.map((t) => m.deep(t, wall))
out.needs = q.needs.map((c) => m.needs(c)[1] || m.needs(c)[0].join())
out.opens = q.opens.map((c) => { const at = performance.now(); let hit; try { hit = Boolean(m.opens(c, q.dir)) } catch (x) { hit = x.message }; return [hit, performance.now() - at] })
out.login = q.login.map((p) => m.login(p, q.dir))
out.store = q.store.map(([t, job]) => m.forStore(t, job))
await m.clean(q.file)
await m.default.setup({ tool: domain("tool"), shell: domain("shell"), session: domain("session"), location: { directory: q.dir }, event: { subscribe: async function* () {} } })
const env = { ...process.env, KEEP: "1" }
await hooks["shell.create.before"]({ command: "x # needs HF_TOKEN", env }); out.env = Object.keys(env)
out.shut = [await tool("tool.execute.after", { status: "completed", tool: "read", input: {}, result: { content: [{ type: "text", text: "plain" }] } }),
  await tool("tool.execute.before", { tool: "shell", input: { command: "echo hi" } })]
out.before = []
for (const [tool_, input] of q.before) out.before.push(String(await tool("tool.execute.before", { tool: tool_, input })))
console.log(JSON.stringify(out))"""
STANDS = """import * as mod from "node:module"
import { readFileSync } from "node:fs"
import { pathToFileURL } from "node:url"
const fake = "data:text/javascript," + encodeURIComponent("export class Database { query() { return { run: (...p) => p, all: (...p) => p, values: (...p) => p, get: (...p) => p } } prepare() { return this.query() } }")
if (mod.registerHooks) mod.registerHooks({ resolve: (s, c, next) => (s === "bun:sqlite" ? { url: fake, shortCircuit: true } : next(s, c)) })
else mod.register("data:text/javascript," + encodeURIComponent(`export const resolve = (s, c, next) => (s === "bun:sqlite" ? { url: ${JSON.stringify(fake)}, shortCircuit: true } : next(s, c))`))
const { Database } = await import("bun:sqlite"), m = await import(pathToFileURL(process.argv[2])), key = readFileSync(0, "utf8"), hooks = {}, got = {}
const domain = (d) => ({ hook: async (n, f) => { hooks[`${d}.${n}`] = f } })
await m.default.setup({ tool: domain("tool"), shell: domain("shell"), session: domain("session"), location: { directory: "." }, event: { subscribe: async function* () {} } })
const done = { status: "completed", tool: "read", input: {}, result: { content: [{ type: "text", text: `it is ${key} here` }], metadata: { output: key } } }
const failed = { status: "error", tool: "x", input: {}, error: Object.assign(new Error(`no ${key} here`), {}) }
failed.error.constructor = class { constructor(x) { Object.assign(this, x) } }
const talk = { messages: [{ role: "user", content: [{ type: "text", text: `old ${key} here` }] }] }, env = { A_KEY: key, KEEP: "here" }
await hooks["tool.execute.after"](done); await hooks["tool.execute.after"](failed); hooks["session.context"](talk); hooks["shell.create.before"]({ command: "x", env })
Object.assign(got, { result: done.result, error: { message: failed.error.message }, model: talk, shell: env })
got.store = new Database().query("insert into session_message (data) values (?)").run(JSON.stringify({ text: `end ${key} here` }))
got.logins = new Database().query("insert into credential (value) values (?)").run(key)
console.log(JSON.stringify(got))"""
RUNS = """import { pathToFileURL } from "node:url"
const m = await import(pathToFileURL(process.argv[2])), wall = m.build({ A_KEY: "q7Rt2LmZ9xWv4KpD8s" }), hooks = {}, slow = []
await m.default.setup({ tool: { hook: async (n, f) => { hooks[n] = f } }, shell: { hook: async () => {} }, session: { hook: async () => {} }, location: { directory: "." }, event: { subscribe: async function* () {} } })
const blank = [..."\\t\\n\\v\\f\\r \\u00a0\\u2003\\u2028\\u2029\\u3000\\ufeff", "\\r\\n"], marks = [..."!\\"#$%&'()*+,-./:;<=>?@[\\\\]^_`{|}~aA1"], BEGIN = "-----BEGIN" + " PRIVATE KEY-----"
const starts = ["key", "password ", "password=", "token: ", "machine ", "login a password ", "a REG_SZ b", "bearer ", "://a:", "eyJabcdef.", "[cut", "a:1234:", "A1b2".repeat(16), ".env:", "/.ssh/", "/users/a", "q7Rt2LmZ", BEGIN, BEGIN + "A".repeat(40), "KEY=C:/abcdef1 "]
const rep = (a, n) => a.repeat(Math.ceil(n / a.length)).slice(0, n), HEAD = "password PRIVATE KEY bearer :// REG_ key env\\n"
const rows = [...blank, ...marks, ...starts].map((a) => [a, (n) => rep(a, n)])
for (const a of starts) for (const b of blank) rows.push([a + b, (n) => rep(a + b, n)], [a + b + b, (n) => rep(a, n / 2) + rep(b, n / 2)])
const ways = { hide: (x) => m.hide(HEAD + x, wall), read: (x) => hooks["execute.before"]({ tool: "read", input: { path: x } }).catch(() => {}), grep: (x) => hooks["execute.before"]({ tool: "grep", input: { path: x } }).catch(() => {}), opens: (x) => m.opens("cat " + x, ".") }
let tried = 0
all: for (const [way, go] of Object.entries(ways)) for (const [name, make] of way === "hide" ? rows : rows.slice(0, blank.length + marks.length + starts.length)) for (const n of [10000, 40000, 160000]) {
  let ms = Infinity
  for (let i = 0; i < 3 && ms > 1000 && !(i && ms > 4000); i++) { const from = performance.now(); await go(make(n)); ms = Math.min(ms, performance.now() - from) }  // a busy computer is slow once, a bad pattern each time
  tried++
  if (ms > 1000) { slow.push([way, name, n, Math.round(ms)]); if (slow.length > 2) break all; break }
}
console.log(JSON.stringify({ tried, slow }))"""
SECRET = [("TINYFISH_API_KEY", O, 1), ("HF_TOKEN", O, 1), ("dbPassword", "correct", 1), ("GH_PAT", O, 1), ("NPM_AUTH", O, 1), ("KEY2", O, 1), ("CLIENTSECRET", O, 1), ("DATABASE_URL", "postgres://bob:hunter22@db/x", 1),
          ("SOME_THING", "ghp_" + "aB3d" * 9, 1), ("PWD", "C:/x", 0), ("OLDPWD", "/tmp/abcdef", 0), ("SSH_AUTH_SOCK", "/tmp/none.sock", 0), ("GIT_CONFIG_KEY_0", "safe.directory", 0), ("GIT_AUTHOR_NAME", "Bob Builder", 0), ("MAX_THINKING_TOKENS", "64000", 0),
          ("KEYBOARD", "qwerty", 0), ("OPENCODE_SESSION_ID", "ses_" + O, 0), ("GOOGLE_APPLICATION_CREDENTIALS", __file__, 0), ("PATH", "/usr/bin", 0), ("TOKENIZERS_PARALLELISM", "false", 0)]
b64 = lambda s: base64.b64encode(s.encode()).decode()
HIDES = [  # (text, what may not be left of it)
    ('{\\"password\\": \\"correct9horse\\"}', "correct9horse"), ("Password            : correct9horse", "correct9horse"), (f"$env:API_KEY = '{O}'", O),
    ("x\n" * 9000 + f"{A} y", A), ("-----BEGIN" " RSA PRIVATE KEY-----\n" + ("MIIEow1BAAKCAQ7x" * 4 + "\n") * 230 + "-----END RSA PRIVATE KEY-----", "MIIEow1"),
    (f"x {A} y", A), (f"{A[:13]}", A[:13]), (f"see {A[9:22]}..", A[9:22]), (b64(A), b64(A)[2:-4]), (b64("a" + A + "b"), b64("a" + A)[4:-6]), ("\r\n".join(A), "\r\n".join(A[:12])),
    (json.dumps(list(A)), '"R", "t", "2"'), (A.encode().hex(), A.encode().hex()), (" ".join(f"{c:02X}" for c in A.encode()), "37 52 74"), (A[::-1], A[::-1]), (f"{A[:20]}\n   {A[20:]}", A[20:]),
    (f"head {A[:6]}\n\n[lines 3-9 of 20 cut (3 KB); full output saved to C:\\x]\n\n{A[-5:]} tail", A[:6]), (f"n {C} m", C), (f"key {B}", B[3:]),
    (f"DB_PASSWORD={O}", O), ("PASSWORD=correcthorse", "correct"), ('"password": "correcthorse"', "correct"), ("user: bob\npassword: correcthorse\nport: 80", "correct"), ("2: password: hunter22", "hunter"),
    (f"    NEW_TOKEN    REG_SZ    {O}", O), (f'"apiKey": "{O}"', O), (f"'client_secret' => '{O}'", O), (f"api_key = {O}", O), (f"Authorization: Bearer {O}", O), ("postgres://bob:hunter22@db/x", "hunter"),
    ("sk-proj-" + O, O), ("ghp_" + O + "abcd", O), ("-----BEGIN" " OPENSSH PRIVATE KEY-----\n" + (O + O + "\n") * 3 + "-----END OPENSSH PRIVATE KEY-----", O), ("Line 4: " + (O + O + O)[:70], O),
    ("machine h login bob password correcthorse", "correct"), ("db.host:5432:app:bob:correcthorse", "correct"), (json.dumps({"x": {"type": "oauth", "access": O, "refresh": O}}), O),
    ("Found 1 matches\nC:\\p\\.env:\n  Line 2: plainword\n\nC:\\p\\a.py:\n  Line 1: ok", "plainword"), ("./sub/auth.json:3:  plainword", "plainword"), (".env.review:plainword", "plainword"), ("Found 2 matches\nC:\\p\\.env:\n  Line 1: A=1\n\n  Line 2: WHO=plainword\n", "plainword"),
    ("C:\\Program Files (x86)\\it's, a\\auth.json:\n  Line 1: plainword", "plainword"), ("\\\\localhost\\C$\\Users\\me\\.config\\gh\\hosts.yml:\n  Line 1: plainword", "plainword")]
# the telling name behind another `name:` or `name=`, as a search, a log, an address or a command prints it; @K a key, @P a password
WITHIN = ["config/app.ini:12:DB_PASSWORD=@P", "config/app.ini:12:API_KEY=@K", 'src/settings.py:12:API_KEY="@K"', 'src/settings.py:12:API_KEY = "@K"', 'src/a.ts:3:const apiKey = "@K"', 'src/settings.py:12:    api_key = "@K"', "config/app.ini:API_KEY=@K",
          "C:\\p\\config\\app.ini:12:API_KEY=@K", "main:config/app.ini:12:API_KEY=@K", "compose.yml:9:      - POSTGRES_PASSWORD=@P", "Dockerfile:4:ENV API_KEY=@K", 'run.ps1:2:$env:API_KEY="@K"', "INFO:root:password=@P", "DEBUG:app.client:api_key=@K",
          "level=info msg=start token=@K", "GET https://api.example.com/v1?user=bobby1&api_key=@K", "https://example.com/cb?state=abcdef&access_token=@K", "grant_type=password&username=bobby1&password=@P", "Server=db.local;Database=app;User=bob;Password=@P;",
          "ConnectionString=Server=db;Uid=bobby1;Pwd=@P;", '"Env": ["PATH=/usr/bin:/bin","API_KEY=@K"]', "docker run -e API_KEY=@K x", "docker run --env=API_KEY=@K x", "docker build --build-arg=NPM_TOKEN=@K .", "Set-Cookie: session_token=@K; Path=/",
          "app --api-key @K --x 1", 'a.sh:3:app --api-key "@K"', "app -ApiKey @K", "app --password @P", "curl -s -u bob:@P https://h/", "curl --user 'bob:@P' https://h/",
          '-H "X-Api-Key: @K"', "> x-api-key: @K", "API_KEY=@K", "config/app.ini:12:GH=ghp_@Kaaaaaaaa"]
HIDES += [("x\n" + w.replace("@K", O).replace("@P", "correct9horse") + "\ny", O if "@K" in w else "correct9") for w in WITHIN]
KEEPS = ["docker run -u 1000:1000 x", "app --max-tokens 64000", "app --token-file ./conf1/token1", "app --secret-id prod/app1/db", 'app --password "$PW1x"', "  --auth-token string   the token1", "PWD=/home/bob/work1", "OLDPWD=/c/work1/a", "Env: PWD=C:\\p\\work1", '"pwd": "C:\\\\p\\\\work1"', "a.sh:3:PWD=$HOME/work1", "pwd: ~/work1", "src/a.py:12:password: string", "a.ini:12:retries=30:45:done1", "A1B2C3D4" * 8, "PASS: api/tests/test_x2.py", "pins:12:node:26-slim@sha256:" + "0a1b" * 16, "a.log:12:30:45:done", "password: string", "const token = await getToken(ctx, 12345)", "password = user_password", "if (password === other.password1) return", "key: value", "primaryKey: 'user_id'", "tokens: 123456789 used", "--------" * 6,
         "commit 49ef45d889a7c7ae8acddb5d4611f69567d0272a", 'const P = process.env.X_KEY || (w ? "python" : "python3")', "process.env: what the process has", "cacheKey = `${a}-${b}`", "http://127.0.0.1:4096/api", "<input type=\"password\" name=\"password\">",
         "API_KEY=<your key>", "API_KEY=", "password: [hidden: a password]", "[hidden: HF_TOKEN]", "session_key=ses_123", "C:\\p\\a.env.example:3: X=1", "the token is in the vault", "import { secretName } from './key-wall.js'"]
NEEDS = [("hf download x # needs HF_TOKEN", "HF_TOKEN"), ('curl -H "Authorization: Bearer $env:HF_TOKEN" "https://h/?a=1&b=2"  # needs: HF_TOKEN', "HF_TOKEN"), ("a.exe b # needs A_KEY, B_KEY", "A_KEY,B_KEY"), ("ls # needs care", ""),
         ("hf x; echo 1 # needs HF_TOKEN", None), ("hf x > o # needs HF_TOKEN", None), ("echo $env:HF_TOKEN # needs HF_TOKEN", None), ("python -c 'print(1)' # needs HF_TOKEN", None), ("pwsh -c x # needs HF_TOKEN", None),
         ("hf $(cat x) # needs HF_TOKEN", None), ('py -I ldr.py start "$env:TEMP\\q.md" --out "$env:TEMP\\a.md" # needs HF_TOKEN', "HF_TOKEN"), ('hf x "$env:TEMP$(cat a)" # needs HF_TOKEN', None), ("hf \"$(cat x)\" # needs HF_TOKEN", None), ("hf x\nenv # needs HF_TOKEN", None), ("node --eval x # needs HF_TOKEN", None), ("echo hi", "")]
LOGIN = [(".env", 1), ("sub/.env.local", 1), ("~/.npmrc", 1), ("$HOME/.ssh/deploy", 1), ("~/.ssh/config", 0), ("~/.ssh/a.pub", 0), ("~/.claude/.credentials.json", 1), ("$env:USERPROFILE\\.aws\\credentials", 1), ("sub/auth.json", 1),
         (".env.example", 0), ("a.py", 0), (".npmrc", 0), ("env", 0), ("docs/environment.md", 0)]
OPENS = [("cat a.env", 1), ("Get-Content ./.env.review | sort", 1), ("cd sub; cat .env", 1), ("rg process.env src", 0), ("cat .env", 0), (r'rg "\.env" docs', 0), ("python a.py a.env", 0), ("cat a.env.example", 0),
         ("node -e \"open(process.env.X)\"", 0), ("grep file:///usr/x a.txt", 0),
         # the same file in Windows' other spellings; on another computer (`<far>`: a name nobody has, new in each row) by its name only, for a pattern looks like one too
         *([(r"cat \\?\<top>\a.env", 1), (r"cat \\.\<top>\a.env", 1), (r"cat \\localhost\<share>\a.env", 1), (r"cat \\?\UNC\localhost\<share>\a.env", 1), (r"cat \\<far>\x\.env", 1), ("cat //<far>/x/.env", 1), (r"cat \\?\UNC\<far>\x\.env", 1),
            (r"cat \\<far>\C$\x\.env", 1), (r"cat @\\<far>\x\.env", 1), ("cat file://<far>/x/.env", 1), (r"cat \\<far>\x\auth.json.", 1), (r"cat \\<far>\x\.env::$DATA", 1), (r"cat \\<far>\x\y\..\.ssh\id_a", 1), (r"cat \\<far>\users\bob\.npmrc", 1),
            (r"git grep '\\<far>\\b'", 0), (r"git grep '@\\<far>\\b'", 0), (r"rg '\\<far>+\\.env' src", 0), (r"rg '\\<far>\\.env' src", 0), (r"cat \\<far>\x\a.txt", 0), ("cat file://<far>/x/.env.example", 0)] if os.name == "nt" else [])]
BEFORE = [("read", {"path": ".env"}, "holds a login"), ("read", {"path": "a.py"}, "[object"), ("grep", {"pattern": "x", "path": ".env"}, "holds a login"), ("grep", {"pattern": "x"}, "[object"),
          ("grep", {"pattern": "x", "path": "a/" * 600}, "too long"), ("grep", {"pattern": "x", "include": "a" * 1001}, "too long"), ("grep", {"pattern": "x", "path": "a/" * 400}, "[object"),
          *([("grep", {"pattern": "x", "path": top}, "holds a login") for top in ("\\\\?\\C:\\", "\\\\.\\C:\\", "\\\\localhost\\C$\\")] if os.name == "nt" and Path.home().drive.upper() == "C:" else []),
          ("write", {"path": "a", "content": "p: [hidden: a key]"}, "would overwrite"), ("edit", {"path": "a", "newString": "[hidden: NAME]"}, "[object")]


@unittest.skipUnless(NODE, "needs node")
class KeyWall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        top = Path(cls.tmp.name)
        (top / "run.mjs").write_text(RUN, encoding="utf-8")
        (top / "a.env").write_text("x")
        (top / ".env.review").write_text("x")
        cls.file = top / "sh_1.out"
        cls.raw = b"\xff\x00 caf\xc3\xa9 " + (b"." * (1 << 20))[:-len(A) // 2 - 9] + A.encode() + b" end " + B.encode()  # over the edge of a piece
        cls.file.write_bytes(cls.raw)
        cls.store = [[json.dumps({"text": f"a\n{A}\\\" {O}", "n": 1}), False], [json.dumps({"output": f"token ghp_{O}abcd"}), True], [f"plain {A}", False], ["ses_1", False], [json.dumps({"t": f"password: hunter22"}), False]]
        ask = {"vars": {"A_KEY": A, "HF_TOKEN": B, "C_PASS": C, "HOOK_URL": "https://example.com/hooks"}, "secret": [x[:2] for x in SECRET], "hide": [x[0] for x in HIDES] + KEEPS, "deep": [{"password": "correcthorse", "n": [1, None, f"x{A}"]}, {"a": 1},
               [{"entry": {"path": "C:\\p\\.env"}, "line": 2, "text": "plainword", "submatches": [{"text": "plain"}]}]], "needs": [x[0] for x in NEEDS], "login": [x[0] for x in LOGIN], "opens": [x[0].replace("<top>", str(top)).replace("<share>", str(top).replace(":", "$", 1)).replace("<far>", "no" + os.urandom(5).hex()) for x in OPENS], "store": cls.store,
               "before": [x[:2] for x in BEFORE], "dir": str(top), "file": str(cls.file), "far": "/\\127.0.0.1\\C$\\Windows"}
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "SYSTEMDRIVE")}  # no real secret goes in
        env.update(HF_TOKEN=B, A_KEY=A, DB_PASSWORD=C, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=str(top))
        done = subprocess.run([NODE, str(top / "run.mjs"), str(PLUGIN)], input=json.dumps(ask), capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
        if done.returncode:
            raise AssertionError(done.stderr[-2000:])
        cls.out, cls.err = json.loads(done.stdout), done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_which_variable_is_a_secret(self):
        for (name, _, want), got in zip(SECRET, self.out["secret"], strict=True):
            with self.subTest(name=name):
                self.assertEqual(got, bool(want))

    def test_a_secret_is_hidden_in_each_spelling_and_shape(self):
        for (text, gone), got in zip(HIDES, self.out["hide"], strict=False):
            with self.subTest(text=text[:60]):
                self.assertIn("[hidden: ", got)
                self.assertNotIn(gone, got)

    def test_code_and_prose_stay_as_they_are(self):
        for text, got in zip(KEEPS, self.out["hide"][len(HIDES):], strict=True):
            with self.subTest(text=text[:60]):
                self.assertEqual(got, text)

    def test_the_key_is_in_nothing_that_an_agent_gets(self):
        """The wall whole, with a stand-in for `bun:sqlite`: each way out is searched for the key itself."""
        with tempfile.TemporaryDirectory() as top:
            Path(top, "stands.mjs").write_text(STANDS, encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "SYSTEMDRIVE")}
            env.update(A_KEY=A, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
            done = subprocess.run([NODE, str(Path(top, "stands.mjs")), str(PLUGIN)], input=A, capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        got = json.loads(done.stdout)
        self.assertEqual(got.pop("logins"), [A])  # OpenCode's own logins are never touched
        for way, text in got.items():
            with self.subTest(way=way):
                self.assertNotIn(A, json.dumps(text))
                self.assertIn("here", json.dumps(text))  # the rest of it arrives

    def test_a_text_of_a_stranger_neither_stops_nor_leads_away(self):
        self.assertLess(self.out["ms"], 3000)
        self.assertTrue(self.out["far"])  # `/\\host\\share` was looked for: Windows logs in at that host

    def test_no_long_run_of_anything_stops_the_wall(self):
        """One thread serves every chat. Each kind of blank, mark and beginning of a pattern, alone and in pairs, up to 160,000 letters: under a second."""
        with tempfile.TemporaryDirectory() as top:
            Path(top, "runs.mjs").write_text(RUNS, encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "SYSTEMDRIVE")}
            env.update(KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
            done = subprocess.run([NODE, str(Path(top, "runs.mjs")), str(PLUGIN)], capture_output=True, text=True, encoding="utf-8", timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        got = json.loads(done.stdout)
        self.assertEqual(got["slow"], [])
        self.assertGreater(got["tried"], 1500)

    def test_a_structured_result(self):
        one, same, found = self.out["deep"]
        self.assertEqual((one["password"], one["n"][:2], A in json.dumps(one)), ("[hidden: password]", [1, None], False))
        self.assertEqual(same, {"a": 1})
        self.assertNotIn("plain", json.dumps(found))

    def test_needs_gives_a_key_to_one_plain_command(self):
        for (command, names), got in zip(NEEDS, self.out["needs"], strict=True):
            with self.subTest(command=command):
                self.assertTrue(got.startswith("it ") if names is None else got == names, got)
        left = {n.upper() for n in self.out["env"]}
        self.assertTrue({"HF_TOKEN", "KEEP", "PATH"} <= left)
        self.assertFalse({"A_KEY", "DB_PASSWORD"} & left)

    def test_login_files(self):
        for (path, want), got in zip(LOGIN, self.out["login"], strict=True):
            with self.subTest(path=path):
                self.assertEqual(got, bool(want))
        for (command, want), (got, ms) in zip(OPENS, self.out["opens"], strict=True):
            with self.subTest(command=command):
                self.assertEqual(got, bool(want))
                self.assertLess(ms, 1500)  # Windows looks 2.7 s for a computer nobody has, and every chat waits
        for (tool, args, want), got in zip(BEFORE, self.out["before"], strict=True):
            with self.subTest(tool=tool, args=args):
                self.assertIn(want, got)

    def test_what_goes_into_the_store_stays_readable(self):
        first, job, plain, sid, prompt = self.out["store"]
        self.assertEqual(json.loads(first), {"text": f"a\n[hidden: A_KEY]\\\" {O}", "n": 1})  # an owner's own text: known values only
        self.assertNotIn(O, json.loads(job)["output"])
        self.assertEqual((plain, sid, prompt), ("plain [hidden: A_KEY]", "ses_1", self.store[4][0]))

    def test_an_output_file_keeps_its_length(self):
        got = self.file.read_bytes()
        self.assertEqual(len(got), len(self.raw))
        self.assertFalse(A.encode() in got or B.encode() in got)
        self.assertEqual((got[:9], got.count(b" end ")), (self.raw[:9], 1))

    def test_without_the_store_nothing_is_shown_and_no_shell_runs(self):
        after, before = self.out["shut"]
        self.assertIn("is not shown", after["result"]["content"][0]["text"])
        self.assertNotIn("plain", json.dumps(after["result"]))
        self.assertIn("no shell runs", before)
        self.assertFalse(any(x in self.err for x in (A, B, C)))

    def test_the_login_list_is_git_guards_own(self):
        guards = [g for g in (PLUGIN.with_name("git-guard.js"), PLUGIN.with_name("outside.mjs")) if g.is_file() and "const LOGIN_FILE" in g.read_text(encoding="utf-8")]
        if not guards:
            self.skipTest("the guards here have no list yet")
        for name in ("LOGIN_FILE", "LOGINS", "NOT_LOGINS", "ENVS", "NAMED"):
            with self.subTest(name=name):
                theirs = re.search(rf"^const {name} = .*?(?=\n(?:const|//|\n|function))", guards[0].read_text(encoding="utf-8"), re.S | re.M)[0]
                self.assertIn(theirs, PLUGIN.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
