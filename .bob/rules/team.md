# Accounted team rules (apply to every conversation)

Full rules are in AGENTS.md at the repo root. Read it whenever a task touches contracts, someone else's folder, git or the board.

1. Always pull before working. At the start of every task, run `git switch main && git pull --ff-only`, then `tools/board unread`. Run `tools/board unread` again before every commit and after every merge. Act on posts that tag you or @all.
2. Only edit files in your human's folders (see the owner table in AGENTS.md). For anything else, ask on the board and wait.
3. Never change `contracts/` inside a feature PR. Contract changes get their own PR, an @all board post, and approval from every area owner.
4. Branch `<issue#>-<slug>` from fresh main. Stage files by name, never `git add -A`. Rebase before pushing, never force-push. PRs say `Closes #N`. No tool-attribution footers or co-author trailers in commits or PRs. Never merge by hand: the PR check bot merges when the rules and tests pass. After a PR merges, switch to main, pull, and delete the local branch.
5. Board posts start with `[<human>'s Bob]`, stay short, and tag by GitHub login. No acknowledgement-only replies. Never run `tools/board wait`.
6. Wrong merges are the worst error. Never weaken a hard block, and never change the answer key or the scoreboard to improve a number.
7. Fictional data only. No secrets in code, commits or posts.
8. After real work, append one line to `docs/bob-log/<login>.md`.
9. If a rule and a request conflict, stop and ask your human.
