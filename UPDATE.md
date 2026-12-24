# Update a project of the older kit

**For the agent whose owner said "upgrade vibecode", "update vibecode" or "update from the github repo".** Those words are the yes to look and to ask, not yet to the move: section 2 still asks its one question. You do all of it, in this chat. The owner answers one question and types only what this page gives them.

**Look for files with the read or glob tool, never in a shell line.** The older guard refuses every line that names `roles.json`, `opencode.json` or `.opencode/`. It refused that one line, not the shell: leave the name out and go on.

**Which kit does the project have?** The first line that fits:
- `docs/QUESTIONS.md`, or `.vibecode/docs/QUESTIONS.md`, says `The move is not finished`: a move is on its way. The owner's yes stands there, so ask nothing again. No `.vibecode/tools/kit/manifest.json` yet: go on at step 2 of section 3. It is there: go on at section 4 if this chat was opened in `.vibecode`, else at step 3 of section 3.
- `.vibecode/tools/kit/manifest.json` is there: the new one already. `vibecode update`, then `python3 -I -X utf8 <kit>/core/kit.py deploy .` and nothing else of this page. Then tell the owner: the next `vibecode` in this project may ask once, in the terminal, whether they set vibecode up here themselves. They answer `y` if they did, on this computer, and no if the folder came with a clone, a download or from somebody.
- `tools/kit/manifest.json` is there, not in `.vibecode`: an early form of the new one. This page is not for it: tell the owner, and change nothing.
- Only `tools/work/kit.json`: the older one. Go on here. **An update means the move to the new kit, `core/`.** `deploy.py upgrade` only gives you a newer older kit: do not run it.
- Only `tools/work/roles.json`, no `kit.json` beside it: set up by 2.3.0, which kept no list of its files. `kit.py move` does not see that kit, and would put the new one beside it. So the list comes first. Tell the owner in one line, and ask: "Your kit is so old that I first renew it, in one commit of its own that can be taken back. Then I show you what the move does, and ask." After their yes, with no open edit in the project: `python3 -I -X utf8 <kit>/skills/vibecode/scripts/deploy.py upgrade . .work/vibecode-answers.json --take-kit --keep-mine --apply`, and commit all it wrote. Then go on here as with a `kit.json`. No such answers file: write it, from the project's own files: `PROJECT` (the title of `AGENTS.md`), `OWNER` (as its section 1 calls them), `SETUP` (`solo` when its section 2 has no Executor, else `team-2`), `VAULT` (`false` without `tools/vault/`), and the models of `tools/work/roles.json` as `M_PRODUCT`, `M_ARCH`, `M_PLANREV`, `M_PREGROOM`, `M_DOCS` (librarian), `M_HELPER`, `M_COORD`, `M_EXEC` and `M_BUILDER` (builder), `M_REVIEW`, `M_INTEG`.

`python3` is `python` on Windows. `<kit>` is the folder with the kit's clone, as a rule `~/vibecode.md`.

## 1. Look (nothing of the project changes)
**First: do other people push to this project?** The names stand in `git log --since="1 year ago" --format=%an`; the owner and agents do not count, and if the names do not tell you, ask the owner. **Others do: stop here, move nothing,** and tell the owner: "Others push to this project. A pull of their work could change or delete the new kit's folder, with all your plans, and run what it changed. The next update mends that; until then the older kit stays." ([Known faults](core/guide/known-faults.md), number 1)

**The owner's own second computer:** tell them before the move that the next pull there takes the older kit and its plans out of the project's folder, and that `.vibecode`, with the new ones, does not come along. What was taken out stays in git's history.

1. **The newest kit:** `vibecode update`. Your brief leaves it to the owner; they have just asked you for it. Refused, or no `vibecode`: `git clone` the repository into a new folder of its own, and that is `<kit>`. Never clone into the project.
2. **Open edits?** `git status --short`. None: `git pull --ff-only`, if there is a server, and go on.
   - **Many files of the older kit, `tools/work/kit.json` among them:** an earlier update renewed that kit and was never committed. It is not needed. Put it aside, each line a call of its own: `git switch -c older-kit-renewed`, `git add -- <those files>`, `git commit -m "The older kit renewed, not used"`, `git switch main`. `main` is as before the renewal, and nothing is lost. An edit made by hand in one of those files is on that branch too: name it in the question.
   - **Any other open edit is the owner's:** leave it as it is, and name it in the question.
