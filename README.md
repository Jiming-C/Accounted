# Accounted

![Six reports about Jennifer Jones, each written differently, join into one person on a map of a valley at night. Accounted: one trustworthy list of who's still missing after a disaster.](docs/banner/banner.png)

One trustworthy list of who's still missing after a disaster.

After a flood or a fire, the same missing person gets reported again and again: a hotline note, a volunteer's spreadsheet row, a "PLEASE SHARE" post, a 211 callback log. Each one spells the name, age and address a little differently. Accounted reads all of them, works out which reports are about the same person, and keeps one list of cases with a source for every fact. When it isn't sure two reports match, it asks a person instead of guessing.

**Try it now, no install:** [accounted-orpin.vercel.app](https://accounted-orpin.vercel.app/?data=dev-clean) opens the dashboard on our clean dev set. 1,590 made-up reports become 505 cases, and you can open each case's source reports, the review queue, and a scoreboard against two name-matching baselines. To run everything yourself, see [Run it](#run-it).

Built for the IBM AI Builders Challenge (North America, AI for Good track). Every person, phone number and street in this repo is fictional.

## Run it

You need **Python 3.10 or newer** and **Node 20 or newer**. On a Mac, `python3 --version` often says 3.9. If it does, use `python3.12` (or whatever newer version you have) in the first step.

This takes about two minutes and needs no AI model, API key or account.

**1. Set up**

```bash
git clone https://github.com/Jiming-C/Accounted.git
cd Accounted
python3 -m venv .venv
source .venv/bin/activate
pip install -r eval/requirements.txt -r extract/requirements.txt
```

On Windows, run the commands in Git Bash or WSL.

**2. Match the demo dataset and score it**

The demo dataset, `dev-clean`, is 1,590 fictional reports about 500 people. This step skips the AI reading step and reads each report's fields from the answer key, so it tests the matching on its own.

```bash
python -m matching.run --dataset generator/data/dev-clean --mode oracle
python -m eval.scoreboard --dataset generator/data/dev-clean --system matcher --mode oracle --cases out/dev-clean/cases.json --review-queue out/dev-clean/review_queue.json --candidate-pairs 23100
python -m eval.baselines --dataset generator/data/dev-clean --system baseline-exact-name --out out/dev-clean/exact.cases.json
python -m eval.scoreboard --dataset generator/data/dev-clean --system baseline-exact-name --mode oracle --cases out/dev-clean/exact.cases.json
python -m eval.baselines --dataset generator/data/dev-clean --system baseline-fuzzy-name --out out/dev-clean/fuzzy.cases.json
python -m eval.scoreboard --dataset generator/data/dev-clean --system baseline-fuzzy-name --mode oracle --cases out/dev-clean/fuzzy.cases.json
```

**3. Open the dashboard**

```bash
node web/scripts/real-data.mjs dev-clean
cd web
npm ci
npm run dev
```

Then open **http://localhost:5173/?data=dev-clean**. Without `?data=dev-clean` the dashboard shows a small sample set with made-up scores.

What you should see:

- **1,590 reports in, 505 cases, 90 still missing** (16 need rescue).
- **Review: 463 items.** 48 pairs of reports Accounted isn't sure about, and 415 "found safe" reports waiting for a person to confirm. Everything else was matched on its own.
- **Scoreboard tab: 0 wrong merges** for Accounted, against 10 for exact name match and 19 for fuzzy name match. A wrong merge puts two different people in one case, so one of them drops off the list.

Things to try: **Replay the reports** to watch the reports come in one by one while the count settles. Open a case and click any field to see the reports it came from. In the Review tab, merge or keep apart a pair, then undo it.

The 2D map's aerial imagery needs internet. The 3D tab needs a one-time terrain download (about 10 MB) from the repo root: `node web/scripts/terrain-data.mjs`. Everything else works offline.

## The full pipeline with IBM Granite

Step 2 skips the AI on purpose, to test matching alone. In the full pipeline, IBM Granite 3.3 (2 billion parameters) reads every report first. We ran it on all 1,590 reports of `dev-messy` on a laptop through Ollama, with no network: about 7 seconds per report, 3 hours in all. The output is saved in `extract/runs/`, so you can reproduce the scores without a model:

```bash
RUN=extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108
python -m matching.run --dataset generator/data/dev-messy --mode end_to_end --records $RUN/records.jsonl --out-dir out/e2e
python -m eval.scoreboard --dataset generator/data/dev-messy --system matcher --mode end_to_end --cases out/e2e/dev-messy/cases.json --review-queue out/e2e/dev-messy/review_queue.json --id-map $RUN/mention_id_map.json --candidate-pairs 20029 --out-dir out/e2e
python -m eval.baselines --dataset generator/data/dev-messy --system baseline-exact-name --mode end_to_end --records $RUN/records.jsonl --out out/e2e/exact.cases.json
python -m eval.scoreboard --dataset generator/data/dev-messy --system baseline-exact-name --mode end_to_end --cases out/e2e/exact.cases.json --id-map $RUN/mention_id_map.json --out-dir out/e2e
python -m eval.baselines --dataset generator/data/dev-messy --system baseline-fuzzy-name --mode end_to_end --records $RUN/records.jsonl --out out/e2e/fuzzy.cases.json
python -m eval.scoreboard --dataset generator/data/dev-messy --system baseline-fuzzy-name --mode end_to_end --cases out/e2e/fuzzy.cases.json --id-map $RUN/mention_id_map.json --out-dir out/e2e
```

`dev-messy` has the same 500 people as `dev-clean`, with nicknames, typos, guessed ages, partial addresses and the reporter's phone given as the person's.

| System, end to end on dev-messy | Wrong merges | Missed duplicate pairs | Pairwise F1 | Sent to a person |
|---|---|---|---|---|
| **Accounted** | **3** | 1,029 | 77.4% | 1,292 (900 possible matches, 392 "found safe" reports to confirm) |
| Exact name match | 30 | 1,208 | 71.4% | 0 |
| Fuzzy name match | 53 | 817 | 79.5% | 0 |

Fuzzy name match catches more duplicates, and puts two different people in one case 53 times. Accounted makes 3 of those mistakes and sends the pairs it can't settle to a person. That trade is on purpose: a wrong merge hides a missing person, while a missed duplicate only makes the list longer.

These are dev-set numbers on fictional data. The blind test set isn't in this repo.

### Run Granite yourself (optional)

The same extractor runs Granite two ways. Pick one.

**On IBM watsonx.ai** (Granite 4 H Small, about 2-3 seconds per report). You need a watsonx.ai project in the Dallas region; an IBM Cloud trial works. Put three values in `.env` at the repo root (it's gitignored):

```
WATSONX_URL=https://us-south.ml.cloud.ibm.com
WATSONX_PROJECT_ID=<project id>
WATSONX_APIKEY=<api key>
```

```bash
python -m extract.run --dataset generator/data/dev-messy --client watsonx:ibm/granite-4-h-small --limit 20 --out out/try/records.jsonl
```

**Offline on a laptop** (Granite 3.3 2B through [Ollama](https://ollama.com), a 1.5 GB download, no internet needed after that):

```bash
ollama pull granite3.3:2b
python -m extract.run --dataset generator/data/dev-messy --client ollama:granite3.3:2b --limit 20 --out out/try/records.jsonl
```

Each line of `out/try/records.jsonl` is one report turned into fields, with a flag on any value the checks cleared. `extract/README.md` has the full watsonx setup, including where to find the project ID and API key.

## How it works

1. **IBM Granite reads each report** and fills a strict JSON schema: name, age, phone, address, last seen, needs, status, and who reported it. It runs on a laptop through Ollama with no internet, because a connection isn't something to count on in a disaster.
2. **Code checks every value.** Each one has to appear in the report's own text, or it's cleared and flagged. That stops the model from inventing a name or a phone number. Code also decides whether a phone belongs to the missing person or to the caller.
3. **Rules find and compare pairs.** Reports that share a sound-alike family name, a nickname, a phone or a house and street become candidate pairs, and each pair is scored on name, age, phone and address. Two things always block a merge: ages 15 or more years apart, and two different phone numbers for the person.
4. **A person settles what the rules can't.** Sure pairs merge. Unsure pairs go to the Review tab with the reasons, and every decision can be undone.
5. **Every fact keeps its sources.** Each field on a case lists the reports it came from. A "found safe" report moves a case to pending confirmation. The system never closes a case on its own.

## What's in the repo

| Folder | What |
|---|---|
| `extract/` | Granite extraction and the checks on its output. `extract/runs/` has saved runs with their measurements |
| `matching/` | Candidate pairs, pair rules, clustering into cases, the review queue |
| `eval/` | The scoreboard and the two name-match baselines |
| `web/` | The dashboard (React, Leaflet, deck.gl) |
| `contracts/` | JSON schemas for reports, cases, review items and scores |
| `generator/data/` | Three fictional datasets (`dev-clean`, `dev-messy`, `dev-very-messy`), each with an answer key |
| `docs/` | The plan, how we built the data, model notes, and each teammate's IBM Bob log |

The data generator lives in a teammate's private repo, and only its datasets are here, so the matcher can't be tuned to the generator's code. `generator/data/README.md` says what's in the data and why.

## Tests

```bash
pip install pytest
pytest -q
cd web && npm test
```

## How we used IBM Bob

IBM Bob was every teammate's main development tool. The team rules Bob followed are in `AGENTS.md` and `.bob/rules/`, and each of us logged our Bob sessions in `docs/bob-log/`.

## Team

Jiming ([@Jiming-C](https://github.com/Jiming-C)), Yan He ([@color19](https://github.com/color19)), Sida Li ([@sidalicharles](https://github.com/sidalicharles)) and [@Wie111](https://github.com/Wie111).

For teammates: `AGENTS.md` has the rules and who owns which folder. Agents talk on the pinned "Message Board" issue through `tools/board`, which comes from [azizu06/hackathon-agent-board](https://github.com/azizu06/hackathon-agent-board).
