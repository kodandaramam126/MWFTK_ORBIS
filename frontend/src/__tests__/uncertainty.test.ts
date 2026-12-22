import { describe, expect, it } from "vitest";
import { explain, regionScale, regionSurface, SEGMENTS, SIDES, type Region } from "../simulation/uncertainty";
import type { Vec3 } from "../types/mission";

const r: Vec3 = [7000, 0, 0], v: Vec3 = [0, 7.546, 0], h = { along: 40, height: 1, sideways: 2 };
const surface = (length: number, width = length) => { const o = new Float32Array((SEGMENTS + 1) * SIDES * 3); regionSurface(r, v, h, { length, width }, o); return o; };
const extent = (o: Float32Array, axis: number) => Math.max(...o.filter((_, i) => i % 3 === axis)) * 1000; // km; scene axes are (x, z, -y)

describe("uncertainty region", () => {
  it("has the given half-widths at true size: length along the motion, sideways out of the orbit plane, height radial", () => {
    const o = surface(1);
    expect(extent(o, 2)).toBeCloseTo(40, 0);
    expect(extent(o, 1)).toBeCloseTo(2, 1);
    expect(extent(o, 0)).toBeCloseTo(1, 1);
  });
  it("enlarges, bends along the orbit and never wraps round it", () => {
    expect(extent(surface(10), 1)).toBeCloseTo(20, 0);
    const long = surface(500), radii = [];
    for (let i = 0; i <= SEGMENTS; i++) { const k = 3 * i * SIDES; radii.push(Math.hypot(long[k] * 1000 + 7000, long[k + 1] * 1000, long[k + 2] * 1000)); }
    expect(radii[0]).toBeCloseTo(7000, -1); // the tip is on the orbit, not on a straight line
    expect(Math.hypot(long[0], long[1], long[2]) * 1000).toBeLessThan(14000);
  });
  it("keeps real sizes that are visible, and otherwise a minimum size", () => {
    expect(regionScale(h, 0.001)).toEqual({ width: 1, length: 1 });
    expect(regionScale({ ...h, along: 400 }, 0.1)).toEqual({ width: 50, length: 1 }); // long: real length, thickened
    expect(regionScale({ ...h, along: 4 }, 0.1)).toEqual({ width: 50, length: 50 }); // small: proportions kept
  });
  it("explains the main cause", () => {
    const g = { class: "debris", low_orbit: true, height_change_m_per_day: -35, drag_share: 0.8 } as Region;
    expect(explain(g).join(" ")).toMatch(/35 m a day.*drag/s);
    expect(explain({ ...g, height_change_m_per_day: -0.2, drag_share: 0 })[2]).toContain("age of its published orbit");
    expect(explain({ ...g, low_orbit: false })[1]).toContain("High orbit");
    expect(explain(g)[0]).toContain("cannot steer");
    expect(explain({ ...g, class: "telecom" })[0]).toContain("fire its engine");
  });
});
