// Display geometry of the solar-system views. Physical values stay in km / au; only this file turns them into scene units.
// TRUE scale: one linear factor for distances and radii. EDUCATIONAL scale: distances and radii are compressed separately
// (directions stay true) and the view is labelled NOT TO SCALE. Nothing here feeds back into any calculation.
import type { Vec3 } from "../../types/mission";
import { eciDirToScene } from "../orbit";

export type SolarView = "earth_moon" | "inner" | "full";
export type ScaleMode = "educational" | "true";
export type ViewAngle = "oblique" | "top" | "side";
/** Displayed Moon distance in displayed Earth radii (true value: 60). Outside the drawn GEO ring at 6.6. */
const EDU_MOON = { earth_moon: 8, inner: 2.2, full: 2.2 };

export const AU_KM = 149_597_870.7;
export const SUN_RADIUS_KM = 695_700, MOON_RADIUS_KM = 1737.4, EARTH_RADIUS_KM = 6378.137;
export const MOON_MEAN_KM = 384_400;
const TRUE_UNITS_PER_AU = 10;
const TRUE_UNITS_PER_KM = TRUE_UNITS_PER_AU / AU_KM;
const OBLIQUITY = (23.43928 * Math.PI) / 180;
/** Scene direction of the north ecliptic pole (J2000). */
export const ECLIPTIC_POLE: Vec3 = eciDirToScene([0, -Math.sin(OBLIQUITY), Math.cos(OBLIQUITY)]);

const len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);
const mul = (v: Vec3, k: number): Vec3 => [v[0] * k, v[1] * k, v[2] * k];

/** Heliocentric position [au, J2000 equatorial] -> scene units. Educational: distance ~ sqrt(r), direction unchanged. */
export function helioToScene(rAu: Vec3, scale: ScaleMode, view: SolarView): Vec3 {
  const d = eciDirToScene(rAu);
  if (scale === "true") return mul(d, TRUE_UNITS_PER_AU);
  const r = len(rAu);
  return r === 0 ? [0, 0, 0] : mul(d, ((view === "earth_moon" ? 15 : 10) * Math.sqrt(r)) / r);
}

/** Displayed body radius in scene units. Educational: compressed towards the Earth's size; the Sun is capped. */
export function bodyRadius(body: string, km: number, scale: ScaleMode, view: SolarView): number {
  if (scale === "true") return km * TRUE_UNITS_PER_KM;
  if (body === "sun") return view === "earth_moon" ? 7 : 2.2;
  if (body === "moon") return (0.42 * km) / EARTH_RADIUS_KM; // same factor as the Earth: their size ratio is true
  return 0.42 * (km / EARTH_RADIUS_KM) ** 0.45;
}

/** Scene units per km for anything drawn around the Earth (satellites): follows the displayed Earth radius. */
export const earthUnitsPerKm = (scale: ScaleMode, view: SolarView) => bodyRadius("earth", EARTH_RADIUS_KM, scale, view) / EARTH_RADIUS_KM;

export function geocentricMoonToScene(rKm: Vec3, scale: ScaleMode, view: SolarView): Vec3 {
  const d = eciDirToScene(rKm);
  if (scale === "true") return mul(d, TRUE_UNITS_PER_KM);
  return mul(d, (EDU_MOON[view] * 0.42) / MOON_MEAN_KM);
}

/** Radii of the Earth's shadow at a true distance behind the Earth, in Earth radii (negative umbra = beyond its apex). */
export const shadowRadii = (km: number, umbraKm: number, penumbraApexKm: number) => ({ umbra: 1 - km / umbraKm, penumbra: 1 + km / penumbraApexKm });

/** Default camera distance from the focus [scene units]. */
export function viewDistance(view: SolarView, scale: ScaleMode, angle: ViewAngle): number {
  if (view === "earth_moon") {
    const moon = len(geocentricMoonToScene([MOON_MEAN_KM, 0, 0], scale, view));
    return moon * (angle === "side" ? 3.7 : 3.4);
  }
  return len(helioToScene([view === "inner" ? 1.67 : 30.2, 0, 0], scale, view)) * (angle === "top" ? 3.0 : view === "full" ? 2.15 : 2.4);
}

/** Camera direction from the focus. "side" looks across the Sun-Earth line with the Sun on the left.
 *  `close`: framing a single planet, from its sunlit side. sunDir points from the focus to the Sun. */
export function viewDirection(angle: ViewAngle, sunDir: Vec3, close = false): Vec3 {
  const p = ECLIPTIC_POLE;
  // component of the Sun direction in the ecliptic plane
  const k = sunDir[0] * p[0] + sunDir[1] * p[1] + sunDir[2] * p[2];
  let s: Vec3 = [sunDir[0] - k * p[0], sunDir[1] - k * p[1], sunDir[2] - k * p[2]];
  s = len(s) > 1e-6 ? mul(s, 1 / len(s)) : eciDirToScene([1, 0, 0]);
  const q: Vec3 = [p[1] * s[2] - p[2] * s[1], p[2] * s[0] - p[0] * s[2], p[0] * s[1] - p[1] * s[0]]; // pole x sun
  const mix = (a: number, b: number, c: number): Vec3 => {
    const v: Vec3 = [a * p[0] + b * q[0] + c * s[0], a * p[1] + b * q[1] + c * s[1], a * p[2] + b * q[2] + c * s[2]];
    return mul(v, 1 / len(v));
  };
  if (angle === "top") return mix(1, 0.01, 0);
  if (angle === "side") return mix(0.12, 1, 0);
  return close ? mix(0.35, 0.6, 0.85) : mix(0.5, 0.85, 0.35);
}
