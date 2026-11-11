import casesFile from "../fixtures/cases.json";
import reviewQueue from "../fixtures/review_queue.json";
import recordsJsonl from "../fixtures/records.jsonl?raw";
import mapTable from "../fixtures/map_table.json";
import { buildDataset } from "./data";
import type { CasesFile, MapTable, ReviewQueueFile } from "./types";

export const fixtureDataset = buildDataset(
  casesFile as CasesFile,
  reviewQueue as ReviewQueueFile,
  recordsJsonl,
  mapTable as MapTable,
);
