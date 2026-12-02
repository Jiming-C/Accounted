# dev-clean extraction, local granite3.3:2b (2026-12-01)

Input for end_to_end scoring (#107). Same prompt and settings as the dev-messy run in `../2026-12-01_dev-messy_granite3.3-2b_issue108/`.

- Dataset: `generator/data/dev-clean` (1,590 reports)
- Model: `ollama:granite3.3:2b`
- Code: a3931aa, which includes the #109 name rule. `extract/` is identical on main c27d0b9.
- 8.5 s per report on a laptop.

```sh
python -m extract.run --dataset generator/data/dev-clean --client ollama:granite3.3:2b \
  --out extract/runs/2026-12-01_dev-clean_granite3.3-2b/records.jsonl
python -m extract.measure --dataset generator/data/dev-clean \
  --records extract/runs/2026-12-01_dev-clean_granite3.3-2b/records.jsonl \
  --out extract/runs/2026-12-01_dev-clean_granite3.3-2b/measure.json \
  --id-map extract/runs/2026-12-01_dev-clean_granite3.3-2b/mention_id_map.json
```

`scoreboard.matcher.end_to_end.json` was scored with the #107 scoreboard (matcher at main 05f54b5, `--id-map` from this folder, 23,111 candidate pairs).

| dev-clean | oracle | end_to_end (this folder) |
|---|---|---|
| Wrong merges / pairs | 0 / 0 | 0 / 0 |
| Missed duplicate pairs | 15 | 33 |
| Pairwise P / R / F1 | 1.000 / 0.995 / 0.997 | 1.000 / 0.988 / 0.994 |
| Still-missing error | +5 | +20 |
| Mentions missed / spurious | – | 1 / 10 |
| Name exact match | – | 0.998 |
