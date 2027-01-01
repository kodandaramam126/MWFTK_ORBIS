import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./api";
import { CraftSelect, useOptions } from "./Protect";
import { ResponseView } from "./ResponseView";
import type { Assessment } from "./response";
import "./response.css";

interface Form { miss_km: number; crossing_deg: number; hours_to_tca: number; altitude_km: number; sigma_scale: number; radius_m: number; covariance: boolean; craft: string; delay: number; error: number;
  own: boolean; own_h: number; own_dv: number; own_dir: string; wait: boolean; wait_h: number; wait_sigma: number; wait_miss: number }
const START: Form = { miss_km: 0.05, crossing_deg: 60, hours_to_tca: 24, altitude_km: 550, sigma_scale: 1, radius_m: 10, covariance: true, craft: "SYN-CHEM", delay: 1, error: 1, own: false, own_h: 6, own_dv: 0.05, own_dir: "+T",
  wait: false, wait_h: 6, wait_sigma: 0.5, wait_miss: 0.3 };
const EXAMPLES: { name: string; text: string; set: Partial<Form> }[] = [
  { name: "Plenty of time", text: "24 hours and a normal engine", set: {} }, { name: "Short warning", text: "Only 3 hours left", set: { hours_to_tca: 3 } }, { name: "Too late", text: "1 hour left", set: { hours_to_tca: 1 } },
  { name: "Weak engine", text: "An electric thruster", set: { craft: "SYN-ELEC", hours_to_tca: 12 } }, { name: "No engine", text: "It cannot move itself", set: { craft: "SYN-NONE" } }, { name: "Unknown uncertainty", text: "No covariance: no probability", set: { covariance: false } } ];
const DIRS: Record<string, [string, number[]]> = { "+T": ["forward", [0, 1, 0]], "-T": ["backward", [0, -1, 0]], "+R": ["away from Earth", [1, 0, 0]], "-R": ["towards Earth", [-1, 0, 0]], "+N": ["left", [0, 0, 1]], "-N": ["right", [0, 0, -1]] };
const LATENCY = ["assessment_min", "review_min", "command_min", "uplink_min", "reserve_min"] as const;

