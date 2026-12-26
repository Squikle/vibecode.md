"""What looks like a key, a token or a password never goes into the index. Better a harmless word lost.

A pattern misses some: a password written without its name, a short key that only stands near its name, a list of user and
password with neither word. Files named for such lists stay out (`files.PRIVATE`).

Every repeat here that may fail has a bound: one text of 20,000 blanks held every search up for 14 s."""
import base64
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
    r"(?:(?P<sure>(?i:(?:pass|kenn)w(?:or)?[dt]e?s?|\u043f\u0430\u0440\u043e\u043b[^\W\d_]{1,3}|passphrase|passcode|pwd|(?<![a-z])pw(?![a-z])))[^\n:=]{0,40}?"
    r"|(?:(?<![A-Za-z])(?i:[a-z]{0,10}(?:token|secrets?)|(?:api|auth|access|private)?key|pass)"
    r"|(?<=[a-z])(?:Pass|Key|Token|Secret))\d{0,3}[\\\"'`*)\]]{0,6}(?:[^\S\n]?\([^()\n]{0,40}\))?"
    r"(?:[^\S\n]{1,3}(?:for|of|to|on|at|from|in)\b[^\n:=]{0,40}?)?[^\S\n]{0,40})" + SIGN)
NAMES = ("passw", "kennw", "\u043f\u0430\u0440\u043e\u043b", "passphrase", "passcode", "pwd", "pw", "pass", "key", "token", "secret")
LEAD = r"(?:[^\S\n]|[\"'`*\\(\[{|>=:])*"
REST = re.compile(rf"{LEAD}([^\n]{{0,200}}\S*)")  # of a line; behind 200 characters a long one comes back
NEXT = re.compile(rf"{LEAD}(?:\n{LEAD}){{0,3}}([^\n]{{0,200}}\S*)")  # with nothing behind the name: the next line
# Told apart from a value: "the key is to ask", and `key: value` where it only shows the form.
PROSE = re.compile(LEAD + r"(?:a|an|the|to|that|this|not|in|on|of|for|never|always|still|no|only|one|what|where|which|how|"
                   r"when|by|at|from|with|it|its|as|and|or|so|now|already|also|just|then|all|both|my|our|your|his|her|their)"
                   r"(?![\w-])", re.I)
FORM = re.compile(LEAD + r"value[\"'`*)\]}.,;]*(?=[^\S\n]*(?:\n|\Z|,|in (?:a|the)\b))", re.I)
# A question with one of these asks for a secret, whatever the answer looks like.
ASKS = re.compile(r"(?<![a-z])(?:pass(?:w(?:or)?[dt]s?|phrase|code)?|kennwort|pwd?|pin|secrets?|tokens?|(?:api)?keys?)(?![a-z])", re.I)
BEGINS = r"(?:gh[pousr]_|github_pat_|glpat-|sk-(?:ant-|proj-)|xox[a-z]-|AIza|GOCSPX-|eyJ)"  # of a key: no word begins so


def _cut(m):
    """A key at the end of a line: by what stands there, or by that and the next line as one word."""
    first, more = m[2], m[4] or ""
    if len(first) >= 6 and re.search(r"\d", first):
        return GONE if not more or len(more) >= 4 and re.search(r"\d", more) else GONE + m["gap"] + more
    return GONE if re.search(r"\d", first + more) and RULES[1][1].fullmatch(m["begin"] + first + more) else m[0]


def _login(m):
    """`user:password` as base64, as Docker's `config.json` and npm have it behind `auth`; any other word there is plain talk or code."""
    try:
        said = base64.b64decode(m[2].rstrip("=") + "=" * (-len(m[2].rstrip("=")) % 4), "-_" if re.search("[-_]", m[2]) else None, validate=True).decode()
    except ValueError:
        return m[0]
    return m[1] + GONE if ":" in said[1:] and all(x.isprintable() or x in "\r\n\t" for x in said) else m[0]


