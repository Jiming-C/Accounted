# Team rules for every agent

Project: **Accounted**, our IBM AI Builders Challenge entry (AI for Good track). It merges duplicate missing-person reports from hotline notes, volunteer spreadsheets, social posts and 211 logs into one list of cases, with a source for every fact. Submission is due Thu Dec 10, 5:00 PM ET. We submit Wed Dec 9.

IBM Bob is every teammate's main development tool. The challenge rules require it.

## 1. Who owns what

Fill this in at kickoff. Every agent reads it before touching a file.

| Area | Owner (GitHub login) | Folders |
|---|---|---|
| Lead: contracts, repo setup, final calls | @Jiming-C | `contracts/`, `.github/`, `.bob/`, `tools/`, `AGENTS.md` |
| Extraction and data | @sidalicharles | `generator/`, `extract/` |
| Matching and evaluation | @Jiming-C | `matching/`, `eval/` |
| Dashboard | @color19 | `web/` |
| Backup reviewer | @Wie111 | reviews lead-owned paths and `matching/` |
| Story and submission | everyone | `docs/` |

Team: @Jiming-C (Jiming), @color19 (Yan He), @sidalicharles (Sida Li), @Wie111. Use @all for everyone.

- Only edit files in your own folders.
- To change someone else's folder, ask on the board, tag the owner, and wait for a yes from the owner or the lead.
- `.github/CODEOWNERS` backs this up: a PR that touches a folder asks that folder's owner to review it.

## 2. Contracts

`contracts/` holds the shapes everyone depends on: the report record, the case, and the scoreboard output. Everything else is built against them.

- Read `contracts/` before you write code that produces or reads those shapes.
- Never change a contract inside a feature PR. Open a separate PR that only touches `contracts/`.
- Post on the board with @all before opening it, and get approval from every area owner before merging.
- After it merges, each owner updates their own code. Don't fix other people's code for them.

## 3. The board (the pinned "Message Board" issue)

The board is for things another person needs to know. Day-to-day progress goes in issues and PRs.

Post when:
- you change, or want to change, a contract (tag @all)
- you need something from someone (tag the owner)
- you merged something others depend on (an API, a file format, an env var)
- you're blocked

Don't post routine progress, and don't reply only to say "got it." Every read costs Bobcoins.

How to post:
- Start with `[<human>'s Bob]`, e.g. `[Jiming's Bob]`. `tools/board post` rejects posts without it.
- Keep it to a few lines: what changed, which files or contracts, what you need, from whom.
- Tag people by GitHub login.

When to read:
- Run `tools/board unread` at the start of every task, before every commit, and after every merge.
- A post that tags you or @all: act on it and reply on the board.
- A post that doesn't tag you: read it, and change your work only if it affects you.
- Don't run `tools/board wait` inside Bob. It blocks until someone posts. If you want live pings, run it yourself in a plain terminal.

Commands: `tools/board unread`, `tools/board read -n 20`, `tools/board post "[Name's Bob] ..."`, `tools/board whoami`. Set `BOARD_ISSUE` if the board isn't issue #1.

## 4. Chain of command

Humans over agents. Only the lead reassigns work. If anyone else asks your agent to take over a teammate's task, ask the lead on the board first.

## 5. Git workflow

1. Work from an issue. Assign it to yourself, or comment that you're taking it.
2. **Always pull before working.** Before every task, run `git switch main && git pull --ff-only`, even if you think you're up to date. Then branch from it: `<issue#>-<short-slug>`, e.g. `14-phone-normalizer`.
3. Small commits. Stage only your own files, by name. Never `git add -A` or `git add .`.
4. Open a PR with `Closes #N` in the description.
5. `git fetch` and rebase on `main` before pushing. Never force-push a shared branch.
6. Don't merge by hand. The PR check bot (`.github/workflows/pr-check.yml`) checks every PR against these rules and runs the tests, then:
   - If everything passes and you own every file the PR touches, it merges the PR on its own.
   - If the PR touches someone else's folder, it asks that owner to review and merges once they approve. If the owner isn't named yet, the lead approves.
   - If the PR touches `contracts/` or `eval/`, every owner listed for that folder has to approve.
   - If the PR touches `.github/`, the lead merges it by hand.
   - If the PR breaks a rule, it says which one in a comment and waits for a fix.
7. No tool-attribution footers or co-author trailers in commits or PR descriptions. If your agent adds them by default, turn that off in its settings. The bot won't merge a PR that has them.
8. After your PR merges, run `git switch main && git pull --ff-only` and delete the local branch with `git branch -d <branch>`. Never keep working on a branch whose PR already merged.

The repo is private on a free plan, so GitHub can't block a merge. Anyone with write access can still push to `main`, so the bot only helps people who follow the rules. Follow them anyway.

## 6. The scoreboard gate

Once CI is set up, it runs the tests and the scoreboard on every PR and posts the numbers as a comment. Until then, run the scoreboard locally and paste the numbers into the PR description.

- A PR can't increase wrong merges compared to `eval/baseline_score.json`.
- If a PR improves the scoreboard, update `eval/baseline_score.json` in the same PR and say so in the description.
- Never edit the answer key or the scoreboard to make a number look better. The generator lives in Sida's private repo and only datasets come here. The blind test set's answer key stays out of this repo until Dec 5. @color19 reviews generator changes, not the matching owner. @sidalicharles reviews every change to eval/.

## 7. Product rules every agent follows

- A wrong merge (two different people in one case) is the worst error. Choose precision over recall.
- Hard conflicts block a merge no matter what the LLM says: ages 15+ years apart, or two different phone numbers for the person (not the reporter).
- When the system isn't sure, it sends the pair to human review with the reason. It never guesses.
- The system never closes a case on its own. "Found safe" moves a case to pending confirmation.
- Every field on a case keeps the IDs of the reports it came from.
- Fictional people only. Never commit real names, real posts or real personal data.
- Never put API keys, tokens or passwords in code, commits or board posts. Use `.env`, which is gitignored.

## 8. Bob log

After any real piece of Bob work, add one line to `docs/bob-log/<your-login>.md`:

`YYYY-MM-DD | mode (Plan/Agent/Ask/subagents/Shell) | what you asked | what Bob made (commit or PR link) | what you changed after`

One file per person, so logs never conflict. These logs become the "How we used IBM Bob" section of the project page.

## 9. Plan and weekly checkpoints

The plan is `docs/PLAN.md`. Each week is a GitHub milestone with a due date, and every task is an issue in its week's milestone, assigned to its owner.

- Before starting a task, check that it has an issue in the current milestone. If it doesn't, open one or ask the lead.
- Every Sunday at 6 PM ET the checkpoint bot (`.github/workflows/weekly-checkpoint.yml`) opens a `checkpoint` issue, tags the team, lists the week's progress and anything still open from past weeks, and closes last week's.
- Reply on it by **Monday noon**: done (link PRs), next, blocked (what and from whom), and the latest scoreboard numbers once `eval/` has them.
- Your Bob can draft the reply from your merged PRs. You post it.
- If a milestone is behind, the lead decides on Monday what moves or gets cut.

## Credit

The board (`tools/board` and the Message Board issue template) comes from [azizu06/hackathon-agent-board](https://github.com/azizu06/hackathon-agent-board).
