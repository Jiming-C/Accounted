# dev-very-messy extraction, local granite3.3:2b (2026-12-01)

Input for end_to_end scoring (#107). Same prompt and settings as the dev-messy run in `../2026-12-01_dev-messy_granite3.3-2b_issue108/`.

- Dataset: `generator/data/dev-very-messy` (1,590 reports)
- Model: `ollama:granite3.3:2b`
- Code: a3931aa, which includes the #109 name rule. `extract/` is identical on main c27d0b9.
- The log says 11.5 s per report on a laptop, but that includes one manual pause, so the real rate is a little lower.

```sh
python -m extract.run --dataset generator/data/dev-very-messy --client ollama:granite3.3:2b \
  --out extract/runs/2026-12-01_dev-very-messy_granite3.3-2b/records.jsonl
python -m extract.measure --dataset generator/data/dev-very-messy \
  --records extract/runs/2026-12-01_dev-very-messy_granite3.3-2b/records.jsonl \
  --out extract/runs/2026-12-01_dev-very-messy_granite3.3-2b/measure.json \
  --id-map extract/runs/2026-12-01_dev-very-messy_granite3.3-2b/mention_id_map.json
```

`scoreboard.matcher.end_to_end.json` was scored with the #107 scoreboard (matcher at main 05f54b5, `--id-map` from this folder, 18,271 candidate pairs).

| dev-very-messy | oracle | end_to_end (this folder) |
|---|---|---|
| Wrong merges / pairs | 4 / 11 | 6 / 24 |
| Missed duplicate pairs | 1,416 | 1,553 |
| Pairwise P / R / F1 | 0.992 / 0.495 / 0.660 | 0.981 / 0.446 / 0.613 |
| Still-missing error | +530 | +631 |
| Mentions missed / spurious | – | 9 / 38 |
| Name exact match | – | 0.885 |
