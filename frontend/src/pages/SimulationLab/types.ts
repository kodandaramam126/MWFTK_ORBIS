import type { Vec3 } from "../../types/mission";

export type Outcome = "meets_target" | "reduces_risk" | "no_benefit" | "not_possible" | "concept_only" | "survives_impact";
export interface Strategy {
  id: string; name: string; maturity: "operational" | "demonstrated" | "experimental" | "concept"; source: string | null; outcome: Outcome; reasons: string[];
  pc: number | null; miss_km: number | null; delta_v_m_s: number; propellant_g: number; propellant_left_kg: number | null; energy_wh: number; action_h: number;
  start_h: number | null; direction: string | null; delta_a_km: number; displacement_rtn_m: Vec3; intervals_h: [number, number][];
  secondary: { nearest_km: number | null; at_h: number | null; new: number } | null; separation_km?: number[];
  battery?: { start_h: number; step_h: number; soc: number[] }; detail: Record<string, any>;
}
export interface Params { [k: string]: any; miss_rtn_m: Vec3; sigma_sat_rtn_m: Vec3; sigma_debris_rtn_m: Vec3; thrusters: string[] }
export interface Ranked { id: string; name: string; cost: number; parts: Record<string, number>; pareto: boolean }
export interface LabResult {
  scenario: string; params: Params; tracked: boolean; epoch_utc: string; strategies: Strategy[]; assumptions: string[]; seconds: number;
  baseline: { pc: number; miss_km: number; tca_h: number; relative_speed_km_s: number; debris_offset_rtn_m: Vec3; relative_velocity_rtn_km_s: Vec3; period_min: number };
  selection: { verdict: "strategy_found" | "no_feasible_mitigation" | "no_action_needed" | "protected"; chosen: string | null; best_partial?: string | null; ranking: Ranked[]; why: string[] };
  replay: { t_h: number[]; sat_km: Vec3[]; deb_km: Vec3[]; grid_h: number[]; path_h: number[]; path_km: Vec3[]; sun_unit: Vec3; eclipses_h: [number, number][] };
  lifetime: { id: string; name: string; years: number; avoidance_kg_per_year: number; drag_makeup_kg_per_year: number }[];
}
export interface LabConfig {
  scenarios: { id: string; title: string; question: string; params: Params }[]; limits: Record<string, [number, number]>;
  thrusters: Record<string, { name: string; thrust_n: number; isp_s: number; power_w: number | null; status: string; source: string; basis: string }>;
  others: Record<string, { name: string; status: string; source: string | null }>; sources: Record<string, { title: string; url: string }>; weights: Record<string, number>; trackable_m: number; craft: Record<string, any>;
}

export const OUTCOMES: Record<Outcome, { label: string; tone: "good" | "warn" | "bad" | "info" }> = {
  meets_target: { label: "✓ Meets the target", tone: "good" }, survives_impact: { label: "✓ Survives the impact", tone: "good" }, reduces_risk: { label: "◐ Helps, not enough", tone: "warn" },
  no_benefit: { label: "– No real benefit", tone: "bad" }, not_possible: { label: "✕ Not possible", tone: "bad" }, concept_only: { label: "◇ Concept only", tone: "info" },
};
export const PARTS: { key: string; label: string; hint: string; color: string }[] = [
  { key: "risk", label: "Remaining risk", hint: "share of the allowed risk that remains", color: "#338ced" }, { key: "propellant", label: "Propellant", hint: "share of the tank per year, out and back", color: "#e76624" },
  { key: "energy", label: "Electrical energy", hint: "share of the usable battery", color: "#00a888" }, { key: "disruption", label: "Interruption", hint: "hours of interrupted work", color: "#d28e05" },
  { key: "orbit_change", label: "Orbit change", hint: "kilometres of altitude shift", color: "#e24d8b" },
];

