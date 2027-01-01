// Types and plain-language wording for the response-feasibility (ORFE) service.
export interface Check { check: string; passed: boolean | null; detail: string }
export interface Meeting { object: string; t_s: number; miss_km: number; rel_speed_km_s: number; new?: boolean; before_km?: number | null }
export interface Candidate {
  candidate_id: string; label: string; status: CandidateStatus; why: string; burn_start_s: number; burn_start_utc: string; hours_before: number; direction: string; direction_text: string;
  dv_rtn_m_s: number[]; dv_m_s: number; burn_model: string; burn_length_s: number | null; propellant_g: number | null; miss_km: number; pc: number | null; pc_method: string | null;
  pc_if_sigma_half_double: number[] | null; orbit_change_km: number; checks: Check[]; independent: { ok: boolean; difference_m: number | null; passed: boolean };
  execution: { samples: number; passed: number; fraction: number; fraction_low_95: number; fraction_first_half: number; miss_km_5_50_95: number[]; seed: number } | null; new_encounters: Meeting[] | null }
export type CandidateStatus = "ROBUSTLY_FEASIBLE" | "NOMINALLY_FEASIBLE" | "NOT_FEASIBLE" | "INDETERMINATE";
export interface Cell { t_s: number; dv_m_s: number; ok: boolean; reason: string | null; direction: string; miss_km: number; pc: number | null }
export interface Deadline { last_burn_s: number; last_burn_utc: string; decision_by_s: number; decision_by_utc: string; time_left_to_decide_s: number; resolution_s: number | null; meaning: string; steps: { step: string; latest_start_s: number; latest_start_utc: string; minutes: number }[] }
export interface Review { at_utc: string; decision: string; candidate_id: string | null; note: string; effect: string }
interface Body { name: string; catalogue_id: string; covariance_rtn_km: number[][] | null; covariance_method: string | null; frame: string; r_km: number[]; v_km_s: number[] }
export interface Assessment {
  assessment_id: string; created_utc: string; model_version: string; outcome: string; summary: string; sha256: string; stale: boolean; reviews: Review[]; level: string; goal: string; response_risk: string; response_needed: boolean; suggested: string | null;
  encounter: { source_id: string; provenance: string; tca_utc: string; seconds_to_tca: number; primary: Body; secondary: Body; provider_pc: number | null; hard_body_radius_km: number | null;
    hard_body_radius_source: string | null; data_age_h: number | null; notes: string[] };
  no_action: { miss_km: number; pc: number | null; risk: { status: string; method?: string | null; reason?: string; checks?: Check[]; warnings?: string[]; assumptions?: string[] } };
  wait: { hours: number; assumed_miss_km: number; sigma_factor: number; pc_now: number | null; pc_then: number | null; text: string; assumption: string } | null;
  envelope: { times_s: number[]; sizes_m_s: number[]; cells: Cell[]; directions: string[]; note: string };
  counts: { tried: number; worked: number; failed_by: Record<string, number> };
  window: { found: boolean; last_burn_s?: number; last_burn_utc?: string; resolution_s?: number; decision_by_s?: number; decision_by_utc?: string; earliest_burn_s?: number; time_left_to_decide_s?: number;
    last_robust_s?: number | null; robust?: Deadline | null; meaning?: string; steps?: { step: string; latest_start_s: number; latest_start_utc: string; minutes: number }[] };
  candidates: Candidate[]; secondary: { available: boolean; objects: number; note: string; description?: string } | null; missing: string[];
  spacecraft: { name: string; wet_mass_kg: number; usable_propellant_kg: number; thrust_n: number; isp_s: number; provenance: string } | null; latency: Record<string, number | string>;
  execution_error: Record<string, number | string>; policy: Record<string, { value: number; source: string; purpose: string }>;
  search: { method: string; evaluations: number; seed: number; runtime_s: number; global_optimum: boolean }; force_model: string; disclaimer: string }
export interface Options {
  spacecraft: { id: string; name: string; wet_mass_kg: number; dry_mass_kg: number; thrust_n: number; isp_s: number; usable_propellant_kg: number; provenance: string }[];
  latency: Record<string, number | string>; execution: Record<string, number | string>; policy: Record<string, { value: number; source: string; purpose: string }>; scenario_limits: Record<string, [number, number]> }
