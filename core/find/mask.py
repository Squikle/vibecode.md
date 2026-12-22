"""What looks like a key, a token or a password never goes into the index. Better a harmless word lost.

A pattern misses some: a password written without its name, a short key that only stands near its name, a list of user and
password with neither word. Files named for such lists stay out (`files.PRIVATE`).

Every repeat here that may fail has a bound: one text of 20,000 blanks held every search up for 14 s."""
import re

GONE = "<masked>"
# May stand between a name and its value: quotes, also escaped ones, bold, a table's border.
Q = r"[\s\\\"'`*|(\[{]{0,20}"
PASS = r"(?:passw(?:or)?d|passphrase|pwd|(?<=[a-z0-9]_)pass)(?=\D{0,240}\d)\w{0,20}"  # no digit near: no more to try
VALUE = r"(?:[^\s\"'`\\]|\\(?![\"'`nrt]))"  # one character of a password

# A name, then `:`, `=`, an arrow or `is`: what comes after it on the line goes, however short. A name that is also a word
# of plain talk must have the sign right behind it, or a bracket, `for the router` and the like between.
SIGN = r"(?P<sign>:|=>?|->|\u2192|(?<![A-Za-z])(?i:is)(?![A-Za-z]))"
NAMED = re.compile(
    r"(?:(?P<sure>(?i:passw(?:or)?ds?|passphrase|passcode|pwd|(?<![a-z])pw(?![a-z])))[^\n:=]{0,40}?"
    r"|(?:(?<![A-Za-z])(?i:[a-z]{0,10}(?:token|secrets?)|(?:api|auth|access|private)?key|pass)"
    r"|(?<=[a-z])(?:Pass|Key|Token|Secret))\d{0,3}[\\\"'`*)\]]{0,6}(?:[^\S\n]?\([^()\n]{0,40}\))?"
    r"(?:[^\S\n]{1,3}(?:for|of|to|on|at|from|in)\b[^\n:=]{0,40}?)?[^\S\n]{0,40})" + SIGN)
NAMES = ("passw", "passphrase", "passcode", "pwd", "pw", "pass", "key", "token", "secret")
LEAD = r"(?:[^\S\n]|[\"'`*\\(\[{|>=:])*"
REST = re.compile(rf"{LEAD}([^\n]{{0,200}}\S*)")  # of a line; behind 200 characters a long one comes back
NEXT = re.compile(rf"{LEAD}(?:\n{LEAD}){{0,3}}([^\n]{{0,200}}\S*)")  # with nothing behind the name: the next line
# Told apart from a value: "the key is to ask", and `key: value` where it only shows the form.
PROSE = re.compile(LEAD + r"(?:a|an|the|to|that|this|not|in|on|of|for|never|always|still|no|only|one|what|where|which|how|"
                   r"when|by|at|from|with|it|its|as|and|or|so|now|already|also|just|then|all|both|my|our|your|his|her|their)"
                   r"(?![\w-])", re.I)
