# Contracts

JSON Schema (draft 2020-12) files for every data shape the pipeline produces or consumes.
Every schema requires `"contract_version": "1.0"`.

## Data flow

```
generator/data/<dataset>/reports.jsonl     raw reports, what the system sees      (Sida, committed)
generator/data/<dataset>/answer_key.json   the right answers                      (Sida, committed for dev only)
generator/data/<dataset>/map_table.json    street-level coordinates               (Sida, committed)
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
        v  web/ reads cases.json, review_queue.json, and out/<dataset>/records.jsonl
           (records.jsonl provides channel, received_at and raw_text behind clickable sources)
           web/ also reads generator/data/<dataset>/map_table.json for street-level pins
           (or web/fixtures/ for local dev)                                        (Yan)
```

Only `web/` reads `map_table.json`. `extract/` and `matching/` must never read it:
the table would let matching snap noisy address text to true addresses and inflate scores.

## Dataset layout

Dev datasets live in `generator/data/<dataset>/`:

```
generator/data/dev-clean/
    reports.jsonl        one raw report per line
    answer_key.json      the right answers (committed for dev, gitignored for test)
    map_table.json       street-level coordinates (committed)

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

- `report_record.mentions` is an array , one entry per person the report names.
- `case.mention_ids` lists every mention in the case (across all source reports).
- `answer_key.mentions` has one entry per `(report_id, n)` pair, carrying the
  `person_id` for matching and `stated` fields for extraction scoring.

## Age range table

When a report states an age in words, extraction writes `age_text` exactly as stated and
computes `age_min`/`age_max` by this table. Scoring checks `age_min` and `age_max`.

| Stated text | age_min | age_max | Example |
|---|---|---|---|
| Exact N (e.g. "72") | N | N | "72" → 72..72 |
| "about N" or "Nish" (e.g. "70ish", "about 40") | N-3 | N+3 | "70ish" → 67..73 |
| "Ns" decade (e.g. "70s", "thirties") | N | N+9 | "70s" → 70..79 |
| "elderly" | 65 | null | |
| "teen" | 13 | 19 | |
| Anything else | null | null | keep age_text |

Note: "70ish" → 67..73 (not 68..74 or 68..75). Apply this table consistently everywhere.

## Needs enum

`needs` in mentions (report_record), in stated (answer_key), and in case fields is a
closed enum. Recognized values (snake_case):

`oxygen`, `insulin`, `walker`, `wheelchair`, `heart_condition`, `dementia`, `lives_alone`

Anything that does not fit one of these values goes in `description` instead.
`description` is not scored per field.

## Schemas

| File | Shape | Produced by | Read by |
|---|---|---|---|
| `raw_report.schema.json` | One line of `reports.jsonl` | generator | extract |
| `report_record.schema.json` | One line of `records.jsonl` | extract | matching |
| `case.schema.json` | `cases.json` wrapper + case array | matching | web, eval |
| `review_item.schema.json` | `review_queue.json` wrapper + item array | matching | web |
| `answer_key.schema.json` | `answer_key.json` | generator | eval |
| `scoreboard.schema.json` | `scoreboard.<system>.<mode>.json` | eval | CI, board, video |
| `map_table.schema.json` | `generator/data/<dataset>/map_table.json` | generator | web only |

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