export interface ListRow { assessment_id: string; created_utc: string; outcome: string; provenance: string; primary: string; secondary: string; tca_utc: string; stale: boolean; reviewed: boolean }

export const OUTCOME: Record<string, { title: string; tone: "ok" | "warn" | "bad" | "info"; next: string }> = {
  ROBUSTLY_FEASIBLE: { title: "A response passed the tested model", tone: "ok", next: "Compare the responses below, then record your decision. This is a model result, not a flight clearance." },
  NOMINALLY_FEASIBLE: { title: "A response passed as calculated, but not with errors", tone: "warn", next: "Get the missing information, or look for a larger burn with more margin." },
  INDETERMINATE: { title: "Not enough information to say", tone: "warn", next: "Add the missing information listed here." },
  INSUFFICIENT_INFORMATION: { title: "Not enough information to judge the risk", tone: "warn", next: "Ask for a conjunction message with uncertainty data (a CDM)." },
  NO_FEASIBLE_RESPONSE: { title: "No feasible response found in this search", tone: "bad", next: "See why below. The search is limited, so this does not prove that none exists." },
  NO_RESPONSE_NEEDED: { title: "The risk is below the level that calls for a response", tone: "ok", next: "Keep watching. New data can change this." },
};
export const STATUS: Record<CandidateStatus, { text: string; chip: string }> = {
  ROBUSTLY_FEASIBLE: { text: "Robust in the tested model", chip: "pass" }, NOMINALLY_FEASIBLE: { text: "Passes as calculated only", chip: "warn" }, NOT_FEASIBLE: { text: "Fails a check", chip: "fail" }, INDETERMINATE: { text: "Cannot be decided", chip: "info" },
};
export const LEVEL: Record<string, string> = { ACT: "High: calls for a response", WATCH: "Raised: keep watching", LOW: "Low", UNKNOWN: "Cannot be calculated" };
export const SOURCE: Record<string, { tag: string; text: string }> = {
  synthetic_scenario: { tag: "MADE-UP EXAMPLE", text: "A practice encounter. Not a real satellite or warning." },
  provider_conjunction_message: { tag: "CDM PROVIDED · SOURCE NOT VERIFIED", text: "From the message you provided. VYOMA checked its form, not who wrote it." },
  propagated_estimate: { tag: "ESTIMATE FROM PUBLIC ORBITS", text: "Positions calculated from published orbits, not measured." },
};
export const WHY_NOT: Record<string, { group: "late" | "craft" | "goal"; text: string }> = {
  too_late: { group: "late", text: "Too soon to prepare, or too close to the encounter" }, no_engine: { group: "craft", text: "The engine cannot do this" }, propellant: { group: "craft", text: "Not enough propellant" },
  burn_limit: { group: "craft", text: "The burn would be too long or too large" }, orbit_limit: { group: "craft", text: "The orbit would change too much" }, goal_not_met: { group: "goal", text: "The objects would still pass too close" },
};
/** A length of time in words a person would use. */
export function span(seconds: number): string {
  const s = Math.abs(seconds);
  if (s < 90) return `${Math.round(s)} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}
export const before = (t: number) => `${span(t)} before`;
export const km = (v: number) => (v < 1 ? `${Math.round(v * 1000)} m` : `${v.toFixed(v < 10 ? 2 : 1)} km`);
/** A probability as "1 in N": easier to compare than powers of ten. */
export function chance(p: number | null | undefined): string {
  if (p == null) return "not known";
  if (p < 1e-9) return "less than 1 in a billion";
  const n = 1 / p, mag = 10 ** Math.max(0, Math.floor(Math.log10(n)) - 1);
  return `1 in ${(Math.round(n / mag) * mag).toLocaleString("en-US")}`;
}
export const push = (v: number) => (v < 0.1 ? `${(v * 1000).toFixed(v < 0.01 ? 1 : 0)} mm/s` : `${v.toFixed(2)} m/s`);
export const utc = (iso: string) => `${iso.slice(0, 16).replace("T", " ")} UTC`;