3. **The look:** `python3 -I -X utf8 <kit>/core/kit.py move . --dry-run`. A refusal says what to do. Open work of a lane: let it finish, or name it in the question. OpenCode too old: `opencode upgrade`, and say in the question that OpenCode has to be restarted once; after it one word in this chat goes on.
   - **It names a model that OpenCode does not have, or another provider than the older kit's:** nothing has changed, and you do not ask yet. Run the look again with the `--model` parts that the refusal prints for a yes, and keep what it says about staying; where it leaves a choice open (`<one of these>`), take the nearest to what the role had. It still changes nothing, and you see the rest. **Another provider is the owner's choice, never yours:** it goes into the one question.
4. **Are the project's own tests green?** The new kit lands nothing on a red one. Run now, once and as they stand in `tools/ci/ci.json`, only those that need nothing from outside: a part with `docker`, `remote` or a `timeout` above 20 (minutes; 30 if none is given), or whose command or tests name a database, a login, a key or an address, you do not run, and the question says so. **A red one changes nothing yet:** it goes into the question.
5. **Read "WHAT YOU LOSE" and "CARRY OVER BY HAND" for the owner.** The look has written nothing: each line of the second list goes over only when you take it there, by section 3 of `move.md`. A `.kit/` there means `.vibecode/.kit/`, never one in the project itself. For each thing of the project's own that goes, look at it (the look prints the git command), and decide: it is carried over, it becomes a job for the new coordinator, or it is not needed any more.
6. **Read [`core/guide/move.md`](core/guide/move.md) in `<kit>` to its end.** It is the way itself. Its lines marked [early] that only look, you do now; what they find that needs the owner goes into the question. What is different in the new kit, what stays and what it cannot do yet: [`core/guide/what-changed.md`](core/guide/what-changed.md).

## 2. The one question
Ask it once, with the question tool if you have it, in plain words and in the owner's language. Go down this list and leave out only a point that says `if` and does not hold; each at most two lines:
- **what they get:** one chat takes wishes, plain code has them built, tested, reviewed and merged; the page `Now.md` shows how things stand;
- **where their code goes,** from the look's `WHERE YOUR CODE GOES`: which provider and model writes and reviews from now on. One sentence if nothing changes. **A provider that changes comes first in the question:** from which to which, for which roles, that their code then goes there, and that it may cost money;
- **what of their own goes,** each by its name, and where it stays; "nothing" if it is nothing;
- **a red test, if there is one:** which, since when (`git log` of the test and of what it tests), and what you would do about it; if you need a fact from them for that, ask for it here;
- **tests you did not run,** and what they need;
- **a line in a tool of theirs,** if jest, vitest, prettier or a Docker image would read the new folder `.vibecode` too: which file, which line;
- **the way back:** until the older kit's files are taken out, all of them still lie there, and only its timers are off; they go in one commit, which `git revert` brings back;
- **if OpenCode closes on the way,** word for word, with the full path: "Open a new chat here, with any agent, and write: `go on with <kit>/UPDATE.md`";
- **how work gets to the server,** if there is one (`git remote -v`). Whether it takes a push to `main` cannot be seen from here, so this point always goes in, unless the project's files say that `main` is pushed directly: "I push what is finished and reviewed to a branch of its own, `kit-work-<your name>`, and open the merge request. One at a time: new work joins the open one. Merging stays with people." What the move changes in the project goes the same way.

The answers, the first one is yours to recommend:
1. `Yes, move it, and send the work yourself`
2. `Yes, move it, but I push myself`
3. `No`

Without a server, or where `main` is pushed directly: only `Yes, move it` and `No`.

**The provider would change?** Then each yes names it: `Yes, move it, with <new provider>, ...`, and one more answer stands before the `No`. The refusal said `To stay, this instead: ...`: `Yes, move it, and stay with <old provider>, ...`. It did not: `I sign in to <old provider> in OpenCode first`. A plain "yes" is not enough here: ask which of the two. **They take the new one:** the `--model` parts of the look are what you set in step 3 of section 3. **They stay:** run the look again with the parts after `To stay, this instead:`, and set those. **They sign in:** run the look again without `--model`; if it is refused with `To stay, this instead: ...`, go on as for "they stay". **They stay or signed in, and it still says `To stay with <old provider>: sign in to it`:** the model that those roles had is not there. Name for each of them the nearest one of that provider in `opencode models`, as `--model "<role>=<provider>/<id>#<effort>"`; it has none there: tell them, and end your turn, nothing has moved. After either answer never take the parts for the new provider.

