"""`key-wall.js` through node, on made-up secrets only: what is a secret variable, what of a text is hidden and what is
left alone, `# needs NAME`, the login files, an OpenCode file cleaned in place, and that it fails shut. Node has no
`bun:sqlite`: that is the fail-shut case; one test gives it a stand-in, and there the wall stands whole."""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_outside import TAKES_IN, TAKES_NONE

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
const fake = "data:text/javascript," + encodeURIComponent("export class Database { query(sql) { return { run: (...p) => p, all: (...p) => globalThis.rows?.(sql)?.map((r) => ({ ...r })) ?? p, values: (...p) => globalThis.rows?.(sql) ?? p, get: (...p) => { const r = globalThis.rows?.(sql); return r ? { ...r[0] } : p } } } prepare(sql) { return this.query(sql) } }")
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
# OpenCode's list of makers and its table of keys typed in by hand, `{makers: {maker: a value, or one for each of its keys}, events}`: a list of values under
# `renewed` gives the next one after each event, `last` is typed in with the first event, `null` breaks the asking; asked for a login itself, a maker refuses
TYPED = """integration: { list: async () => { asked.list = (asked.list ?? 0) + 1; if (asked.list <= typed?.hang) return new Promise(() => {}); if (!typed) throw new TypeError("no list"); const rows = [new Database().query(`select "id", "integration_id", "label", "value", "active" from "${typed.table ?? "credential"}"`)[typed.how ?? "values"]()].flat(); return typed.list ?? { data: [...new Set(rows.map((r) => r[1]))].map((id) => ({ id, connections: [{ type: "env", id }, ...rows.filter((r) => r[1] === id).map((r) => ({ type: "credential", id: r[0] }))] })) } },
  connection: { resolve: async (c) => { asked.maker = c.id; throw new TypeError("it does not renew") } } },
  event: { subscribe: async function* () { for (const type of typed?.events ?? []) { if (!typed.burst || !late) await pause(120); late++; yield { type } } } }"""
# the clock of the wall and of the events, moved by hand: each timer runs in its turn, and what it began is done before the next one, however slow the computer is
CLOCK = """const timers = []; let now = 0
globalThis.setTimeout = (run, ms, ...x) => { const timer = { at: now + ms, run: () => run(...x) }; timers.push(timer); return timer }
const pause = (ms) => new Promise((done) => setTimeout(done, ms)), MINUTE = 60e3  // longer than the wall waits for anything
const pass = async (ms) => {
  for (const end = now + ms; ;) {
    await new Promise((done) => setImmediate(done))
    const next = timers.filter((x) => x.at <= end).sort((a, b) => a.at - b.at)[0]
    if (!next) { now = end; return }
    timers.splice(timers.indexOf(next), 1); now = next.at; next.run()
  }
}
"""
# the wall whole on a made-up home: each text as a program printed it, then as the agent and the store get it
OWNER = STANDS[:STANDS.index("const done =")].replace('readFileSync(0, "utf8")', 'JSON.parse(readFileSync(0, "utf8"))').replace("event: { subscribe: async function* () {} }", TYPED).replace(
    "await m.default", CLOCK + 'const typed = JSON.parse(readFileSync(process.env.HOME + "/typed.json", "utf8")), asked = {}; let late = 0\nglobalThis.rows = (sql) => /\\bfrom "credential/.test(sql) ? Object.entries(typed?.makers ?? {}).filter(([id]) => late || id !== "last").flatMap(([id, v]) => [v].flat().map((x, n) => [`cred_${id}${n}`, id, "a label", typed.column ? x.key : JSON.stringify(x.renewed ? x.renewed[Math.min(late, x.renewed.length - 1)] : x), 1])) : undefined\nawait m.default') + """const me = globalThis[Symbol.for("key-wall/3")], first = (await pass(60), await hooks["tool.execute.after"]({ status: "completed", tool: "shell", input: {}, result: { content: [{ type: "text", text: "a wall is there before the events" }] } }), me.wall)
await pass(MINUTE)
for (const text of key) {
  const e = { status: "completed", tool: "shell", input: {}, result: { content: [{ type: "text", text }] } }
  await hooks["tool.execute.after"](e)
  ;(got.after ??= []).push(e.result.content.map((x) => x.text)); (got.store ??= []).push(new Database().query("insert into session_message (data) values (?)").run(JSON.stringify({ text }))[0])
}
const refused = [], at = process.env.HOME
for (const workdir of [at, at.replace(/^([a-z]):/i, "/$1").split("\\\\").join("/")])  // the second as Git Bash writes it: OpenCode takes that too
  refused.push(await hooks["tool.execute.before"]({ tool: "shell", input: { command: "cat .env", workdir } }).catch((x) => x.message))
console.log(JSON.stringify({ ...got, refused, asked, same: Boolean(first) && me.wall === first }))
process.exit(0)"""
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
    ("C:\\Program Files (x86)\\it's, a\\auth.json:\n  Line 1: plainword", "plainword"), ("\\\\localhost\\C$\\Users\\me\\.config\\gh\\hosts.yml:\n  Line 1: plainword", "plainword"),
         ("opencode.jsonc.bak-1:3:  plainword", "plainword"), ("Found 1 matches\nC:\\Users\\me\\.config\\opencode\\opencode.jsonc:\n  Line 1: plainword", "plainword"),
         ("a.env:2:PORT=80\na.env-3-plainword", "plainword"), ("> C:\\p\\.env:2:plainword\n  C:\\p\\.env:3:otherword", "plainword"), ("  C:\\p\\.env:3:otherword", "otherword"),  # beside a hit: `rg -A`, Select-String
         (f'\x1b[36mapi\x1b[0mKey: "{O}"', O), (f"{A[:20]}\x1b[1m{A[20:]}", A[20:]),
         (f"\x1b[01;31m\x1b[KAPI_KEY\x1b[m\x1b[K={O}", O)]  # as `grep --color` paints it
