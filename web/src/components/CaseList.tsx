import { memo, useMemo } from "react";
import { NO_FILTER, displayName, type CaseFilter } from "../data";
import { NEED_LABEL, STATUS_LABEL, STATUS_ORDER, titleCase } from "../labels";
import type { Case, CaseStatus, Need } from "../types";

interface Props {
  cases: Case[];
  total: number;
  filter: CaseFilter;
  onFilter: (filter: CaseFilter) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

function CaseList({ cases, total, filter, onFilter, selectedId, onSelect }: Props) {
  const filtered = filter.text !== "" || filter.status !== "all" || filter.need !== "all";
  const sorted = useMemo(
    () =>
      [...cases].sort(
        (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.case_id.localeCompare(b.case_id),
      ),
    [cases],
  );
  return (
    <nav className="case-list" aria-label="Cases">
      <h2>
        {filtered ? `${cases.length} of ${total}` : total} {total === 1 ? "case" : "cases"}
      </h2>
      <div className="filters">
        <input
          type="search"
          placeholder="Name, street, town or phone"
          aria-label="Search cases"
          value={filter.text}
          onChange={(e) => onFilter({ ...filter, text: e.target.value })}
        />
        <select
          aria-label="Status"
          value={filter.status}
          onChange={(e) => onFilter({ ...filter, status: e.target.value as CaseStatus | "all" })}
        >
          <option value="all">Any status</option>
          {STATUS_ORDER.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
        <select
          aria-label="Needs"
          value={filter.need}
          onChange={(e) => onFilter({ ...filter, need: e.target.value as Need | "all" })}
        >
          <option value="all">Any needs</option>
          {(Object.keys(NEED_LABEL) as Need[]).map((n) => (
            <option key={n} value={n}>
              {NEED_LABEL[n]}
            </option>
          ))}
        </select>
        {filtered && (
          <button className="link" onClick={() => onFilter(NO_FILTER)}>
            Clear
          </button>
        )}
      </div>
      {cases.length === 0 && <p className="muted small empty">No cases match.</p>}
      <ul>
        {sorted.map((c) => (
          <Row key={c.case_id} c={c} selected={c.case_id === selectedId} onSelect={onSelect} />
        ))}
      </ul>
    </nav>
  );
}

// Rows only re-render when their own case or selection changes.
const Row = memo(function Row({
  c,
  selected,
  onSelect,
}: {
  c: Case;
  selected: boolean;
  onSelect: (id: string) => void;
}) {
  const age = c.fields.age.value;
  const town = c.fields.address.value?.town;
  return (
    <li>
      <button
        className={`case-row${selected ? " selected" : ""}`}
        onClick={() => onSelect(c.case_id)}
        aria-current={selected}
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
});

export default memo(CaseList);
