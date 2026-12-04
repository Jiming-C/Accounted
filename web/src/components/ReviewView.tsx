import { useState } from "react";
import { displayName, reviewOrder } from "../data";
import type { Decision } from "../decisions";
import { DECISION_LABEL, STATUS_LABEL, formatTime, titleCase } from "../labels";
import type { Case, ReviewItem } from "../types";

interface Props {
  items: ReviewItem[];
  cases: Case[];
  originalCases: Case[];
  isLive: boolean;
  onDecide: (item: ReviewItem, action: Decision["action"]) => void;
  onUndo: (reviewId: string) => void;
  onOpenCase: (caseId: string) => void;
  onGoLive: () => void;
}

function addressOf(c: Case): string {
  const a = c.fields.address.value;
  if (!a) return "Address not reported";
  return a.text ?? ([a.street, a.town].filter(Boolean).map((s) => titleCase(s!)).join(", ") || "Address not reported");
}

function CaseSide({ item, onOpen }: { item: Case; onOpen: (id: string) => void }) {
  const age = item.fields.age.value;
  return (
    <div className="review-case">
      <span className={`badge status-${item.status}`}>{STATUS_LABEL[item.status]}</span>
      <strong>{displayName(item)}</strong>
      <span className="muted">{age === null ? "Age not reported" : `Age ${age}`}</span>
      <span className="muted">{addressOf(item)}</span>
      <button className="link" onClick={() => onOpen(item.case_id)}>
        Open {item.case_id}
      </button>
    </div>
  );
}

function ActionButton({
  item,
  action,
  label,
  disabled,
  onDecide,
}: {
  item: ReviewItem;
  action: Decision["action"];
  label: string;
  disabled: boolean;
  onDecide: Props["onDecide"];
}) {
  const suggested = item.suggested === action;
  return (
    <button className={suggested ? "decide suggested" : "decide"} disabled={disabled} onClick={() => onDecide(item, action)}>
      {label}
      {suggested && <span>suggested</span>}
    </button>
  );
}

const PAGE = 20;

export default function ReviewView({ items, cases, originalCases, isLive, onDecide, onUndo, onOpenCase, onGoLive }: Props) {
  const byId = new Map(cases.map((c) => [c.case_id, c]));
  const originals = new Map(originalCases.map((c) => [c.case_id, c]));
  const [shown, setShown] = useState(PAGE);
  const open = reviewOrder(items.filter((i) => i.status === "open"));
  const decided = items.filter((i) => i.status === "resolved");

  return (
    <section className="review">
      <header>
        <h2>Review</h2>
        <p className="muted">
          {open.length} open {open.length === 1 ? "item" : "items"}. A person makes every call.
        </p>
      </header>

      {!isLive && (
        <p className="review-note">
          Go live to make decisions.{" "}
          <button className="link" onClick={onGoLive}>
            Go live
          </button>
        </p>
      )}

      {open.length === 0 && <p className="muted">Nothing left to review.</p>}

      {open.slice(0, shown).map((item) => {
        const sides = item.case_ids.map((id) => byId.get(id)).filter((c): c is Case => Boolean(c));
        return (
          <article className="review-card" key={item.review_id}>
            <p className="review-meta">
              <code>{item.review_id}</code>
              <span>Score {item.score.toFixed(2)}</span>
            </p>
            <div className={sides.length > 1 ? "review-cases" : "review-cases single"}>
              {sides.map((c) => (
                <CaseSide key={c.case_id} item={c} onOpen={onOpenCase} />
              ))}
            </div>
            <ul className="plain small">
              {item.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            {item.hard_block && <p className="hard-block">Hard block: these can't be merged</p>}
            <div className="review-actions">
              {item.kind === "confirm_safe" ? (
                <ActionButton item={item} action="confirm_safe" label="Confirm safe" disabled={!isLive} onDecide={onDecide} />
              ) : (
                <>
                  <ActionButton item={item} action="merge" label="Merge" disabled={!isLive || item.hard_block} onDecide={onDecide} />
                  <ActionButton item={item} action="keep_apart" label="Keep apart" disabled={!isLive} onDecide={onDecide} />
                </>
              )}
            </div>
          </article>
        );
      })}

      {open.length > shown && (
        <button className="decide more" onClick={() => setShown(shown + PAGE)}>
          Show {Math.min(PAGE, open.length - shown)} more of {open.length - shown}
        </button>
      )}

      {decided.length > 0 && (
        <details className="review-decided">
          <summary>Decided ({decided.length})</summary>
          <ul className="plain small">
            {decided.map((item) => (
              <li key={item.review_id}>
                <code>{item.review_id}</code>{" "}
                {DECISION_LABEL[item.decision?.action ?? ""] ?? item.decision?.action}:{" "}
                {item.case_ids
                  .map((id) => {
                    const c = originals.get(id);
                    return c ? `${displayName(c)} (${id})` : id;
                  })
                  .join(" and ")}
                {item.decision && <span className="muted"> · {formatTime(item.decision.at)}</span>}
                {item.decision && item.decision.action !== "already_merged" && (
                  <button className="link undo" disabled={!isLive} onClick={() => onUndo(item.review_id)}>
                    Undo
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
