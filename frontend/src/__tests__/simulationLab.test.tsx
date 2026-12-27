import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SimulationLab } from "../pages/SimulationLab/SimulationLab";
import { extent, geometry } from "../pages/SimulationLab/LabScene";
import { burn, odds, years, type LabResult, type Strategy } from "../pages/SimulationLab/types";

const strategy = (id: string, extra: Partial<Strategy> = {}): Strategy => ({ id, name: id, maturity: "operational", source: null, outcome: "meets_target", reasons: [], pc: 1e-7, miss_km: 0.8, delta_v_m_s: 0.01, propellant_g: 1, propellant_left_kg: 1, energy_wh: 0, action_h: 0.1,
  start_h: 0.5, direction: "+T", delta_a_km: 0, displacement_rtn_m: [0, -800, 0], intervals_h: [[0.5, 0.6]], secondary: null, separation_km: [0, 0.8], detail: {}, ...extra });
const params = { warning_h: 6, mass_kg: 250, propellant_kg: 2, debris_diameter_m: 0.1, altitude_km: 550, crossing_angle_deg: 90, debris_mass_kg: 0.5, target_pc: 1e-6, reaction_h: 0.5, threats_per_year: 6, array_w: 2000, battery_wh: 1000, bus_w: 300,
  area_min_m2: 1, area_nominal_m2: 4, area_max_m2: 10, density_factor: 1, bumper_mm: 1, spacing_mm: 50, wall_mm: 2, thrusters: ["chemical"], abep: false, long_eclipse: false, miss_rtn_m: [20, 40, 0], sigma_sat_rtn_m: [20, 100, 20], sigma_debris_rtn_m: [50, 400, 50] } as any;
const result = (over: Partial<LabResult> = {}): LabResult => ({ scenario: "A", params, tracked: true, epoch_utc: "2026-12-22T00:00:00Z", assumptions: ["All hypothetical."], seconds: 1, strategies: [strategy("chemical"), strategy("ducking", { outcome: "reduces_risk", displacement_rtn_m: [0, 0, 0], separation_km: undefined })],
  baseline: { pc: 4e-5, miss_km: 0.035, tca_h: 6, relative_speed_km_s: 10.7, debris_offset_rtn_m: [20, 40, 0], relative_velocity_rtn_km_s: [0, -7.6, 7.6], period_min: 95 },
  selection: { verdict: "strategy_found", chosen: "chemical", ranking: [{ id: "chemical", name: "chemical", cost: 0.7, parts: { risk: 0.7, propellant: 0, energy: 0, disruption: 0, orbit_change: 0 }, pareto: true }], why: ["It costs least."] },
  replay: { t_h: [0, 6], sat_km: [[7000, 0, 0], [0, 7000, 0]], deb_km: [[7000, 0, 0], [0, 7000, 0]], grid_h: [0, 6], path_h: [0, 6], path_km: [[7000, 0, 0], [0, 7000, 0]], sun_unit: [1, 0, 0], eclipses_h: [] }, lifetime: [], ...over });
const limits = Object.fromEntries(Object.entries(params).filter(([, v]) => typeof v === "number").map(([k, v]) => [k, [(v as number) / 100, (v as number) * 100]]));
const config = { scenarios: [{ id: "A", title: "First", question: "Q?", params }, { id: "C", title: "Late", question: "Too late?", params }], limits, thrusters: { chemical: { name: "Chemical", thrust_n: 10, isp_s: 220, power_w: null, status: "operational", source: "x", basis: "b" } }, others: {}, sources: {},
  weights: { risk: 1, propellant: 1, energy: 1, disruption: 1, orbit_change: 1 }, trackable_m: 0.05 };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const serve = (run: (body: any) => { status?: number; body: unknown }) => {
  const posts: any[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (!String(url).endsWith("/run")) return { ok: true, status: 200, json: async () => config };
    posts.push(JSON.parse(String(init?.body)));
    const r = run(posts[posts.length - 1]);
    return { ok: !r.status, status: r.status ?? 200, json: async () => r.body };
  }));
  return posts;
};
const open = () => render(<MemoryRouter><SimulationLab /></MemoryRouter>);

describe("AEGIS laboratory", () => {
  it("runs a scenario, shows the choice, and re-runs only on request", async () => {
    const posts = serve(() => ({ body: result() }));
    open();
    await screen.findByText("Recommended");
    expect(screen.getByText(/HYPOTHETICAL/)).toBeTruthy();
    expect(posts).toHaveLength(1);
    fireEvent.change(screen.getByLabelText(/Spacecraft mass/), { target: { value: "500" } });
    expect(screen.getByText(/results are from the previous run/)).toBeTruthy();
    expect(posts).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1].params.mass_kg).toBe(500);
  });
  it("says plainly when nothing works", async () => {
    serve(() => ({ body: result({ strategies: [strategy("ducking", { name: "Ducking", outcome: "reduces_risk" })], selection: { verdict: "no_feasible_mitigation", chosen: null, best_partial: "ducking", ranking: [], why: ["No available strategy brings the risk below the target."] } }) }));
    open();
    expect(await screen.findByText("No feasible mitigation")).toBeTruthy();
    expect(screen.getByText("Ducking is the best that can be done")).toBeTruthy();
    expect(screen.queryByText("Recommended")).toBeNull();
  });
  it("shows the server's reason when an experiment is refused", async () => {
    serve(() => ({ status: 422, body: { detail: "This experiment cannot be simulated: it re-enters" } }));
    open();
    expect((await screen.findByRole("alert")).textContent).toContain("re-enters");
  });
  it("draws the miss distance the server reports", () => {
    const g = geometry(result(), null), r = [20, 40, 0], v = [0, -7.6, 7.6], k = (r[1] * v[1]) / (2 * 7.6 ** 2);
    expect(g.sat.distanceTo(g.near)).toBeCloseTo(Math.hypot(r[0], r[1] - k * v[1], -k * v[2]), 6);
    expect(extent(result(), [strategy("x"), null])).toBeCloseTo(760);
  });
  it("words numbers for people", () => {
    expect([odds(4.07e-5), odds(7e-7), odds(1e-20), odds(null)]).toEqual(["1 in 24,600", "1 in 1.4 million", "practically zero", "—"]);
    expect([years(0.01), years(11.46), years(300)]).toEqual(["4 days", "11.5 years", "over 50 years"]);
    const b = burn(250, 1, 0.1, 10, 220); // m = dv M / ve for a small burn
    expect(b.need_kg).toBeCloseTo(250 / (220 * 9.80665), 3);
    expect(b.enough).toBe(false);
    expect(b.seconds).toBeCloseTo(25, 1);
  });
});