# (one of these stands in the small letters of the line, the rule, what stays); only such lines are looked at.
RULES = [(hints.split(), re.compile(rule), to) for hints, rule, to in (
    # A key that the end of a line or of the text cuts, too short for the next rule, with what of it begins the next line.
    ("ghp_ gho_ ghu_ ghs_ ghr_ github_pat_ glpat- sk- xox aiza gocspx- eyj",
     rf"(?m)\b(?P<begin>{BEGINS})([\w-]{{0,2000}})[^\S\n]{{0,200}}$(?:(?P<gap>\n[^\S\n]{{0,20}}(?:\|[^\S\n]{{0,20}})?)(?!{BEGINS})([\w-]{{1,2000}}))?", _cut),
    ("sk- sk_ rk_ whsec_ gocspx- ya29. hf_ ghp_ gho_ ghu_ ghs_ ghr_ github_pat_ glpat- npm_ pypi- akia asia xox xapp- aiza "
     "sg. gsk_ xai- eyj",
     r"\b(?:sk-[\w-]{16,}|[sr]k_(?:live|test)_\w{10,}|whsec_[\w+/]{16,}|GOCSPX-[\w-]{16,}|ya29\.[\w-]{10,}|hf_\w{20,}"
     r"|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|pypi-[\w-]{16,}|A[KS]IA[A-Z0-9]{16}"
     r"|xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,}|AIza[\w-]{30,}|SG\.[\w-]{16,100}\.[\w-]{16,}|gsk_\w{20,}|xai-\w{20,}"
     r"|eyJ[\w-]{6,2000}\.[\w-]{6,}\.[\w-]*)", GONE),
    (":a", r"(?<!\d)\d{8,10}:[\w-]{35}", GONE),  # a Telegram bot, also in `/bot<it>/`
    ("bearer", r"(?i)(bearer\s{1,20})(?=[\w.~+/=-]{0,200}?\d)[\w.~+/=-]{16,}", rf"\1{GONE}"),
    ("basic", r"(?i)(\bbasic\s{1,20})(?=[\w+/]{0,200}?[\d=])[a-z0-9+/]{8,}={0,2}", rf"\1{GONE}"),
    # `user:password@host`, up to the last @; a port with a path behind it is none.
    ("://", r"(://[^\s:/@]{0,100}:)(?!\d{2,5}(?:[/\s]|$))[^\s\"'<>`]{1,200}(?=@[\w.-])", rf"\1{GONE}"),
    ("://", r"(://)(?=[^\s/@:]{0,200}?\d|[^\s/@:]{16})[^\s/@:]{8,2000}(?=@)", rf"\1{GONE}"),
    ("-u --user", r"((?:(?<!\S)-u|--user)[ =]?[\"']?[^\s:\"'/]{1,100}:)(?!/)[^\s\"']{4,}", rf"\1{GONE}"),
    # a password that a command takes with no name of it
    ("sshpass login mysql", r"(?i)(\b(?:sshpass|login|mysql\w{0,10})\b[^\n|;&]{0,200}?\s-p[ =]?[\"']?)[^\s\"'-][^\s\"']{3,}", rf"\1{GONE}"),
    ("--pass", r"(?i)(--pass(?:w(?:or)?d|phrase)?[ =][\"']?)[^\s\"'-][^\s\"']{3,}", rf"\1{GONE}"),
    ("securestring", r"(?i)(-securestring\s{1,20}(?:-string\s{1,20})?[\"'])[^\"'\n]{1,200}", rf"\1{GONE}"),
    ("pin", r"(?i)((?<![a-z0-9])pin[\"'`*\\]{0,4}\s{0,3}[:=]\s{0,3}[\"'`*\\]{0,4})\d{4,12}(?![\w.])", rf"\1{GONE}"),
    ("pass pwd", rf"(?i)({PASS}{Q})(?={VALUE}{{0,200}}?\d)(?={VALUE}{{0,200}}?[^\W\d_]){VALUE}{{6,}}", rf"\1{GONE}"),
    ("auth", r"(?i)((?<![a-z0-9])auth[\"'`*\\]{0,4}\s{0,3}[:=]\s{0,3}[\"'`*\\]{0,4})([a-z0-9+/_-]{8,}={0,2})", _login),
    # A name such as `EXAMPLE_API_KEY_2`, then a value with a letter and a digit, also on the next line.
    ("token secret credential key", r"(?i)((?:token|secret|credential|(?<![a-z])key|api[ _-]?key|access[_-]?key)[\w-]{0,40}"
     rf"{Q}[:=]{Q})(?!(?:msg|ses|prt)_)(?=[\w/+.=~-]{{0,200}}?\d)(?=[\w/+.=~-]{{0,200}}?[a-z])[\w/+.=~-]{{16,}}",
     rf"\1{GONE}"))]



