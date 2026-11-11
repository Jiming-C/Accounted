import { countStillMissing } from "../data";
import type { Case } from "../types";

export default function StillMissing({ cases }: { cases: Case[] }) {
  const { total, pending } = countStillMissing(cases);
  return (
    <div className="counter" aria-live="polite">
      <span className="counter-number">{total}</span>
      <span className="counter-label">
        still missing
        {pending > 0 && <span className="muted"> ({pending} found safe, not yet confirmed)</span>}
      </span>
    </div>
  );
}
