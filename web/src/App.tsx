import { Suspense, lazy, useEffect, useMemo, useState } from "react";
import CaseDetail from "./components/CaseDetail";
import CaseList from "./components/CaseList";
import CaseMap from "./components/CaseMap";
import ReplayBar from "./components/ReplayBar";
import ReviewView from "./components/ReviewView";
import ScoreboardView from "./components/ScoreboardView";
import StillMissing from "./components/StillMissing";
import { NO_FILTER, filterCases, mentionIndex, type Dataset } from "./data";
import { applyDecisions, describeDecision, undoDecision, type Decision } from "./decisions";
import { formatTime } from "./labels";
import { buildTimeline, casesAt, countSeparately, cutoffAt } from "./replay";
import type { ReviewItem, Scoreboard } from "./types";

// deck.gl is large, so the 3D view loads only when its tab is opened.
const CaseTerrain = lazy(() => import("./components/CaseTerrain"));

interface Props {
  dataset: Dataset;
  scoreboards: Scoreboard[];
  sampleScores: boolean;
}

type Tab = "cases" | "terrain" | "review" | "scoreboard";

const TAB_LABEL: Record<Tab, string> = { cases: "Cases", terrain: "3D", review: "Review", scoreboard: "Scoreboard" };

export default function App({ dataset, scoreboards, sampleScores }: Props) {
  const [tab, setTab] = useState<Tab>("cases");
  const [selectedId, setSelectedId] = useState<string | null>(dataset.cases[0]?.case_id ?? null);
  const [filter, setFilter] = useState(NO_FILTER);
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [toast, setToast] = useState<{ reviewId: string; text: string } | null>(null);

  const index = useMemo(() => mentionIndex(dataset.records), [dataset.records]);
  const timeline = useMemo(() => buildTimeline(dataset.records), [dataset.records]);
  const cutoff = step === null ? Infinity : cutoffAt(timeline, step);
  const live = useMemo(
    () => applyDecisions(dataset.cases, dataset.reviewQueue.items, decisions, timeline),
    [dataset.cases, dataset.reviewQueue.items, decisions, timeline],
  );
  const cases = useMemo(
    () => (step === null ? live.cases : casesAt(live.cases, timeline, cutoff)),
    [live.cases, timeline, step, cutoff],
  );
  const shown = useMemo(() => filterCases(cases, filter), [cases, filter]);
  const selected = cases.find((c) => c.case_id === selectedId) ?? null;
  const openReviews = live.queue.filter((i) => i.status === "open").length;

  function decide(item: ReviewItem, action: Decision["action"]) {
    setDecisions((ds) => [...ds, { review_id: item.review_id, action, at: new Date().toISOString() }]);
    if (action === "merge" && selectedId === item.case_ids[1]) setSelectedId(item.case_ids[0]);
    setToast({ reviewId: item.review_id, text: describeDecision(item, action, live.cases) });
  }

  function undo(reviewId: string) {
    setDecisions((ds) => undoDecision(ds, reviewId));
    setToast((t) => (t?.reviewId === reviewId ? null : t));
  }

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 8000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const caseViews = tab === "cases" || tab === "terrain";

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-dot" aria-hidden />
          Accounted
        </div>
        <nav className="tabs" aria-label="Views">
          {(["cases", "terrain", "review", "scoreboard"] as Tab[]).map((t) => (
            <button
              key={t}
              className={tab === t ? "tab active" : "tab"}
              aria-current={tab === t}
              onClick={() => setTab(t)}
            >
              {TAB_LABEL[t]}
              {t === "review" && openReviews > 0 && <span className="count">{openReviews}</span>}
            </button>
          ))}
        </nav>
        <p className="dataset">
          <code>{dataset.name}</code>
          <span>
            {dataset.records.length.toLocaleString("en-US")} reports · updated {formatTime(dataset.generatedAt)}
          </span>
        </p>
      </header>

      <div className={`shell shell-${tab}`}>
        {caseViews && (
          <aside className="rail pane">
            <CaseList
              cases={shown}
              total={cases.length}
              filter={filter}
              onFilter={setFilter}
              selectedId={selectedId}
              onSelect={setSelectedId}
            />
          </aside>
        )}

        {tab === "scoreboard" ? (
          <main className="stage pane">
            <ScoreboardView boards={scoreboards} sample={sampleScores} />
          </main>
        ) : tab === "review" ? (
          <main className="stage pane">
            <ReviewView
              items={live.queue}
              cases={live.cases}
              originalCases={dataset.cases}
              isLive={step === null}
              onDecide={decide}
              onUndo={undo}
              onOpenCase={(id) => {
                setSelectedId(id);
                setTab("cases");
              }}
              onGoLive={() => {
                setPlaying(false);
                setStep(null);
              }}
            />
          </main>
        ) : (
          <>
            <main className="stage pane">
              <StillMissing
                cases={cases}
                countedSeparately={countSeparately(timeline, cutoff)}
                reports={step ?? timeline.records.length}
                totalReports={timeline.records.length}
              />
              {tab === "terrain" ? (
                <Suspense fallback={<div className="map-frame terrain-frame" />}>
                  <CaseTerrain
                    cases={shown}
                    streets={dataset.mapTable.streets}
                    selected={selected}
                    onSelect={setSelectedId}
                    onOpenCase={() => setTab("cases")}
                  />
                </Suspense>
              ) : (
                <CaseMap
                  cases={shown}
                  streets={dataset.mapTable.streets}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                />
              )}
              <ReplayBar
                records={timeline.records}
                step={step}
                playing={playing}
                onStep={setStep}
                onPlaying={setPlaying}
              />
            </main>
            {tab === "cases" && (
              <aside className="inspector pane">
                {selected ? (
                  <CaseDetail key={selected.case_id} item={selected} index={index} />
                ) : (
                  <p className="muted">
                    {selectedId && step !== null
                      ? "No report about this person has come in yet at this point in the replay."
                      : "Pick a case from the list."}
                  </p>
                )}
              </aside>
            )}
          </>
        )}
      </div>

      {toast && (
        <div className="toast" role="status">
          <span>{toast.text}</span>
          <button className="link" onClick={() => undo(toast.reviewId)}>
            Undo
          </button>
        </div>
      )}
    </div>
  );
}
