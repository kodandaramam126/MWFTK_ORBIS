// Debris Dynamics: how fragments are born, spread, come down and multiply, and why orbits that cross can collide.
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBoundary, webglAvailable } from "../../components/ErrorBoundary";
import { LineChart, PAIR } from "./charts";
import { CloudScene, type Epoch } from "./CloudScene";
import { Slider, useStudy } from "./controls";
import { circular, crossing, duration, metres, years, type Cascade, type Cloud, type LabConfig, type Reentry } from "./types";

const TABS = [["breakup", "Break-up and cloud"], ["reentry", "Coming down"], ["cascade", "Chain reaction"], ["crossing", "Crossing orbits"]] as const;
type P = Record<string, any>;
const span = (s: number) => (s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${(s / 3600).toFixed(1)} h` : s < 63115200 ? `${Math.round(s / 86400)} days` : `${(s / 31557600).toFixed(1)} years`);
const REAL = "In January 2013, 3.9 years after the real break-up of Cosmos 2251, NASA counted 84 % of its catalogued fragments still in orbit. This model gives 71 %. Today the real survivors sit around 728 km; the model puts them around 794 km. The pattern is right; the exact numbers are not.";

export function Debris({ config }: { config: LabConfig }) {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("breakup");
  return <><div className="lab-actions lab-tabs" role="group" aria-label="Debris experiments">{TABS.map(([id, name]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{name}</button>)}<Link to="/simulator">Follow real debris in the Simulator →</Link></div>
    {tab === "breakup" ? <Breakup config={config} /> : tab === "reentry" ? <Down /> : tab === "cascade" ? <Chain /> : <Crossing config={config} />}</>;
}

function Frame({ title, text, children, busy, stale, error, onRun, out }: { title: string; text: string; children: React.ReactNode; busy: boolean; stale: boolean; error: string | null; onRun: () => void; out: React.ReactNode }) {
  return <div className="lab-grid"><aside className="lab-card lab-controls"><h2>{title}</h2><p className="lab-muted">{text}</p>{children}<div className="lab-actions"><button className="primary" disabled={busy || !stale} onClick={onRun}>{busy ? "Simulating…" : stale ? "Run" : "Up to date"}</button></div>{error && <p className="lab-error" role="alert">{error}</p>}</aside><div className="lab-main" aria-busy={busy}>{out}</div></div>;
}
function useForm<T>(path: string, first: P) {
  const [p, setP] = useState<P>(first), [ran, setRan] = useState(""), study = useStudy<T>(), now = JSON.stringify(p);
  const run = (q: P = p) => { setRan(JSON.stringify(q)); void study.run(path, q); };
  useEffect(() => run(first), []); // eslint-disable-line react-hooks/exhaustive-deps
  const field = (k: string, label: string, unit: string, step: number, lim: [number, number], log = false) => <Slider key={k} f={{ key: k, label, unit, step, log }} value={p[k]} limits={lim} onChange={(v) => setP((o) => ({ ...o, [k]: v }))} />;
  return { p, setP, study, run, field, stale: now !== ran };
}

function Breakup({ config }: { config: LabConfig }) {
  const f = useForm<Cloud>("breakup", { kind: "collision", target_kg: 900, projectile_kg: 5, speed_km_s: 10, altitude_km: 790, inclination_deg: 74, years: 10, min_size_m: 0.1, rocket_body: false, density_factor: 1, watch_km: 550, seed: 1 });
  const c = f.study.data, epoch = useRef<Epoch>({ k: 0, tau: 0, hold: 0 }), [k, setK] = useState(0), [tau, setTau] = useState(0), [playing, setPlaying] = useState(true), [gl] = useState(webglAvailable);
  useEffect(() => { epoch.current = { k: 0, tau: 0, hold: 0 }; }, [c]);
  useEffect(() => { if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) setPlaying(false); }, []);
  useEffect(() => { const id = setInterval(() => { setK(epoch.current.k); setTau(epoch.current.tau); }, 120); return () => clearInterval(id); }, []);
  const s = c?.stats[Math.min(k, (c?.stats.length ?? 1) - 1)], days = useMemo(() => c?.stats.filter((x) => x.t_s > 0) ?? [], [c]);
  const stage = !c || !s ? "" : s.t_s === 0 ? "The moment of break-up" : !c.ring_s || s.t_s < c.ring_s ? "The cloud stretches along the orbit" : !c.shell_s || s.t_s < c.shell_s ? "A ring: fragments all around one orbit" : "A shell: the orbits themselves have fanned out";
  return <Frame title="Break something up" text="A hypothetical event, using NASA's Standard Breakup Model. Every fragment gets its own size, shape and speed, and then follows its own orbit." busy={f.study.busy} stale={f.stale} error={f.study.error} onRun={() => f.run()} out={!c || !s ? <p className="lab-empty" role="status">Breaking it up…</p> : <>
    <section className="lab-verdict"><div><small>{span(s.t_s + tau)} after the event</small><h2>{stage}</h2></div><p>{c.event.catastrophic ? "" : `The impact is too weak to destroy the satellite (${c.event.energy_j_g!.toFixed(0)} J/g; 40 are needed), so only a crater's worth breaks off. `}The model predicts {Math.round(c.event.predicted_fragments).toLocaleString("en-US")} fragments of {(100 * c.params.min_size_m).toFixed(0)} cm or more, flying apart at a median {c.event.median_dv_m_s.toFixed(0)} m/s.{c.event.sampled ? ` ${c.event.simulated} of them are followed.` : ""}</p></section>
    <div className="lab-half"><div className="lab-view tall">{gl ? <ErrorBoundary fallback={(e) => <div className="lab-flat"><p>3D view failed: {e.message}</p></div>}><CloudScene c={c} epoch={epoch} playing={playing} /></ErrorBoundary> : <div className="lab-flat"><p>WebGL is not available. The numbers below are complete.</p></div>}</div>
      <dl className="lab-facts"><div><dt>Still in orbit</dt><dd>{Math.round((100 * s.in_orbit) / c.event.simulated)} %</dd></div><div><dt>Spread along the orbit</dt><dd>{s.along_deg == null ? "—" : `${s.along_deg.toFixed(0)}°`}</dd></div><div><dt>Spread of orbit planes</dt><dd>{s.plane_deg == null ? "—" : `${s.plane_deg.toFixed(0)}°`}</dd></div><div><dt>Passes within 1 km of a satellite at {c.params.watch_km} km</dt><dd>{s.passes_1km_year.toFixed(2)} a year</dd></div></dl></div>
    <div className="lab-play"><button onClick={() => setPlaying(!playing)} aria-label={playing ? "Pause" : "Play"}>{playing ? "❚❚" : "▶"}</button><input type="range" min={0} max={c.times_s.length - 1} step={1} value={k} aria-label="Time after the event" aria-valuetext={span(c.times_s[k] ?? 0)} onChange={(e) => { epoch.current = { k: +e.target.value, tau: 0, hold: 0 }; setK(+e.target.value); setPlaying(false); }} /><span>{span(c.times_s[k] ?? 0)}</span></div>
    <p className="lab-muted">Sizes of the dots are symbolic; positions are calculated for each of the {c.fragments.i.length} largest fragments. The slider moves in ever longer steps, from minutes to years.</p>
    <div className="lab-two"><section className="lab-card"><h3>Fragments still in orbit</h3><LineChart logX label="Share of fragments in orbit over time" x={(d) => span(d * 86400)} y={(v) => `${v.toFixed(0)} %`} yMax={100} series={[{ name: "In orbit", color: PAIR[0], points: days.map((x) => [x.t_s / 86400, (100 * x.in_orbit) / c.event.simulated]) }]} /></section>
      <section className="lab-card"><h3>How the cloud spreads</h3><LineChart logX label="Spread of the cloud over time" x={(d) => span(d * 86400)} y={(v) => `${v.toFixed(0)}°`} yMax={360} series={[{ name: "Along the orbit", color: PAIR[0], points: days.map((x) => [x.t_s / 86400, x.along_deg ?? 0]) }, { name: "Orbit planes", color: PAIR[1], dash: "7 4", points: days.map((x) => [x.t_s / 86400, x.plane_deg ?? 0]) }]} /></section></div>
    <section className="lab-card"><h3>Compared with reality</h3><p>{REAL} <a href={config.sources.cosmos?.url} target="_blank" rel="noreferrer">NASA's count</a> · <a href={config.sources.breakup?.url} target="_blank" rel="noreferrer">Break-up model</a></p><p className="lab-muted">Not included: sunlight pressure, the pull of the Sun and Moon, tumbling, and the 11-year solar cycle.</p></section></>}>
    <div className="lab-actions" role="group" aria-label="Kind of event">{["collision", "explosion"].map((x) => <button key={x} aria-pressed={f.p.kind === x} onClick={() => f.setP((o) => ({ ...o, kind: x }))}>{x === "collision" ? "Collision" : "Explosion"}</button>)}</div>
    {f.p.kind === "collision" && <>{f.field("target_kg", "Satellite", "kg", 10, [1, 9000], true)}{f.field("projectile_kg", "What hits it", "kg", 0.1, [0.001, 9000], true)}{f.field("speed_km_s", "Impact speed", "km/s", 0.5, [1, 15])}</>}
    {f.field("altitude_km", "Altitude", "km", 10, [250, 1500])}{f.field("inclination_deg", "Tilt of the orbit", "°", 1, [0, 180])}{f.field("years", "Follow it for", "years", 0.1, [0.1, 50], true)}{f.field("min_size_m", "Smallest fragment", "m", 0.01, [0.05, 0.3])}{f.field("density_factor", "Air density", "× average", 0.1, [0.2, 5])}{f.field("watch_km", "Watch a satellite at", "km", 10, [200, 1500])}
    <label className="lab-check"><input type="checkbox" checked={f.p.rocket_body} onChange={(e) => f.setP((o) => ({ ...o, rocket_body: e.target.checked }))} /> It is a rocket stage</label></Frame>;
}

