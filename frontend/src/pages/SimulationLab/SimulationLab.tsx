// AEGIS, the debris-mitigation laboratory (Phase 12). Hypothetical spacecraft only: it talks to /api/aegis, which keeps no state and
// cannot reach the live mission. Every number on this page is either the server's or the rocket equation in types.ts.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBoundary, webglAvailable } from "../../components/ErrorBoundary";
import { LluviaPanel } from "../../components/Lluvia";
import { CostChart, PAIR, SeparationChart, ShieldChart } from "./charts";
import { extent, LabScene, type Play, type View } from "./LabScene";
import { burn, duration, grams, metres, odds, OUTCOMES, PARTS, speed, years, type LabConfig, type LabResult, type Params, type Strategy } from "./types";
import "./lab.css";

interface Field { key: string; label: string; unit: string; step: number; log?: boolean; digits?: number; max?: number }
const MAIN: Field[] = [{ key: "warning_h", label: "Warning time", unit: "h", step: 0.1 }, { key: "mass_kg", label: "Spacecraft mass", unit: "kg", step: 10 }, { key: "propellant_kg", label: "Propellant left", unit: "kg", step: 0.01, digits: 4 },
  { key: "debris_diameter_m", label: "Debris size", unit: "m", step: 0.01, log: true, digits: 4 }];
const MORE: { title: string; fields: Field[] }[] = [
  { title: "Encounter", fields: [{ key: "altitude_km", label: "Altitude", unit: "km", step: 5 }, { key: "crossing_angle_deg", label: "Crossing angle", unit: "°", step: 5 }, { key: "debris_mass_kg", label: "Debris mass", unit: "kg", step: 0.1, log: true, digits: 5 },
    { key: "target_pc", label: "Allowed risk", unit: "", step: 0, log: true }, { key: "reaction_h", label: "Time to plan a burn", unit: "h", step: 0.1 }, { key: "threats_per_year", label: "Threats per year", unit: "", step: 1 }] },
  { title: "Power and shape", fields: [{ key: "array_w", label: "Solar array", unit: "W", step: 50 }, { key: "battery_wh", label: "Battery", unit: "Wh", step: 20 }, { key: "bus_w", label: "Own consumption", unit: "W", step: 10 },
    { key: "area_min_m2", label: "Area edge-on", unit: "m²", step: 0.1 }, { key: "area_nominal_m2", label: "Area normally", unit: "m²", step: 0.1 }, { key: "area_max_m2", label: "Area broadside", unit: "m²", step: 0.1 }, { key: "density_factor", label: "Air density", unit: "× average", step: 0.1 }] },
  { title: "Shield", fields: [{ key: "bumper_mm", label: "Outer plate", unit: "mm", step: 0.1 }, { key: "spacing_mm", label: "Gap", unit: "mm", step: 5 }, { key: "wall_mm", label: "Inner wall", unit: "mm", step: 0.1 }] },
];
const WORDS: Record<string, string> = { "+T": "forwards", "-T": "backwards", "+R": "away from Earth", "-R": "towards Earth", "+N": "to the left", "-N": "to the right" };
const VERDICT = { strategy_found: "Recommended", no_feasible_mitigation: "No feasible mitigation", no_action_needed: "No action needed", protected: "Protected by the shield" };

function Slider({ f, value, limits, onChange }: { f: Field; value: number; limits: [number, number]; onChange: (v: number) => void }) {
  const [lo, hi] = limits, a = f.log ? Math.log10(lo) : lo, b = f.log ? Math.log10(hi) : hi;
  const shown = f.key === "target_pc" ? odds(value) : `${+value.toPrecision(3)} ${f.unit}`;
  return <label className="lab-slider"><span>{f.label}<b>{shown}</b></span>
    <input type="range" min={a} max={b} step={f.log ? (b - a) / 200 : f.step} value={f.log ? Math.log10(value) : value} aria-valuetext={shown} onChange={(e) => onChange(f.log ? Math.min(hi, Math.max(lo, +(10 ** +e.target.value).toPrecision(3))) : +e.target.value)} /></label>;
}

