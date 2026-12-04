import { countStillMissing } from "../data";
import type { Case } from "../types";

interface Props {
  cases: Case[];
  countedSeparately: number;
  reports: number;
  totalReports: number;
}

const fmt = (n: number) => n.toLocaleString("en-US");

// The pipeline in four numbers: reports in, what a naive count would say,
// how many people they really are, and who is still missing.
export default function StillMissing({ cases, countedSeparately, reports, totalReports }: Props) {
  const { total, pending } = countStillMissing(cases);
  const rescue = cases.filter((c) => c.status === "needs_rescue").length;
  return (
    <section className="summary" aria-label="Summary" aria-live="polite">
      <div className="metric">
        <span className="metric-label">Reports in</span>
        <strong>{fmt(reports)}</strong>
        <span className="metric-sub">
          {reports < totalReports ? `of ${fmt(totalReports)}, replaying` : "Hotline, sheets, social"}
        </span>
      </div>
      <div className="metric">
        <span className="metric-label">Counted naively</span>
        <strong className="naive">{fmt(countedSeparately)}</strong>
        <span className="metric-sub">Every name in every report</span>
      </div>
      <div className="metric">
        <span className="metric-label">People after matching</span>
        <strong>{fmt(cases.length)}</strong>
        <span className="metric-sub">Sources kept per fact</span>
      </div>
      <div
        className="metric key"
        title={pending > 0 ? `${fmt(pending)} more were found safe but not yet confirmed` : undefined}
      >
        <span className="metric-label">Still missing</span>
        <strong>{fmt(total)}</strong>
        <span className="metric-sub">
          <span className="status-needs_rescue">{rescue} need rescue</span>
        </span>
      </div>
    </section>
  );
}
