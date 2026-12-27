import { pace, toSlider, toTime } from "../pages/SimulationLab/Sling";
import { armAngle, armSpeed, GROUND, place, standing } from "../pages/SimulationLab/SlingScene";
import { LAUNCH_DAY, skyTurn, sunAt, useZoom, ZoomButtons } from "../pages/SimulationLab/Space";
import { FLYBY, guideView, moment, paths, SHOW, veilDensity } from "../pages/SimulationLab/VeilScene";
import { oneIn } from "../pages/SimulationLab/Manta";
import { T, trialPlace } from "../pages/SimulationLab/MantaScene";
import { turnWings, type Craft } from "../pages/SimulationLab/craft";
import type { Futures, SlingStudy, VeilStudy } from "../pages/SimulationLab/types";
import * as THREE from "three";
import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SimulationLab } from "../pages/SimulationLab/SimulationLab";
import { extent, geometry } from "../pages/SimulationLab/LabScene";
import { position } from "../pages/SimulationLab/CloudScene";
import { stateAt } from "../pages/SimulationLab/LaunchScene";
import { overPlace } from "../pages/SimulationLab/SpacecraftScene";
import { burn, circular, crossing, hall, odds, years, type LabResult, type Strategy } from "../pages/SimulationLab/types";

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
  weights: { risk: 1, propellant: 1, energy: 1, disruption: 1, orbit_change: 1 }, trackable_m: 0.05, craft: { altitude_km: 550, mass_kg: 250, propellant_kg: 5, battery_wh: 1200, thrusters: ["chemical", "hall"] } };
beforeEach(() => window.history.replaceState({}, "", "/simulation-lab?scenario=A"));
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
  it("asks for approval before the mission's manoeuvre happens", async () => {
    window.history.replaceState({}, "", "/simulation-lab?view=mission");
    const hall = strategy("hall", { detail: { thrusting_s: 10 } }), chem = strategy("chemical", { name: "Chemical", detail: { thrusting_s: 1 } });
    const posts = serve(() => ({ body: result({ strategies: [chem, hall] }) }));
    open();
    await screen.findByText("A fragment is coming");
    expect(posts[0].params).toMatchObject({ warning_h: 24, propellant_kg: 5, battery_wh: 1200 });
    fireEvent.click(screen.getByRole("button", { name: /Back to work/ }));
    expect(screen.getByText(/First approve a manoeuvre/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /6The encounter/ }));
    expect(screen.getByText(/Waiting for your approval/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve simulated manoeuvre" }));
    expect(screen.queryByText(/Waiting for your approval/)).toBeNull();
    expect(screen.getByText(/what would have happened without you/)).toBeTruthy();
  });
  it("places a fragment where its orbital elements say", () => {
    const [a, e] = [7000, 0.1], d = (p: number[]) => Math.hypot(...p), period = 2 * Math.PI * Math.sqrt(a ** 3 / 398600.4418);
    expect(d(position(a, e, 1, 2, 3, 0, 0))).toBeCloseTo(a * (1 - e), 6); // perigee
    expect(d(position(a, e, 1, 2, 3, Math.PI, 0))).toBeCloseTo(a * (1 + e), 6); // apogee
    const x = position(a, e, 1, 2, 3, 0.7, 0), y = position(a, e, 1, 2, 3, 0.7, period);
    x.forEach((v, i) => expect(y[i]).toBeCloseTo(v, 5));
    expect(position(a, 0, Math.PI / 2, 0, Math.PI / 2, 0, 0)[2]).toBeCloseTo(a, 6); // a polar orbit passes over the pole
  });
  it("gives the orbital speeds and meeting speeds of the project brief", () => {
    for (const [h, v, m] of [[200, 7.78, 88.5], [400, 7.67, 92.6], [550, 7.59, 95.6], [800, 7.45, 100.9], [2000, 6.9, 127.2]]) { expect(circular(h).kms).toBeCloseTo(v, 1); expect(circular(h).minutes).toBeCloseTo(m, 0); }
    expect([crossing(7.5, 0).kms, crossing(7.5, 60).kms, crossing(7.5, 180).kms].map((x) => +x.toFixed(6))).toEqual([0, 7.5, 15]);
  });
  it("runs the engine like the server does", () => {
    const m = { thrust_n: 0.1, power_w: 1470, isp_s: 1500, volts: 229.2, check: {} as any, cathode_flow: 0.06, constants: { current_utilization: 0.7, voltage_utilization: 0.95, mass_utilization: 0.95, thrust_correction: 0.915 }, gases: { xenon: { u: 131.293, ev: 12.13 }, argon: { u: 39.948, ev: 15.76 } } };
    const spt = hall(m, 1350, 300, "xenon"); // JPL: 80 mN, 1600 s
    expect(spt.thrust_n).toBeCloseTo(0.0803, 4); expect(spt.isp_s).toBeCloseTo(1705.3, 0);
    expect(hall(m, 1470, 229.196, "xenon").thrust_n).toBeCloseTo(0.1, 4);
    expect(hall(m, 1470, 300, "argon").isp_s).toBeGreaterThan(spt.isp_s);
  });
  it("puts the launch site under the rocket, flying south-east", () => {
    const q = overPlace(13.72, 80.23, 135), f = (13.72 * Math.PI) / 180, l = (80.23 * Math.PI) / 180, site = new THREE.Vector3(Math.cos(f) * Math.cos(l), Math.sin(f), -Math.cos(f) * Math.sin(l));
    expect(site.clone().applyQuaternion(q).y).toBeCloseTo(1, 6);
    const pole = new THREE.Vector3(0, 1, 0).applyQuaternion(q); // heading 135: north is behind
    expect(pole.x).toBeLessThan(0);
  });
  it("continues the flight on its orbit after the last calculated moment", () => {
    const row = (t: number, h: number, stage: number) => ({ t, h_km: h, down_km: t, v_m_s: 7640, air_m_s: 7300, vr_m_s: 0, pitch_deg: 0, thrust_kn: 0, drag_kn: 0, q_kpa: 0, mach: 0, g: 0, mass_kg: 1000 - t, stage, fairing: false }), s = { rows: [row(0, 0, 0), row(10, 20, 1), row(20, 450, 2)] } as any;
    expect(stateAt(s, 5).h_km).toBeCloseTo(10); expect(stateAt(s, 5).mass_kg).toBe(1000); // a stage change is a jump, not a ramp
    const later = stateAt(s, 120); expect(later.h_km).toBe(450); expect((later.down_km - 20) / 100).toBeCloseTo((7640 / (1 + 450 / 6378.137) - 319) / 1000, 6);
  });
});

