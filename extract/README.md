# extract

## What it does

Reads `reports.jsonl` from a dataset folder and writes `out/<dataset>/records.jsonl` in the shape defined by `contracts/report_record.schema.json`. Every report gets a record. LLM failures and schema failures fall back to the regex parser; both paths set flags on the record.

## Run

```sh
# LLM extraction
python -m extract.run --dataset generator/data/dev-messy --client ollama:<model> [--limit 50]

# Fallback only
python -m extract.run --dataset generator/data/dev-messy --client fallback

# Measure quality
python -m extract.measure --dataset generator/data/dev-messy --records out/dev-messy/records.jsonl [--only-records] [--out out/dev-messy/measure.json]
```

## How it works

1. The LLM is asked to copy spans from the report into a JSON schema (no inference).
2. Code computes `age_min`/`age_max` from the age table in `contracts/`.
3. **Grounding check** — every extracted string must appear verbatim in `raw_text`; strings that don't are nulled and flagged `ungrounded:<field>`.
4. Schema validation.
5. One retry on failure, then fallback.

Responses are cached in `out/<dataset>/cache/` keyed by model, prompt version, and report text.

## Fallback rules

The fallback parser uses generic heuristics: capitalized-name runs for names, age-table words for age, claim keywords, needs keywords. Phones are **not** assigned in fallback because the parser cannot tell whose phone number it is. The fallback never reads generator templates.

## Flags

| Flag | Meaning |
|---|---|
| `llm_failed` | The LLM call failed or returned output that didn't match the schema, twice |
| `schema_invalid` | The assembled record failed `report_record` validation, so the fallback record was used |
| `ungrounded:<field>` | Extracted string not found in raw_text |
| `no_mentions` | No missing-person mentions found |
| `empty_mention:m<i>` | Mention `i` has no usable fields |
| `fallback` | Record produced by fallback parser |
| `fallback_reporter_guess` | Reporter fields are defaults (relationship unknown, knows_person true), not extracted |
| `fallback_phone_unassigned` | Phone found but not assigned to a person |

## Reading measure output

`accuracy` counts `null == null` as correct, so for mostly-empty fields read `recall_nonnull` instead. LLM and fallback results are reported separately.

## Model choice

Model selection is pending #21. `OllamaClient` reads `OLLAMA_HOST` (default `http://localhost:11434`). Do not put API keys in code; use `.env` (gitignored).
