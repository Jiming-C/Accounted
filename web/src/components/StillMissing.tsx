import { countStillMissing } from "../data";
import type { Case } from "../types";

interface Props {
  cases: Case[];
  countedSeparately: number;
}

export default function StillMissing({ cases, countedSeparately }: Props) {
  const { total, pending } = countStillMissing(cases);
  return (
    <header className="hero" aria-live="polite">
      <h1 className="hero-number">{total}</h1>
      <p className="hero-label">still missing</p>
      <p className="hero-sub">
        {countedSeparately} if every report is counted as a different person
        {pending > 0 && (
          <>
            <br />
            {pending} found safe, waiting for confirmation (not counted)
          </>
        )}
      </p>
    </header>
  );
}
