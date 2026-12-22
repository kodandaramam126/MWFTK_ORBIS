import { describe, expect, it } from "vitest";
import { gmst, julianDate, primeMeridian, sample, span, RATES, ViewClock, type EphemerisTable } from "../simulation/environment/timeline";
import * as THREE from "three";
import { bodyOrientation } from "../rendering/environment/SolarSystemView";
import { eciDirToScene } from "../simulation/orbit";
import { bodyNow } from "../simulation/environment/timeline";
import { clockDate, clockTime } from "../components/WorldClock";

const T0 = Date.parse("2026-12-22T00:00:00Z") / 1000;
const w = (2 * Math.PI) / (88 * 86400); // Mercury-like circle
const table: EphemerisTable = { start_unix: T0, step_s: 2 * 86400, rotation: {}, model: "", bodies: { x: Array.from({ length: 30 }, (_, k) => [Math.cos(w * k * 172800), Math.sin(w * k * 172800), 0]).flat() } };

describe("solar-system timeline", () => {
  it("interpolates position and velocity between the server's samples", () => {
    for (const d of [0, 0.7, 11.3, 57.9]) {
      const s = sample(table, "x", T0 + d * 86400)!, a = w * d * 86400;
      expect(Math.hypot(s.r[0] - Math.cos(a), s.r[1] - Math.sin(a))).toBeLessThan(0.002);
      expect(Math.hypot(...s.v) / w).toBeCloseTo(1, 1);
    }
    expect(sample(table, "x", T0 - 1)).toBeNull();
    expect(sample(table, "x", T0 + 59 * 86400)).toBeNull();
    expect(sample(table, "nope", T0)).toBeNull();
  });
  it("turns the Earth and planets at their real rates", () => {
    expect((gmst(Date.parse("1992-08-20T12:14:00Z") / 1000) * 180) / Math.PI).toBeCloseTo(152.5788, 2); // Vallado, example 3-5
    expect((gmst(T0 + 86164.0905) - gmst(T0)) % (2 * Math.PI)).toBeCloseTo(0, 5); // one sidereal day
    const mars = { ra_deg: 0, dec_deg: 0, w0_deg: 176.63, rate_deg_day: 350.89198226 };
    expect(primeMeridian(mars, T0 + 88642.663)).toBeCloseTo(primeMeridian(mars, T0), 1); // Mars's sidereal day
  });
  it("shows the side of Mars that faces the Earth, as JPL Horizons gives it", () => {
    // 2026-12-22 00:00 UTC, light left Mars 8.28 min earlier; direction Mars -> Earth; Horizons sub-observer point 332.744 W, 23.07 N
    const mars = { ra_deg: 317.68143, dec_deg: 52.8865, w0_deg: 176.63, rate_deg_day: 350.89198226 };
    const d = new THREE.Vector3(...eciDirToScene([0.920833, -0.324057, -0.196105])).normalize().applyQuaternion(bodyOrientation(mars, T0 - 8.2815 * 60).invert());
    const eastLongitude = (Math.atan2(-d.z, d.x) * 180) / Math.PI; // local -Z is 90 E on the map
    expect(Math.abs(((360 - eastLongitude) % 360) - 332.744)).toBeLessThan(1);
  });
  it("gives distances, speed and light time", () => {
    const flat = (f: (k: number) => number[]) => Array.from({ length: 10 }, (_, k) => f(k)).flat();
    const t: EphemerisTable = { start_unix: T0, step_s: 86400, rotation: {}, model: "", bodies: { earth: flat(() => [1, 0, 0]), mars: flat((k) => [2, k * 0.01, 0]), moon: flat((k) => [0, 384400, k * 86400]) } };
    const m = bodyNow(t, "mars", T0)!, moon = bodyNow(t, "moon", T0)!;
    expect(m.earthKm).toBeCloseTo(149597870.7, 0);
    expect(m.speed).toBeCloseTo((0.01 * 149597870.7) / 86400, 3);
    expect(m.light_s).toBeCloseTo(499.005, 2);
    expect(moon.speed).toBeCloseTo(1, 6);
    expect(moon.earthKm).toBeCloseTo(384400, 3);
  });
  it("is live by default, runs fast on request and comes back to the true time", () => {
    let live = 1000, tick = 0;
    const c = new ViewClock(() => live, () => tick);
    expect([c.isLive, c.now()]).toEqual([true, 1000]);
    c.setRate(86400); tick = 2; live = 1002;
    expect(c.now()).toBe(1000 + 2 * 86400);
    c.setRate(3600); tick = 3;
    expect(c.now()).toBe(1000 + 2 * 86400 + 3600);
    c.setRate(1);
    expect(c.now()).toBe(1002);
  });
  it("never asks the server for more than it allows", () => {
    for (const { rate } of RATES) { const s = span(rate); expect(s.days / s.step).toBeLessThanOrEqual(1000); expect((s.days - s.before) * 86400).toBeGreaterThan(rate * 60); }
  });
});

describe("world clock", () => {
  it("shows IST five and a half hours ahead of GMT, with its own date", () => {
    const t = Date.parse("2026-12-22T19:45:07Z") / 1000;
    expect([clockTime(t, "UTC"), clockTime(t, "Asia/Kolkata")]).toEqual(["19:45:07", "01:15:07"]);
    expect(clockDate(t, "Asia/Kolkata")).toContain("23 Dec 2026");
    expect(julianDate(T0)).toBe(2461396.5);
  });
});