/** EXPLORE: what happens when the assumptions change? Made-up encounters only. */
export function Explore() {
  const o = useOptions();
  const [f, setF] = useState<Form>(START), [res, setRes] = useState<Assessment | null>(null), [prev, setPrev] = useState<Assessment | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const up = (p: Partial<Form>) => setF((x) => ({ ...x, ...p }));
  const run = async (g: Form) => {
    setBusy(true); setErr(null);
    const scale = (d: Record<string, number | string> | undefined, keys: readonly string[], k: number) => d && k !== 1 ? Object.fromEntries(keys.map((q) => [q, Number(d[q]) * k])) : null;
    const body = { source: { kind: "synthetic", miss_km: g.miss_km, crossing_deg: g.crossing_deg, hours_to_tca: g.hours_to_tca, altitude_km: g.altitude_km, sigma_scale: g.sigma_scale, radius_m: g.radius_m, covariance: g.covariance }, spacecraft: g.craft,
      latency: scale(o?.latency, LATENCY, g.delay), execution: scale(o?.execution, ["magnitude", "pointing_deg", "timing_s"], g.error), manual: g.own ? { hours_before: g.own_h, dv_rtn_m_s: DIRS[g.own_dir][1].map((c) => c * g.own_dv) } : null,
      wait: g.wait ? { hours: g.wait_h, sigma_factor: g.wait_sigma, miss_km: g.wait_miss } : null };
    try { const r = await api<Assessment>("/api/response-feasibility/assess", { method: "POST", body: JSON.stringify(body) }); setPrev(res); setRes(r); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const slide = (k: keyof Form, label: string, min: number, max: number, step: number, show: (v: number) => string) => (
    <label>{label}<span className="rv-val mono">{show(f[k] as number)}</span><input type="range" min={min} max={max} step={step} value={f[k] as number} onChange={(e) => up({ [k]: Number(e.target.value) } as Partial<Form>)} /></label>);
  const small = (r: Assessment) => { const c = r.candidates.find((x) => x.candidate_id === r.suggested); return c ? `${c.dv_m_s.toFixed(3)} m/s` : "none"; };
  return (
    <div className="pred orfe">
      <section className="gs-panel"><header className="panel-head"><div><h1>Explore</h1><p className="muted">Change one thing at a time and see what it does to the possible responses.</p></div><span className="tag">MADE-UP EXAMPLES</span></header>
        <div className="ex-cards">{EXAMPLES.map((e) => <button key={e.name} disabled={busy} onClick={() => { const g = { ...START, ...e.set }; setF(g); run(g); }}><b>{e.name}</b><span>{e.text}</span></button>)}</div>
        <details className="ex-more" open={!!res}><summary>Change the values yourself</summary>
          <div className="rv-form sliders">
            {slide("hours_to_tca", "Time until the encounter", 0.5, 72, 0.5, (v) => `${v} h`)}{slide("miss_km", "Passing distance", 0, 5, 0.05, (v) => `${v.toFixed(2)} km`)}{slide("crossing_deg", "Crossing angle", 5, 175, 5, (v) => `${v}°`)}
            {slide("sigma_scale", "Position uncertainty", 0.2, 5, 0.1, (v) => `${v.toFixed(1)} × normal`)}{slide("radius_m", "Combined size", 1, 50, 1, (v) => `${v} m`)}{slide("altitude_km", "Height", 350, 1200, 50, (v) => `${v} km`)}
            {slide("delay", "Delays on the ground", 0, 3, 0.25, (v) => `${v} × normal`)}{slide("error", "Engine errors", 0, 5, 0.5, (v) => `${v} × normal`)}<CraftSelect o={o} value={f.craft} onChange={(craft) => up({ craft })} />
          </div>
          <label className="ex-check"><input type="checkbox" checked={f.covariance} onChange={(e) => up({ covariance: e.target.checked })} /> The uncertainty is known</label>
          <label className="ex-check"><input type="checkbox" checked={f.own} onChange={(e) => up({ own: e.target.checked })} /> Also test my own burn</label>
          {f.own && <div className="rv-form sliders">{slide("own_h", "Start before the encounter", 0.1, 48, 0.1, (v) => `${v.toFixed(1)} h`)}{slide("own_dv", "Push", 0.005, 2, 0.005, (v) => `${v.toFixed(3)} m/s`)}<label>Direction<select value={f.own_dir} onChange={(e) => up({ own_dir: e.target.value })}>{Object.entries(DIRS).map(([k, [t]]) => <option key={k} value={k}>{t}</option>)}</select></label></div>}
          <label className="ex-check"><input type="checkbox" checked={f.wait} onChange={(e) => up({ wait: e.target.checked })} /> Also ask: what if I wait for new data?</label>
          {f.wait && <div className="rv-form sliders">{slide("wait_h", "Wait", 0.5, 48, 0.5, (v) => `${v} h`)}{slide("wait_sigma", "Uncertainty then", 0.1, 2, 0.1, (v) => `${v.toFixed(1)} × now`)}{slide("wait_miss", "Distance then", 0, 3, 0.05, (v) => `${v.toFixed(2)} km`)}</div>}
          <div className="panel-tools"><button className="btn primary" disabled={busy} onClick={() => run(f)}>Calculate</button><button className="btn" disabled={busy} onClick={() => setF(START)}>Reset values</button></div>
        </details>
        {busy && <p role="status">Trying about 3,000 burns. This takes 10 to 60 seconds…</p>}{err && <p className="warn-text" role="alert">{err}</p>}
        {res && prev && <p className="ex-diff">Compared with the previous run: burns that pass <b>{Math.round((prev.counts.worked / prev.counts.tried) * 100)} % → {Math.round((res.counts.worked / res.counts.tried) * 100)} %</b>; suggested push <b>{small(prev)} → {small(res)}</b>.</p>}
        <p className="small">To fly around an encounter in 3D, open the <Link to="/simulator">Simulator</Link>.</p>
      </section>
      {res && <ResponseView a={res} onChange={setRes} review={false} />}
    </div>
  );
}
