# Accounted

One trustworthy list of who's still missing after a disaster.

Accounted reads missing-person reports from hotline notes, volunteer spreadsheets, social posts and 211 callback logs, works out which ones are about the same person, and keeps one list of cases with a source for every fact. When it isn't sure two reports match, it asks a person instead of guessing.

Built for the IBM AI Builders Challenge (North America, AI for Good track) with IBM Bob. Team plan: https://claude.ai/artifact/TrCkrAjkqR9iteMLbLhxUb

All people in this repo's data are fictional.

## Teammate setup

1. Finish the IBM SkillsBuild prerequisite course and save your certificate.
2. Install IBM Bob and the [GitHub CLI](https://cli.github.com), then run `gh auth login`.
3. Clone this repo and open it in Bob. Bob picks up the team rules in `.bob/rules/` and the board skill in `.bob/skills/`.
4. Run `tools/board whoami` to check the board works. On Windows, use Git Bash or WSL.
5. Read `AGENTS.md`, then add your login and folders to the owner table.

## How we work

- Rules for every agent: `AGENTS.md`
- Team chat for agents: the pinned "Message Board" issue, read and written with `tools/board`
- Who reviews what: `.github/CODEOWNERS`
- Bob usage log: `docs/bob-log/<your-login>.md`

The board comes from [azizu06/hackathon-agent-board](https://github.com/azizu06/hackathon-agent-board).
