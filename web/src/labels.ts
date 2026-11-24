import type { CaseStatus, Channel, Need } from "./types";

export const STATUS_LABEL: Record<CaseStatus, string> = {
  needs_rescue: "Needs rescue",
  missing: "Missing",
  pending_confirmation: "Found safe, not confirmed",
  confirmed_safe: "Confirmed safe",
};

// Order for the case list: most urgent first.
export const STATUS_ORDER: CaseStatus[] = [
  "needs_rescue",
  "missing",
  "pending_confirmation",
  "confirmed_safe",
];

export const NEED_LABEL: Record<Need, string> = {
  oxygen: "Oxygen",
  insulin: "Insulin",
  walker: "Walker",
  wheelchair: "Wheelchair",
  heart_condition: "Heart condition",
  dementia: "Dementia",
  lives_alone: "Lives alone",
};

export const CHANNEL_LABEL: Record<Channel, string> = {
  hotline: "Hotline",
  sheet: "Volunteer sheet",
  social: "Social post",
  "211": "211",
};

export const DECISION_LABEL: Record<string, string> = {
  merge: "Merged",
  keep_apart: "Kept apart",
  confirm_safe: "Confirmed safe",
  already_merged: "Already merged",
};

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function titleCase(s: string): string {
  return s.replace(/\b\w/g, (ch) => ch.toUpperCase());
}
