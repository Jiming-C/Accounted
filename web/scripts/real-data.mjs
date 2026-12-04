// Copies one dataset's matcher output into web/public/real/<dataset>/ so the
// dashboard can open it with ?data=<dataset>. Oracle mode only: the matcher
// read the answer key's stated values, so the report records come from there.
//
//   python -m matching.run --dataset generator/data/dev-messy --mode oracle
//   node web/scripts/real-data.mjs dev-messy
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync, copyFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const dataset = process.argv[2] ?? "dev-messy";
const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const data = join(root, "generator", "data", dataset);
const out = join(root, "out", dataset);
const dest = join(root, "web", "public", "real", dataset);

for (const f of [join(data, "reports.jsonl"), join(data, "answer_key.json"), join(out, "cases.json")]) {
  if (!existsSync(f)) {
    console.error(`Missing ${f}. Run the matcher first:\n  python -m matching.run --dataset generator/data/${dataset} --mode oracle`);
    process.exit(1);
  }
}

const readJson = (f) => JSON.parse(readFileSync(f, "utf8"));
const key = readJson(join(data, "answer_key.json"));
const reporters = new Map(key.reporters.map((r) => [r.report_id, r.stated]));
const mentions = new Map();
for (const m of key.mentions) {
  if (!mentions.has(m.report_id)) mentions.set(m.report_id, []);
  mentions.get(m.report_id).push(m);
}

const records = readFileSync(join(data, "reports.jsonl"), "utf8")
  .split("\n")
  .filter((line) => line.trim())
  .map((line) => {
    const r = JSON.parse(line);
    const rp = reporters.get(r.report_id) ?? {};
    return JSON.stringify({
      report_id: r.report_id,
      channel: r.channel,
      received_at: r.received_at,
      raw_text: r.raw_text,
      reporter: {
        name: rp.name ?? null,
        relationship: rp.relationship ?? "unknown",
        knows_person: rp.knows_person ?? true,
        phone: rp.phone ?? null,
      },
      mentions: (mentions.get(r.report_id) ?? [])
        .sort((a, b) => a.n - b.n)
        .map((m) => ({ mention_id: `${m.report_id}#${m.n}`, name: m.stated.name ?? null, claim: m.stated.claim ?? null })),
    });
  });

mkdirSync(dest, { recursive: true });
writeFileSync(join(dest, "records.jsonl"), records.join("\n") + "\n");
copyFileSync(join(out, "cases.json"), join(dest, "cases.json"));
copyFileSync(join(data, "map_table.json"), join(dest, "map_table.json"));
const queue = join(out, "review_queue.json");
if (existsSync(queue)) copyFileSync(queue, join(dest, "review_queue.json"));
else writeFileSync(join(dest, "review_queue.json"), JSON.stringify({ contract_version: "1.0", dataset, generated_at: new Date().toISOString(), items: [] }));
const boards = readdirSync(out).filter((f) => /^scoreboard\.[a-z-]+\.(oracle|end_to_end)\.json$/.test(f));
for (const f of boards) copyFileSync(join(out, f), join(dest, f));

console.log(`Wrote ${records.length} reports and ${boards.length} scoreboards to web/public/real/${dataset}/. Open http://localhost:5173/?data=${dataset}`);
