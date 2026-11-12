import casesFile from "../fixtures/cases.json";
import reviewQueue from "../fixtures/review_queue.json";
import recordsJsonl from "../fixtures/records.jsonl?raw";
import mapTable from "../fixtures/map_table.json";
import { buildDataset } from "./data";
import type { CasesFile, MapTable, ReviewQueueFile, Scoreboard } from "./types";

export const fixtureDataset = buildDataset(
  casesFile as CasesFile,
  reviewQueue as ReviewQueueFile,
  recordsJsonl,
  mapTable as MapTable,
);

// Sample numbers for building the page, not results.
export const fixtureScoreboards = Object.values(
  import.meta.glob<Scoreboard>("../fixtures/scoreboard.*.json", { eager: true, import: "default" }),
);