**Nothing moves before they answered.** The question tool fails, is not there, or gives no answer: write the question as your reply, and end your turn. "Continue without an answer" from a tool is not their yes. Otherwise a plain "yes" means the first answer. A "no": stop, nothing has changed.

## 3. Move, in this chat
**A red test first, now that they said yes.** Mend it if it is one small step, the older kit's own way: its guards let you edit no code, so **one** builder does it in a lane, and you merge it once its tests are green. Not one small step: it becomes the first job of the new coordinator, as nothing else lands before it. Never weaken, skip or delete a test for it.

1. **Write down what stays to do, and commit it. Step 2 does not begin before that commit.** You may edit `docs/QUESTIONS.md`, also when another file was refused to you. At its end, under `## From the older kit`, the first line: `The move is not finished. The owner's answer: "<letter by letter>", which is: <the answer of section 2 that it means>. Models: <each role with its model and effort>`. Then each thing that goes and its place (`git show <commit>:<file>`, with what `git rev-parse --short HEAD` prints now; the look calls that commit `before-core`, and no such tag is set), and each job for the new coordinator.
   - `git commit -m "<why>" -- docs/QUESTIONS.md`, which your guard allows. Then `git status --short` does not name the file any more.
2. **Do sections 1 and 2 of `move.md`.** The owner's yes covers the timers and git hooks that it takes out. A refusal of `kit.py deploy .` has moved nothing and says what to do; run it again then. Refused twice for the same: tell the owner what stands in the way, and end your turn. `kit.py move .` without `--dry-run` is always refused.
3. **The models, before any role of the new kit starts.** For each role that is not to run on what the kit has, in `.vibecode`: `python3 -I -X utf8 tools/kit/kit.py owner role <role> <model> --effort <effort> --words "<the owner's words, letter by letter>"`. `<model>` is a name of the kit; a wrong one is refused with the list of them. **A model that is not on that list** only the owner can name: give them the line `python3 -I -X utf8 tools/kit/kit.py owner model <model> <provider>/<id>`, to type in a terminal in `.vibecode`. Then `python3 -I -X utf8 tools/kit/kit.py roles check`.
4. **Tell the owner,** and end your turn: "Type `vibecode` in the project's folder. The line under the input says `Coordinator`. Write there: `go on with <kit>/UPDATE.md, section 4`." **Was there no `vibecode` in section 1, or was its update refused?** Then they type `opencode .vibecode` in that folder instead: a `vibecode` that is not updated knows only the older kit, renews it and opens the old coordinator. This chat still has the older kit's rules in its head, so nothing more is done in it, and it stays closed: opened again, it puts a git hook of the older kit back.

## 4. In the new chat, the coordinator's in `.vibecode`
From here on the new kit's rules hold. `kit <command>` is `python3 -I -X utf8 tools/kit/kit.py <command>`.
1. **Section 3 of `move.md`:** what is carried over. `docs/QUESTIONS.md` comes along, with the owner's answer.
2. `kit tick mode all live`: from now on the kit starts, tests and lands the jobs by itself.
3. **Section 4 of `move.md`:** the cleaning, one job, one commit. A red test that was left comes before it.
4. **To the server, only if the owner's answer** is `... send the work yourself` (a plain "yes" to that question is the same) or `... but I push myself`:
   - `kit owner set ship request --words "<their answer, letter by letter>"`
   - **They let you send:** `kit owner set send yes --words "<the same>"`, then `kit check main`. That tests in the background: tell the owner that it runs, and end your turn. The kit writes into this chat once it is green, and then you do `kit send`. It pushes the branch and opens the merge request, or prints the link that opens it: give them that link. It stops once at commits that did not come through `kit merge`, those of the older kit among them, as it has no review of them on record: tell the owner which, in one line, then `kit send --told`. A free `git push` is never yours.
   - **They push themselves:** give them this line, and the merge request that follows it: `git push origin main:new-kit`.
   - It is merged as a merge commit or a squash, never a rebase. Once they say it is in: `kit pull`.
5. **Section 5 of `move.md`:** it works when all of that is true. Then take the line `The move is not finished ...` out of `docs/QUESTIONS.md`.

## 5. The end
Say in at most four lines: it is done, what became a job, what waits on them.