def host(name):
    """The host alone, when a plug-in is named by its web address, else None: any part of such a one may be a key, and no pattern knows a
    plain word for one."""
    found = re.search(r"://(?:[^/?#\\]{0,2000}@)?([\w.-]{1,253})|^[\w.+-]{1,100}@([\w.-]{1,253}):(?!//)", name)
    return found and (found[1] or found[2]) or ("an unknown host" if "://" in name else None)


COLOUR = re.compile(r"\x1b\[[0-9;]{0,20}[A-Za-z]|\[[0-9;]{1,20}m")  # a colour mark, also one that lost its ESC
MOVE = re.compile(r"\x1b\[[0-9;]{0,20}[A-IL-Za-ln-z]")  # of the cursor: no colour (m), no erase (J, K)
# PowerShell breaks a long line of a message so, also in the middle of a word. What only underlines the line above (`~~~~`, `^^^^`, `---`) is no
# piece of one; a sign with more behind it may be.
PIPE = re.compile(r"[^\S\n]{0,20}\n[^\S\n]{3,40}\|(?![^\S\n]{0,400}(?:[~^]|[-~^+_]{2,400})(?:\s|\Z))[^\S\n]{1,20}")
WORDS = re.compile(r"\S+")
MOST = 12  # lines that one word may go over
PIECE, REST_OF = re.compile(r"\S*"), re.compile(r"[^\n]{0,200}\S*")
BEGUN = re.compile(r"(?<![A-Za-z0-9])(?:sk[-_]|rk_|whsec_|GOCSPX-|ya29\.|hf_|gh[pousr]_|github_pat_|glpat-|npm_|pypi-|A[KS]IA|xox[a-z]-|xapp-|AIza|SG\.|gsk_|xai-|eyJ)[\w.+/-]*\Z")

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
TEMP = re.compile(r"\b(?:(?:System/Volumes/Data/)?private/)?var/folders/[a-z0-9_]{2}/[a-z0-9_]{30}/[TCX0](?:/tmp[a-z0-9_]{8})?(?=/|\Z)")
OF_GIT = re.compile(r"(?:commit|head|sha|rev|merge|base|main)\W{0,4}$", re.I)


def _value(text, at, end, sure):
    """Where a value ends, when the words behind it are to stay: at its quote, else at the first blank; that of a password, which may
    hold blanks, at the end of the sentence."""
    if at and text[at - 1] in "\"'`" and (shut := text.find(text[at - 1], at, end)) > 0:
        return shut
    stop = re.compile(r"[.!?]+(?=\s)" if sure else r"[.!?;,]*(?=\s)").search(text, at, end)
    return stop.start() if stop else end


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


def _named(text, small, line=True):
    """What stands behind a name and its sign goes, to the end of the line; without `line` only the value."""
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
                at = look = rest.end() if line else _value(text, rest.start(1), rest.end(), m["sure"])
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


def _temp(m):
    """Is it a path in the temp folder that macOS makes, and only the names that the system made up look like a key? What stands around them must be plain:
    short, or in small letters and with no long name that has a digit."""
    if not (own := TEMP.search(m[0])) or GONE in m.string[max(0, m.start() - len(GONE) - 1):m.end() + len(GONE)]:  # the rest of a word that a rule has cut is not plain
        return False
    around = m[0][:own.start()], m[0][own.end():]
    return not NEAR.search(" ".join(around) + m.string[m.end():m.end() + 30]) and not any(
        len(x) > 16 and (re.search("[A-Z]", x) or re.search(r"(?=[^/]{16})[^/]*\d", x)) for x in around)


def _one(m):
    word, text, start = m[0], m.string, m.start()
    if len(TURN.findall(word)) < 3 or _hide(word, True) == word:
        return word
    before = text[max(0, start - 60):start]
    if SHA.fullmatch(word) and OF_GIT.search(before):
        return word
    named = NEAR.search(before) or SET.search(before)
    if not named and _temp(m):
        return word
    return _hide(word, bool(named or NEAR.search(text, start, m.end() + 30)))


