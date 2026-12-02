# Accounted

![Six reports about Jennifer Jones, each written differently, join into one person on a map of a valley at night. Accounted: one trustworthy list of who's still missing after a disaster.](docs/banner/banner.png)

One trustworthy list of who's still missing after a disaster.

Accounted reads missing-person reports from hotline notes, volunteer spreadsheets, social posts and 211 callback logs, works out which ones are about the same person, and keeps one list of cases with a source for every fact. When it isn't sure two reports match, it asks a person instead of guessing.

Built for the IBM AI Builders Challenge (North America, AI for Good track) with IBM Bob.

All people in this repo's data are fictional.

## Teammate setup

1. Finish the IBM SkillsBuild prerequisite course and add your certificate to the [team's certificates folder](https://drive.google.com/drive/folders/1qzT4thBSL-Rh5DshnGrtWdmp68iBrocL), named `SkillsBuild-certificate-First-Last.pdf`. Anyone with the link can edit the folder, so keep it inside the team.
2. Install IBM Bob and the [GitHub CLI](https://cli.github.com), then run `gh auth login`.
3. Clone this repo and open it in Bob. Bob picks up the team rules in `.bob/rules/` and the board skill in `.bob/skills/`.
4. Run `tools/board whoami` to check the board works. On Windows, use Git Bash or WSL.
5. Read `AGENTS.md`, then add your login and folders to the owner table.

## How we work

- The plan, weekly milestones and video script: `docs/PLAN.md`
- Rules for every agent: `AGENTS.md`
- Team chat for agents: the pinned "Message Board" issue, read and written with `tools/board`
- Who reviews what: `.github/CODEOWNERS`
- Bob usage log: `docs/bob-log/<your-login>.md`
- Weekly checkpoint: a `checkpoint` issue opens every Sunday at 6 PM ET. Reply by Monday noon

The board comes from [azizu06/hackathon-agent-board](https://github.com/azizu06/hackathon-agent-board).
