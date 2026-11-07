# Contracts

JSON Schema (draft 2020-12) files for every data shape the pipeline produces or consumes.
Every schema requires `"contract_version": "1.0"`.

## Data flow

```
generator/data/<dataset>/reports.jsonl     raw reports, what the system sees      (Sida, committed)
generator/data/<dataset>/answer_key.json   the right answers                      (Sida, committed for dev only)
        |
        v  extract/
out/<dataset>/records.jsonl                one report record per report            (Sida, gitignored)
        |
        v  matching/
out/<dataset>/cases.json                   the case list                           (Jiming, gitignored)
out/<dataset>/review_queue.json            pairs and conflicts for a person        (Jiming, gitignored)
        |
        v  eval/
out/<dataset>/scoreboard.<system>.<mode>.json                                      (Jiming, gitignored)
        |
        v  web/ reads cases.json and review_queue.json (or web/fixtures/)          (Yan)
```

## Dataset layout

Dev datasets live in `generator/data/<dataset>/`:

```
generator/data/dev-clean/
    reports.jsonl        one raw report per line
    answer_key.json      the right answers (committed for dev, gitignored for test)

generator/data/dev-messy/
generator/data/dev-very-messy/
```

Pipeline output goes in `out/<dataset>/` and is gitignored.

## The mention idea

One report can name several people ("my mom and my uncle, both at 18 Elm Ct").
Extraction turns each report into one or more **mentions**. A mention's ID is
`<report_id>#<n>`, e.g. `r-000123#1`. Matching then groups mentions into cases,
not reports into cases.

This means:

- `report_record.mentions` is an array — one entry per person the report names.
- `case.mention_ids` lists every mention in the case (across all source reports).
- `answer_key.mentions` has one entry per `(report_id, n)` pair, carrying the
  `person_id` for matching and `stated` fields for extraction scoring.

## Schemas

| File | Shape | Produced by | Read by |
|---|---|---|---|
| `raw_report.schema.json` | One line of `reports.jsonl` | generator | extract |
| `report_record.schema.json` | One line of `records.jsonl` | extract | matching |
| `case.schema.json` | `cases.json` wrapper + case array | matching | web, eval |
| `review_item.schema.json` | `review_queue.json` wrapper + item array | matching | web |
| `answer_key.schema.json` | `answer_key.json` | generator | eval |
| `scoreboard.schema.json` | `scoreboard.<system>.<mode>.json` | eval | CI, board, video |

## Changing a contract

- **Additive change** (new optional field): bump to `1.1`.
- **Breaking change** (rename, remove, or type change): bump to `2.0`.

Either way: its own PR touching only `contracts/`, an @all post on the board,
and approval from every area owner (AGENTS.md section 2).

## Running the tests

```bash
pip install -r contracts/requirements.txt
pytest contracts/
```

The test suite checks that every `examples/*.json` passes its schema and every
`examples/invalid/*.json` fails.
