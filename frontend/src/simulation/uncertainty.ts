// The region an object may be in around its predicted position (server estimate, /api/live/uncertainty) and its display shape.
import { eciToScene, propagate } from "./orbit";
import type { Vec3 } from "../types/mission";

export interface Region {
  norad_id: number; name: string; class: string; hours: number; utc: string; unix: number; r_km: Vec3; v_km_s: Vec3;
  half_width_km: { along: number; height: number; sideways: number }; timing_s: number; confidence: number; age_days: number; low_orbit: boolean;
  height_change_m_per_day: number | null; drag_share: number; perigee_km: number; basis: string;
}
/** Shared between the panel (which loads it) and the 3D scene (which draws it). */
export const regionStore: { region: Region | null; loadedAt: number; scale: Scale } = { region: null, loadedAt: 0, scale: { length: 1, width: 1 } };

export const SEGMENTS = 48, SIDES = 16;
const len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);

/** How much larger than real the region is drawn. Its thickness is usually far too small to see, so it gets a minimum size on
 *  screen; its length keeps its real size as soon as that is visible, so a longer uncertainty looks longer. */
export interface Scale { length: number; width: number }
export function regionScale(h: Region["half_width_km"], minUnits: number): Scale {
  const width = Math.max(1, (minUnits * 1000) / Math.max(h.sideways, h.height, 1e-3));
  return { width, length: Math.max(1, Math.min(width, (3 * minUnits * 1000) / Math.max(h.along, 1e-3))) };
}

/** Surface points of the region relative to its centre [scene units]: an ellipsoid bent along the orbit, enlarged by
 *  `scale`. Its length is cut at 45 % of the orbit so that it never overlaps itself. */
export function regionSurface(r: Vec3, v: Vec3, h: Region["half_width_km"], scale: Scale, out: Float32Array): void {
  const speed = len(v), half = Math.min(h.along * scale.length, 0.45 * 2 * Math.PI * len(r)) / speed, c = eciToScene(r);
  for (let i = 0; i <= SEGMENTS; i++) {
    const s = Math.sin(((i / SEGMENTS) * 2 - 1) * Math.PI / 2), w = Math.sqrt(Math.max(0, 1 - s * s)) * scale.width; // denser near the tips
    const [p, q] = propagate(r, v, s * half), d = len(p);
    const n: Vec3 = [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]], nl = len(n);
    for (let j = 0; j < SIDES; j++) {
      const a = (j / SIDES) * 2 * Math.PI, up = (Math.cos(a) * h.height * w) / d, side = (Math.sin(a) * h.sideways * w) / nl;
      const e = eciToScene([p[0] * (1 + up) + n[0] * side, p[1] * (1 + up) + n[1] * side, p[2] * (1 + up) + n[2] * side]);
      out.set([e[0] - c[0], e[1] - c[1], e[2] - c[2]], 3 * (i * SIDES + j));
    }
  }
}

/** Plain-language account of how the object moves and what makes its position uncertain. */
export function explain(r: Region): string[] {
  const dh = r.height_change_m_per_day, out = [r.class === "debris"
    ? "It follows its own orbit around the Earth, just as a satellite does, but it has no engine and cannot steer. Only gravity, thin air and sunlight change its path."
    : "It follows its own orbit. If it is an active satellite it can also fire its engine, and no prediction knows that in advance."];
  if (!r.low_orbit) return [...out, "High orbit: air drag plays no part. Differences come mostly from the pull of the Moon and Sun, and from station-keeping burns by active satellites."];
  if (dh !== null && dh <= -1) out.push(`Air drag is pulling it down by about ${Math.abs(dh) >= 1000 ? `${(Math.abs(dh) / 1000).toFixed(1)} km` : `${Math.abs(dh).toFixed(0)} m`} a day.`);
  else out.push("Its height is nearly steady: there is very little air drag at this altitude.");
  out.push(r.drag_share > 0.5
    ? "Most of the uncertainty comes from drag: a tumbling fragment's shape and the changing density of the upper air are hard to predict, so it arrives early or late."
    : "Most of the uncertainty comes from the age of its published orbit. It grows along the path, much less sideways.");
  return out;
}
