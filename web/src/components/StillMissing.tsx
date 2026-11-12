import { countStillMissing } from "../data";
import type { Case } from "../types";

interface Props {
  cases: Case[];
  countedSeparately: number;
}

export default function StillMissing({ cases, countedSeparately }: Props) {
  const { total, pending } = countStillMissing(cases);
  return (
    <div className="counter" aria-live="polite">
      <div className="counter-main">
        <span className="counter-number">{total}</span>
        <span className="counter-label">
          still missing
          {pending > 0 && <span className="muted"> ({pending} found safe, not yet confirmed)</span>}
        </span>
      </div>
      <span className="counter-sub muted small">
        {countedSeparately} if every report is counted as a different person
      </span>
    </div>
  );
}
