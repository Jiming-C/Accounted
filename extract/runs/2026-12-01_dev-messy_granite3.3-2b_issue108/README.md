# dev-messy, local granite3.3:2b, after the #108 name rule

The model answers are the same as `../2026-11-28_dev-messy_granite3.3-2b/` (#103). This run reprocessed the cached model output with the step 2b name rule from #108, so no new model calls were made (17 s for 1,590 reports).

```sh
python -m extract.run --dataset generator/data/dev-messy --client ollama:granite3.3:2b \
  --out extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/records.jsonl
python -m extract.measure --dataset generator/data/dev-messy \
  --records extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/records.jsonl \
  --out extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/measure.json \
  --id-map extract/runs/2026-12-01_dev-messy_granite3.3-2b_issue108/mention_id_map.json
```

`scoreboard.matcher.end_to_end.json` was scored with the #107 scoreboard (matcher at main 05f54b5, `--id-map` from this folder, 20,029 candidate pairs).

| dev-messy end_to_end | Before (#103 records) | After (this folder) |
|---|---|---|
| Wrong merges / pairs | 5 / 33 | **3 / 6** |
| Missed duplicate pairs | 1,041 | 1,029 |
| Pairwise P / R / F1 | 0.982 / 0.629 / 0.766 | 0.997 / 0.633 / 0.774 |
| Name exact match | 0.91 | 0.936 |
| Mentions missed / spurious | 2 / 37 | 2 / 37 |

The 3 remaining wrong merges are a family name alone plus full names at one house (Carrera), a planted namesake (Biran Brown) and a planted Sr./Jr. case (Wayne Gibson).
