import { useMemo, useState } from "react";
import CaseDetail from "./components/CaseDetail";
import CaseList from "./components/CaseList";
import CaseMap from "./components/CaseMap";
import ReplayBar from "./components/ReplayBar";
import ScoreboardView from "./components/ScoreboardView";
import StillMissing from "./components/StillMissing";
import { NO_FILTER, filterCases, mentionIndex, type Dataset } from "./data";
import { formatTime } from "./labels";
import { buildTimeline, casesAt, countSeparately, cutoffAt } from "./replay";
import type { Scoreboard } from "./types";

interface Props {
  dataset: Dataset;
  scoreboards: Scoreboard[];
  sampleScores: boolean;
}

type Tab = "cases" | "scoreboard";

export default function App({ dataset, scoreboards, sampleScores }: Props) {
  const [tab, setTab] = useState<Tab>("cases");
  const [selectedId, setSelectedId] = useState<string | null>(dataset.cases[0]?.case_id ?? null);
  const [filter, setFilter] = useState(NO_FILTER);
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);

  const index = useMemo(() => mentionIndex(dataset.records), [dataset.records]);
  const timeline = useMemo(() => buildTimeline(dataset.records), [dataset.records]);
  const cutoff = step === null ? Infinity : cutoffAt(timeline, step);
  const cases = useMemo(
    () => (step === null ? dataset.cases : casesAt(dataset.cases, timeline, cutoff)),
    [dataset.cases, timeline, step, cutoff],
  );
  const shown = useMemo(() => filterCases(cases, filter), [cases, filter]);
  const selected = cases.find((c) => c.case_id === selectedId) ?? null;

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Accounted</h1>
          <p className="muted">
            Dataset <code>{dataset.name}</code>, updated {formatTime(dataset.generatedAt)},{" "}
            {dataset.records.length} reports
          </p>
          <nav className="tabs" aria-label="Views">
            {(["cases", "scoreboard"] as Tab[]).map((t) => (
              <button
                key={t}
                className={tab === t ? "tab active" : "tab"}
                aria-current={tab === t}
                onClick={() => setTab(t)}
              >
                {t === "cases" ? "Cases" : "Scoreboard"}
              </button>
            ))}
          </nav>
        </div>
        {tab === "cases" && (
          <StillMissing cases={cases} countedSeparately={countSeparately(timeline, cutoff)} />
        )}
      </header>

      {tab === "scoreboard" ? (
        <ScoreboardView boards={scoreboards} sample={sampleScores} />
      ) : (
        <>
          <ReplayBar
            records={timeline.records}
            step={step}
            playing={playing}
            onStep={setStep}
            onPlaying={setPlaying}
          />
          <main className="layout">
            <CaseList
              cases={shown}
              total={cases.length}
              filter={filter}
              onFilter={setFilter}
              selectedId={selectedId}
              onSelect={setSelectedId}
            />
            <section className="right">
              <CaseMap
                cases={shown}
                streets={dataset.mapTable.streets}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
              {selected ? (
                <CaseDetail key={selected.case_id} item={selected} index={index} />
              ) : (
                <p className="muted panel">
                  {selectedId && step !== null
                    ? "No report about this person has come in yet at this point in the replay."
                    : "Pick a case from the list."}
                </p>
              )}
            </section>
          </main>
        </>
      )}
    </div>
  );
}