function Down() {
  const f = useForm<Reentry>("reentry", { altitude_km: 400, area_to_mass: 0.02, density_factor: 1 }), d = f.study.data, names = ["Quiet Sun (half)", "Average", "Active Sun (three times)"], colors = ["#338ced", "#e76624", "#00a888"];
  const mid = d?.curves[1].lifetime_days;
  return <Frame title="Coming down" text="Even at hundreds of kilometres there is a little air. It slows debris until it falls and burns up." busy={f.study.busy} stale={f.stale} error={f.study.error} onRun={() => f.run()} out={!d ? <p className="lab-empty" role="status">Falling…</p> : <>
    <section className="lab-verdict"><div><small>From {d.params.altitude_km} km, in average air</small><h2>{mid == null ? `Still up after ${d.limit_years} years` : `Down in ${mid < 700 ? `${mid.toFixed(0)} days` : years(mid / 365.25)}`}</h2></div><p>The Sun swells the upper air and thins it again. The same object could last {d.curves.map((c) => (c.lifetime_days == null ? `over ${d.limit_years} years` : c.lifetime_days < 700 ? `${c.lifetime_days.toFixed(0)} days` : years(c.lifetime_days / 365.25))).join(", ")} in thin, average or dense air.</p></section>
    <section className="lab-card"><h3>Altitude</h3><LineChart label="Altitude over time" yMin={100} x={(v) => (v < 1000 ? `${v.toFixed(0)} d` : `${(v / 365.25).toFixed(0)} y`)} y={(v) => `${v.toFixed(0)} km`} series={d.curves.map((c, i) => ({ name: names[i], color: colors[i], dash: ["", "7 4", "2 4"][i] || undefined, points: c.t_days.map((t, j) => [t, c.alt_km[j]]) }))} H={280} /><p className="lab-muted">The fall is slow for most of the time and very fast at the end. Counted as down at 120 km.</p></section></>}>
    {f.field("altitude_km", "Starting altitude", "km", 10, [150, 1000])}{f.field("area_to_mass", "Lightness", "m²/kg", 0.001, [0.001, 2], true)}<p className="lab-muted">A solid satellite is about 0.01, a thin panel fragment 0.2, foil 1 or more.</p>{f.field("density_factor", "Air density", "× average", 0.1, [0.2, 5])}</Frame>;
}