# the telling name behind another `name:` or `name=`, as a search, a log, an address or a command prints it; @K a key, @P a password
WITHIN = ["config/app.ini:12:DB_PASSWORD=@P", "config/app.ini:12:API_KEY=@K", 'src/settings.py:12:API_KEY="@K"', 'src/settings.py:12:API_KEY = "@K"', 'src/a.ts:3:const apiKey = "@K"', 'src/settings.py:12:    api_key = "@K"', "config/app.ini:API_KEY=@K",
          "C:\\p\\config\\app.ini:12:API_KEY=@K", "main:config/app.ini:12:API_KEY=@K", "compose.yml:9:      - POSTGRES_PASSWORD=@P", "Dockerfile:4:ENV API_KEY=@K", 'run.ps1:2:$env:API_KEY="@K"', "INFO:root:password=@P", "DEBUG:app.client:api_key=@K",
          "level=info msg=start token=@K", "GET https://api.example.com/v1?user=bobby1&api_key=@K", "https://example.com/cb?state=abcdef&access_token=@K", "grant_type=password&username=bobby1&password=@P", "Server=db.local;Database=app;User=bob;Password=@P;",
          "ConnectionString=Server=db;Uid=bobby1;Pwd=@P;", '"Env": ["PATH=/usr/bin:/bin","API_KEY=@K"]', "docker run -e API_KEY=@K x", "docker run --env=API_KEY=@K x", "docker build --build-arg=NPM_TOKEN=@K .", "Set-Cookie: session_token=@K; Path=/",
          "app --api-key @K --x 1", 'a.sh:3:app --api-key "@K"', "app -ApiKey @K", "app --password @P", "curl -s -u bob:@P https://h/", "curl --user 'bob:@P' https://h/",
          '-H "X-Api-Key: @K"', "> x-api-key: @K", "API_KEY=@K", "config/app.ini:12:GH=ghp_@Kaaaaaaaa"]
HIDES += [("x\n" + w.replace("@K", O).replace("@P", "correct9horse") + "\ny", O if "@K" in w else "correct9") for w in WITHIN]
HIDES += [(f"x [hidden: A_KEY]{O[:9]} y", O[:9]), (f"x {O[-9:]}[hidden: a key] y", O[-9:])]  # what is joined to a mark in a result is the rest of a key
KEEPS = ["docker run -u 1000:1000 x", "app --max-tokens 64000", "app --token-file ./conf1/token1", "app --secret-id prod/app1/db", 'app --password "$PW1x"', "  --auth-token string   the token1", "PWD=/home/bob/work1", "OLDPWD=/c/work1/a", "Env: PWD=C:\\p\\work1", '"pwd": "C:\\\\p\\\\work1"', "a.sh:3:PWD=$HOME/work1", "pwd: ~/work1", "src/a.py:12:password: string", "a.ini:12:retries=30:45:done1", "A1B2C3D4" * 8, "PASS: api/tests/test_x2.py", "pins:12:node:26-slim@sha256:" + "0a1b" * 16, "a.log:12:30:45:done", "password: string", "const token = await getToken(ctx, 12345)", "password = user_password", "if (password === other.password1) return", "key: value", "primaryKey: 'user_id'", "tokens: 123456789 used", "--------" * 6,
         "commit 49ef45d889a7c7ae8acddb5d4611f69567d0272a", 'const P = process.env.X_KEY || (w ? "python" : "python3")', "process.env: what the process has", "cacheKey = `${a}-${b}`", "http://127.0.0.1:4096/api", "<input type=\"password\" name=\"password\">",
         "API_KEY=<your key>", "API_KEY=", "password: [hidden: a password]", "[hidden: HF_TOKEN]", "session_key=ses_123", "C:\\p\\a.env.example:3: X=1", "a.env.example-3-X=1", "2026-12-24-12-the env of it", "the token is in the vault", "import { secretName } from './key-wall.js'", ".opencode/opencode.jsonc:3:  plainword"]
