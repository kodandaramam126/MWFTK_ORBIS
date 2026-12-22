// Client side of /api/environment: feature flags, slow-changing astronomy (30 s) and the selected object's sunlight (20 s).
import { useEffect, useMemo, useState } from "react";
import type { Vec3 } from "../../types/mission";

export interface PlanetInfo { r_au: Vec3; sun_distance_au: number; radius_km: number; a_au: number; e: number; i_deg: number; period_days: number }
export interface EnvironmentState {
  utc: string; clock: string; sun_eci_km: Vec3; earth_sun_km: number; earth_sun_au: number; moon_eci_km: Vec3; earth_moon_km: number;
  sun_earth_moon_deg: number; moon_illuminated_fraction: number; irradiance_w_m2: number; shadow_km: { umbra: number; penumbra_apex: number };
  planets: Record<string, PlanetInfo>; provenance: string; models: Record<string, string>; unavailable: Record<string, string>; frame: string;
}
export interface OrbitPaths { orbits: Record<string, Vec3[]>; moon_path_km: Vec3[]; model: string }
export interface Eclipse { penumbra_entry: string | null; umbra_entry: string | null; umbra_exit: string | null; penumbra_exit: string | null; reaches_umbra: boolean }
export interface Illumination {
  name: string; utc: string; state: "sunlight" | "penumbra" | "umbra" | "unavailable"; visible_sun_fraction: number; irradiance_w_m2: number;
  window_hours: number; eclipses: Eclipse[]; provenance: string; orbit_model: string; models: Record<string, string>;
}
export type Features = Record<"realistic_environment" | "extended_solar_system" | "eclipse_visualization", boolean>;
const NONE: Features = { realistic_environment: false, extended_solar_system: false, eclipse_visualization: false };

/** GET url now and every `ms` while it is non-null. Keeps the last good value; `error` says why there is none. */
export function usePolled<T>(url: string | null, ms: number): { data: T | null; error: string | null } {
  const [got, setGot] = useState<{ url: string | null; data: T | null; error: string | null }>({ url: null, data: null, error: null });
  useEffect(() => {
    if (!url) return;
    let alive = true;
    const load = async () => {
      try {
        const r = await fetch(url), body = await r.json().catch(() => null);
        if (!r.ok || !body) throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${r.status}`);
        if (alive) setGot({ url, data: body as T, error: null });
      } catch (e) {
        if (alive) setGot((g) => ({ url, data: g.url === url ? g.data : null, error: (e as Error).message }));
      }
    };
    void load();
    const id = setInterval(load, ms);
    return () => { alive = false; clearInterval(id); };
  }, [url, ms]);
  return got.url === url ? got : { data: null, error: null }; // never show one object's values under another's name
}

/** Everything is off until the server says otherwise, so a server without Phase 11 simply shows the Original view. */
export function useFeatures(): Features {
  const { data } = usePolled<{ features: Partial<Features> }>("/api/environment/config", 300_000);
  return useMemo(() => ({ ...NONE, ...data?.features }), [data]);
}

/** The next (or current) shadow passage after `now` [ms]. */
export function nextEclipse(e: Eclipse[], now: number): Eclipse | null {
  return e.find((x) => x.penumbra_exit === null || Date.parse(x.penumbra_exit) > now) ?? null;
}
