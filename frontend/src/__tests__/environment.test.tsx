import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { AU_KM, bodyRadius, ECLIPTIC_POLE, geocentricMoonToScene, helioToScene, shadowRadii, viewDirection } from "../simulation/environment/scales";
import { nextEclipse, usePolled, type Eclipse } from "../simulation/environment/useEnvironment";
import { visibleBodies } from "../rendering/environment/SolarSystemView";
import { EnvironmentSelector, isSolar } from "../pages/SpaceSimulator/EnvironmentPanel";
import type { Vec3 } from "../types/mission";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const len = (v: Vec3) => Math.hypot(...v);
const unit = (v: Vec3) => v.map((c) => c / len(v));
const near = (a: number[], b: number[], d = 9) => a.forEach((x, i) => expect(x).toBeCloseTo(b[i], d));

describe("solar-system scales", () => {
  const mars: Vec3 = [1.2, -0.7, -0.35];
  it("true scale is one linear factor for distances, radii and the Moon", () => {
    const perAu = len(helioToScene([1, 0, 0], "true", "inner"));
    expect(len(helioToScene(mars, "true", "inner")) / len(mars)).toBeCloseTo(perAu, 9);
    expect(bodyRadius("mars", 3389.5, "true", "inner") * AU_KM / 3389.5).toBeCloseTo(perAu, 9);
    expect(len(geocentricMoonToScene([384400, 0, 0], "true", "inner")) * AU_KM / 384400).toBeCloseTo(perAu, 9);
  });
  it("educational scale keeps directions and order, and only compresses", () => {
    near(unit(helioToScene(mars, "educational", "inner")), unit(helioToScene(mars, "true", "inner")));
    const d = [0.39, 0.72, 1, 1.52, 5.2, 9.5, 19.2, 30.1].map((r) => len(helioToScene([r, 0, 0], "educational", "full")));
    expect([...d].sort((a, b) => a - b)).toEqual(d);
    expect(d[7] / d[0]).toBeLessThan(30.1 / 0.39);
    expect(helioToScene([0, 0, 0], "educational", "full")).toEqual([0, 0, 0]);
  });
  it("educational Moon clears the drawn GEO ring and the Sun", () => {
    const e = bodyRadius("earth", 6378.137, "educational", "earth_moon"), moon = len(geocentricMoonToScene([363300, 0, 0], "educational", "earth_moon"));
    expect(moon).toBeGreaterThan(e * (42164 / 6378.137));
    expect(len(helioToScene([0.983, 0, 0], "educational", "earth_moon")) - bodyRadius("sun", 695700, "educational", "earth_moon")).toBeGreaterThan(moon * 1.15);
  });
  it("shadow radii at the Moon's distance match eclipse geometry", () => {
    const s = shadowRadii(384400, 1.384e6, 1.359e6);
    expect(s.umbra).toBeCloseTo(0.722, 2); // about 2.65 Moon radii
    expect(s.penumbra).toBeCloseTo(1.283, 2);
  });
  it("view directions: top looks along the ecliptic pole, side has the Sun on the left", () => {
    const sun: Vec3 = [1, 0, 0];
    near(viewDirection("top", sun), ECLIPTIC_POLE, 1);
    const d = viewDirection("side", sun), p = ECLIPTIC_POLE;
    const right = [-(d[1] * p[2] - d[2] * p[1]), -(d[2] * p[0] - d[0] * p[2]), -(d[0] * p[1] - d[1] * p[0])]; // look x up, look = -d
    expect(right[0]).toBeLessThan(-0.9);
  });
});

describe("environment selection", () => {
  const all = { realistic_environment: true, extended_solar_system: true, eclipse_visualization: true };
  it("offers only what the server enables, and nothing when all is off", () => {
    const { rerender } = render(<EnvironmentSelector value="original" onChange={() => {}} features={{ ...all, extended_solar_system: false }} />);
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Original", "Near-Earth (enhanced)", "Earth orbital network"]);
    rerender(<EnvironmentSelector value="original" onChange={() => {}} features={{ realistic_environment: false, extended_solar_system: false, eclipse_visualization: true }} />);
    expect(screen.queryByRole("combobox")).toBeNull();
  });
  it("reports the chosen environment", () => {
    const f = vi.fn();
    render(<EnvironmentSelector value="original" onChange={f} features={all} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "full" } });
    expect(f).toHaveBeenCalledWith("full");
    expect(isSolar("full") && !isSolar("network")).toBe(true);
  });
  it("hides planets that the compressed Earth-Moon view would misplace", () => {
    const on = { sun: true, moon: true, planets: true };
    expect(visibleBodies({ view: "earth_moon", scale: "educational" }, on)).toEqual(["earth", "sun", "moon"]);
    expect(visibleBodies({ view: "full", scale: "educational" }, on)).toHaveLength(10);
  });
});

describe("environment data", () => {
  it("keeps the last good value on failure but never carries it to another object", async () => {
    let ok = true;
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok ? new Response('{"v":1}') : new Response('{"detail":"gone"}', { status: 503 }))));
    const h = renderHook(({ u }) => usePolled<{ v: number }>(u, 20), { initialProps: { u: "/a" } });
    await waitFor(() => expect(h.result.current.data?.v).toBe(1));
    ok = false;
    await waitFor(() => expect(h.result.current.error).toBe("gone"));
    expect(h.result.current.data?.v).toBe(1);
    h.rerender({ u: "/b" });
    expect(h.result.current.data).toBeNull();
  });
  it("picks the current or next eclipse", () => {
    const e = (a: string | null, b: string | null): Eclipse => ({ penumbra_entry: a, umbra_entry: a, umbra_exit: b, penumbra_exit: b, reaches_umbra: true });
    const list = [e(null, "2026-01-01T00:10:00Z"), e("2026-01-01T01:00:00Z", null)];
    expect(nextEclipse(list, Date.parse("2026-01-01T00:05:00Z"))).toBe(list[0]);
    expect(nextEclipse(list, Date.parse("2026-01-01T00:20:00Z"))).toBe(list[1]);
    expect(nextEclipse([], 0)).toBeNull();
  });
});

describe("Moon and Earth's shadow", () => {
  it("only raises a possible eclipse near the anti-Sun point", async () => {
    const { moonShadow } = await import("../pages/SpaceSimulator/EnvironmentPanel");
    expect(moonShadow(154.3)).toBe("No (26° away)");
    expect(moonShadow(179.2)).toContain("possible");
  });
});