# what the owner types and where a chat stands reach the agent letter for letter; only a key whose value is known is hidden there
OWN = ["the branch sk" "-keyboard-shortcuts-2 is ready", "sk" "-sidebar-round2-colours and sk" "-toolbar-7a-and-the-page", "hf" "_hub_download_with_retries_v2(repo)", "npm" "_config_registry_and_cache_folder_2",
       "pypi" "-publish-py312-wheels-now", "C:/Projects/sk" "-learn-experiments-2026", "why does tools/coordinate/[hidden: a key] stand there?", "C:/work/key-wall2/[hidden: A_KEY]/a.py"]
NEEDS = [("hf download x # needs HF_TOKEN", "HF_TOKEN"), ('curl -H "Authorization: Bearer $env:HF_TOKEN" "https://h/?a=1&b=2"  # needs: HF_TOKEN', "HF_TOKEN"), ("a.exe b # needs A_KEY, B_KEY", "A_KEY,B_KEY"), ("ls # needs care", ""),
         ("hf x; echo 1 # needs HF_TOKEN", None), ("hf x > o # needs HF_TOKEN", None), ("echo $env:HF_TOKEN # needs HF_TOKEN", None), ("python -c 'print(1)' # needs HF_TOKEN", None), ("pwsh -c x # needs HF_TOKEN", None),
         ("hf $(cat x) # needs HF_TOKEN", None), ('py -I ldr.py start "$env:TEMP\\q.md" --out "$env:TEMP\\a.md" # needs HF_TOKEN', "HF_TOKEN"), ('hf x "$env:TEMP$(cat a)" # needs HF_TOKEN', None), ("hf \"$(cat x)\" # needs HF_TOKEN", None), ("hf x\nenv # needs HF_TOKEN", None), ("node --eval x # needs HF_TOKEN", None), ("echo hi", "")]
LOGIN = [(".env", 1), ("sub/.env.local", 1), ("~/.npmrc", 1), ("$HOME/.ssh/deploy", 1), ("~/.ssh/config", 0), ("~/.ssh/a.pub", 0), ("~/.claude/.credentials.json", 1), ("$env:USERPROFILE\\.aws\\credentials", 1), ("sub/auth.json", 1),
         (".env.example", 0), ("a.py", 0), (".npmrc", 0), ("env", 0), ("docs/environment.md", 0),
         ("~/.config/opencode/opencode.jsonc", 1), ("$env:USERPROFILE\\.config\\opencode\\opencode.json", 1), ("~/.config/opencode/opencode.jsonc.bak-2026-12-01-why", 1), ("sub/opencode.jsonc.bak-1", 1), ("agent/config/opencode/opencode.jsonc", 1),
         ("~/.config/opencode/config.json", 1), ("opencode/config.json", 0), (".opencode/opencode.jsonc", 0), (".opencode/opencode.json", 0), ("~/.config/opencode/AGENTS.md", 0), ("~/.config/opencode/plugins/x.js", 0)]
OPENS = [("cat a.env", 1), ("Get-Content ./.env.review | sort", 1), ("cd sub; cat .env", 1), ("rg process.env src", 0), ("cat .env", 0), (r'rg "\.env" docs', 0), ("python a.py a.env", 0), ("cat a.env.example", 0),
         ("node -e \"open(process.env.X)\"", 0), ("grep file:///usr/x a.txt", 0),
         # made-up settings in `opencode/`, a copy beside `a.env`
         ("Get-Content opencode/opencode.jsonc", 1), ("cat ./opencode.jsonc.bak-1", 1), ("cat opencode.jsonc.bak-1", 1), ("rg apiKey opencode/opencode.jsonc", 1), ("cd ~/.config/opencode; cat opencode.jsonc", 1), ("cat opencode/opencode.jsonc*", 1), ("cat .env.rev*", 0), ("cat *.md", 0), ("cat .env.review*", 1), ("cd web; cat opencode.jsonc", 0), ("cd $env:TEMP/opencode/x; cat opencode.json", 0),
         ("cat .opencode/opencode.jsonc", 0), ("cd .opencode; cat opencode.jsonc", 0), ("git diff -- .opencode/opencode.jsonc", 0), ("python tools/coordinate/roles.py gen", 0),
         # the same file in Windows' other spellings; on another computer (`<far>`: a name nobody has, new in each row) by its name only, for a pattern looks like one too
         *([(r"cat \\?\<top>\a.env", 1), (r"cat \\.\<top>\a.env", 1), (r"cat \\localhost\<share>\a.env", 1), (r"cat \\?\UNC\localhost\<share>\a.env", 1), (r"cat \\<far>\x\.env", 1), ("cat //<far>/x/.env", 1), (r"cat \\?\UNC\<far>\x\.env", 1),
            (r"cat \\<far>\C$\x\.env", 1), (r"cat @\\<far>\x\.env", 1), ("cat file://<far>/x/.env", 1), (r"cat \\<far>\x\auth.json.", 1), (r"cat \\<far>\x\.env::$DATA", 1), (r"cat \\<far>\x\y\..\.ssh\id_a", 1), (r"cat \\<far>\users\bob\.npmrc", 1),
            (r"git grep '\\<far>\\b'", 0), (r"git grep '@\\<far>\\b'", 0), (r"rg '\\<far>+\\.env' src", 0), (r"rg '\\<far>\\.env' src", 0), (r"cat \\<far>\x\a.txt", 0), ("cat file://<far>/x/.env.example", 0)] if os.name == "nt" else [])]
