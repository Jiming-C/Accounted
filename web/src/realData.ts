import { buildDataset, type Dataset } from "./data";
import type { Scoreboard, ScoreSystem } from "./types";

export interface RealData {
  dataset: Dataset;
  scoreboards: Scoreboard[];
}

const SYSTEMS: ScoreSystem[] = ["matcher", "baseline-exact-name", "baseline-fuzzy-name", "baseline-llm-pairs"];
const MODES: Scoreboard["mode"][] = ["oracle", "end_to_end"];

// Files written by web/scripts/real-data.mjs into web/public/real/<name>/.
export async function loadRealData(name: string): Promise<RealData> {
  const base = `${import.meta.env.BASE_URL}real/${encodeURIComponent(name)}/`;
  const get = async (file: string) => {
    const res = await fetch(base + file);
    if (!res.ok || res.headers.get("content-type")?.includes("text/html")) {
      throw new Error(`Couldn't load ${file} for ${name}.`);
    }
    return res.text();
  };
  const [cases, queue, records, map] = await Promise.all(
    ["cases.json", "review_queue.json", "records.jsonl", "map_table.json"].map(get),
  );
  // A static host can't list a folder, so ask for every name eval/ can write.
  const boards = await Promise.all(
    SYSTEMS.flatMap((system) =>
      MODES.map((mode) => get(`scoreboard.${system}.${mode}.json`).then(JSON.parse, () => null)),
    ),
  );
  return {
    dataset: buildDataset(JSON.parse(cases), JSON.parse(queue), records, JSON.parse(map)),
    scoreboards: boards.filter((b): b is Scoreboard => b !== null),
  };
}
