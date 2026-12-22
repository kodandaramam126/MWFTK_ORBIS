import { useEffect, useState } from "react";
import { bothTimes } from "../../components/WorldClock";
import { useMission } from "../../providers/MissionProvider";
import { bodyName, visibleBodies, type SolarLayers, type SolarViewState } from "../../rendering/environment/SolarSystemView";
import { nextEclipse, usePolled, type EnvironmentState, type Features, type Illumination } from "../../simulation/environment/useEnvironment";
import type { SolarView, ViewAngle } from "../../simulation/environment/scales";

export type EnvironmentId = "original" | "near_earth" | "network" | SolarView;
export const ENVIRONMENTS: { id: EnvironmentId; label: string; needs?: keyof Features }[] = [
  { id: "original", label: "Original" },
  { id: "near_earth", label: "Near-Earth (enhanced)", needs: "realistic_environment" },
  { id: "network", label: "Earth orbital network", needs: "realistic_environment" },
  { id: "earth_moon", label: "Earth–Moon", needs: "extended_solar_system" },
  { id: "inner", label: "Inner solar system", needs: "extended_solar_system" },
  { id: "full", label: "Full solar system", needs: "extended_solar_system" },
];
export const isSolar = (e: EnvironmentId): e is SolarView => e === "earth_moon" || e === "inner" || e === "full";
export const DEFAULT_LAYERS: SolarLayers = { atmosphere: true, clouds: true, lights: true, stars: true, sun: true, moon: true, planets: true, orbits: true, ecliptic: false, shadow: true, satellites: true, labels: true };
const LAYER_NAMES: Record<keyof SolarLayers, string> = { atmosphere: "Atmosphere", clouds: "Clouds", lights: "City lights", stars: "Star map", sun: "Sun", moon: "Moon", planets: "Planets",
  orbits: "Orbit paths", ecliptic: "Ecliptic grid", shadow: "Earth's shadow", satellites: "Satellites", labels: "Labels" };
/** What each kind of view can switch. The near-Earth views draw the Sun and planets as one sky layer. */
const EARTH_KEYS: (keyof SolarLayers)[] = ["atmosphere", "clouds", "lights", "stars", "planets", "moon"];
const SOLAR_KEYS = Object.keys(LAYER_NAMES) as (keyof SolarLayers)[];