FORM = re.compile(LEAD + r"value[\"'`*)\]}.,;]*(?=[^\S\n]*(?:\n|\Z|,|in (?:a|the)\b))", re.I)
# A question with one of these asks for a secret, whatever the answer looks like.
ASKS = re.compile(r"(?<![a-z])(?:pass(?:w(?:or)?ds?|phrase|code)?|pwd?|pin|secrets?|tokens?|(?:api)?keys?)(?![a-z])", re.I)
# (one of these stands in the small letters of the line, the rule, what stays); only such lines are looked at.
RULES = [(hints.split(), re.compile(rule), to) for hints, rule, to in (
    ("sk- sk_ rk_ whsec_ gocspx- ya29. hf_ ghp_ gho_ ghu_ ghs_ ghr_ github_pat_ glpat- npm_ pypi- akia asia xox xapp- aiza "
     "sg. gsk_ xai- eyj",
     r"\b(?:sk-[\w-]{16,}|[sr]k_(?:live|test)_\w{10,}|whsec_[\w+/]{16,}|GOCSPX-[\w-]{16,}|ya29\.[\w-]{10,}|hf_\w{20,}"
     r"|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|pypi-[\w-]{16,}|A[KS]IA[A-Z0-9]{16}"
     r"|xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,}|AIza[\w-]{30,}|SG\.[\w-]{16,100}\.[\w-]{16,}|gsk_\w{20,}|xai-\w{20,}"
     r"|eyJ[\w-]{6,2000}\.[\w-]{6,}\.[\w-]*)", GONE),
    (":a", r"\b\d{8,10}:[\w-]{35}", GONE),  # a Telegram bot
    ("bearer", r"(?i)(bearer\s{1,20})(?=[\w.~+/=-]{0,200}?\d)[\w.~+/=-]{16,}", rf"\1{GONE}"),
    ("basic", r"(?i)(\bbasic\s{1,20})(?=[\w+/]{0,200}?[\d=])[a-z0-9+/]{8,}={0,2}", rf"\1{GONE}"),
    # `user:password@host`, up to the last @; a port with a path behind it is none.
    ("://", r"(://[^\s:/@]{0,100}:)(?!\d{2,5}(?:[/\s]|$))[^\s\"'<>`]{1,200}(?=@[\w.-])", rf"\1{GONE}"),
    ("://", r"(://)(?=[^\s/@:]{0,200}?\d|[^\s/@:]{16})[^\s/@:]{8,2000}(?=@)", rf"\1{GONE}"),
    ("-u --user", r"((?:(?<!\S)-u|--user)[ =]?[\"']?[^\s:\"'/]{1,100}:)(?!/)[^\s\"']{4,}", rf"\1{GONE}"),
    ("pass pwd", rf"(?i)({PASS}{Q})(?={VALUE}{{0,200}}?\d)(?={VALUE}{{0,200}}?[^\W\d_]){VALUE}{{6,}}", rf"\1{GONE}"),
    # A name such as `EXAMPLE_API_KEY_2`, then a value with a letter and a digit, also on the next line.
    ("token secret credential key", r"(?i)((?:token|secret|credential|(?<![a-z])key|api[ _-]?key|access[_-]?key)[\w-]{0,40}"
     rf"{Q}[:=]{Q})(?!(?:msg|ses|prt)_)(?=[\w/+.=~-]{{0,200}}?\d)(?=[\w/+.=~-]{{0,200}}?[a-z])[\w/+.=~-]{{16,}}",
     rf"\1{GONE}"))]

HEADER = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
BREAK = r"(?:[\s>|\"'`,]|\\[nrt])"
# The lines behind it that look like a key's. A mere mention of the header has none, and nothing is lost behind it.
BODY = re.compile(
    rf"(?:{BREAK}*(?:(?:Proc-Type|DEK-Info|Version|Comment|Hash|Charset): [^\n\\]*"
    rf"|(?=[A-Za-z]*[\d+/=]|[A-Za-z]{{40}})[A-Za-z0-9+/=]{{16,}}(?={BREAK}|-----|\Z)"
    rf"|[A-Za-z0-9+/=]+(?={BREAK}*-----END)|=?[A-Za-z0-9+/]+={{1,2}}(?={BREAK}|\Z)))+(?:{BREAK}*-----END[A-Z0-9 ]*-----)?")