describe("sling launch", () => {
  const s = { spin_s: 3600, omega: 44.44, arm_m: 50, breaking: [{ t: -3553 }], marks: { shell: 48.5, on1: 56.5, out1: 169, sep1: 172, on2: 281, out2: 453 } } as unknown as SlingStudy;
  it("gives every moment one place on the slider", () => {
    for (const t of [-3600, -1800, -4.1, -3, -0.05, 0.01, 2, 5.9, 6.1, 200, 540]) expect(toTime(s, toSlider(s, t))).toBeCloseTo(t, 4);
  });
  it("slows down for the release and never stands still", () => {
    for (let t = -3600; t < 540; t += 0.37) expect(pace(s, t, false)).toBeGreaterThan(0);
    expect(pace(s, 0.001, false)).toBeLessThan(0.01);
    expect(pace(s, -1800, false)).toBe(150);
  });
  it("points the arm at the exit at the release, at full speed", () => {
    expect(armAngle(s, 0)).toBeCloseTo(0);
    expect(armAngle(s, 0.001) - armAngle(s, -0.001)).toBeCloseTo(0.002 * 44.44, 5);
    expect(armSpeed(s, -1800)).toBeCloseTo(44.44 * Math.SQRT1_2, 5);
  });
});

describe("the upright wheel", () => {
  const s = { spin_s: 3600, omega: 44.44, arm_m: 50, angle_deg: 45, rows: [{ t: 0, h_km: 0.1, down_km: 0, v_m_s: 2222, air_m_s: 2222 }, { t: 0.05, h_km: 0.1 + 0.0785674, down_km: 0.0785674, v_m_s: 2222, air_m_s: 2222 }] } as unknown as SlingStudy;
  it("lets go below the axle, throws upwards at the release angle, and never touches the ground", () => {
    const a = place(s, 0, new THREE.Vector3()), b = place(s, 0.01, new THREE.Vector3()), before = place(s, -0.0001, new THREE.Vector3());
    expect(a.x).toBeCloseTo(35.36, 1); expect(a.y).toBeCloseTo(-35.36, 1); expect(a.z).toBe(0);
    expect(b.sub(a).normalize().y).toBeCloseTo(Math.SQRT1_2, 3); expect(a.clone().sub(before).normalize().y).toBeCloseTo(Math.SQRT1_2, 2); // the throw continues the turn
    for (let t = -2; t < 0; t += 0.003) expect(place(s, t, new THREE.Vector3()).y).toBeGreaterThan(GROUND + 5);
  });
  it("turns the lying model upright, roof towards the viewer", () => { const up = new THREE.Vector3(0, 1, 0).applyQuaternion(standing(45)); expect(up.z).toBeCloseTo(1, 6); });
});

describe("the sky", () => {
  it("puts the Sun where it is: overhead at noon near 23.4 degrees north in June", () => {
    expect(THREE.MathUtils.radToDeg(Math.asin(sunAt(Date.UTC(2027, 5, 21, 12) / 1000).y))).toBeCloseTo(23.43, 1);
    const sun = sunAt(LAUNCH_DAY).applyQuaternion(skyTurn(overPlace(17.7, 83.3, 90), LAUNCH_DAY)); // seen from the sling at 12:45
    expect(THREE.MathUtils.radToDeg(Math.asin(sun.y))).toBeGreaterThan(50); expect(sun.z).toBeGreaterThan(0.3); // high, in the south
  });
  it("moves with the flight", () => {
    const Z = new THREE.Vector3(0, 0, 1), site = overPlace(17.7, 83.3, 123), at = (down: number, t: number) => skyTurn(new THREE.Quaternion().setFromAxisAngle(Z, down / 6371).multiply(site), LAUNCH_DAY + t);
    expect(THREE.MathUtils.radToDeg(at(0, 0).angleTo(at(3000, 400)))).toBeGreaterThan(25);
  });
});

