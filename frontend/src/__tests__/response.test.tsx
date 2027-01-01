import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { MissionProvider } from "../providers/MissionProvider";
import { ResponseView } from "../ground-station/ResponseView";
import { chance, km, push, span, type Assessment, type Candidate } from "../ground-station/response";

class FakeWS { readyState = 0; send() {} close() {} }
(globalThis as any).WebSocket = FakeWS;
beforeEach(() => { (globalThis as any).fetch = vi.fn(() => Promise.reject(new Error("offline in test"))); localStorage.clear(); });
afterEach(cleanup);
const at = (p: string) => render(<MemoryRouter initialEntries={[p]}><MissionProvider><App /></MissionProvider></MemoryRouter>);

const cand = (id: string, over: Partial<Candidate> = {}): Candidate => ({ candidate_id: id, label: `Option ${id}`, status: "ROBUSTLY_FEASIBLE", why: "Passes every check", burn_start_s: -36000, burn_start_utc: "", hours_before: 10, direction: "+T", direction_text: "forward",
  dv_rtn_m_s: [0, 0.02, 0], dv_m_s: 0.02, burn_model: "finite", burn_length_s: 1, propellant_g: 4.6, miss_km: 1.8, tca_shift_s: 0, pc: 1e-12, pc_method: "m", pc_if_sigma_half_double: [0, 1e-7], orbit_change_km: 0.01,
  checks: [{ check: "Enough time", passed: true, detail: "ok" }, { check: "No new encounter", passed: null, detail: "not checked" }], independent: { ok: true, difference_m: 0.001, passed: true }, execution: null, new_encounters: [], ...over } as Candidate);
const make = (over: Partial<Assessment> = {}): Assessment => ({ assessment_id: "ORFE-1", created_utc: "", model_version: "1", outcome: "ROBUSTLY_FEASIBLE", summary: "S.", sha256: "a".repeat(64), stale: false, reviews: [], level: "ACT", goal: "collision probability", response_risk: "SUPPORTED", response_needed: true, suggested: "R1",
  encounter: { source_id: "X", provenance: "synthetic_scenario", tca_utc: "2027-01-15T12:00:00+00:00", seconds_to_tca: 86400, primary: { name: "A", catalogue_id: "1", covariance_rtn_km: null, covariance_method: null, frame: "J2000", r_km: [], v_km_s: [] },
    secondary: { name: "B", catalogue_id: "2", covariance_rtn_km: null, covariance_method: null, frame: "J2000", r_km: [], v_km_s: [] }, provider_pc: null, hard_body_radius_km: null, hard_body_radius_source: null, data_age_h: null, notes: [] },
  no_action: { miss_km: 0.05, pc: 2.5e-3, risk: { status: "COMPUTED", method: "m" } }, wait: null,
  envelope: { times_s: [-80000, -40000], sizes_m_s: [0.01, 0.1], directions: ["+T"], note: "", cells: [-80000, -40000].flatMap((t_s) => [0.01, 0.1].map((dv_m_s) => ({ t_s, dv_m_s, ok: dv_m_s > 0.05 && t_s > -50000, reason: t_s < -50000 ? "too_late" : dv_m_s < 0.05 ? "goal_not_met" : null, direction: "+T", miss_km: 1, pc: null }))) },
  counts: { tried: 4, worked: 1, failed_by: {} }, window: { found: true, last_burn_s: -3600, last_burn_utc: "2027-01-15T11:00:00+00:00", decision_by_s: -10800, decision_by_utc: "2027-01-15T09:00:00+00:00", time_left_to_decide_s: 75600, resolution_s: 5, steps: [] },
  candidates: [cand("R1"), cand("R2", { status: "NOT_FEASIBLE", why: "Fails: enough time" })], secondary: null, missing: [], spacecraft: null, latency: {}, execution_error: { magnitude: 0.01, pointing_deg: 1, timing_s: 2, source: "demo" },
  policy: { separation_km: { value: 2, source: "demo", purpose: "p" } }, search: { method: "grid", evaluations: 4, seed: 1, runtime_s: 1, global_optimum: false }, force_model: "J2", disclaimer: "No spacecraft is commanded.", ...over });

describe("four questions", () => {
  it("shows four main pages; the rest waits under Engineering details", () => {
    at("/ground-station");
    for (const t of ["Overview", "Watch", "Protect", "Explore"]) expect(screen.getByTitle(new RegExp(`^${t}:`))).toBeTruthy();
    expect(screen.queryByTitle("Risk Analytics")).toBeNull();
    fireEvent.click(screen.getByTitle("Engineering details"));
    expect(screen.getByTitle("Risk Analytics")).toBeTruthy();
  });
  it("an old address still opens, with its group unfolded", () => { at("/ground-station/digital-twin"); expect(screen.getByTitle("Orbital Digital Twin")).toBeTruthy(); });
  it.each([["watch", /What is happening around the spacecraft/], ["protect", /until when/], ["explore", /Change one thing at a time/]])("%s opens without a server", (p, text) => { at(`/ground-station/${p}`); expect(screen.getByText(text)).toBeTruthy(); });
  it("Protect will not run without a message", () => { at("/ground-station/protect"); expect((screen.getByRole("button", { name: "Find responses" }) as HTMLButtonElement).disabled).toBe(true); });
});