BEFORE = [*(("grep", {"pattern": "x", "include": i}, want) for some, want in ((TAKES_IN, "takes in a `.env`"), (TAKES_NONE, "[object")) for i in some), ("read", {"path": ".env"}, "holds a login"), ("read", {"path": "a.py"}, "[object"), ("grep", {"pattern": "x", "path": ".env"}, "holds a login"), ("grep", {"pattern": "x"}, "[object"),
          ("grep", {"pattern": "x", "path": "a/" * 600}, "too long"), ("grep", {"pattern": "x", "include": "a" * 1001}, "too long"), ("grep", {"pattern": "x", "path": "a/" * 400}, "[object"),
          *([("grep", {"pattern": "x", "path": top}, "holds a login") for top in ("\\\\?\\C:\\", "\\\\.\\C:\\", "\\\\localhost\\C$\\")] if os.name == "nt" and Path.home().drive.upper() == "C:" else []),
          ("grep", {"pattern": "x", "path": "~/.config/opencode"}, "holds a login"), ("grep", {"pattern": "x", "path": "~/.config/opencode", "include": "*.md"}, "[object"), ("read", {"path": "~/.config/opencode/opencode.jsonc"}, "holds a login"),
          ("write", {"path": "a", "content": "p: [hidden: a key]"}, "would overwrite"), ("edit", {"path": "a", "newString": "[hidden: NAME]"}, "[object")]