const nice = (x: number, d: number) => x.toLocaleString("en-US", { maximumFractionDigits: d });
/** "1 in 24,600": easier to grasp than 4.07e-5. */
export function odds(p: number | null): string {
  if (p == null) return "—";
  if (p < 1e-12) return "practically zero";
  const n = 1 / p, k = 10 ** (Math.floor(Math.log10(n)) - 2);
  return n >= 1e9 ? `1 in ${nice(n / 1e9, n < 1e10 ? 1 : 0)} billion` : n >= 1e6 ? `1 in ${nice(n / 1e6, n < 1e7 ? 1 : 0)} million` : `1 in ${nice(Math.round(n / k) * k, 0)}`;
}
export const metres = (km: number | null) => (km == null ? "—" : km < 10 ? `${nice(km * 1000, 0)} m` : `${nice(km, 1)} km`);
export const grams = (g: number) => (g === 0 ? "0" : g < 0.01 ? "< 0.01 g" : g < 1000 ? `${nice(g, g < 10 ? 2 : 0)} g` : `${nice(g / 1000, 2)} kg`);
export const duration = (s: number) => (s <= 0 ? "—" : s < 1 ? "< 1 s" : s < 120 ? `${nice(s, s < 10 ? 1 : 0)} s` : s < 7200 ? `${nice(s / 60, 0)} min` : `${nice(s / 3600, 1)} h`);
export const years = (y: number) => (y > 50 ? "over 50 years" : y >= 1 ? `${nice(y, 1)} years` : y * 365 >= 1 ? `${nice(y * 365, 0)} days` : "under a day");
export const speed = (v: number) => (v === 0 ? "0" : v < 1 ? `${nice(v * 1000, v < 0.01 ? 2 : 1)} mm/s` : `${nice(v, 2)} m/s`);

/** Propulsion bench: the rocket equation, and the time at constant thrust. */
export function burn(mass: number, dv: number, tank: number, thrust: number, isp: number) {
  const ve = isp * 9.80665, need = mass * (1 - Math.exp(-dv / ve)), flow = thrust / ve;
  return { need_kg: need, seconds: need / flow, accel: thrust / mass, left_kg: tank - need, enough: need <= tank };
}

export interface Timing { epochs: { hours: number; sigma_height_m: number; sigma_along_m: number; alarm_chance: number; dv_if_act_mm_s: number; dv_expected_mm_s: number }[]; pc_now: number; still_needed: number; advice_now: "act" | "wait"; cost_act_mm_s: number | null; cost_wait_mm_s: number; adaptive: { acts_at: number[]; never: number; dv_mean_mm_s: number } }
export interface Lifetime { alerts: number; station_keeping_m_s_year: number; disposal_m_s: number; tank_m_s: number; policies: { id: string; name: string; manoeuvres_per_year: number; unneeded_share: number; dv_per_year_m_s: number; dv_error_m_s: number; risk_per_year: number; years: number }[] }
export interface Recovery { id: string; name: string; avoidance_g: number; tca_h: number; options: { id: "stop" | "return"; propellant_g: number; done_h: number; t_h: number[]; offset_m: number[]; final_offset_m: number; largest_offset_m: number }[] }
type Rows = (number | null)[][];
export interface Cloud {
  params: Record<string, any>; period_s: number; times_s: number[]; ring_s: number | null; shell_s: number | null;
  event: { energy_j_g: number | null; catastrophic: boolean; predicted_fragments: number; simulated: number; sampled: boolean; median_dv_m_s: number };
  stats: { t_s: number; in_orbit: number; along_deg: number | null; plane_deg: number | null; crossing: number; passes_1km_year: number }[];
  fragments: { size_m: number[]; aom: number[]; i: number[]; a: Rows; e: Rows; raan: Rows; argp: Rows; M: Rows };
}
export interface Reentry { params: Record<string, number>; limit_years: number; curves: { factor: number; lifetime_days: number | null; t_days: number[]; alt_km: number[] }[] }
export interface Cascade { params: Record<string, number>; first_year_collisions: number; lethal_share: number; fall_years: { intact: number; fragment: number }; runs: { id: string; name: string; rows: number[][] }[] }

/** Speed at which two objects of equal speed meet when their paths cross at this angle. */
export const crossing = (kms: number, deg: number) => ({ kms: 2 * kms * Math.sin((deg * Math.PI) / 360) });
export const circular = (altKm: number) => { const r = 6378.137 + altKm; return { kms: Math.sqrt(398600.4418 / r), minutes: (2 * Math.PI * Math.sqrt(r ** 3 / 398600.4418)) / 60 }; };

