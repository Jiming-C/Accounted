# Scoring matcher output

Oracle mode evaluates the answer key's stated mentions. End-to-end mode
evaluates the extractor's records, whose mention numbering can differ from
the answer key. Align those IDs before comparing clusters.

## Reproduce dev-messy end-to-end scores without model calls

Use the saved local Granite extraction from PR #103:

```sh
python -m matching.run \
  --dataset generator/data/dev-messy --mode end_to_end \
  --records extract/runs/2026-11-28_dev-messy_granite3.3-2b/records.jsonl \
  --out-dir out/issue65

python -m eval.scoreboard \
  --dataset generator/data/dev-messy \
  --cases out/issue65/dev-messy/cases.json \
  --review-queue out/issue65/dev-messy/review_queue.json \
  --id-map extract/runs/2026-11-28_dev-messy_granite3.3-2b/mention_id_map.json \
  --candidate-pairs 20150 --system matcher --mode end_to_end \
  --out-dir out/issue65
```

Use the candidate-pair count printed by the matcher if it changes. The score
is written to `out/issue65/dev-messy/scoreboard.matcher.end_to_end.json`.

Instead of `--id-map`, pass `--records` with the same records file. This
computes the map with `extract.measure.mention_id_map()`, using the existing
content-based alignment helper. If neither flag is supplied, end-to-end
scoring looks for `<out-dir>/<dataset>/records.jsonl` and fails with a clear
message if it is absent. Oracle mode does not accept alignment options.

## What alignment changes

- A map's keys are extracted mention IDs. Values are answer-key IDs or `null`
  for spurious extracted mentions. An explicit `null` takes precedence even
  if the extracted ID happens to match an answer-key ID.
- `extraction.missed_mentions` and `extraction.spurious_mentions` are integer
  counts. The saved dev-messy run has 2 missed and 37 spurious mentions.
- Mapped IDs are used only for evaluation; cases, field sources and review
  IDs retain the extractor's IDs so they still resolve in the dashboard.
- Spurious mentions are excluded from pairwise, B-cubed and wrong-merge
  metrics. All true mentions remain in the recall denominator. Missing true
  mentions use the existing singleton convention for B-cubed scoring.
- Case counts, still-missing counts and review load describe the actual
  matcher output, including spurious-only cases; alignment does not hide
  those product errors.

Python callers can pass `mention_id_map=...` to `score()`. Without it, the
API retains its existing assumption that IDs are already aligned. The CLI
requires alignment inputs in end-to-end mode to avoid silently scoring
extracted IDs as if they were answer-key IDs. Oracle scores are unchanged.
