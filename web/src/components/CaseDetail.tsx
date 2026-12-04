import { useEffect, useRef, useState } from "react";
import { displayName, nameOnlySources, sourcesFor } from "../data";
import { CHANNEL_LABEL, NEED_LABEL, STATUS_LABEL, formatTime, titleCase } from "../labels";
import type { AddressValue, Case, ReportRecord } from "../types";

interface Props {
  item: Case;
  index: Map<string, ReportRecord>;
}

type Row = { label: string; value: string | null; sources: string[] };

function rows(c: Case): Row[] {
  const f = c.fields;
  const a = f.address.value;
  return [
    { label: "Name", value: f.name.value, sources: f.name.sources },
    {
      label: "Also reported as",
      value: f.aliases.value?.length ? f.aliases.value.join(", ") : null,
      sources: f.aliases.sources,
    },
    {
      label: "Age",
      value: f.age.value === null ? null : String(f.age.value),
      sources: f.age.sources,
    },
    { label: "Phone", value: f.person_phone.value, sources: f.person_phone.sources },
    {
      label: "Address",
      value: a ? (a.text ?? [a.street, a.town].filter(Boolean).map((s) => titleCase(s!)).join(", ")) : null,
      sources: f.address.sources,
    },
    { label: "Last seen", value: f.last_seen.value, sources: f.last_seen.sources },
    {
      label: "Needs",
      value: f.needs.value.length ? f.needs.value.map((n) => NEED_LABEL[n]).join(", ") : null,
      sources: f.needs.sources,
    },
  ];
}

function conflictValue(field: string, value: unknown): string {
  if (field !== "address" || value === null) return String(value);
  const a = value as AddressValue;
  return a.text ?? [a.street, a.town].filter(Boolean).join(", ");
}

export default function CaseDetail({ item, index }: Props) {
  const [focus, setFocus] = useState<string | null>(null);
  const sources = sourcesFor(item.mention_ids, index);
  const list = useRef<HTMLOListElement>(null);
  const nameOnly = item.confidence < 1 ? nameOnlySources(item) : [];

  // The source list sits below the fields, usually out of view.
  useEffect(() => {
    if (!focus) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.current
      ?.querySelector(".focused")
      ?.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [focus]);

  return (
    <article className="detail">
      <header className="detail-head">
        <div>
          <h2>{displayName(item)}</h2>
          <p className="detail-id">Case {item.case_id}</p>
        </div>
        <span className={`badge status-${item.status}`}>{STATUS_LABEL[item.status]}</span>
      </header>
      <div className="meter" role="meter" aria-label="Confidence" aria-valuenow={Math.round(item.confidence * 100)} aria-valuemin={0} aria-valuemax={100}>
        <span className="meter-fill" style={{ width: `${item.confidence * 100}%` }} />
        <span className="meter-label">Confidence</span>
        <span className="meter-value">{Math.round(item.confidence * 100)}%</span>
      </div>
      {nameOnly.length > 0 && (
        <p className="meter-note">
          {nameOnly.map((s) => (
            <button
              key={s}
              className={`chip${focus === s ? " active" : ""}`}
              onClick={() => setFocus(focus === s ? null : s)}
              title="Show the report this came from"
            >
              {s}
            </button>
          ))}{" "}
          {nameOnly.length === 1 ? "only gives a name, so it is" : "only give a name, so they are"} matched on the name
          alone.
        </p>
      )}

      <dl className="fields">
        {rows(item).map((r) => (
          <div key={r.label} className="field">
            <dt>{r.label}</dt>
            <dd>
              {r.value ?? <span className="muted">Not reported</span>}
              {r.sources.length > 0 && (
                <span className="chips" aria-label="Source reports">
                  {r.sources.map((s) => (
                    <button
                      key={s}
                      className={`chip${focus === s ? " active" : ""}`}
                      onClick={() => setFocus(focus === s ? null : s)}
                      title="Show the report this came from"
                    >
                      {s}
                    </button>
                  ))}
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>

      {item.conflicts.length > 0 && (
        <section>
          <h3>Reports disagree</h3>
          <ul className="plain">
            {item.conflicts.map((c) => (
              <li key={c.field}>
                <strong>{titleCase(c.field)}:</strong>{" "}
                {c.values.map((v) => `${conflictValue(c.field, v.value)} (${v.sources.join(", ")})`).join(" vs ")}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3>
          {sources.length} source {sources.length === 1 ? "report" : "reports"}
        </h3>
        <ol className="sources" ref={list}>
          {sources.map(({ mentionId, record }) => (
            <li key={mentionId} className={focus === mentionId ? "focused" : undefined}>
              <p className="source-meta">
                <span className="chip static">{mentionId}</span>
                {CHANNEL_LABEL[record.channel]} · {formatTime(record.received_at)} · reported by{" "}
                {record.reporter.name ?? "unnamed caller"} ({record.reporter.relationship})
              </p>
              <blockquote>{record.raw_text}</blockquote>
            </li>
          ))}
        </ol>
      </section>

      <section>
        <h3>History</h3>
        <ul className="plain small">
          {item.history.map((h, i) => (
            <li key={i}>
              <span className="muted">{formatTime(h.at)}</span> · {h.by} · {h.detail ?? h.action}
            </li>
          ))}
        </ul>
      </section>
    </article>
  );
}
