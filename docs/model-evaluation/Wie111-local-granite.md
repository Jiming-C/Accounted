# Local Granite pilot — Wie111 (issue #21)

**Status: five-report pilot complete.**
Issue #21 was subsequently closed by [PR #57](https://github.com/Jiming-C/Accounted/pull/57),
which added the watsonx.ai Granite client and setup docs.

---

## Purpose

Issue #21 (pick the model) asked @Wie111 to measure local Granite speed per
report on a laptop, as the local half of the model-selection decision. This
document records the method, raw results, and scoring from that pilot.

---

## Hardware and software

| Item | Value |
|---|---|
| Machine | M2 MacBook Air, 8 GB unified memory |
| OS | macOS (arm64) |
| Python | 3.13.9 (system) |
| Virtual environment | `.venv/` created from `extract/requirements.txt` |
| Ollama | 0.40.16 |
| Model | `granite3.3:2b` (downloaded via `ollama pull granite3.3:2b`) |
| Extractor | `extract/` as of commit `98e8b26` (PR #53 merged) |

No source files were modified. No prompts, model settings, or scoring code
were changed.

---

## Method

Five reports were taken from `generator/data/dev-messy/reports.jsonl`
(r-000001 through r-000005). The existing `extract_report()` function was
called directly with:

- `OllamaClient("granite3.3:2b")` — standard `--client ollama:granite3.3:2b`
- `JsonlCache(None)` — response cache bypassed; every report hit the model
  fresh
- An in-memory instrumented wrapper counted `complete()` calls and timed each
  one with `time.perf_counter()`

The instrumented wrapper preserved `client.name` so cache keys and the record's
`extraction.model` field were unaffected. The answer key was not sent to the
model.

**Model loading state was not measured.** Whether the model was cold or warm
at the start of the run is unknown; timing should not be generalised to other
hardware configurations.

Results were saved to `out/issue21/pilot-1794712937/` (Git-ignored).

---

## Timing

| Report | Channel | Total (s) | Model calls | Call duration (s) | Retries |
|---|---|---|---|---|---|
| r-000001 | social | 19.622 | 1 | 19.601 (ok) | 0 |
| r-000002 | sheet | 10.813 | 1 | 10.790 (ok) | 0 |
| r-000003 | sheet | 13.462 | 1 | 13.443 (ok) | 0 |
| r-000004 | sheet | 12.338 | 1 | 12.325 (ok) | 0 |
| r-000005 | sheet | 11.980 | 1 | 11.951 (ok) | 0 |

**Wall-clock total:** 68.2 s for 5 reports

**Per-report range:** 10.8 – 19.6 s

**Mean (all 5):** 13.6 s

**Mean (r-000002 through r-000005):** 12.1 s

The r-000001 value (19.6 s) is higher than the rest. This *may* reflect model
loading overhead on the first inference; it may also reflect report length or
prompt structure differences. It is unverified.

As a linear extrapolation from five reports (four sheet, one social), 13.6 s/report
implies roughly 6 hours for the 1,590-report dev set on this hardware. This is not
an observed full-dataset runtime; the five-report sample does not represent all
channels or report complexity. Jiming noted the speed concern in a
[#21 comment](https://github.com/Jiming-C/Accounted/issues/21#issuecomment-6900144978)
and decided to switch to hosted models.

---

## Extraction results

All five reports:

- Used method `llm` (no fallbacks triggered)
- Required exactly one model call (no retries)
- Carried zero extraction flags
- Passed schema validation

Format validity is confirmed. Extraction *correctness* is a separate question,
measured below.

---

## Scoring (`extract.measure --only-records`)

Scored against `generator/data/dev-messy/answer_key.json` using
`--only-records`, which limits evaluation to the five processed reports and
excludes the remaining 1,585 answer-key entries.

### Mention alignment

| Metric | Value |
|---|---|
| True mentions | 5 |
| Predicted mentions | 5 |
| Aligned | 5 |
| Missed | 0 |
| Spurious | 0 |

Perfect alignment: one mention predicted per report, all matched.

### Mention field scores

| Field | Accuracy | Recall (non-null) | Notes |
|---|---|---|---|
| `name` | 0.80 | 0.80 | 1/5 wrong; "Weaver girl" vs answer key "Weaver" |
| `age` | 1.00 | 1.00 | — |
| `age_text` | 0.80 | 1.00 | Accuracy penalised by null/non-null mismatch; non-null cases all correct |
| `person_phone` | 1.00 | 1.00 | Perfect; phone correctly separated from reporter's phone |
| `address_text` | 0.80 | 0.80 | 1/5 wrong; "near 8121 Tyler Viw" vs "8121 Tyler Viw" |
| `last_seen_text` | 1.00 | — | No non-null ground truth in this slice |
| `needs` | 0.60 | 0.50 | 2/5 wrong; set mismatches |
| `claim` | 1.00 | 1.00 | Perfect |

`accuracy` counts `null == null` as correct. For sparse fields, read
`recall_nonnull` instead (see `extract/README.md`).

### Reporter field scores

| Field | Accuracy | Recall (non-null) | Notes |
|---|---|---|---|
| `reporter.name` | 1.00 | 1.00 | — |
| `reporter.relationship` | 0.00 | 0.00 | 0/5 correct — see below |
| `reporter.knows_person` | 0.00 | 0.00 | 0/5 correct — see below |
| `reporter.phone` | 1.00 | 1.00 | Perfect |

---

## Reporter-field concerns

### Confirmed mismatches

All five predicted `relationship` and `knows_person` values differ from the
answer key:

| Report | True `relationship` | Pred | True `knows_person` | Pred |
|---|---|---|---|---|
| r-000001 | `family` | `stranger` | `true` | `false` |
| r-000002 | `family` | `unknown` | `true` | `false` |
| r-000003 | `friend` | `volunteer` | `true` | `false` |
| r-000004 | `coworker` | `stranger` | `true` | `false` |
| r-000005 | `neighbor` | `volunteer` | `true` | `false` |

**r-000001:** The raw text contains "looking for my family the Weaver girl."
The model predicted `stranger` and `false`. The answer key says `family` /
`true`. This is a confirmed extraction error — the signal is present in the
text.

**r-000002 through r-000005:** The raw text in these sheet-format reports
contains a "Reported by:" field that is either blank or holds only a name,
with no relationship word. The answer-key values (`family`, `friend`,
`coworker`, `neighbor`) do not appear in the raw text. Whether the extractor
is expected to infer these values, or whether the answer key records
ground-truth metadata that is not present in the report text, is an **open
question** raised in a [#21 comment](https://github.com/Jiming-C/Accounted/issues/21)
and not yet answered by @sidalicharles.

### Scorer note (historical finding — fixed in PR #57)

At the time of this pilot, `_accumulate_reporter` in `extract/measure.py`
excluded `false` from `nonnull_total` via `tv is not False`. This meant
reports where the answer key says `knows_person: false` were not counted in
`recall_nonnull`, excluding valid false-valued cases from the denominator and
therefore changing the population being evaluated; the direction of any change
in the resulting ratio depended on predictions for those cases. This did not
affect the pilot scores (all five true values were `true`).

This was raised in a [#21 comment](https://github.com/Jiming-C/Accounted/issues/21)
and subsequently fixed in [PR #57](https://github.com/Jiming-C/Accounted/pull/57),
which changed the guard to `tv is not None`.

---

## Subsequent developments

After seeing the pilot numbers, Jiming [commented on #21](https://github.com/Jiming-C/Accounted/issues/21#issuecomment-6900144978):

> At 13.6 s per report a dev set takes about 6 hours on a laptop … Decision:
> testing now: a light hosted model … local stays possible, not required.
> `--client ollama:<model>` already works, so the app can run offline if the
> internet goes down.

A [subsequent comment](https://github.com/Jiming-C/Accounted/issues/21#issuecomment-6900324354)
assigned @sidalicharles to add a hosted client
(preferably Granite on watsonx.ai) with a fallback deadline of Wed Nov 18.

[PR #57](https://github.com/Jiming-C/Accounted/pull/57) (merged 2026-11-17)
delivered the watsonx.ai Granite client and setup docs, and also fixed the
`recall_nonnull` scorer issue noted above. It closed issue #21.

This pilot's local-speed measurement was @Wie111's contribution to issue #21.

---

## Saved artefacts (Git-ignored)

| Path | Contents |
|---|---|
| `out/issue21/pilot-1794712937/records.jsonl` | Five extracted records |
| `out/issue21/pilot-1794712937/timing.json` | Per-report call counts and durations |
| `out/issue21/pilot-1794712937/measure.json` | Full scoring output |