/** Shows what an overlay-free picture cannot: why nothing moves, or what the shield does. */
function Half({ r, id, onPick, play, view, R, i, gl }: { r: LabResult; id: string; onPick: (id: string) => void; play: React.MutableRefObject<Play>; view: View; R: number; i: number; gl: boolean }) {
  const s = r.strategies.find((x) => x.id === id) ?? null, o = s && OUTCOMES[s.outcome];
  return <section className="lab-half" style={{ ["--side" as string]: PAIR[i] }} aria-label={i ? "Right strategy" : "Left strategy"}>
    <header><select value={id} onChange={(e) => onPick(e.target.value)} aria-label="Strategy shown"><option value="none">Do nothing</option>{r.strategies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
      {o ? <span className={`lab-pill ${o.tone}`}>{o.label}</span> : <span className="lab-pill bad">Risk {odds(r.baseline.pc)}</span>}</header>
    <div className="lab-view">{s?.id === "shield" ? <div className="lab-flat"><ShieldChart s={s} /></div>
      : s?.id === "removal" && s.outcome === "concept_only" ? <div className="lab-flat"><dl className="lab-kv"><dt>Reach the object</dt><dd>{speed(s.detail.reach_m_s)}</dd><dt>Bring it down</dt><dd>{speed(s.detail.deorbit_m_s)}</dd><dt>Servicer propellant</dt><dd>{grams(s.detail.propellant_kg * 1000)}</dd></dl><p>{s.detail.note}</p></div>
      : gl ? <ErrorBoundary fallback={(e) => <div className="lab-flat"><p>3D view failed: {e.message}</p></div>}><LabScene r={r} s={s} play={play} view={view} R={R} color={PAIR[i]} /></ErrorBoundary> : <div className="lab-flat"><p>WebGL is not available, so there is no 3D view. The numbers below are complete.</p></div>}
      {s?.outcome === "not_possible" && s.id !== "shield" && <div className="lab-over">Not possible here</div>}</div>
    <dl className="lab-facts"><div><dt>Chance of collision</dt><dd>{s ? odds(s.pc) : odds(r.baseline.pc)}</dd></div><div><dt>Miss distance</dt><dd>{metres(s ? s.miss_km : r.baseline.miss_km)}</dd></div>
      <div><dt>Speed change</dt><dd>{s ? speed(s.delta_v_m_s) : "0"}</dd></div><div><dt>Propellant</dt><dd>{s ? grams(s.propellant_g) : "0"}</dd></div></dl>
    <p>{s ? s.reasons[0] ?? (s.direction ? `${s.id === "differential_drag" ? `Turns ${s.direction === "-T" ? "broadside to slow down" : "edge-on to slow down less"}` : `Pushes ${WORDS[s.direction]}`} ${s.start_h!.toFixed(1)} h from now, for ${duration(s.detail.thrusting_s ?? s.action_h * 3600)}.` : "") : "The spacecraft keeps its course."}</p>
  </section>;
}

function Bench({ config }: { config: LabConfig }) {
  const [mass, setMass] = useState(250), [dv, setDv] = useState(0.1), [tank, setTank] = useState(1);
  return <section className="lab-card"><h2>Propulsion bench</h2><p className="lab-muted">One push, by the rocket equation. It says what the engine needs, not whether the encounter is avoided.</p>
    <div className="lab-row3"><Slider f={{ key: "m", label: "Mass", unit: "kg", step: 10 }} value={mass} limits={[50, 1000]} onChange={setMass} /><Slider f={{ key: "dv", label: "Speed change", unit: "m/s", step: 0.001 }} value={dv} limits={[0.001, 2.001]} onChange={setDv} /><Slider f={{ key: "t", label: "Propellant", unit: "kg", step: 0.01 }} value={tank} limits={[0, 5]} onChange={setTank} /></div>
    <div className="lab-scroll"><table><thead><tr><th>Engine</th><th>Thrust</th><th>Propellant needed</th><th>Time</th><th>Acceleration</th><th>Left in the tank</th></tr></thead><tbody>{Object.entries(config.thrusters).map(([k, t]) => { const b = burn(mass, dv, tank, t.thrust_n, t.isp_s); return <tr key={k}><td>{t.name}</td><td>{t.thrust_n} N</td><td>{grams(b.need_kg * 1000)}</td><td>{duration(b.seconds)}</td><td>{(b.accel * 1000).toPrecision(2)} mm/s²</td><td>{b.enough ? grams(b.left_kg * 1000) : "✕ not enough"}</td></tr>; })}</tbody></table></div></section>;
}

export function SimulationLab() {
  const [config, setConfig] = useState<LabConfig | null>(null), [error, setError] = useState<string | null>(null);
  const [scenario, setScenario] = useState("A"), [params, setParams] = useState<Params | null>(null), [weights, setWeights] = useState<Record<string, number>>({});
  const [r, setR] = useState<LabResult | null>(null), [busy, setBusy] = useState(false), [ran, setRan] = useState("");
  const [pair, setPair] = useState<[string, string]>(["none", "none"]), [view, setView] = useState<View>("encounter"), [review, setReview] = useState<{ choice: string; note: string } | null>(null), [note, setNote] = useState("");
  const [gl] = useState(webglAvailable), play = useRef<Play>({ u: 0, playing: true }), [u, setU] = useState(0), [playing, setPlaying] = useState(true), seq = useRef(0);

  const run = useCallback(async (id: string, p: Params, w: Record<string, number>, fresh: boolean) => {
    const n = ++seq.current;
    setBusy(true); setError(null);
    try {
      const res = await fetch("/api/aegis/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scenario: id, params: p, weights: w }) }), b = await res.json().catch(() => null);
      if (n !== seq.current) return;
      if (!res.ok || !b) throw new Error(typeof b?.detail === "string" ? b.detail : `The server answered ${res.status}`);
      const out = b as LabResult, sel = out.selection, has = (x: string) => out.strategies.some((s) => s.id === x);
      setR(out); setRan(JSON.stringify([id, p, w])); setReview(null); setNote("");
      setPair(([a, c]) => {
        const best = sel.chosen ?? sel.best_partial ?? "none";
        if (!fresh && (a === "none" || has(a)) && (c === "none" || has(c))) return [a, c];
        const other = sel.ranking.find((x) => x.id !== best && (best !== "chemical" || x.id === "hall"))?.id;
        return [other ?? "none", best];
      });
    } catch (e) { if (n === seq.current) setError((e as Error).message); } finally { if (n === seq.current) setBusy(false); }
  }, []);
  const open = useCallback((c: LabConfig, id: string, w: Record<string, number>) => { const p = c.scenarios.find((s) => s.id === id)!.params; setScenario(id); setParams(p); void run(id, p, w, true); }, [run]);
  useEffect(() => {
    let alive = true;
    fetch("/api/aegis/config").then(async (x) => { if (!x.ok) throw new Error(x.status === 404 ? "the laboratory is switched off on this server" : `the server answered ${x.status}`); return x.json() as Promise<LabConfig>; })
      .then((c) => { if (!alive) return; const want = (new URLSearchParams(location.search).get("scenario") ?? "A").toUpperCase(); setConfig(c); setWeights(c.weights); open(c, c.scenarios.some((s) => s.id === want) ? want : "A", c.weights); }).catch((e) => alive && setError((e as Error).message));
    return () => { alive = false; };
  }, [open]);
  useEffect(() => { // one clock for both halves; a closer look around the encounter itself
    let id = 0, last = performance.now(), shown = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000); last = now;
      if (play.current.playing) play.current.u = (play.current.u + dt / (view === "encounter" ? 9 : 24)) % 1;
      if (now - shown > 100) { shown = now; setU(play.current.u); }
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [view]);
  useEffect(() => { play.current.playing = playing; }, [playing]);
  useEffect(() => { if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setPlaying(false); play.current.u = 0.5; } }, []);

  const shown = useMemo(() => (r ? pair.map((id) => r.strategies.find((s) => s.id === id) ?? null) : []) as (Strategy | null)[], [r, pair]);
  const R = useMemo(() => (r ? extent(r, shown) : 300), [r, shown]);
  const stale = !!params && !!ran && JSON.stringify([scenario, params, weights]) !== ran;
  const set = (k: string, v: unknown) => setParams((p) => {
    const q = { ...p!, [k]: v } as Params; // keep the three areas in order
    if (k === "area_min_m2") { q.area_nominal_m2 = Math.max(q.area_nominal_m2, q.area_min_m2); q.area_max_m2 = Math.max(q.area_max_m2, q.area_nominal_m2); }
    if (k === "area_nominal_m2") { q.area_min_m2 = Math.min(q.area_min_m2, q.area_nominal_m2); q.area_max_m2 = Math.max(q.area_max_m2, q.area_nominal_m2); }
    if (k === "area_max_m2") { q.area_nominal_m2 = Math.min(q.area_nominal_m2, q.area_max_m2); q.area_min_m2 = Math.min(q.area_min_m2, q.area_nominal_m2); }
    return q;
  });
  const save = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ exported_utc: new Date().toISOString(), note: "Hypothetical laboratory experiment. Not a command and not flight advice.", operator_review: review, ...r }, null, 1)], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = `vyoma-aegis-${scenario}.json`; a.click(); URL.revokeObjectURL(url);
  };
  if (!config || !params) return <main className="lab"><LabHeader /><p className="lab-empty" role="status">{error ? `The laboratory cannot start: ${error}.` : "Opening the laboratory…"}</p></main>;
  const sel = r?.selection, chosen = r?.strategies.find((s) => s.id === (sel?.chosen ?? sel?.best_partial));
  return <main className="lab"><LabHeader />
    <nav className="lab-scenarios" aria-label="Scenarios">{config.scenarios.map((s) => <button key={s.id} aria-pressed={s.id === scenario} onClick={() => open(config, s.id, weights)}><b>{s.id}</b><span>{s.title}</span></button>)}</nav>
    <div className="lab-grid">
      <aside className="lab-card lab-controls"><h2>Experiment {scenario}</h2><p className="lab-muted">{config.scenarios.find((s) => s.id === scenario)!.question}</p>
        {MAIN.map((f) => <Slider key={f.key} f={f} value={params[f.key]} limits={config.limits[f.key]} onChange={(v) => set(f.key, v)} />)}
        <fieldset><legend>Engines on board</legend>{Object.entries(config.thrusters).map(([k, t]) => <label key={k}><input type="checkbox" checked={params.thrusters.includes(k)} onChange={(e) => set("thrusters", Object.keys(config.thrusters).filter((x) => (x === k ? e.target.checked : params.thrusters.includes(x))))} /> {t.name}</label>)}
          <label><input type="checkbox" checked={params.abep} onChange={(e) => set("abep", e.target.checked)} /> Air-breathing plasma (experimental)</label></fieldset>
        {MORE.map((g) => <details key={g.title}><summary>{g.title}</summary>{g.fields.map((f) => <Slider key={f.key} f={f} value={params[f.key]} limits={config.limits[f.key]} onChange={(v) => set(f.key, v)} />)}
          {g.title === "Power and shape" && <label className="lab-check"><input type="checkbox" checked={params.long_eclipse} onChange={(e) => set("long_eclipse", e.target.checked)} /> Orbit with the longest eclipses</label>}</details>)}
        <details><summary>What matters most</summary>{PARTS.map((p) => <Slider key={p.key} f={{ key: p.key, label: p.label, unit: "×", step: 0.5 }} value={weights[p.key] ?? 1} limits={[0, 10]} onChange={(v) => setWeights((w) => ({ ...w, [p.key]: v }))} />)}</details>
        <div className="lab-actions"><button className="primary" disabled={busy || !stale} onClick={() => run(scenario, params, weights, false)}>{busy ? "Simulating…" : stale ? "Run experiment" : "Up to date"}</button><button disabled={busy} onClick={() => { setWeights(config.weights); open(config, scenario, config.weights); }}>Reset</button></div>
        {error && <p className="lab-error" role="alert">{error}</p>}
      </aside>
      <div className="lab-main" aria-busy={busy}>{r && sel ? <>
        <section className={`lab-verdict ${sel.verdict}`} aria-live="polite"><div><small>{VERDICT[sel.verdict]}</small><h2>{sel.verdict === "strategy_found" ? chosen?.name : sel.verdict === "protected" ? "Whipple shield" : sel.verdict === "no_action_needed" ? "Stay on course" : chosen ? `${chosen.name} is the best that can be done` : "Nothing helps"}</h2></div>
          <p>{sel.why.join(" ")}</p>{stale && !busy && <p className="lab-stale">You changed the settings. These results are from the previous run.</p>}</section>
        <div className="lab-split">{([0, 1] as const).map((i) => <Half key={i} i={i} r={r} id={pair[i]} onPick={(id) => setPair((p) => (i ? [p[0], id] : [id, p[1]]))} play={play} view={view} R={R} gl={gl} />)}</div>
        <div className="lab-play"><button onClick={() => setPlaying(!playing)} aria-label={playing ? "Pause" : "Play"}>{playing ? "❚❚" : "▶"}</button>
          <input type="range" min={0} max={1} step={0.002} value={u} aria-label="Replay position" onChange={(e) => { play.current.u = +e.target.value; setU(+e.target.value); setPlaying(false); }} />
          <div role="group" aria-label="View"><button aria-pressed={view === "encounter"} onClick={() => setView("encounter")}>Encounter</button><button aria-pressed={view === "orbit"} onClick={() => setView("orbit")}>Orbit</button></div></div>
        <p className="lab-muted">{view === "encounter" ? `Seen from the spacecraft's original position. Distances are to scale and the same on both sides; the spacecraft and debris are drawn far larger than real. The debris really passes at ${r.baseline.relative_speed_km_s.toFixed(1)} km/s. ${2 * Math.max(...r.params.sigma_debris_rtn_m) < 1.4 * R ? "Amber: where the debris could be (2σ)." : `Its position is uncertain by ± ${2 * Math.max(...r.params.sigma_debris_rtn_m)} m (2σ), more than this view shows.`}`
          : "The last orbit before the encounter, to scale. The avoidance itself is hundreds of metres, too small to see from here. Coloured: where the strategy acts."}</p>
        <section className="lab-card"><h2>Distance from the original path</h2><SeparationChart r={r} pair={shown} /></section>
        <section className="lab-card"><h2>All strategies</h2><div className="lab-scroll"><table><thead><tr><th>Strategy</th><th>Result</th><th>Collision chance</th><th>Miss</th><th>Speed change</th><th>Propellant</th><th>Energy</th><th>Technology</th></tr></thead><tbody>
          <tr><td>Do nothing</td><td /><td>{odds(r.baseline.pc)}</td><td>{metres(r.baseline.miss_km)}</td><td>0</td><td>0</td><td>0</td><td /></tr>
          {r.strategies.map((s) => <tr key={s.id} className={s.id === sel.chosen ? "chosen" : ""}><td>{s.id === sel.chosen ? "★ " : ""}{s.name}<small>{s.reasons[0]}</small></td><td><span className={`lab-pill ${OUTCOMES[s.outcome].tone}`}>{OUTCOMES[s.outcome].label}</span></td><td>{odds(s.pc)}</td><td>{metres(s.miss_km)}</td>
            <td>{s.pc == null ? "—" : speed(s.delta_v_m_s)}</td><td>{s.pc == null ? "—" : grams(s.propellant_g)}</td><td>{s.pc == null ? "—" : `${s.energy_wh.toFixed(0)} Wh`}</td><td>{s.source ? <a href={config.sources[s.source].url} target="_blank" rel="noreferrer" title={config.sources[s.source].title}>{s.maturity}</a> : s.maturity}</td></tr>)}</tbody></table></div></section>
        <div className="lab-two">{sel.ranking.length > 0 && <section className="lab-card"><h2>Why this one</h2><CostChart ranking={sel.ranking} /></section>}
          {r.lifetime.length > 0 && <section className="lab-card"><h2>How long the propellant lasts</h2><p className="lab-muted">With {r.params.threats_per_year} such threats a year, moving out and back each time, plus making up for air drag.</p>
            <div className="lab-scroll"><table><thead><tr><th>Engine</th><th>Avoidance / year</th><th>Air drag / year</th><th>Tank lasts</th></tr></thead><tbody>{r.lifetime.map((l) => <tr key={l.id}><td>{l.name}</td><td>{grams(l.avoidance_kg_per_year * 1000)}</td><td>{grams(l.drag_makeup_kg_per_year * 1000)}</td><td><b>{years(l.years)}</b></td></tr>)}</tbody></table></div>{r.lifetime.every((l) => l.drag_makeup_kg_per_year > 3 * l.avoidance_kg_per_year) && <p className="lab-muted">Air drag, not debris, empties this tank. The engine matters more for staying in orbit than for any single encounter.</p>}</section>}</div>
        <section className="lab-card lab-review"><h2>Operator review</h2>{review ? <p>Recorded: <b>{review.choice}</b>{review.note && ` · ${review.note}`}. <button onClick={() => setReview(null)}>Change</button></p>
          : <div className="lab-actions"><input value={note} maxLength={300} placeholder="Reason (optional)" aria-label="Reason" onChange={(e) => setNote(e.target.value)} /><button onClick={() => setReview({ choice: "agreed", note })}>Agree</button><button onClick={() => setReview({ choice: "disagreed", note })}>Disagree</button></div>}
          <p className="lab-muted">Your review is kept only in the file you save. Nothing here can command a spacecraft.</p><button onClick={save}>Save this experiment</button></section>
        <details className="lab-card"><summary>Assumptions</summary><ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}{Object.values(config.thrusters).map((t) => <li key={t.name}>{t.name}: {t.thrust_n} N, {t.isp_s} s{t.power_w ? `, ${t.power_w} W` : ""} ({t.basis}).</li>)}</ul>
          <h3>Sources</h3><ul>{Object.values(config.sources).map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a></li>)}</ul></details>
        <Bench config={config} />
      </> : <p className="lab-empty" role="status">{error ? "No result yet." : "Flying every strategy through the full simulation…"}</p>}</div>
    </div><LluviaPanel /></main>;
}

function LabHeader() {
  return <header className="lab-head"><Link to="/">← VYOMA</Link><div><h1>AEGIS <span>Debris Mitigation Laboratory</span></h1><p>What can a spacecraft physically do about debris, and what does each answer cost?</p></div><span className="lab-badge">HYPOTHETICAL · separate from the live mission</span></header>;
}
