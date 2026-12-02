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

- Every mention in the map has to be in a case. If the cases file leaves any
  out, scoring stops with an error, the same as oracle mode. Otherwise you
  could drop the bad cases and score 0 wrong merges.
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

## Baselines

Exact name and fuzzy name run in both modes. In end-to-end mode they read the
same `records.jsonl` as the matcher and never open `answer_key.json`, so they
work on the blind set:

```sh
python -m eval.baselines \
  --dataset generator/data/dev-messy --system baseline-fuzzy-name \
  --mode end_to_end \
  --records extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/records.jsonl \
  --out out/issue114/fuzzy.cases.json

python -m eval.scoreboard \
  --dataset generator/data/dev-messy --cases out/issue114/fuzzy.cases.json \
  --id-map extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/mention_id_map.json \
  --system baseline-fuzzy-name --mode end_to_end --out-dir out/issue114
```

A mention with no name is its own case in both baselines, because two blanks
aren't a match.

End to end on dev-messy with the Dec 1 extraction run (the only dataset with a
saved run so far):

| System | Wrong merges | Wrong pairs | Missed pairs | Pairwise P / R / F1 | B-cubed F1 | Still-missing error |
|---|---|---|---|---|---|---|
| Matcher | 3 | 6 | 1029 | 0.9966 / 0.6328 / 0.7741 | 0.8442 | +417 |
| Exact name | 30 | 72 | 1208 | 0.9568 / 0.5689 / 0.7135 | 0.8089 | +422 |
| Fuzzy name | 53 | 210 | 817 | 0.9043 / 0.7084 / 0.7945 | 0.8619 | +260 |

Fuzzy name has the better F1 and the closer still-missing count, because it
merges more. It also puts two different people in one case 53 times, against 3
for the matcher. The matcher also sends 900 possible matches to a person here
instead of guessing. A baseline has no review step.