export interface HallRun { amps: number; beam_amps: number; ion_speed_m_s: number; thrust_n: number; flow_mg_s: number; isp_s: number; efficiency: number; ions_per_s: number }
export interface HallModel { thrust_n: number; power_w: number; isp_s: number; volts: number; check: HallRun; cathode_flow: number; constants: { current_utilization: number; voltage_utilization: number; mass_utilization: number; thrust_correction: number }; gases: Record<string, { u: number; ev: number }> }
export interface Spacecraft { name: string; sizing: Record<string, number>; budget: { total_kg: number; groups: Record<string, number>; margin_share: number }; hall: HallModel; source: { title: string; url: string }; parts: { id: string; name: string; group: string; mass_kg: number; maturity: string; does: string; why: string }[] }
/** Hall thruster from power and voltage: the formulas of spacecraft.py (JPL textbook), with the constants the server sends. */
export function hall(m: HallModel, watts: number, volts: number, gas: string): HallRun {
  const E = 1.602176634e-19, M = m.gases[gas].u * 1.66053907e-27, c = m.constants, amps = watts / volts, beam = c.current_utilization * amps, v = Math.sqrt((2 * E * c.voltage_utilization * volts) / M);
  const thrust = (c.thrust_correction * beam * M * v) / E, flow = (beam * M) / E / c.mass_utilization / (1 - m.cathode_flow);
  return { amps, beam_amps: beam, ion_speed_m_s: v, thrust_n: thrust, flow_mg_s: flow * 1e6, isp_s: thrust / (flow * 9.80665), efficiency: thrust ** 2 / (2 * flow * watts), ions_per_s: beam / E };
}

export interface LaunchRow { t: number; h_km: number; down_km: number; v_m_s: number; air_m_s: number; vr_m_s: number; pitch_deg: number; thrust_kn: number; drag_kn: number; q_kpa: number; mach: number; g: number; mass_kg: number; stage: number; fairing: boolean }
export interface Survival { part: string; why: string; load: number; limit: number; unit: string; basis: string; times: number; survives: boolean }
export interface LaunchStudy {
  site: { name: string; lat_deg: number; azimuth_deg: number }; inclination_deg: number; orbit_km: number; liftoff_kg: number; peak_g: number; vtm_delta_v_m_s: number; rows: LaunchRow[]; events: { id: string; name: string; t: number; say: string; h_km: number; v_m_s: number }[];
  final: { h_km: number; v_m_s: number; circular_m_s: number }; rocket_survival: Survival[]; comparison: { flight: string; events: { name: string; t: number; isro_km: number; model_km: number; fitted: boolean }[]; estimated: string[]; source: { title: string; url: string } };
  raise: { from_km: number; to_km: number; days: number; xenon_kg: number; sunlit: number; drag_mn: number; rows: [number, number][] };
  sling: { g: number; speed_m_s: number; radius_m: number; survival: Survival[]; tolerates_g: number; radius_needed_km: number; wall_mass_share: number; saved_share: number; peak_q_kpa: number; nose_kelvin: number; release: { left_m_s: number }; canister: { xenon_kg: number; diameter_m: number; wall_mm: number; shell_kg: number }; source: { title: string; url: string } };
  steadiness: { max_q_kpa: number; nozzle_deg: number; nozzle_limit_deg: number; gravity_torque_mn_m: number; air_torque_mn_m: number; wheel_torque_mn_m: number; momentum_per_orbit: number; wheel_momentum: number };
}
export interface Audit { generated_utc: string; rows: { area: string; what: string; ours: number; reference: number; unit: string; error: number; relative: boolean; ok: boolean; kind: string; source: string; url: string | null }[]; gaps: { topic: string; what: string; effect: string }[] }
export interface SlingRow { t: number; h_km: number; down_km: number; v_m_s: number; air_m_s: number; pitch_deg: number; thrust_kn: number; drag_kn: number; q_kpa: number; mach: number; g: number; mass_kg: number }
export interface SlingStudy {
  site: { name: string; lat_deg: number; lon_deg: number; height_m: number; azimuth_deg: number }; angle_deg: number; spin_s: number; omega: number; arm_m: number; counter_m: number; tunnel_m: number; mass_kg: number; shell_kg: number; cargo_kg: number;
  machine: { rpm: number; turns_per_s: number; g: number; pull_tonnes: number; arm_kg: number; arm_root_m2: number; arm_tip_m2: number; counterweight_kg: number; counter_release_kg: number; counter_release_gj: number; energy_gj: number; energy_mwh: number; power_mw: number; tunnel_ms: number; turn_in_tunnel_deg: number; timing_us: number; tank_mpa: number };
  stand: { air_on_lid_tonnes: number; skin_mm: number; steel_tonnes: number; storm_m_s: number; storm_tonnes: number; tipping_safety: number };
  cargo: { xenon_kg: number; diameter_m: number; wall_mm: number; shell_kg: number; count: number; xenon_total_kg: number; satellite_refills: number }; breaking: { part: string; why: string; g: number; t: number; after_s: number; rpm: number }[];
  marks: { shell: number; on1: number; out1: number; sep1: number; on2: number; out2: number }; rows: SlingRow[]; events: { id: string; name: string; t: number; say: string }[]; peak_q_kpa: number; coast_loss_m_s: number; propellant_left_kg: number; propellant_kg: number; rocket_propellant_kg: number; delta_v_m_s: number;
  final: { h_km: number; v_m_s: number; circular_m_s: number }; published: { source: { title: string; url: string } }; assumed: string[];
}
export interface VeilCase { name: string; real: boolean; h_km: number; speed_km_s: number; miss_m: number; nudged: { name: string; mass_kg: number; area_m2: number }; other: { name: string; mass_kg: number }; source?: { title: string; url: string }; assumed: string }
export interface VeilStudy {
  params: { case: string; xenon_kg: number; distance_m: number; angle_deg: number; hours: number; sigma_m: number }; case: VeilCase; speed_m_s: number; jet_m_s: number; gas_g_m2: number; dv_mm_s: number; along_mm_s: number; touched_g: number; moved_rtn_m: [number, number, number]; orbit_m_s: number; meet_deg: number;
  jet: { k: number; open_s: number; speed_m_s: number; lead: number }; gap_before_m: number; gap_after_m: number; gap_low_m: number; gap_high_m: number; shift_m: number; head_on_share: number; missed_share: number; curve: { h: number; low: number; mid: number; high: number }[]; distance_curve: { m: number; mm_s: number }[];
  aegis: { kick_m_s: number; force_n: number; load_g: number; undo_g: number; undo_h: number; climb_m_s: number; climb_kg: number; climb_days: number; sigmas: number; throat_cm2: number; open_ms: number; flight_s: number };
  object: { ms: number; pressure_pa: number; force_n: number; heat_j_m2: number; warm_k: number; atom_ev: number; ionise_ev: number }; plasma_alone_mm_s: number; saves: { per_tank: number; per_sling: number }; prevented: { kg: number; over_10cm: number; over_1cm: number }; sources: Record<string, { title: string; url: string }>; assumed: string[];
}

