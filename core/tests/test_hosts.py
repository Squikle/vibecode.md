"""The kit is a project of its own: no file of it holds an address its code does not call or install from. A new one gets
a line in KEPT, with the file that calls it; so does a link that is only there to read. Not `gate/hosts.py`: that is about
the machines a gate runs on."""
import re
import unittest

import common

KEPT = {  # {a host outside this machine: the files that may name it}
    "a.com": ("guard/tests/test_outside.py", "guard/tests/test_ways.py"),  # made up: the guard is asked about it, nothing calls it
    "key-abc.a.com": ("guard/tests/test_outside.py",),
    "localhost.a.com": ("guard/tests/test_outside.py",),
    # in what providers answer when a limit is used up, word for word; nothing calls them
    **dict.fromkeys(("ai.dev", "aistudio.google.com", "claude.ai", "console.groq.com", "docs.claude.com", "status.claude.com", "x.test"), ("guard/tests/test_waits.py",)),
    "opencode.ai": ("guard/tests/test_key_wall.py",),  # the `$schema` of a settings file, as OpenCode writes it
    "h.invalid": ("gate/tests/test_place.py",),  # made up: in an older settings file, whose password must not be shown
    "192.0.2.1": ("engine/tests/test_opencode.py",),  # an address of no machine: a server's file names it, and no password may go there
    "ssh.github.com": ("watch/outside.py",),  # the same server by its other name, in an `origin`
    "shop.localhost": ("walk/tests/test_walk.py",),  # this machine: a walk asks a server of its own by this name
    "github.com": ("README.md", "guide/older-kit.md", "guide/start-here.md",  # links to the kit's own repository, to read
                   "guard/tests/test_outside.py",  # in a command the guard is asked about
                   "watch/outside.py", "watch/README.md", "watch/tests/test_strangers.py",  # the owner's `gh` is asked there for open pull requests, once an hour
                   "branch/backup.py", "branch/README.md", "branch/tests/test_backup.py", "guide/move.md", "guide/parts/settings.md",  # `kit backup` sends there, by the owner's word
                   "design/rules/01-vercel-web-interface-guidelines.md",
                   "design/rules/02-emil-review-animations.md",
                   "design/rules/03-emil-remove-animations.md",
                   "design/rules/04-jakub-better-accessibility.md",
                   "design/rules/05-jakub-better-layout.md",
                   "design/rules/06-jakub-better-ui-and-icons.md",
                   "design/rules/07-jakub-better-writing.md",
                   "design/rules/08-impeccable-product-restraint.md",
                   "design/rules/09-digest-motion-numbers.md",
                   "design/rules/11-digest-dense-pro-tool-ui.md"),  # the source of a rule set
    # links in the copied rule sets: their sources and licences, to read; nothing calls them
    "apcacontrast.com": ("design/rules/01-vercel-web-interface-guidelines.md",),
    "code.visualstudio.com": ("design/rules/11-digest-dense-pro-tool-ui.md",),
    "developer.apple.com": ("design/rules/09-digest-motion-numbers.md", "design/rules/11-digest-dense-pro-tool-ui.md"),
    "easing.dev": ("design/rules/02-emil-review-animations.md",),
    "easings.co": ("design/rules/02-emil-review-animations.md",),
    "emilkowal.ski": ("design/rules/03-emil-remove-animations.md",),
    "evilmartians.com": ("design/rules/README.md",),
    "joshwcomeau.com": ("design/rules/README.md",),
    "m3.material.io": ("design/rules/09-digest-motion-numbers.md",),
    "radix-ui.com": ("design/rules/README.md",),
    "vercel.com": ("design/rules/01-vercel-web-interface-guidelines.md",),
    "www.apache.org": ("design/rules/LICENSE-APACHE-2.0.txt",),
    "polyformproject.org": ("LICENSE",),
    "www.nngroup.com": ("design/rules/09-digest-motion-numbers.md", "design/rules/11-digest-dense-pro-tool-ui.md"),
    "www.w3.org": ("design/rules/01-vercel-web-interface-guidelines.md", "design/rules/10-digest-wcag22-aa-interactive.md"),
}
MINE = re.compile(r"localhost|127\.0\.0\.1|\[::1\]|(.+\.)?example(\.\w+)?")  # this machine, and names nobody can own
HOST = re.compile(r"://(?:[^\s/@\"'`<>]*@)?(\[[\da-f:]+\]|\w[\w-]*(?:\.[\w-]+)+|localhost\b)"
                  r"|(?<![\w.@/-])((?:[a-z\d-]+\.)+(?:com|org|net|dev|ai))\b", re.I)


def hosts(text):
    return {(url or bare).lower() for url, bare in HOST.findall(text)}


class Hosts(unittest.TestCase):
    def test_each_address_is_one_the_kit_calls(self):
        found, read = {}, 0
        for path in sorted(p for p in common.HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            name, read = path.relative_to(common.HERE).as_posix(), read + 1
            for host in hosts(path.read_bytes().decode("utf-8", "replace")) if name != "tests/test_hosts.py" else ():
                if not MINE.fullmatch(host):
                    found.setdefault(host, []).append(name)
        self.assertGreater(read, 50)
        self.assertEqual({h: files for h, files in found.items() if not set(files) <= set(KEPT.get(h, ()))}, {})
        self.assertEqual(set(KEPT) - set(found), set(), "nothing names these any more: take them out of KEPT")

    def test_what_counts_as_an_address(self):
        for text, want in (("see https://docs.vendor.com/x", "docs.vendor.com"), ("pip install vendor.ai", "vendor.ai"),
                           ("git clone ssh://git@vendor.org:22/a", "vendor.org"), ("ws://10.1.2.3:80", "10.1.2.3"),
                           ("(vendor.net/kit)", "vendor.net"), ("common.py and kit.json", None), ("re.compile(r'://')", None)):
            with self.subTest(text=text):
                self.assertEqual(hosts(text), {want} if want else set())
        for host in ("localhost", "127.0.0.1", "[::1]", "x.example", "example.com"):
            with self.subTest(host=host):
                self.assertTrue(MINE.fullmatch(host))


if __name__ == "__main__":
    unittest.main()
