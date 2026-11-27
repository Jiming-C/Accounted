import { useMemo, useState } from "react";
import CaseDetail from "./components/CaseDetail";
import CaseList from "./components/CaseList";
import CaseMap from "./components/CaseMap";
import ReplayBar from "./components/ReplayBar";
import ReviewView from "./components/ReviewView";
import ScoreboardView from "./components/ScoreboardView";
import StillMissing from "./components/StillMissing";
import { NO_FILTER, filterCases, mentionIndex, type Dataset } from "./data";
import { applyDecisions, type Decision } from "./decisions";
import { formatTime } from "./labels";
import { buildTimeline, casesAt, countSeparately, cutoffAt } from "./replay";
import type { ReviewItem, Scoreboard } from "./types";

interface Props {
  dataset: Dataset;
  scoreboards: Scoreboard[];
  sampleScores: boolean;
}

type Tab = "cases" | "review" | "scoreboard";

const TAB_LABEL: Record<Tab, string> = { cases: "Cases", review: "Review", scoreboard: "Scoreboard" };

export default function App({ dataset, scoreboards, sampleScores }: Props) {
  const [tab, setTab] = useState<Tab>("cases");
  const [selectedId, setSelectedId] = useState<string | null>(dataset.cases[0]?.case_id ?? null);
  const [filter, setFilter] = useState(NO_FILTER);
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [decisions, setDecisions] = useState<Decision[]>([]);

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
  }

  return (
    <div className={`shell${tab !== "cases" ? " wide" : ""}`}>
      <aside className="rail">
        <div className="brand">
          <span className="brand-dot" aria-hidden />
          <span>Accounted</span>
        </div>
        <nav className="tabs" aria-label="Views">
          {(["cases", "review", "scoreboard"] as Tab[]).map((t) => (
            <button
              key={t}
              className={tab === t ? "tab active" : "tab"}
              aria-current={tab === t}
              onClick={() => setTab(t)}
            >
              {TAB_LABEL[t]}
              {t === "review" && ` (${openReviews})`}
            </button>
          ))}
        </nav>
        {tab === "cases" && (
          <CaseList
            cases={shown}
            total={cases.length}
            filter={filter}
            onFilter={setFilter}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        )}
        <p className="rail-foot">
          Dataset <code>{dataset.name}</code>
          <br />
          Updated {formatTime(dataset.generatedAt)}
          <br />
          {dataset.records.length} reports
        </p>
      </aside>

      {tab === "scoreboard" ? (
        <main className="stage">
          <ScoreboardView boards={scoreboards} sample={sampleScores} />
        </main>
      ) : tab === "review" ? (
        <main className="stage">
          <ReviewView
            items={live.queue}
            cases={live.cases}
            originalCases={dataset.cases}
            isLive={step === null}
            onDecide={decide}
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
          <main className="stage">
            <StillMissing cases={cases} countedSeparately={countSeparately(timeline, cutoff)} />
            <CaseMap
              cases={shown}
              streets={dataset.mapTable.streets}
              selectedId={selectedId}
              onSelect={setSelectedId}
            />
            <ReplayBar
              records={timeline.records}
              step={step}
              playing={playing}
              onStep={setStep}
              onPlaying={setPlaying}
            />
          </main>
          <aside className="inspector">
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
        </>
      )}
    </div>
  );
}