export function EnvironmentSelector({ value, onChange, features }: { value: EnvironmentId; onChange: (e: EnvironmentId) => void; features: Features }) {
  const options = ENVIRONMENTS.filter((e) => !e.needs || features[e.needs]);
  if (options.length < 2) return null; // the server offers nothing beyond the Original view
  return <label className="hud-field">Environment
    <select value={value} onChange={(e) => onChange(e.target.value as EnvironmentId)}>{options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</select>
  </label>;
}

export function LayerToggles({ solar, layers, setLayers }: { solar: boolean; layers: SolarLayers; setLayers: (l: SolarLayers) => void }) {
  return <div className="env-layers">{(solar ? SOLAR_KEYS : EARTH_KEYS).map((k) => (
    <label key={k}><input type="checkbox" checked={layers[k]} onChange={(e) => setLayers({ ...layers, [k]: e.target.checked })} /> {!solar && k === "planets" ? "Sun and planets" : LAYER_NAMES[k]}</label>))}</div>;
}

/** Sunlight on the selected object, computed by the server from orbit geometry (not from the picture). */
export function Sunlight() {
  const { session, live } = useMission();
  const isLive = session?.operating_mode === "live_monitoring";
  const id = isLive ? session?.live?.selected : session?.selected_object;
  const { data: d, error } = usePolled<Illumination>(id == null ? null : `/api/environment/illumination/${encodeURIComponent(String(id))}?hours=6`, 20_000);
  if (id == null) return <div className="env-sunlight">Select an object to see its sunlight and eclipse times.</div>;
  if (!d) return <div className="env-sunlight">{error ? `Sunlight unavailable: ${error}` : "Computing sunlight…"}</div>;
  const next = nextEclipse(d.eclipses, isLive && live ? live.payload.unix * 1000 : Date.parse(d.utc));
  const state = { sunlight: "In sunlight", penumbra: "In partial shadow (penumbra)", umbra: "In Earth's shadow (umbra)", unavailable: "Unavailable" }[d.state];
  return <div className="env-sunlight">
    <div><b>{d.name}</b> · {state} · {(100 * d.visible_sun_fraction).toFixed(0)}% of the Sun visible · {d.irradiance_w_m2.toFixed(0)} W/m²</div>
    <div>{next ? <>{d.state === "sunlight" ? "Next eclipse" : "Eclipse"} from {bothTimes(next.penumbra_entry)} to {bothTimes(next.penumbra_exit)}{next.reaches_umbra ? "" : " (partial only)"}</> : `No eclipse in the next ${d.window_hours} h`}</div>
    <div className="muted-hud">Calculated from {d.orbit_model} · reference irradiance, not telemetry</div>
  </div>;
}

/** The Moon enters the penumbra within about 1.6 deg of the anti-Sun point; the Moon model is good to 0.2 deg. */
export const moonShadow = (elongationDeg: number) => { const off = 180 - elongationDeg; return off > 2 ? `No (${off.toFixed(0)}° away)` : "Close: eclipse possible"; };

const ANGLES: [ViewAngle, string][] = [["oblique", "Oblique"], ["top", "Top-down"], ["side", "Side"]];
const km = (x: number) => `${Math.round(x).toLocaleString("en-US")} km`;

export function EnvironmentPanel({ live, env, error, state, setState, layers, setLayers, onReturn }: {
  live: boolean; env: EnvironmentState | null; error: string | null; state: SolarViewState; setState: (s: SolarViewState) => void;
  layers: SolarLayers; setLayers: (l: SolarLayers) => void; onReturn: () => void;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 5000); return () => clearInterval(t); }, []);
  const p = env?.planets[state.focus];
  const bodies = visibleBodies(state, { sun: true, moon: true, planets: true });
  const age = env && env.clock === "live_utc" ? Math.max(0, Math.round((now - Date.parse(env.utc)) / 1000)) : null;
  return (
    <aside className="ctx env-panel" aria-label="Solar system">
      <header><span className="ctx-title">SOLAR SYSTEM</span><button style={{ fontSize: 11, padding: "0 10px" }} onClick={onReturn}>Return to Earth</button></header>
      <div className="ctx-body">
        <div className="env-seg" role="group" aria-label="Viewing angle">{ANGLES.map(([a, n]) => <button key={a} aria-pressed={state.angle === a} onClick={() => setState({ ...state, angle: a })}>{n}</button>)}</div>
        <div className="env-seg" role="group" aria-label="Scale">
          <button aria-pressed={state.scale === "educational"} onClick={() => setState({ ...state, scale: "educational" })}>Educational</button>
          <button aria-pressed={state.scale === "true"} onClick={() => setState({ ...state, scale: "true" })}>True scale</button>
        </div>
        <p>{state.scale === "true" ? "Real sizes and distances. A dot marks a body too small to see." : "Not to scale: directions are real, distances and sizes are compressed."}</p>
        <div className="env-bodies" role="group" aria-label="Focus">{bodies.map((b) => <button key={b} aria-pressed={state.focus === b} onClick={() => setState({ ...state, focus: b })}>{bodyName(b)}</button>)}</div>
        {!env ? <p className="env-error">{error ? `Positions unavailable: ${error}` : "Loading positions…"}</p> : !live && !p ? <p>Details here are for the live moment. Choose Live to see them.</p> : <dl>
          {state.focus === "sun" && <><dt>Radius</dt><dd>{km(695_700)}</dd><dt>Earth–Sun</dt><dd>{env.earth_sun_au.toFixed(4)} au</dd><dt>Sunlight at Earth</dt><dd>{env.irradiance_w_m2.toFixed(0)} W/m²</dd></>}
          {state.focus === "moon" && <><dt>Distance from Earth</dt><dd>{km(env.earth_moon_km)}</dd><dt>Sun–Earth–Moon</dt><dd>{env.sun_earth_moon_deg.toFixed(1)}°</dd>
            <dt>Lit, seen from Earth</dt><dd>{(100 * env.moon_illuminated_fraction).toFixed(0)}%</dd><dt>In Earth's shadow</dt><dd>{moonShadow(env.sun_earth_moon_deg)}</dd><dt>Radius</dt><dd>{km(1737.4)}</dd></>}
          {p && <>{live && <><dt>Distance from Sun</dt><dd>{p.sun_distance_au.toFixed(4)} au</dd><dt>Position (x, y, z)</dt><dd>{p.r_au.map((c) => (c + 0).toFixed(3).replace(/^-(0\.0+)$/, "$1")).join(", ")} au</dd></>}
            <dt>Orbital period</dt><dd>{p.period_days < 1000 ? `${p.period_days.toFixed(1)} days` : `${(p.period_days / 365.25).toFixed(1)} years`}</dd>
            <dt>Mean radius</dt><dd>{km(p.radius_km)}</dd><dt>Orbit</dt><dd>a {p.a_au.toFixed(3)} au · e {p.e.toFixed(4)} · i {p.i_deg.toFixed(2)}°</dd></>}
          {state.focus === "earth" && live && <><dt>Moon distance</dt><dd>{km(env.earth_moon_km)}</dd><dt>Sunlight</dt><dd>{env.irradiance_w_m2.toFixed(0)} W/m²</dd><dt>Umbra length</dt><dd>{km(env.shadow_km.umbra)}</dd><dt>Moon in shadow</dt><dd>{moonShadow(env.sun_earth_moon_deg)}</dd></>}
        </dl>}
        <LayerToggles solar layers={layers} setLayers={setLayers} />
        {env && <details><summary>Source and accuracy</summary>
          <p>{env.models.planets}.</p><p>{env.models.moon}.</p>
          <p>Frame: {env.frame}. Time: {env.utc.slice(0, 19).replace("T", " ")} UTC ({env.clock === "live_utc" ? `live${age != null ? `, ${age} s ago` : ""}` : "simulation clock"}).</p>
          {error && <p className="env-error">Last update failed: {error}</p>}
        </details>}
      </div>
    </aside>
  );
}
