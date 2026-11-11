import { displayName } from "../data";
import { NEED_LABEL, STATUS_LABEL, STATUS_ORDER, titleCase } from "../labels";
import type { Case } from "../types";

interface Props {
  cases: Case[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export default function CaseList({ cases, selectedId, onSelect }: Props) {
  const sorted = [...cases].sort(
    (a, b) =>
      STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) ||
      a.case_id.localeCompare(b.case_id),
  );
  return (
    <nav className="case-list" aria-label="Cases">
      <h2>{cases.length} cases</h2>
      <ul>
        {sorted.map((c) => {
          const age = c.fields.age.value;
          const town = c.fields.address.value?.town;
          return (
            <li key={c.case_id}>
              <button
                className={`case-row${c.case_id === selectedId ? " selected" : ""}`}
                onClick={() => onSelect(c.case_id)}
                aria-current={c.case_id === selectedId}
              >
                <span className="case-row-top">
                  <span>
                    <strong>{displayName(c)}</strong>
                    {age !== null && <span className="muted">{`, ${age}`}</span>}
                  </span>
                  <span className={`badge status-${c.status}`}>{STATUS_LABEL[c.status]}</span>
                </span>
                <span className="case-row-meta muted">
                  {town ? titleCase(town) : "Town unknown"} · {c.mention_ids.length}{" "}
                  {c.mention_ids.length === 1 ? "report" : "reports"}
                </span>
                {c.fields.needs.value.length > 0 && (
                  <span className="tags">
                    {c.fields.needs.value.map((n) => (
                      <span key={n} className="tag">
                        {NEED_LABEL[n]}
                      </span>
                    ))}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