WORD = re.compile(r"[A-Za-z0-9][\w+/.~-]{14,}[\w+/-]={0,2}", re.A)
ID = re.compile(r"((?<![A-Za-z0-9])(?:msg|ses|prt|sh|call|toolu)_[A-Za-z0-9]+)")  # the coding tool's own
PARTS = ID, re.compile(r"([/.])"), re.compile(r"([^A-Za-z0-9])")  # of a word, when the whole of it is no key
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# From one kind of letter to another; a capital that begins a word is none: `OrderList` 1, `K7mDq` 4.
TURN = re.compile(r"(?<=[a-z])[A-Z0-9]|(?<=[A-Z])\d|(?<=\d)[A-Za-z]|(?<=[A-Z]{2})[a-z]")
NEAR = re.compile(r"key|token|secret|passw|passphrase|pwd|credential|bearer|login", re.I)
SET = re.compile(r"(?:\b[A-Z][A-Z0-9_]{2,}[\"'`]?\s*[=:]|\w=)[\s\"'`\\]*$")  # NAME=
OF_GIT = re.compile(r"(?:commit|head|sha|rev|merge|base|main)\W{0,4}$", re.I)


def _lines(small, hints):
    """[(start, end)]: the lines that hold a hint, each with the lines of the 300 characters behind it."""
    out = []
    for hint in hints:
        at = small.find(hint)
        while at >= 0:
            end = small.find("\n", at + 300)
            out.append((small.rfind("\n", 0, at) + 1, end if end >= 0 else len(small)))
            at = small.find(hint, out[-1][1])
    return sorted(out)


def _named(text, small):
    """What stands behind a name and its sign goes, to the end of the line."""
    out, at, look = [], 0, 0
    for start, end in _lines(small, NAMES) if len(small) == len(text) else [(0, len(text))]:
        look = max(look, start)
        while m := NAMED.search(text, look, end):
            look = m.end()
            if not m["sure"] and (PROSE if m["sign"].lower() == "is" else FORM).match(text, look):
                continue
            rest = (NEXT if m["sure"] else REST).match(text, look)
            if rest[1]:
                out += [text[at:rest.start(1)], GONE]
                at = look = rest.end()
    return "".join([*out, text[at:]])


def _random(word, named):
    """No word of a language: it turns often. With no name beside it, it must also be long and of three kinds."""
    bare = re.sub(r"[^A-Za-z0-9]", "", word)
    size, digit = len(bare), re.search(r"\d", bare)
    if size < 16 or len(TURN.findall(bare)) < size * (0.25 if digit else 0.3):
        return False
    if named:
        return bool(re.search("[A-Za-z]", bare)) and (digit or size >= 24)
    return bool(digit and re.search("[a-z]", bare) and re.search("[A-Z]", bare)) and size >= (40 if "/" in word else 32)


def _hide(word, named, splits=PARTS):
    if not ID.search(word) and _random(word, named):
        return GONE
    if not splits or len(word) < 16:
        return word
    return "".join(p if ID.fullmatch(p) else _hide(p, named, splits[1:]) for p in splits[0].split(word))


def _one(m):
    word, text, start = m[0], m.string, m.start()
    if len(TURN.findall(word)) < 3 or _hide(word, True) == word:
        return word
    before = text[max(0, start - 60):start]
    if SHA.fullmatch(word) and OF_GIT.search(before):
        return word
    return _hide(word, bool(NEAR.search(before) or NEAR.search(text, start, m.end() + 30) or SET.search(before)))


def _blocks(text):
    out, at = [], 0
    for m in HEADER.finditer(text):
        if m.start() >= at and (body := BODY.match(text, m.end())):
            out += [text[at:m.start()], GONE]
            at = body.end()
    return "".join([*out, text[at:]])


def mask(text):
    text = _blocks(text)
    text = _named(text, text.lower())
    small = text.lower()
    for hints, rule, to in RULES:
        spans, out, at = _lines(small, hints), [], 0
        if spans and len(small) != len(text):  # a few letters grow when made small
            spans = [(0, len(text))]
        for start, end in spans:
            if end > at:
                out += [text[at:max(start, at)], rule.sub(to, text[max(start, at):end])]
                at = end
        if out and (new := "".join([*out, text[at:]])) != text:
            text, small = new, new.lower()
    return WORD.sub(_one, text)
