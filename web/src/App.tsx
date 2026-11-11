import { useMemo, useState } from "react";
import CaseDetail from "./components/CaseDetail";
import CaseList from "./components/CaseList";
import CaseMap from "./components/CaseMap";
import StillMissing from "./components/StillMissing";
import { mentionIndex, type Dataset } from "./data";
import { formatTime } from "./labels";

export default function App({ dataset }: { dataset: Dataset }) {
  const [selectedId, setSelectedId] = useState<string | null>(dataset.cases[0]?.case_id ?? null);
  const index = useMemo(() => mentionIndex(dataset.records), [dataset.records]);
  const selected = dataset.cases.find((c) => c.case_id === selectedId) ?? null;

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Accounted</h1>
          <p className="muted">
            Dataset <code>{dataset.name}</code>, updated {formatTime(dataset.generatedAt)},{" "}
            {dataset.records.length} reports
          </p>
        </div>
        <StillMissing cases={dataset.cases} />
      </header>
      <main className="layout">
        <CaseList cases={dataset.cases} selectedId={selectedId} onSelect={setSelectedId} />
        <section className="right">
          <CaseMap
            cases={dataset.cases}
            streets={dataset.mapTable.streets}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
          {selected ? (
            <CaseDetail key={selected.case_id} item={selected} index={index} />
          ) : (
            <p className="muted panel">Pick a case from the list.</p>
          )}
        </section>
      </main>
    </div>
  );
}
