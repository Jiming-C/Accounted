# Dev datasets

Made by the generator in the private repo `sidalicharles/accounted-generator` (AGENTS.md section 6), seed 1, 500 fictional people:

```bash
uv run accgen generate --seed 1 --level messy --people 500 --dataset dev-messy --out <dir>
```

Each folder follows `contracts/` v1: `reports.jsonl`, `answer_key.json`, `map_table.json`. All three levels use the same people and the same report plan; only the noise differs. The blind test set uses a different seed and settings and is not here.

| Dataset | Reports | Mentions | People | Still missing at the end |
|---|---|---|---|---|
| dev-clean | 1,590 | 1,772 | 500 | 85 |
| dev-messy | 1,590 | 1,772 | 500 | 85 |
| dev-very-messy | 1,590 | 1,772 | 500 | 85 |

Channels: social 648, sheet 426, hotline 300, 211 216.

Town coordinates in `map_table.json` follow the Guadalupe River valley in Kerr County, each town with its own size and road direction (#127). They're only for the dashboard map; nothing in matching or scoring reads them.

## What's in it

- 1 to 6 reports per person from family, friends, neighbors, coworkers, volunteers and strangers repeating a post.
- Reports naming a whole household, Spanish-language social posts, secondhand 211 calls, "found safe" updates.
- Noise (messy and very messy): nicknames, dropped accents and second family names, family-name-only mentions ("the Weaver boy"), name and street typos, guessed or missing ages, partial and abbreviated addresses, landmark addresses ("near Cedarford Community Church"), wrong-digit and reformatted phones, the reporter's phone given as the person's, stale sheet status.
- Where people were: about 6% of households are visitors from outside the area staying at a local RV park, camp or motel; some residents were last seen at work or school, often in another town; a few are stated at an address they used to live at. These are in `last_seen_text`.

- Same name, different people: 10 groups of unrelated people who share a full name. 2 groups are in the same town, and 2 are under 15 years apart, so the age hard block doesn't separate them.
- Sr. and Jr.: 6 households have a father and son with the same name. The answer key always has the suffix. Messy and very messy reports drop it in about half the mentions (20 and 24 of 38).

## Rules for using it

- Every non-null `stated` value in the answer key appears verbatim in that report's `raw_text`.
- `map_table.json` is for `web/` only (contracts/README.md). It covers the 5 local towns; visitors' home towns (Westbrook, Harlow Springs, Port Ellis, Fallon City) are outside the map and have no entries.
- Fictional people, places and phone numbers only.