describe("one assessment", () => {
  const show = (a: Assessment, review = true) => render(<ResponseView a={a} onChange={() => undefined} review={review} />);
  it("leads with the answer, the time left and the source", () => {
    show(make());
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("A response passed the tested model");
    expect(screen.getByText("MADE-UP EXAMPLE")).toBeTruthy(); expect(screen.getByText("1 in 400")).toBeTruthy(); expect(document.querySelector(".rv-deadline b")?.textContent).toBe("21 h");
  });
  it("headlines the deadline that also holds with errors, and keeps the other one apart", () => {
    const robust = { last_burn_s: -7200, last_burn_utc: "2027-01-15T10:00:00+00:00", decision_by_s: -14400, decision_by_utc: "2027-01-15T08:00:00+00:00", time_left_to_decide_s: 72000, resolution_s: 60, meaning: "m", steps: [] };
    show(make({ window: { ...make().window, robust } }));
    expect(document.querySelector(".rv-deadline b")?.textContent).toBe("20 h");
    expect(screen.getByText("Decide by 2027-01-15 08:00 UTC")).toBeTruthy(); expect(screen.getByText("Decide by 2027-01-15 09:00 UTC")).toBeTruthy();
    cleanup(); show(make());
    expect(screen.getByText("None found")).toBeTruthy(); expect(screen.getByText(/treat this time with caution/)).toBeTruthy();
  });
  it("never claims safety, authority or completeness", () => {
    for (const outcome of ["ROBUSTLY_FEASIBLE", "NOMINALLY_FEASIBLE", "NO_FEASIBLE_RESPONSE", "NO_RESPONSE_NEEDED", "INDETERMINATE"]) {
      show(make({ outcome, encounter: { ...make().encounter, provenance: "provider_conjunction_message" }, secondary: { available: true, objects: 1500, note: "n", description: "1,500 objects" } }));
      expect(document.body.textContent).not.toMatch(/\bsafe\b|official|guarantee|optimal|flight.?ready|no response works/i);
      expect(screen.getByText("CDM PROVIDED · SOURCE NOT VERIFIED")).toBeTruthy(); expect(document.body.textContent).toContain("This does not clear the orbit");
      cleanup();
    }
  });
  it("says when the risk after a burn is not supported", () => { show(make({ response_risk: "RESPONSE_RISK_UNSUPPORTED", outcome: "INDETERMINATE", goal: "distance" })); expect(screen.getByText(/but not after a burn/)).toBeTruthy(); });
  it("never shows an invented probability", () => {
    show(make({ outcome: "INSUFFICIENT_INFORMATION", response_needed: false, candidates: [], suggested: null, level: "UNKNOWN", goal: "distance", no_action: { miss_km: 8, pc: null, risk: { status: "UNAVAILABLE", reason: "no covariance" } }, missing: ["no covariance"] }));
    expect(document.querySelectorAll(".rv-four dd")[1].textContent).toBe("not known"); expect(screen.queryByText(/1 in/)).toBeNull(); expect(screen.getByText(/no burn to compare/)).toBeTruthy();
  });
  it("only a response that passed can be accepted, and the token is needed", () => {
    show(make());
    expect((screen.getByRole("button", { name: /Accept/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Operator token"), { target: { value: "x" } });
    expect((screen.getByRole("button", { name: /Accept/ }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(screen.getByText("Option R2"));
    expect((screen.getByRole("button", { name: /Accept/ }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("sends the token in a header, never in the address or body", async () => {
    const f = vi.fn((..._a: any[]) => Promise.resolve({ ok: true, json: () => Promise.resolve(make()) })); (globalThis as any).fetch = f;
    show(make()); fireEvent.change(screen.getByLabelText("Operator token"), { target: { value: "secret-1" } }); fireEvent.click(screen.getByRole("button", { name: /Reject all/ }));
    await waitFor(() => expect(f).toHaveBeenCalled());
    const [url, init] = f.mock.calls[0];
    expect(init.headers["X-Operator-Token"]).toBe("secret-1"); expect(url + init.body).not.toContain("secret-1");
  });
  it("the chart has a table with the same content", () => {
    show(make()); fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
    expect(screen.getByText("Too soon to prepare, or too close to the encounter")).toBeTruthy(); expect(screen.getAllByText("0.10 m/s").length).toBeGreaterThan(0);
  });
  it("an outdated result cannot be decided on", () => { show(make({ stale: true })); expect(screen.getByText(/Run it again before deciding/)).toBeTruthy(); });
  it("Explore has no decision box", () => { show(make(), false); expect(screen.queryByText("Your decision")).toBeNull(); });
});

it("numbers read like words", () => {
  expect([chance(null), chance(1e-12), chance(2.5e-3), chance(1e-4)]).toEqual(["not known", "less than 1 in a billion", "1 in 400", "1 in 10,000"]);
  expect([span(45), span(600), span(5400), span(7200), km(0.05), km(1.5), push(0.0083), push(0.25)]).toEqual(["45 s", "10 min", "1 h 30 min", "2 h", "50 m", "1.50 km", "8.3 mm/s", "0.25 m/s"]);
});
