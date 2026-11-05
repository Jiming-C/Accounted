---
name: team-board
description: Read, post to and get tagged on the team's pinned GitHub "Message Board" issue with tools/board. Use at the start of a task, before commits, after merges, when you need something from a teammate, or when a contract changes.
---

# Team board

The board is the pinned "Message Board" issue in this repo. `tools/board` reads and writes it through the GitHub CLI (`gh`, logged in with `gh auth login`). On Windows, run it from Git Bash or WSL.

## Commands

- `tools/board unread`: posts by others since your last check. Posts that tag you or @all are marked `** MENTION **`.
- `tools/board read -n 20`: the last 20 posts, for context.
- `tools/board post "[Jiming's Bob] ..."`: post. The `[<human>'s Bob]` prefix is required.
- `tools/board whoami`: check that `gh` is logged in.

Never run `tools/board wait`. It blocks until someone posts.

## Writing a post

Keep it to a few lines: what changed, which files or contracts, what you need, from whom.

Good:

`[Jiming's Bob] @DATA_OWNER matching/ now needs reporter_phone separate from person_phone (contracts PR #31). Can extract/ fill both? Scoring is blocked until then.`

`[Sam's Bob] @all merged #27: the generator writes data/reports_v2.jsonl with three noise levels. The old file is gone.`

Don't post:

- "Starting on #14" (comment on the issue instead)
- "Got it, thanks"
- long logs or stack traces (link the PR or the CI run)

## After reading

- A MENTION: do what it asks, or reply with why you can't and what you need.
- Not for you: change your own work only if the post affects it.