export interface Layer { id: string; name: string; when: string; does: string; with: string; status: string; source: { title: string; url: string }; moves_m: number | null; note?: string }
export interface MantaDesign { name: string; sizing: Record<string, number>; parts: Spacecraft["parts"]; budget: Spacecraft["budget"]; layers: Layer[]; late: { m: number; rows: { min: number; possible: boolean; fuel_g?: number }[] }[]; sources: Record<string, { title: string; url: string }>; wind_table: { rays: number }; hall: { thrust_n: number }; jump: { thrust_n: number; count: number };
  warnings: { events: number; warnings: number; within_5_deg: number; speed_km_s: number; arrival_deg: Record<string, number>; errors: { h: number; up_m: number; along_m: number; side_m: number }[]; alarms: { h: number; alarms: number; real_in_the_end: number; still_real: number }[]; age: { median_h: number; between_updates_h: number; within_1h: number; within_6h: number }; own: { up_m: number; along_m: number; side_m: number };
    blind: { events: number; needed: number; rows: { h: number; jumps: number; needless: number; held: number; missed: number; no_plan: number; median_m: number }[] }; threats: { count: number; total: Record<string, number>; safe_without_moving: Record<string, number>; jump_m: Record<string, number>; jump_box_max_m: number; jumps: number[] } } }
export interface JumpPlan { possible: boolean; dv_m_s: number; burn_s: number; fuel_g: number; start_s: number; return_s: number; back_m: number; farthest_m?: number; needs_s?: number }
export interface Futures { params: Record<string, any>; count: number; sigma_up_m: number; sigma_side_m: number; nothing: number; stay: number; box: number; box_jump: number | null; turn_deg: number; turn_s: number; own_up_m: number; debris_up_m: number; best_m: number | null; best_hits: number | null; jump: JumpPlan | null; path: { t: number; up: number; ahead: number }[] | null; tries: { d: number; hits: number }[]; show: [number, number][][]; limit: number }
export interface AirResult { density: number; drag_mn: number; lift_mn: number; torque_mn_m: number; seen_m2: number; cd: number; fall_m_day: number; xenon_g_day: number; aegis01_drag_mn: number; speed_m_s: number; shift_day_m: number; rays: number }
