// Pieces shared by the laboratory's workspaces.
import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorBoundary } from "../../components/ErrorBoundary";
import { PAIR, ShieldChart } from "./charts";
import { LabScene, type Play, type View } from "./LabScene";
import { duration, grams, metres, odds, OUTCOMES, speed, type LabResult, type Strategy } from "./types";

export interface Field { key: string; label: string; unit: string; step: number; log?: boolean; digits?: number; max?: number }
const WORDS: Record<string, string> = { "+T": "forwards", "-T": "backwards", "+R": "away from Earth", "-R": "towards Earth", "+N": "to the left", "-N": "to the right" };
export function Slider({ f, value, limits, onChange }: { f: Field; value: number; limits: [number, number]; onChange: (v: number) => void }) {
  const [lo, hi] = limits, a = f.log ? Math.log10(lo) : lo, b = f.log ? Math.log10(hi) : hi;
  const shown = f.key === "target_pc" ? odds(value) : `${+value.toPrecision(3)} ${f.unit}`;
  return <label className="lab-slider"><span>{f.label}<b>{shown}</b></span>
    <input type="range" min={a} max={b} step={f.log ? (b - a) / 200 : f.step} value={f.log ? Math.log10(value) : value} aria-valuetext={shown} onChange={(e) => onChange(f.log ? Math.min(hi, Math.max(lo, +(10 ** +e.target.value).toPrecision(3))) : +e.target.value)} /></label>;
}


/** Ask the laboratory for a study. Keeps the last answer while a new one is computed; only the newest request counts. */
export function useStudy<T>() {
  const [state, set] = useState<{ data: T | null; busy: boolean; error: string | null }>({ data: null, busy: false, error: null }), seq = useRef(0);
  useEffect(() => () => { seq.current++; }, []);
  const run = useCallback(async (path: string, body: unknown): Promise<T | null> => {
    const n = ++seq.current;
    set((s) => ({ ...s, busy: true, error: null }));
    try {
      const r = await fetch(`/api/aegis/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), b = await r.json().catch(() => null);
      if (!r.ok || !b) throw new Error(typeof b?.detail === "string" ? b.detail : `The server answered ${r.status}`);
      if (n === seq.current) set({ data: b as T, busy: false, error: null });
      return b as T;
    } catch (e) { if (n === seq.current) set((s) => ({ ...s, busy: false, error: (e as Error).message })); return null; }
  }, []);
  return { ...state, run };
}

/** One replay clock shared by every picture on screen. */
export function usePlay(seconds: number) {
  const play = useRef<Play>({ u: 0, playing: true }), [u, setU] = useState(0), [playing, setPlaying] = useState(true);
  useEffect(() => {
    let id = 0, last = performance.now(), shown = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000); last = now;
      if (play.current.playing) play.current.u = (play.current.u + dt / seconds) % 1;
      if (now - shown > 100) { shown = now; setU(play.current.u); }
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [seconds]);
  useEffect(() => { play.current.playing = playing; }, [playing]);
  useEffect(() => { if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setPlaying(false); play.current.u = 0.5; } }, []);
  return { play, u, playing, setPlaying, seek: (x: number) => { play.current.u = x; setU(x); setPlaying(false); } };
}
export function PlayBar({ clock, view, setView }: { clock: ReturnType<typeof usePlay>; view: View; setView: (v: View) => void }) {
  return <div className="lab-play"><button onClick={() => clock.setPlaying(!clock.playing)} aria-label={clock.playing ? "Pause" : "Play"}>{clock.playing ? "❚❚" : "▶"}</button>
    <input type="range" min={0} max={1} step={0.002} value={clock.u} aria-label="Replay position" onChange={(e) => clock.seek(+e.target.value)} />
    <div role="group" aria-label="View"><button aria-pressed={view === "encounter"} onClick={() => setView("encounter")}>Encounter</button><button aria-pressed={view === "orbit"} onClick={() => setView("orbit")}>Orbit</button></div></div>;
}

/** Shows what an overlay-free picture cannot: why nothing moves, or what the shield does. */
export function Half({ r, id, onPick, play, view, R, i, gl }: { r: LabResult; id: string; onPick?: (id: string) => void; play: React.MutableRefObject<Play>; view: View; R: number; i: number; gl: boolean }) {
  const s = r.strategies.find((x) => x.id === id) ?? null, o = s && OUTCOMES[s.outcome];
  return <section className="lab-half" style={{ ["--side" as string]: PAIR[i] }} aria-label={i ? "Right strategy" : "Left strategy"}>
    <header>{!onPick ? <b>{s?.name ?? "If you do nothing"}</b> : <select value={id} onChange={(e) => onPick(e.target.value)} aria-label="Strategy shown"><option value="none">Do nothing</option>{r.strategies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>}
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
