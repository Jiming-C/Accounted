# dev-messy extraction, local granite3.3:2b (2026-11-28)

Input for end_to_end scoring (#65). Discussed on #21.

- Dataset: `generator/data/dev-messy` (1,590 reports)
- Model: `ollama:granite3.3:2b`, 4 prompt examples, prompt v2
- Code: main at f21eb45
- 7.2 s per report on a laptop. Every report went through the model, with no fallbacks.

```
python -m extract.run --dataset generator/data/dev-messy --client ollama:granite3.3:2b
python -m extract.measure --dataset generator/data/dev-messy --records out/dev-messy/records.jsonl --out out/dev-messy/measure.json --id-map out/dev-messy/mention_id_map.json
```

## Files

| File | What it is |
|---|---|
| `records.jsonl` | One report record per report (contract v1) |
| `mention_id_map.json` | Extracted mention ID → answer-key mention ID, `null` for a spurious mention. Extracted IDs follow reading order, which doesn't always match the answer key (12 differ here), so end_to_end should map through this file rather than match IDs directly. |
| `measure.json` | Field scores from `extract.measure` |

## Headline

Mentions: 1,772 true, 1,807 predicted, 2 missed, 37 spurious.

| Field | Exact match | Contained match |
|---|---|---|
| name | 0.91 | 0.99 |
| age range | 0.90 | |
| person phone | 0.94 | |
| address | 0.71 | 0.85 |
| last seen | 0.63 | 0.84 |
| needs | 0.98 | |
| claim | 0.93 | |