function Chain() {
  const f = useForm<Cascade>("cascade", { altitude_km: 900, thickness_km: 200, objects: 1500, fragments: 3000, launches: 30, removed: 10, mass_kg: 1000, area_m2: 8, years: 200, density_factor: 1 }), d = f.study.data, colors = ["#e76624", "#338ced", "#00a888"];
  const pick = (col: number) => d!.runs.map((r, i) => ({ name: r.name, color: colors[i], dash: ["", "7 4", "2 4"][i] || undefined, points: r.rows.map((x) => [x[0], x[col]] as [number, number]) })), end = d?.runs.map((r) => r.rows[r.rows.length - 1]);
  return <Frame title="Chain reaction" text="Collisions make fragments, and fragments cause collisions: the Kessler syndrome. This is the simplest honest model of it." busy={f.study.busy} stale={f.stale} error={f.study.error} onRun={() => f.run()} out={!d || !end ? <p className="lab-empty" role="status">Counting centuries…</p> : <>
    <section className="lab-verdict"><div><small>After {d.params.years} years with no more launches</small><h2>{end[1][2] > 1.5 * d.params.fragments ? "The debris still grows" : end[1][2] > 0.7 * d.params.fragments ? "The debris barely shrinks" : "The debris slowly clears"}</h2></div><p>Fragments go from {d.params.fragments.toLocaleString("en-US")} to {Math.round(end[1][2]).toLocaleString("en-US")}; with launches going on, to {Math.round(end[0][2]).toLocaleString("en-US")}; removing {d.params.removed} objects a year, to {Math.round(end[2][2]).toLocaleString("en-US")}. At the start there is one destructive collision every {(1 / d.first_year_collisions).toFixed(0)} years on average. Only {Math.round(100 * d.lethal_share)} % of the fragments are heavy enough to shatter such a satellite.</p></section>
    <div className="lab-two"><section className="lab-card"><h3>Fragments over 10 cm</h3><LineChart label="Fragments over time" x={(v) => `${v.toFixed(0)} y`} y={(v) => (v >= 1000 ? `${+(v / 1000).toFixed(1)}k` : v.toFixed(0))} series={pick(2)} /></section><section className="lab-card"><h3>Destructive collisions so far</h3><LineChart label="Accumulated collisions over time" x={(v) => `${v.toFixed(0)} y`} y={(v) => `${+v.toFixed(1)}`} series={pick(3)} /></section></div>
    <p className="lab-muted">One altitude band, treated as a box of evenly mixed objects; average rates only, no avoidance manoeuvres. It shows the mechanism, not a forecast. Falling out of this band takes an intact object {years(d.fall_years.intact)} and a fragment {years(d.fall_years.fragment)}.</p></>}>
    {f.field("altitude_km", "Altitude", "km", 10, [500, 1400])}{f.field("objects", "Satellites and stages", "", 0, [10, 20000], true)}{f.field("fragments", "Fragments today", "", 100, [0, 50000])}{f.field("launches", "New objects a year", "", 1, [0, 500])}{f.field("removed", "Removed a year", "", 1, [0, 200])}{f.field("mass_kg", "Mass of each", "kg", 10, [50, 9000], true)}{f.field("years", "Look ahead", "years", 10, [20, 500])}</Frame>;
}

