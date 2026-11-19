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
| `ungrounded:<field>` | Extracted string not found in raw_text; for `ungrounded:m<i>.needs`, one or more needs values were not supported by any keyword in raw_text and were dropped |
| `no_mentions` | No missing-person mentions found |
| `empty_mention:m<i>` | Mention `i` has no usable fields |
| `fallback` | Record produced by fallback parser |
| `fallback_reporter_guess` | Reporter fields are defaults (relationship unknown, knows_person true), not extracted |
| `fallback_phone_unassigned` | Phone found but not assigned to a person |
| `phone_both_roles:m<i>:<owner>` | The same phone, written once, was given as both the reporter's and the person's; ownership decided by words in the 40 chars before the phone: `person` keeps person_phone and clears reporter.phone, `reporter` clears person_phone, `unclear` clears person_phone |

## Reading measure output

`accuracy` counts `null == null` as correct, so for mostly-empty fields read `recall_nonnull` instead. LLM and fallback results are reported separately.

## Model choice and setup

Default: **Granite on watsonx.ai** (`--client watsonx:ibm/granite-4-h-small`), decided on #21. It's the only Granite chat model in the Dallas region. Local stays possible with `--client ollama:<model>`, so the pipeline still runs offline.

watsonx setup, once per person:
1. Sign in at https://dataplatform.cloud.ibm.com/wx/home?context=wx (an IBM Cloud trial works) and pick the Dallas region. A sandbox project with watsonx.ai Runtime attached is created for you.
2. Copy the project ID from the home page's Developer access tile (or the project's Manage > General tab).
3. On the same tile, click **Create API key**. It's shown only once.
4. Put these in `.env` at the repo root (gitignored):
   ```
   WATSONX_URL=https://us-south.ml.cloud.ibm.com
   WATSONX_PROJECT_ID=<project id>
   WATSONX_APIKEY=<api key>
   ```
5. Smoke test: `python -m extract.run --dataset generator/data/dev-messy --client watsonx:ibm/granite-4-h-small --limit 1`

Cost: about 1,250 tokens and 2-3 s per report. Cached reports cost nothing, and `run.py` prints the tokens it used.
