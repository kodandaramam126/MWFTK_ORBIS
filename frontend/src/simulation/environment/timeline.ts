// Time and motion for the solar-system views. The server computes the positions; this file only interpolates its table and
// keeps the display clock. Fast-forward is purely visual: it changes nothing on the server or in the mission.
import type { Vec3 } from "../../types/mission";

export interface Rotation { ra_deg: number; dec_deg: number; w0_deg: number; rate_deg_day: number }
export interface EphemerisTable { start_unix: number; step_s: number; bodies: Record<string, number[]>; rotation: Record<string, Rotation>; model: string }

/** Position and velocity of a body from the table (cubic Hermite, central-difference slopes). Units of the table, per second. */
export function sample(t: EphemerisTable, body: string, unix: number): { r: Vec3; v: Vec3 } | null {
  const a = t.bodies[body];
  if (!a) return null;
  const n = a.length / 3, x = (unix - t.start_unix) / t.step_s;
  if (!(x >= 0 && x <= n - 1) || n < 4) return null;
  const k = Math.min(n - 2, Math.floor(x)), u = x - k, r: Vec3 = [0, 0, 0], v: Vec3 = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const at = (i: number) => a[3 * i + c];
    // one-sided second-order slopes at the ends of the table
    const slope = (i: number) => (i === 0 ? -1.5 * at(0) + 2 * at(1) - 0.5 * at(2) : i === n - 1 ? 1.5 * at(n - 1) - 2 * at(n - 2) + 0.5 * at(n - 3) : (at(i + 1) - at(i - 1)) / 2);
    const p0 = at(k), p1 = at(k + 1), m0 = slope(k), m1 = slope(k + 1), u2 = u * u, u3 = u2 * u;
    r[c] = (2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * m0 + (3 * u2 - 2 * u3) * p1 + (u3 - u2) * m1;
    v[c] = ((6 * u2 - 6 * u) * (p0 - p1) + (3 * u2 - 4 * u + 1) * m0 + (3 * u2 - 2 * u) * m1) / t.step_s;
  }
  return { r, v };
}

const JD2000 = 2451545, daysSinceJ2000 = (unix: number) => unix / 86400 + 2440587.5 - JD2000;
export const julianDate = (unix: number) => unix / 86400 + 2440587.5;

/** Greenwich mean sidereal angle [rad]: the same IAU-82 expression as backend/app/orbital_physics/earth.py. */
export function gmst(unix: number): number {
  const d = daysSinceJ2000(unix), t = d / 36525;
  const s = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t * t - 6.2e-6 * t ** 3;
  return ((((s % 86400) + 86400) % 86400) / 86400) * 2 * Math.PI;
}
/** Angle of a body's prime meridian [deg] in its IAU rotation model. */
export const primeMeridian = (r: Rotation, unix: number) => (((r.w0_deg + r.rate_deg_day * (daysSinceJ2000(unix) + 69.184 / 86400)) % 360) + 360) % 360;

export const RATES: { rate: number; label: string; say: string }[] = [
  { rate: 1, label: "Live", say: "real speed" }, { rate: 3600, label: "1 hour/s", say: "1 hour per second" },
  { rate: 86400, label: "1 day/s", say: "1 day per second" }, { rate: 864000, label: "10 days/s", say: "10 days per second" },
];
/** The span of positions to request for a rate [days]: a minute or two of playing, plus the Moon's month on either side when fast. */
export const span = (rate: number) => (rate === 1 ? { before: 0.5, days: 2, step: 0.25 } : rate <= 3600 ? { before: 15, days: 36, step: 0.25 } : rate <= 86400 ? { before: 16, days: 180, step: 0.5 } : { before: 18, days: 1500, step: 2 });

/** The clock of the solar-system views: live, or a visual fast-forward that starts from the live time. */
export class ViewClock {
  rate = 1;
  private base = 0;
  private at = 0;
  constructor(private live: () => number, private tick: () => number = () => performance.now() / 1000) {}
  get isLive() { return this.rate === 1; }
  now(): number { return this.isLive ? this.live() : this.base + (this.tick() - this.at) * this.rate; }
  setRate(rate: number) {
    const t = this.now();
    this.base = rate === 1 ? 0 : t; this.at = this.tick(); this.rate = rate; // returning to live drops the fast-forward
  }
}

const AU_KM = 149_597_870.7, C_KM_S = 299_792.458;
export interface BodyNow { sunKm: number; earthKm: number; speed: number; light_s: number }
/** Distances [km], orbital speed [km/s] (around the Sun; around the Earth for the Moon) and light time to the Earth [s]. Geometric: no light-time shift. */
export function bodyNow(t: EphemerisTable, body: string, unix: number): BodyNow | null {
  const e = sample(t, "earth", unix), s = body === "sun" ? null : sample(t, body, unix), len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);
  if (!e || (!s && body !== "sun")) return null;
  const eKm = e.r.map((x) => x * AU_KM) as Vec3;
  if (body === "moon") {
    const d = len(s!.r);
    return { sunKm: len(eKm.map((x, i) => x + s!.r[i]) as Vec3), earthKm: d, speed: len(s!.v), light_s: d / C_KM_S };
  }
  const r = (s ? s.r.map((x) => x * AU_KM) : [0, 0, 0]) as Vec3, d = len(r.map((x, i) => x - eKm[i]) as Vec3);
  return { sunKm: len(r), earthKm: d, speed: s ? len(s.v) * AU_KM : 0, light_s: d / C_KM_S };
}