function Crossing({ config }: { config: LabConfig }) {
  const [angle, setAngle] = useState(90), [v, setV] = useState(7.59), [t, setT] = useState(30), [m, setM] = useState(250), c = crossing(v, angle);
  return <div className="lab-two"><section className="lab-card"><h2>Why orbits that cross can collide</h2><p>Debris does not chase satellites. Two orbits cross, and now and then both objects reach the crossing at the same moment.</p>
    <Slider f={{ key: "a", label: "Angle between the paths", unit: "°", step: 5 }} value={angle} limits={[0, 180]} onChange={setAngle} /><Slider f={{ key: "v", label: "Speed of each", unit: "km/s", step: 0.01 }} value={v} limits={[3, 8]} onChange={setV} />
    <dl className="lab-facts"><div><dt>They meet at</dt><dd>{c.kms.toFixed(1)} km/s</dd></div><div><dt>That is</dt><dd>{Math.round(c.kms * 3600).toLocaleString("en-US")} km/h</dd></div><div><dt>A 1 kg piece carries</dt><dd>{(c.kms ** 2 / 2).toFixed(0)} MJ</dd></div></dl>
    <div className="lab-scroll"><table><thead><tr><th>Altitude</th><th>Orbital speed</th><th>One orbit</th></tr></thead><tbody>{[200, 400, 550, 800, 2000, 35786].map((h) => { const o = circular(h); return <tr key={h}><td>{h.toLocaleString("en-US")} km</td><td>{o.kms.toFixed(2)} km/s</td><td>{o.minutes < 300 ? `${o.minutes.toFixed(1)} min` : `${Math.floor(o.minutes / 60)} h ${Math.round(o.minutes % 60)} min`}</td></tr>; })}</tbody></table></div></section>
    <section className="lab-card"><h2>Seen too late</h2><p>Suppose the spacecraft spots debris coming straight at 10 km/s and fires at once, sideways. How far can it get?</p>
      <Slider f={{ key: "t", label: "Time left", unit: "s", step: 1 }} value={t} limits={[0, 60]} onChange={setT} /><Slider f={{ key: "m", label: "Spacecraft mass", unit: "kg", step: 10 }} value={m} limits={[50, 1000]} onChange={setM} />
      <dl className="lab-facts"><div><dt>Debris is</dt><dd>{10 * t} km away</dd></div></dl>
      <div className="lab-scroll"><table><thead><tr><th>Engine</th><th>Moves the spacecraft by</th></tr></thead><tbody>{Object.entries(config.thrusters).map(([k, e]) => { const d = (0.5 * e.thrust_n * t * t) / m; return <tr key={k}><td>{e.name}</td><td>{d < 0.01 ? `${(d * 1000).toFixed(1)} mm` : d < 1 ? `${(d * 100).toFixed(0)} cm` : metres(d / 1000)}</td></tr>; })}</tbody></table></div>
      <p>{(0.5 * 10 * t * t) / m < 10 ? "Not even the chemical engine gets clear of a spacecraft-sized target by a safe margin." : "Only the chemical engine moves more than its own size."} And the position of small debris is usually uncertain by tens to hundreds of metres, so a few metres do not make it safe. What remains is turning edge-on, which takes minutes ({duration(600)} in this lab), and a shield, which stops only millimetre-sized particles.</p>
      <p className="lab-muted">Ignores detection delay, turning, engine start-up and orbital motion, all of which make it worse.</p></section></div>;
}
