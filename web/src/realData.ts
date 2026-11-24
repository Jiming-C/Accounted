import { buildDataset, type Dataset } from "./data";
import type { Scoreboard } from "./types";

export interface RealData {
  dataset: Dataset;
  scoreboards: Scoreboard[];
}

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
  const board = await get("scoreboard.json").then(JSON.parse, () => null);
  return {
    dataset: buildDataset(JSON.parse(cases), JSON.parse(queue), records, JSON.parse(map)),
    scoreboards: board ? [board] : [],
  };
}
