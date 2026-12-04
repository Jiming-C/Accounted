import { useState } from "react";
import type { Scoreboard, ScoreSystem } from "../types";

interface Props {
  boards: Scoreboard[];
  sample: boolean;
}

const SYSTEM_ORDER: ScoreSystem[] = [
  "matcher",
  "baseline-exact-name",
  "baseline-fuzzy-name",
  "baseline-llm-pairs",
];

const SYSTEM_LABEL: Record<ScoreSystem, string> = {
  matcher: "Accounted",
  "baseline-exact-name": "Exact name match",
  "baseline-fuzzy-name": "Fuzzy name match",
  "baseline-llm-pairs": "LLM judges every pair",
};

const MODE_LABEL: Record<Scoreboard["mode"], string> = {
  oracle: "Matching only (perfect extraction)",
  end_to_end: "End to end (from raw text)",
};

const pct = (x: number) => `${Math.round(x * 100)}%`;
// F1 sits near 100% for every system; whole percents would hide the gaps.
const f1 = (x: number) => `${(x * 100).toFixed(1)}%`;
const signed = (n: number) => (n > 0 ? `+${n}` : String(n));

export default function ScoreboardView({ boards, sample }: Props) {
  const modes = [...new Set(boards.map((b) => b.mode))];
  const [mode, setMode] = useState<Scoreboard["mode"] | undefined>(modes[0]);

  if (boards.length === 0) {
    return <p className="panel muted">No scoreboard files yet. They come from eval/.</p>;
  }

  const rows = boards
    .filter((b) => b.mode === mode)
    .sort((a, b) => SYSTEM_ORDER.indexOf(a.system) - SYSTEM_ORDER.indexOf(b.system));
  const counts = rows[0]?.counts;

  return (
    <section className="scoreboard">
      {sample && (
        <p className="notice">
          Sample numbers for laying out the page. They are not results. Real numbers come from{" "}
          <code>out/&lt;dataset&gt;/scoreboard.&lt;system&gt;.&lt;mode&gt;.json</code> once eval/ runs.
        </p>
      )}
      <header className="detail-head">
        <div>
          <h1 className="page-title">Scoreboard</h1>
          {counts && (
            <p className="muted small">
              Dataset <code>{rows[0].dataset}</code> · {counts.reports} reports · {counts.mentions} people
              named · {counts.true_people} real people
            </p>
          )}
        </div>
        {modes.length > 1 ? (
          <select aria-label="Mode" value={mode} onChange={(e) => setMode(e.target.value as Scoreboard["mode"])}>
            {modes.map((m) => (
              <option key={m} value={m}>
                {MODE_LABEL[m]}
              </option>
            ))}
          </select>
        ) : (
          mode && <span className="muted small">{MODE_LABEL[mode]}</span>
        )}
      </header>

      <div className="table-scroll">
        <table className="scores">
          <thead>
            <tr>
              <th scope="col">System</th>
              <th scope="col" title="Cases holding two or more different people">
                Wrong merges
              </th>
              <th scope="col" title="Pairs of reports about the same person left apart">
                Missed duplicates
              </th>
              <th scope="col">Pairwise F1</th>
              <th scope="col">B-cubed F1</th>
              <th scope="col" title="Predicted minus true, counting missing and needs-rescue cases">
                Still-missing error
              </th>
              <th scope="col" title="Open review items, and their share of candidate pairs">
                Review load
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((b) => (
              <tr key={b.system} className={b.system === "matcher" ? "ours" : undefined}>
                <th scope="row">{SYSTEM_LABEL[b.system]}</th>
                <td className={b.wrong_merges > 0 ? "bad" : "good"}>{b.wrong_merges}</td>
                <td>{b.missed_duplicate_pairs}</td>
                <td>{f1(b.pairwise.f1)}</td>
                <td>{f1(b.bcubed.f1)}</td>
                <td className={b.still_missing.error < 0 ? "bad" : undefined}>
                  {signed(b.still_missing.error)}
                  <span className="muted small">
                    {" "}
                    ({b.still_missing.predicted} vs {b.still_missing.true})
                  </span>
                </td>
                <td>
                  {b.review_load.open_items}
                  <span className="muted small"> ({pct(b.review_load.share_of_candidate_pairs)})</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        A wrong merge puts two different people in one case, so one of them drops off the list. A
        negative still-missing error means people were lost from the count.
      </p>
    </section>
  );
}
