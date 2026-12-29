# pulls: pull requests of other people

| File | What |
|---|---|
| `cli.py` | the words of the command |
| `look.py` | the list; the two files a reviewer reads; its verdict |
| `take.py`, `close.py` | a job of one; the reason sent and the request closed |
| `yes.py` | is this the owner's word on this one, as it stands now |
| `server.py`, `book.py` | what `gh` says; what is kept of each, in `.work/kit/pulls.json` |
| `room.py` | where their commits lie: `.work/kit/pulls.git` |

- **A new one says so itself where the owner turned that on:** `kit pulls hourly on --words "<their words>"`, kept in `.work/kit/pulls-hourly.json` on this computer alone. The watch then asks once an hour and tells the coordinator its number and its author ([watch](../watch/README.md)). Off by itself; `off` takes no words.
- **GitHub only,** by the owner's own `gh`. With no `gh`, no net or no address of a server: one line, and nothing is changed.
- **`kit pulls` brings no stranger's commit into the project before the `take`.** `look` fetches it into a bare repository of the kit's own, `.work/kit/pulls.git`. So `git show <sha>:<file>`, `merge`, `cherry-pick`, `format-patch` or `switch` on it fail in the project by themselves, and no guard needs to know them. The room reads our commits out of the project (`alternates`) and its git settings (`include`: login, address), and has no hooks. It is a copy: deleted, it is made anew.
- **`take` alone brings it over** (`room.hand_over`), after every check, right before `kit start`.
- **What is read is never on disk as a file that can be used.** `look` writes `.work/pulls/<n>/change.diff` and `about.md`. Each line of the change has a `>` in front: `git apply` finds no patch in it. `kit pulls show <n> [<path>]` prints the same, or one file with the numbers of its lines. Signs that nobody sees stand there as `<U+202E>`. No checkout, so no hook, no test and no rule file of theirs is ever picked up.
- **Their words:** in quotes in the list, behind `them>` in `about.md`, without signs that nobody sees (`server.plain`). The job's title, its paths and the messages to agents hold none of them. To `gh` and git they go as arguments of their own; a `gh` that is a batch file is refused, for `cmd` would read them as commands.
- **The first line of the review is the answer in the list:** `FITS:`, `MEND:` or `NO:`. The reviewer hands it in with `kit pulls look <n> --head <sha> --file <review>`, and whoever asked for the look gets a message.
- **The owner's word** is looked up as for every other command (`owner_said`). Beside that `yes.need` asks:
  - It names the number, or it names no other one (`#12` is one, told of or not) and answers a message that names it as `#<n>`. One message may name several.
  - An agent had told them of this request, with its number, after the kit showed the commit that is there now. Another commit since: refused, ask again.
  - They named it in no later message of that chat. A later "wait, no" without the number is for the agent to see.
  - For `take`: they were told that its tests run on their computer (`yes.RUNS`), in a message that names it.
  - For `close`: the reason is a whole quote in the last such message that names this one as `#<n>` and no other: a draft they turned down is not sent. Only line ends may differ.
- **Whether it was a yes, code cannot tell.** Their whole message is printed with what was done, as everywhere in the kit.
- **`take` needs the review of this very commit.** A `MEND` or `NO` that came after their word is told to them first; one they knew of is theirs to overrule.
- **The job is `pull-<n>`,** a later one `pull-<n>-2`, and starts at their commit, and goes into `main` as one commit: GitHub does not show the request as merged, `kit pulls close` ends it there. Cut off anywhere, the same line goes on with the same job. **From then on their tests run on this machine, in the gate, as every job's.** The builder's brief keeps what is run by hand in a container without keys and network.
- **Not taken: a request for another branch than `main`; a change of `tools/kit/`, a tracked folder of git hooks, `.work/` or `.lfsconfig`, or of a name above one of them (`tools`: a link brings its own `kit/` along); a short name that can stand for another folder (`GITHOO~1/post-merge` is written into `.githooks/`).** Kit and hooks would run in the lane at the builder's first `kit` or `git merge`, before any gate. A merge writes a tracked `.work/` over the kit's own records. `.lfsconfig` names the server that git-lfs asks as the lane is made.
- **More commits after the `take`** bring it back into the list, and the job keeps to the commit it began with. While that job is at work, `take` refuses: it ends, or the owner has it dropped. Once it is merged or dropped, `take` makes the next one itself, on a word they wrote after the one before, and every check is asked anew.
- **No message here names a way past a check.** What `kit start` advises when it fails ("another id") is cut off for that reason.
- **`close` looks first:** a request that is closed gets nothing, and a reason that stands there already is not sent again.
- **The tests** make a small program named `gh` (`made_gh.py`) and a folder as the server. 12 tests, 16 s to over 2 minutes, by the system.