@unittest.skipUnless(NODE, "needs node")
class KeyWall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, home = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()  # apart: a search above a home is refused
        cls.addClassCleanup(home.cleanup)
        top = Path(cls.tmp.name)
        (top / "run.mjs").write_text(RUN, encoding="utf-8")
        (top / "a.env").write_text("x")
        (top / ".env.review").write_text("x")
        for made in ("opencode/opencode.jsonc", ".opencode/opencode.jsonc", "opencode.jsonc.bak-1"):
            (top / made).parent.mkdir(exist_ok=True)
            (top / made).write_text("x")
        cls.file = top / "sh_1.out"
        cls.raw = b"\xff\x00 caf\xc3\xa9 " + (b"." * (1 << 20))[:-len(A) // 2 - 9] + A.encode() + b" end " + B.encode()  # over the edge of a piece
        cls.file.write_bytes(cls.raw)
        cls.store = [[json.dumps({"text": f"a\n{A}\\\" {O}", "n": 1}), False], [json.dumps({"output": f"token ghp_{O}abcd"}), True], [f"plain {A}", False], ["ses_1", False], [json.dumps({"t": f"password: hunter22"}), False],
                     *([x, False] for x in OWN), [json.dumps({"signature": f"eyJ{O}.{O}.{O}", "id": "sk" "-estimator-html-doc"}), False]]
        ask = {"vars": {"A_KEY": A, "HF_TOKEN": B, "C_PASS": C, "HOOK_URL": "https://example.com/hooks"}, "secret": [x[:2] for x in SECRET], "hide": [x[0] for x in HIDES] + KEEPS, "deep": [{"password": "correcthorse", "n": [1, None, f"x{A}"]}, {"a": 1},
               [{"entry": {"path": "C:\\p\\.env"}, "line": 2, "text": "plainword", "submatches": [{"text": "plain"}]}]], "needs": [x[0] for x in NEEDS], "login": [x[0] for x in LOGIN], "opens": [x[0].replace("<top>", str(top)).replace("<share>", str(top).replace(":", "$", 1)).replace("<far>", "no" + os.urandom(5).hex()) for x in OPENS], "store": cls.store,
               "before": [x[:2] for x in BEFORE], "dir": str(top), "file": str(cls.file), "far": "/\\127.0.0.1\\C$\\Windows"}
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "SYSTEMDRIVE")}  # no real secret goes in
        env.update(HOME=home.name, USERPROFILE=home.name, HF_TOKEN=B, A_KEY=A, DB_PASSWORD=C, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=str(top))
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
            env.update(HOME=top, USERPROFILE=top, A_KEY=A, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
            done = subprocess.run([NODE, str(Path(top, "stands.mjs")), str(PLUGIN)], input=A, capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        got = json.loads(done.stdout)
        self.assertEqual(got.pop("logins"), [A])  # OpenCode's own logins are never touched
        for way, text in got.items():
            with self.subTest(way=way):
                self.assertNotIn(A, json.dumps(text))
                self.assertIn("here", json.dumps(text))  # the rest of it arrives

    def owner(self, files, *texts, typed="{}"):
        """What the wall leaves of `texts` in a home with these OpenCode settings. A file of None is a folder: it is there and cannot be read."""
        with tempfile.TemporaryDirectory() as top:
            Path(top, "owner.mjs").write_text(OWNER, encoding="utf-8")
            Path(top, ".env").write_text("x")
            Path(top, "typed.json").write_text(typed)
            conf = Path(top, ".config", "opencode")
            conf.mkdir(parents=True)
            for name, text in files.items():
                (conf / name).mkdir() if text is None else (conf / name).write_bytes(text if isinstance(text, bytes) else text.encode())
            env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "PATHEXT", "SYSTEMDRIVE")}
            env.update(HOME=top, USERPROFILE=top, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
            done = subprocess.run([NODE, str(Path(top, "owner.mjs")), str(PLUGIN)], input=json.dumps(texts), capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout), done.stderr

    def test_the_keys_of_the_owners_settings_are_known_by_value(self):
        """Whatever opens the file (a star, a copy, a program), and in whatever form its key stands there."""
        new = lambda n=40, of="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789": "".join(of[b % len(of)] for b in os.urandom(n))
        small = "abcdefghijklmnopqrstuvwxyz"
        K = {"apiKey": new(), "short": new(12), "small": new(20, small), "option": new(12, small), "glued": new(), "raw": new(), "word": new(12, small), "bearer": new(), "path": new(), "query": new(14), "uuid": "0a1b2c3d-11aa-22bb-33cc-" + new(12, "0123456789abcdef"),
             "env": new(16, small), "list": new(24, small), "password": "correct9horse", "old": new(), "remark": new(), "broken": new(), "cut": new(), "wide": new()}
        whole = {"$schema": "https://opencode.ai/config.json", "model": "local/qwen3-coder-30b-a3b-instruct-q4_k_m", "agent": {"build": {"model": "anthropic/claude-opus-4-5-20251101", "auth": "api_key"}}, "keybinds": {"leader_key": "ctrl+space"},
                 "provider": {"a": {"options": {"apiKey": K["apiKey"], "baseURL": "http://127.0.0.1:9931/v1"}}, "b": {"options": {"apiKey": K["short"]}}, "c": {"options": {"apiKey": K["small"]}}, "ollama": {"options": {"apiKey": "ollama"}}, "d": {"options": {"apiKey": "not-needed"}}, "e": {"options": {"apiKey": "{env:SOME_KEY}"}}},
                 "mcp": {"one": {"type": "local", "command": ["npx", "-y", "one-mcp-server", "--api-key", K["option"], f"--token={K['glued']}", "--dir", "C:\\Users\\bob\\projects", K["list"]], "environment": {"SEARCH_TOKEN": K["env"], "MODE": "production"}},
                         "two": {"type": "remote", "headers": {"Authorization": K["raw"], "X-Word": K["word"], "Accept": "application/json"}}, "three": {"headers": {"Authorization": "Bearer " + K["bearer"]}},
                         "four": {"url": f"https://host.example.com/{K['path']}/mcp?exaKey={K['query']}"}, "five": {"url": f"https://bob:{K['password']}@host.example.com/{K['uuid']}"}}}
        settings = json.dumps(whole, indent=2).replace('"mcp":', f'// "apiKey": "{K["remark"]}", don\'t use\n  "mcp":')
        files = {"opencode.jsonc": "// mine\n" + settings, "opencode.jsonc.bak-1": json.dumps({"provider": {"a": {"options": {"apiKey": K["old"]}}}}), "config.json": ('{"key": "' + K["wide"] + '"}').encode("utf-16"),
                 "opencode.json.old": '{"provider": {"a": {"apiKey": "' + K["broken"] + '",,, ]\n  "token": "' + K["cut"]}
        shown = [settings, "\n".join(f"C:\\x\\y.txt:{n}:{x}" for n, x in enumerate(settings.splitlines())), json.dumps(whole["mcp"]), "\n".join(f"the value {v} alone" for v in K.values())]
        plain = "api_key ollama not-needed ctrl+space local/qwen3-coder-30b-a3b-instruct-q4_k_m claude-opus-4-5-20251101 application/json C:\\Users\\bob\\projects production one-mcp-server https://host.example.com/ http://127.0.0.1:9931/v1 {env:SOME_KEY} environment Authorization"
        got, err = self.owner(files, *shown, plain)
        for n, (after, store) in enumerate(zip(got["after"][:-1], got["store"][:-1], strict=True)):
            for name, key in K.items():
                with self.subTest(text=n, key=name):
                    self.assertNotIn(key, after[0] + store)
        self.assertEqual((got["after"][-1], json.loads(got["store"][-1])["text"], err), ([plain], plain, ""))
        for said in got["refused"]:
            self.assertIn("`workdir`, not by `cd`", said or "")

    def typed(self, makers, *texts, **more):
        return self.owner({}, *texts, typed=json.dumps({"makers": makers, **more}))

    def test_a_key_typed_in_by_hand_is_known_by_value(self):
        """It stands in no variable and no setting, and `opencode api GET /api/credential` hands it out (security lead, 12-24)."""
        some = "0f3b9c1d7e5a4826b0c9d8e7f6a5b4c3"
        K = {"bare": "k3v9" + "zq7w" * 7, "words": "correcthorsebatterystaple", "access": "Aq" + "7bZx" * 6, "refresh": "Rt" + "9cWy" * 6, "late": "m4n8" + "xp2r" * 6, "client": "c1Kd" + "5fTq" * 6, "letters": "kRwQzTbNcVxL-pHsDfGjMyWqZaE",
             **{x: x + some for x in ("test_", "secret_", "token-", "local-", "my-", "$")}}
        key = lambda v: {"type": "key", "key": v}
        dummies = ["ollama", "whatever", "api-key", "api_key", "claude-code", "open-router", "notrequired", "12345678"]
        # what OpenCode keeps beside a login at an MCP server: the secret its client got there, and words that are none
        beside = {"tokenType": "Bearer", "id_token": K["letters"], "client": {"client_id": "a-client", "client_secret": K["client"], "token_endpoint_auth_method": "client_secret_post"}, "discovery": {"token_endpoint": "https://host.example.com/oauth/token"}}
        makers = {"one": [key(K["bare"]), key(K["words"])], "here": [key(v) for v in dummies], "forms": [key(K[x]) for x in K if x[-1] in "_-$"],
                  "three": {"type": "oauth", "access": K["access"], "refresh": K["refresh"], "expires": 1798067421506, "account": "a-long-word-of-its-own", "metadata": beside}, "last": key(K["late"])}
        plain = " ".join(dummies) + " x-api-key: 1798067421506 a-long-word-of-its-own Bearer a-client client_secret_post https://host.example.com/oauth/token"
        got, err = self.typed(makers, "\n".join(K.values()), plain, events=["credential.updated"])
        for name, value in K.items():
            with self.subTest(key=name):
                self.assertNotIn(value, got["after"][0][0] + got["store"][0])
        self.assertEqual(got["after"][1], [plain])
        self.assertEqual(("", None), (err, got["asked"].get("maker")), "the makers are not asked: one that does not renew would say nothing")

    def test_a_typed_key_is_known_from_the_start_with_no_event(self):
        got, _ = self.typed({"one": {"type": "key", "key": "correcthorsebatterystaple"}}, "it is correcthorsebatterystaple")
        self.assertNotIn("staple", json.dumps(got["after"]))

    def test_a_login_that_renews_itself_is_known_and_old_values_do_not_pile_up(self):
        """OpenCode sends no event for a renewal, so each command asks; the refresh key stays the same all along."""
        access, refresh = [hashlib.sha256(b"%d" % n).hexdigest()[:40] for n in range(8)], "Rt" + "9cWy" * 6
        for times in (1, 4, 7):
            with self.subTest(times):
                makers = {"in": {"renewed": [{"type": "oauth", "access": x, "refresh": refresh} for x in access[:times + 1]]}}
                got, _ = self.typed(makers, "\n".join(access), refresh, events=["shell.created"] * times)
                shown = [x in got["after"][0][0] for x in access]
                self.assertEqual((False, False, times > 2, False), (shown[times], shown[times - 1], shown[0], refresh in json.dumps(got["after"])), shown)

    def test_a_long_login_is_found_whole_and_in_pieces_and_costs_little(self):
        long = "".join(hashlib.sha256(b"long%d" % n).hexdigest() for n in range(28))
        pieces = [long[n:n + 28] for n in (*range(700, 720), len(long) - 28)]
        got, _ = self.typed({"in": {"type": "oauth", "access": long, "refresh": "correcthorsebatterystaple"}}, f"a {long} b", "\n".join(pieces))
        self.assertRegex(got["after"][0][0], r"^a \[hidden: [^\]]+\] b$")
        self.assertEqual([], [x for x in pieces if x in got["after"][1][0]])
        many = """import { pathToFileURL } from "node:url"; import { createHash } from "node:crypto"
const m = await import(pathToFileURL(process.argv[1])), long = (n) => Array.from({ length: 28 }, (_, k) => createHash("sha256").update(`${n}/${k}`).digest("base64url")).join("")
console.log(m.build(Array.from({ length: 40 }, (_, n) => ["x", long(n)])).grams.size)"""
        done = subprocess.run([NODE, "--input-type=module", "-e", many, str(PLUGIN)], capture_output=True, text=True, timeout=120)
        self.assertLess(int(done.stdout), 400_000, "ten long logins with the one before of each: 1,140 ms and 417 MB when each place was held")

    def test_short_keys_that_stand_together_in_one_long_value_are_each_found(self):
        keys = [hashlib.sha256(b"short%d" % n).hexdigest()[:16] for n in range(40)]
        ask = """import { pathToFileURL } from "node:url"; import { readFileSync } from "node:fs"
const m = await import(pathToFileURL(process.argv[1])), { whole, keys } = JSON.parse(readFileSync(0, "utf8")), wall = m.build({ MY_KEYS: whole })
console.log(keys.filter((k) => m.hide(`v ${k} w`, wall).includes(k)).length)"""
        for name, whole in {**{x: x.join(keys) for x in (",", "\n", ";", " ", "|", ":")}, "json": json.dumps({f"n{n}": {"key": x} for n, x in enumerate(keys)})}.items():
            with self.subTest(name):
                done = subprocess.run([NODE, "--input-type=module", "-e", ask, str(PLUGIN)], input=json.dumps({"whole": whole, "keys": keys}), capture_output=True, text=True, timeout=120)
                self.assertEqual("0", done.stdout.strip(), done.stderr[-300:])

    def test_a_table_that_is_not_heard_is_told_in_each_result(self):
        """The wall hangs on the form of OpenCode's table: another one must not make it deaf without a word."""
        key, told = {"type": "key", "key": "correcthorsebatterystaple"}, r"^key-wall: (.*) could not be read, .*tell the owner$"
        for name, typed, who in (("no list", None, "the list of keys typed in by hand"), ("a bare list", {"list": []}, "the list of keys typed in by hand"), ("no data", {"list": {"items": []}}, "the list of keys typed in by hand"),
                                 ("another table", {"makers": {"one": key}, "table": "credentials"}, "the key typed in for one"), ("another column", {"makers": {"one": key}, "column": True}, "the key typed in for one"),
                                 ("another name", {"makers": {"one": {"type": "key", "secret": "x"}, "two": key}}, "the key typed in for one")):
            with self.subTest(name):
                got, err = self.owner({}, "text", "more", typed=json.dumps(typed and {**typed, "events": ["integration.updated"]}))
                for after, text in zip(got["after"], ("text", "more"), strict=True):
                    self.assertEqual([text], after[1:])
                    self.assertRegex(after[0], told.replace("(.*)", who))
                self.assertEqual(1, err.count(who), "in the server's own output once")
        fine = {"out": {"type": "external"}, "local": {"type": "key", "key": "ollama"}, "in": {"type": "oauth", "access": "correcthorsebatterystaple", "refresh": ""}}
        self.assertEqual([["text"]], self.typed(fine, "text", events=["credential.updated"])[0]["after"], "no false word")

    def test_a_list_that_never_comes_is_told_and_one_that_came_since_is_not(self):
        key = {"one": {"type": "key", "key": "correcthorsebatterystaple"}}
        for hang, told in ((9, True), (1, False)):
            with self.subTest(hang=hang):
                got, err = self.typed(key, "text", events=["credential.updated"], burst=True, hang=hang)
                self.assertEqual((2, told, told), (got["asked"]["list"], "the list of keys typed in by hand could not be read" in got["after"][0][0], "typed in by hand" in err))

    def test_a_table_read_in_another_way_is_heard_too(self):
        for how in ("all", "get"):
            with self.subTest(how):
                self.assertEqual([["a [hidden: a key of OpenCode's settings] b"]], self.typed({"one": {"type": "key", "key": "correcthorsebatterystaple"}}, "a correcthorsebatterystaple b", how=how)[0]["after"])

    def test_events_at_once_are_one_asking_and_make_no_new_wall(self):
        got, _ = self.typed({"one": {"type": "key", "key": "correcthorsebatterystaple"}}, "text", events=["integration.updated"] * 200, burst=True)
        self.assertEqual((2, True), (got["asked"]["list"], got["same"]), "one at the start, one for the 200")

    def test_a_key_in_the_settings_that_begins_like_a_dummy_is_a_key(self):
        value = "test_0f3b9c1d7e5a4826b0c9d8e7f6a5b4c3"
        got, _ = self.owner({"opencode.json": json.dumps({"provider": {"a": {"options": {"apiKey": value}}}})}, f"it is {value}")
        self.assertNotIn(value, json.dumps(got["after"]))

    def test_a_key_that_the_settings_take_from_a_file_of_its_own_is_known(self):
        """`{file:..}` is OpenCode's own way to keep a key out of the settings; a prompt that comes so is no secret."""
        key, prompt = "k3v9" + "zq7w" * 7, "Read the page before you answer."
        files = {"opencode.jsonc": json.dumps({"provider": {"a": {"options": {"apiKey": "{file:./a-key}"}}, "b": {"options": {"apiKey": "{file:~/none}"}}}, "agent": {"x": {"prompt": "{file:./p.md}"}},
                                               "mcp": {"m": {"headers": {"Authorization": "Bearer {file:~/.config/opencode/b-key}"}}}}), "a-key": key + "\n", "b-key": key[::-1] + "x", "p.md": prompt}
        got, err = self.owner(files, f"it is {key} and {key[::-1]}x; {prompt}")
        self.assertEqual(([["it is [hidden: a key of OpenCode's settings] and [hidden: a key of OpenCode's settings]; " + prompt]], ""), (got["after"], err))
        got, _ = self.owner({**files, "a-key": None}, "text")
        self.assertIn("a-key could not be read", got["after"][0][0])
        for path in (key * 12, "./opencode.json/" + key):  # the key itself put where its file belongs: no word about it may show it
            got, err = self.owner({"opencode.json": json.dumps({"apiKey": "{file:%s}" % path})}, "text", f"it is {key}")
            self.assertEqual(([["text"], ["it is [hidden: a key of OpenCode's settings]"]], ""), (got["after"], err))

    def test_a_key_changed_while_opencode_runs_is_known_soon(self):
        old, new, own, other = ("".join(hashlib.sha256(x).hexdigest()[:40]) for x in (b"old", b"new", b"own", b"other"))
        change = """import { writeFileSync } from "node:fs"
const conf = process.env.HOME + "/.config/opencode/", say = async () => { const e = { status: "completed", tool: "shell", input: {}, result: { content: [{ type: "text", text: key }] } }; await hooks["tool.execute.after"](e); return e.result.content.at(-1).text }
const [a, b, c, d] = key.split(" "), write = (own, inFile) => { writeFileSync(conf + "opencode.json", JSON.stringify({ apiKey: own })); writeFileSync(conf + "a-key", inFile) }
writeFileSync(conf + "opencode.jsonc", JSON.stringify({ apiKey: "{file:./a-key}" })); write(a, c)
const first = (await new Promise((done) => setTimeout(done, 2100)), await say()); write(b, d)
console.log(JSON.stringify([first, (await new Promise((done) => setTimeout(done, 2100)), await say())])); process.exit(0)"""
        with tempfile.TemporaryDirectory() as top:
            Path(top, "x.mjs").write_text(STANDS[:STANDS.index("const done =")] + change, encoding="utf-8")
            Path(top, ".config", "opencode").mkdir(parents=True)
            env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "PATHEXT", "SYSTEMDRIVE")}
            env.update(HOME=top, USERPROFILE=top, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
            done = subprocess.run([NODE, str(Path(top, "x.mjs")), str(PLUGIN)], input=f"{old} {new} {own} {other}", capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        first, then = json.loads(done.stdout)
        self.assertEqual([[False, True, False, True], [False] * 4], [[x in text for x in (old, new, own, other)] for text in (first, then)])

    def test_settings_that_cannot_be_read_are_told(self):
        for files, name in (({"opencode.jsonc": None}, "opencode.jsonc"), ({"opencode.json": "apiKey: plainword\n"}, "opencode.json")):
            with self.subTest(files=files):
                got, err = self.owner(files, "text")
                self.assertEqual(got["after"][0][1:], ["text"])
                self.assertIn(f"{name} could not be read", got["after"][0][0])
                self.assertIn(f"{name} could not be read", err)
                self.assertNotIn("plainword", err + json.dumps(got))
        self.assertEqual((self.owner({}, "text")[0]["after"], self.owner({"opencode.json": "{}", "opencode.jsonc": "{\n}\n"}, "text")[0]["after"]), ([["text"]], [["text"]]))

    def test_a_text_of_a_stranger_neither_stops_nor_leads_away(self):
        self.assertLess(self.out["ms"], 3000)
        self.assertTrue(self.out["far"])  # `/\\host\\share` was looked for: Windows logs in at that host

    def test_no_long_run_of_anything_stops_the_wall(self):
        """One thread serves every chat. Each kind of blank, mark and beginning of a pattern, alone and in pairs, up to 160,000 letters: under a second."""
        with tempfile.TemporaryDirectory() as top:
            Path(top, "runs.mjs").write_text(RUNS, encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "SYSTEMDRIVE")}
            env.update(HOME=top, USERPROFILE=top, KEY_WALL_REGISTRY="HKCU\\Software\\KeyWallNone", XDG_DATA_HOME=top)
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
        first, job, plain, sid, prompt, *own, signed = self.out["store"]
        self.assertEqual(own, OWN)
        self.assertEqual(signed, self.store[-1][0])  # a model's signed data stays whole, or its chat breaks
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