describe("the lens", () => {
  it("zooms by buttons, within limits, and back", () => {
    let z: { current: number } = { current: 1 };
    const T = () => { z = useZoom(); return <ZoomButtons zoom={z} />; };
    render(<T />);
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" })); expect(z.current).toBeCloseTo(1.4);
    for (let i = 0; i < 20; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom in" })); expect(z.current).toBe(12);
    fireEvent.click(screen.getByRole("button", { name: "Normal size" })); expect(z.current).toBe(1);
  });
});

describe("the xenon veil", () => {
  const v = { params: { distance_m: 200, angle_deg: 90 }, jet: { k: 20, open_s: 0.3, speed_m_s: 308, lead: 1.02 } } as unknown as VeilStudy;
  it("runs its story forwards and shows the passage from the object", () => {
    let last = -Infinity; for (let u = 0; u <= SHOW; u += 0.1) { const t = moment(u).t; expect(t).toBeGreaterThanOrEqual(last); last = t; }
    expect(moment(16.25).t).toBeCloseTo(0, 6); expect(guideView(16.25)).toBe("object"); expect(moment(SHOW).t).toBe(moment(FLYBY).t);
  });
  it("has gas on the path when the object passes, and none long before or after", () => {
    expect(veilDensity(v, 200, 1, 0)).toBe(1); expect(veilDensity(v, 200, 1, -0.5)).toBe(0); expect(veilDensity(v, 200, 1, 0.5)).toBe(0); expect(veilDensity(v, 400, 1, 0.65)).toBeCloseTo(0.25);
  });
  it("points the jet across the path", () => { const { p, j } = paths(v); expect(p.dot(j)).toBeCloseTo(0, 9); expect(p.length()).toBeCloseTo(1, 9); });
});

describe("AEGIS-02 dodges", () => {
  const path = Array.from({ length: 181 }, (_, i) => { const q = (i / 180) * 2 * Math.PI; return { t: (i / 180) * 5730, up: 100 * Math.sin(q), ahead: -200 * (1 - Math.cos(q)) }; });
  const f = { best_m: -100, path, jump: { possible: true, start_s: 5730 / 4, return_s: 5730 } } as unknown as Futures;
  it("jumps down when that is safer, and comes back to its old place", () => {
    expect(trialPlace(f, T.think)).toEqual([0, 0]);
    expect(trialPlace(f, T.jump + 1)[0]).toBeCloseTo(-100, 0); // below its old place when the debris arrives
    const end = trialPlace(f, T.back); expect(end[0]).toBeCloseTo(0, 6); expect(end[1]).toBeCloseTo(0, 6);
    for (let u = 0; u < T.back; u += 0.05) { const a = trialPlace(f, u), b = trialPlace(f, u + 0.05); expect(Math.hypot(b[0] - a[0], b[1] - a[1])).toBeLessThan(12); } // no jumps in the picture
  });
  it("stays put when no jump is needed or possible", () => { expect(trialPlace({ ...f, path: null } as Futures, T.pass)).toEqual([0, 0]); });
  it("turns both wings, and twists them against each other", () => {
    const L = new THREE.Object3D(), R = new THREE.Object3D(); L.name = "wing_L"; R.name = "wing_R";
    turnWings({ wings: [L, R] } as unknown as Craft, 90); expect(L.rotation.z).toBeCloseTo(-Math.PI / 2); expect(R.rotation.z).toBeCloseTo(-Math.PI / 2);
    turnWings({ wings: [L, R] } as unknown as Craft, 0, 10); expect(L.rotation.z).toBeCloseTo(-R.rotation.z);
  });
});

describe("the simple way in", () => {
  it("starts with one story and keeps the experiments one click away", async () => {
    window.history.replaceState({}, "", "/simulation-lab"); serve(() => ({ body: result() })); open();
    expect(await screen.findByText("A satellite that jumps out of the way of space junk")).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Workspaces" }).querySelectorAll("button").length).toBe(6);
    fireEvent.click(screen.getByRole("button", { name: "More experiments" }));
    for (const name of [/Xenon Veil/, /Debris Dynamics/, /Mission AEGIS-01/, /Mitigation Arena/, /When to act/, /Physics checks/]) expect(screen.getByRole("button", { name })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Mitigation Arena/ })); expect(window.location.search).toBe("?view=arena"); expect(screen.getByRole("button", { name: /← More experiments/ })).toBeTruthy();
  });
  it("words chances so that anyone understands them", () => { expect(oneIn(1496, 14_000_605)).toBe("1 in 9,400"); expect(oneIn(5, 14_000_605)).toBe("1 in 2.8 million"); expect(oneIn(0, 14_000_605)).toBe("less than 1 in 14 million"); });
});