def _blocks(text):
    out, at = [], 0
    for m in HEADER.finditer(text):
        if m.start() >= at and (body := BODY.match(text, m.end())):
            out += [text[at:m.start()], GONE]
            at = body.end()
    return "".join([*out, text[at:]])


def _broken(text, line=True):
    """What PowerShell broke is judged as the one word it was, by the rules for every text. `text` is masked already, so what is new here comes from
    the join alone. Behind a hidden end of a line the word goes too: it may be the rest of the key."""
    out, at = [], 0
    for m in PIPE.finditer(text):
        if m.start() < at:
            continue
        begin = max(at, text.rfind("\n", 0, m.start()) + 1, m.start() - 300)
        before = text[begin:m.start()]
        parts, look = [(begin, m.start())], m
        while look and len(parts) <= MOST:
            end = PIECE.match(text, look.end()).end()
            parts.append((look.end(), end))
            look = PIPE.match(text, end)
        whole = "".join(text[a:b] for a, b in parts)
        head = whole.partition(GONE)[0]
        if before.endswith(GONE):
            out.append(text[at:m.start()])
            at = parts[-1][1]
        elif GONE in whole[len(before):] and (half := BEGUN.search(head, max(0, len(head) - 1000))):  # the beginning of what is hidden already
            out += [text[at:_place(parts, half.start())], GONE]
            at = parts[-1][1]
        else:
            last = parts[-1][1]
            parts[-1] = parts[-1][0], REST_OF.match(text, last).end()  # `pass`, a break, `word: x`
            whole = "".join(text[a:b] for a, b in parts)
            if (new := _whole(whole, line)) != whole and (BEGUN.search(before) or not _whole(whole[len(before):], line).startswith(GONE)):  # else a key begins behind the break
                same = next((i for i, (a, b) in enumerate(zip(whole, new)) if a != b), min(len(whole), len(new)))
                room = min(len(whole), len(new)) - same
                tail = next((i for i in range(room) if whole[-1 - i] != new[-1 - i]), room)
                out += [text[at:_place(parts, same)], new[same:len(new) - tail]]
                at = _place(parts, len(whole) - tail)
    return "".join([*out, text[at:]])


def _place(parts, n):
    """Where the n-th letter of the joined word stands in the text."""
    for a, b in parts:
        if n <= b - a:
            return a + n
        n -= b - a


def mask(text, line=True):
    """Without its colour marks only where one hid a key: `[2m30s]` looks like one too. A move of the cursor may part two words or stand in the
    middle of a key; nobody can tell, so the text is read both ways, and the one that leaves the fewest letters holds.
    `line=False`: for the owner's wishes. "The token is wrong. Make it blue" must keep its second half."""
    got, plain = _masked(text, line), COLOUR.sub("", text) if "[" in text else text
    if MOVE.search(text):
        return min(got, _masked(plain, line), _masked(COLOUR.sub("", MOVE.sub(" ", text)), line), _masked(COLOUR.sub("", WORDS.sub(_apart, text)), line), key=_left)
    return got if plain == text or (new := _masked(plain, line)) == COLOUR.sub("", got) else new


def _apart(m):
    """A word with a move in it, read by itself: with the move gone where that hides more, else with a blank."""
    if not MOVE.search(m[0]):
        return m[0]
    return min(COLOUR.sub("", MOVE.sub(" ", m[0])), COLOUR.sub("", m[0]), key=lambda t: _left(_masked(t)))


def _left(text):
    return len("".join(COLOUR.sub("", text).replace(GONE, "").split()))


def _masked(text, line=True):
    text = _whole(text, line)
    return _broken(text, line) if "|" in text else text


def _whole(text, line=True):
    text = _blocks(text)
    text = _named(text, text.lower(), line)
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


def log_end(path, lines=12):
    """The last lines of a program's log, for a chat or a record. Hidden in the whole text, before it is split or cut: no rule knows half a password."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - 65536))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    if size > 65536:
        text = text.partition("\n")[2]  # the first line may begin in the middle of one
    return [x.rstrip() for x in mask(re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)).splitlines() if x.strip()][-lines:]
