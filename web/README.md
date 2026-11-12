# Dashboard (`web/`)

React and Leaflet app for the Accounted case list. Owner: @color19.

It shows the still-missing counter, the case list (with search and filters), a
street-level map, and a case view where every field links to the reports it came
from. "Replay the reports" plays the reports back in the order they arrived, so you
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

The map tiles come from OpenStreetMap, so the map background needs internet.
Everything else works offline.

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

- **Still missing** counts every case that isn't `confirmed_safe`. A "found safe"
  report only moves a case to `pending_confirmation`, and it stays on the count
  until a person confirms it.
- **Replay** rebuilds each case from the reports that have arrived so far. A field
  with none of its reports in yet shows "Not reported". A case moves to confirmed
  safe only once the reviewer's entry in its history has happened.
- **Map pins** are looked up by town and street. When the town is unknown, the
  street alone is used, but only if exactly one town has that street. Otherwise
  the case gets no pin rather than a guess.
