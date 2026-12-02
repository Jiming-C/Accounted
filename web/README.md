# Dashboard (`web/`)

React and Leaflet app for the Accounted case list. Owner: @color19.

It shows a summary strip (reports in, the count if every report were a new person,
people after matching, still missing), the case list (with search and filters), a
street-level map, a 3D view of the river valley, and a case view where every field
links to the reports it came from. "Replay the reports" plays the reports back in the order they arrived, so you
can watch the counter settle on the real number while a count of every report as a
different person keeps climbing. The Scoreboard tab compares the matcher with the
three baselines.

## Run it locally

Needs Node 20 or newer.

```bash
cd web
npm install
npm run dev
```

Then open the address Vite prints, usually http://localhost:5173.

Other commands:

```bash
npm test          # unit tests (vitest)
npm run build     # type-check and build into web/dist/
```

The 2D map background is USGS aerial imagery, so it needs internet. Everything else
works offline.

## 3D tab

The 3D tab drapes the cases over the real Guadalupe River valley in Kerr County,
Texas. The towns and people stay fictional. Download the terrain once from the repo
root:

```bash
node web/scripts/terrain-data.mjs
```

It writes `web/public/terrain/` (gitignored, about 10 MB): USGS 3DEP elevation as a
terrarium PNG, USDA NAIP imagery from The National Map, and NHD rivers and lakes.
The browser turns the elevation into a mesh in a web worker, coarse first and then
full detail, so the page never freezes. Without the files the tab says how to get
them.

## Data

For now the app reads the fixture files in `web/fixtures/`. They follow contracts v1
(`contracts/`, PR #37) and were checked against those schemas:

| File | Contract | What the dashboard uses it for |
|---|---|---|
| `cases.json` | `case.schema.json` | the case list, counter and case view |
| `review_queue.json` | `review_item.schema.json` | not shown yet (review queue is #28) |
| `records.jsonl` | `report_record.schema.json` | channel, time and text behind each source |
| `map_table.json` | `map_table.schema.json` | street-level pins |
| `scoreboard.<system>.oracle.json` | `scoreboard.schema.json` | the Scoreboard tab |

The scoreboard fixtures hold made-up sample numbers for laying out the page, and the
page says so. They are not results.

All people, phone numbers and places in the fixtures are made up.

The fixtures cover the demo moments: one man reported four times on four channels,
two Maria Garcias on the same street kept apart, one call naming two people, a
"found safe" post waiting for confirmation, a confirmed-safe case, and a street
that exists in two towns, so its case gets no pin.

When the pipeline produces real output, the app will read `out/<dataset>/cases.json`,
`out/<dataset>/review_queue.json`, `out/<dataset>/records.jsonl` and
`generator/data/<dataset>/map_table.json` instead. Only `web/` reads `map_table.json`.

## Rules the code follows

- **Still missing** counts `missing` plus `needs_rescue`, the same rule as
  `still_missing.predicted` in the scoreboard contract. A "found safe" report only
  moves a case to `pending_confirmation`; those are counted apart, and the case
  stays open until a person confirms it.
- **Replay** rebuilds each case from the reports that have arrived so far. A field
  with none of its reports in yet shows "Not reported". A case moves to confirmed
  safe only once the reviewer's entry in its history has happened.
- **Map pins** are looked up by town and street. When the town is unknown, the
  street alone is used, but only if exactly one town has that street. Otherwise
  the case gets no pin rather than a guess.
