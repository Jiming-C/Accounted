// Shapes from contracts v1 (contracts/*.schema.json). Only the parts web/ reads.

export type CaseStatus = "missing" | "needs_rescue" | "pending_confirmation" | "confirmed_safe";

export type Need =
  | "oxygen"
  | "insulin"
  | "walker"
  | "wheelchair"
  | "heart_condition"
  | "dementia"
  | "lives_alone";

export interface Sourced<T> {
  value: T;
  sources: string[];
}

export interface AddressValue {
  text: string | null;
  street: string | null;
  town: string | null;
}

export interface CaseFields {
  name: Sourced<string | null>;
  aliases: Sourced<string[] | null>;
  age: Sourced<number | string | null>;
  person_phone: Sourced<string | null>;
  address: Sourced<AddressValue | null>;
  last_seen: Sourced<string | null>;
  needs: Sourced<Need[]>;
}

export interface Conflict {
  field: string;
  values: { value: unknown; sources: string[] }[];
}

export interface HistoryEntry {
  at: string;
  action: "create" | "merge" | "split" | "status";
  by: "system" | "reviewer";
  detail?: string;
}

export interface Case {
  case_id: string;
  status: CaseStatus;
  mention_ids: string[];
  fields: CaseFields;
  conflicts: Conflict[];
  confidence: number;
  history: HistoryEntry[];
}

export interface CasesFile {
  contract_version: string;
  dataset: string;
  generated_at: string;
  cases: Case[];
}

export interface ReviewItem {
  review_id: string;
  kind: "possible_match" | "confirm_safe";
  case_ids: string[];
  mention_ids: string[];
  score: number;
  reasons: string[];
  hard_block: boolean;
  suggested: "merge" | "keep_apart" | "confirm_safe";
  status: "open" | "resolved";
  decision: { action: string; at: string } | null;
}

export interface ReviewQueueFile {
  contract_version: string;
  dataset: string;
  generated_at: string;
  items: ReviewItem[];
}

export type Channel = "hotline" | "sheet" | "social" | "211";

export interface Mention {
  mention_id: string;
  name: string | null;
  claim: string | null;
}

export interface Reporter {
  name: string | null;
  relationship: string;
  knows_person: boolean;
  phone: string | null;
}

export interface ReportRecord {
  report_id: string;
  channel: Channel;
  received_at: string;
  raw_text: string;
  reporter: Reporter;
  mentions: Mention[];
}

export interface StreetEntry {
  town: string;
  street: string;
  lat: number;
  lon: number;
}

export interface MapTable {
  contract_version: string;
  dataset: string;
  streets: StreetEntry[];
}

export type ScoreSystem =
  | "matcher"
  | "baseline-exact-name"
  | "baseline-fuzzy-name"
  | "baseline-llm-pairs";

export interface PRF {
  precision: number;
  recall: number;
  f1: number;
}

export interface Scoreboard {
  contract_version: string;
  dataset: string;
  system: ScoreSystem;
  mode: "oracle" | "end_to_end";
  git_sha: string;
  counts: { reports: number; mentions: number; true_people: number; cases: number };
  wrong_merges: number;
  wrong_merge_pairs: number;
  missed_duplicate_pairs: number;
  pairwise: PRF;
  bcubed: PRF;
  still_missing: { predicted: number; true: number; error: number };
  review_load: { open_items: number; share_of_candidate_pairs: number };
  extraction: Record<string, number> | null;
}
