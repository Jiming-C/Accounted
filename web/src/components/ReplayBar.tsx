import { useEffect } from "react";
import { formatTime } from "../labels";
import type { ReportRecord } from "../types";

interface Props {
  records: ReportRecord[];
  step: number | null;
  playing: boolean;
  onStep: (step: number | null) => void;
  onPlaying: (playing: boolean) => void;
}

// The whole replay takes about 15 seconds, whatever the number of reports.
const REPLAY_MS = 15000;
const MAX_TICKS = 250;

export default function ReplayBar({ records, step, playing, onStep, onPlaying }: Props) {
  const total = records.length;
  const ticks = Math.max(1, Math.min(total, MAX_TICKS));
  const stride = Math.ceil(total / ticks);

  useEffect(() => {
    if (!playing || step === null) return;
    if (step >= total) {
      onPlaying(false);
      return;
    }
    const timer = setTimeout(() => onStep(Math.min(total, step + stride)), REPLAY_MS / ticks);
    return () => clearTimeout(timer);
  }, [playing, step, total, stride, ticks, onStep, onPlaying]);

  if (step === null) {
    return (
      <div className="replay panel">
        <button
          className="primary"
          onClick={() => {
            onStep(0);
            onPlaying(true);
          }}
        >
          Replay the reports
        </button>
        <span className="muted small">
          Watch {total} reports come in and see how many people they really are.
        </span>
      </div>
    );
  }

  const last = step > 0 ? records[step - 1] : null;
  return (
    <div className="replay panel">
      <button
        className="primary"
        onClick={() => {
          if (step >= total) onStep(0);
          onPlaying(!playing);
        }}
      >
        {playing ? "Pause" : step >= total ? "Play again" : "Play"}
      </button>
      <input
        type="range"
        min={0}
        max={total}
        value={step}
        aria-label="Reports received"
        onChange={(e) => {
          onPlaying(false);
          onStep(Number(e.target.value));
        }}
      />
      <span className="replay-status small">
        <strong>
          {step} of {total}
        </strong>{" "}
        reports
        {last && <span className="muted"> · {formatTime(last.received_at)}</span>}
      </span>
      <button
        onClick={() => {
          onPlaying(false);
          onStep(null);
        }}
      >
        Show all
      </button>
    </div>
  );
}
