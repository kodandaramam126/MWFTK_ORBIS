// Mission AEGIS-01: one threatened spacecraft, seven chapters, real calculations behind each. The operator makes the choices.
import { useCallback, useEffect, useMemo, useState } from "react";
import { webglAvailable } from "../../components/ErrorBoundary";
import { LineChart, PAIR, SeparationChart, type Series } from "./charts";
import { Half, PlayBar, usePlay, useStudy } from "./controls";
import { extent, type View } from "./LabScene";
import { duration, grams, metres, odds, OUTCOMES, speed, type LabConfig, type LabResult, type Recovery, type Strategy, type Timing } from "./types";

const CRAFT = { altitude_km: 550, mass_kg: 250, propellant_kg: 5, battery_wh: 1200, thrusters: ["chemical", "hall"] };
const CHAPTERS = ["The threat", "Parallel universes", "Plasma or chemical", "The Sun disappears", "The best moment", "The encounter", "Back to work"];
const TIMES = [48, 24, 12, 6, 1.5];
const short = (h: number) => `${h} h before`;

export function Mission({ config, onArena }: { config: LabConfig; onArena: () => void }) {
  const [step, setStep] = useState(0), [commit, setCommit] = useState(24), [pick, setPick] = useState<string | null>(null), [approved, setApproved] = useState(false), [weak, setWeak] = useState(false);
  const main = useStudy<LabResult>(), dark = useStudy<LabResult>(), timing = useStudy<Timing>(), back = useStudy<Recovery>();
  const [view, setView] = useState<View>("orbit"), clock = usePlay(view === "encounter" ? 9 : 24), [gl] = useState(webglAvailable);
  const base = useMemo(() => ({ ...config.scenarios[0].params, ...CRAFT }), [config]);
  const fly = main.run, flyDark = dark.run, time = timing.run, undo = back.run;
  useEffect(() => { void fly("run", { scenario: "A", params: { ...base, warning_h: commit } }); setApproved(false); }, [fly, base, commit]);
  useEffect(() => { if (step === 3) void flyDark("run", { scenario: "A", params: { ...base, warning_h: 1.5, long_eclipse: true, battery_wh: weak ? 120 : CRAFT.battery_wh } }); }, [step, weak, flyDark, base]);
  useEffect(() => { if (step === 4) void time("timing", { estimate_m: [50, 300] }); }, [step, time]);
  const r = main.data, by = useCallback((x: LabResult | null, id: string) => x?.strategies.find((s) => s.id === id) ?? null, []);
  const usable = r?.strategies.filter((s) => s.outcome === "meets_target" && s.maturity !== "experimental") ?? [], chosen = by(r, pick ?? "") ?? by(r, r?.selection.chosen ?? "");
  const canUndo = !!chosen && chosen.id in config.thrusters;
  useEffect(() => { if (step === 6 && approved && canUndo) void undo("recover", { scenario: "A", params: { ...base, warning_h: commit }, strategy: chosen!.id }); }, [step, approved, canUndo, chosen?.id, undo, base, commit]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = (n: number) => { setStep(n); setView(n === 0 ? "orbit" : "encounter"); window.scrollTo?.({ top: 0 }); };
  const error = main.error ?? (step === 3 ? dark.error : step === 4 ? timing.error : step === 6 ? back.error : null);
  const show = (...ids: string[]) => { const R = extent(r!, ids.map((id) => by(r, id))); return <><div className={ids.length > 1 ? "lab-split" : ""}>{ids.map((id, i) => <Half key={i} i={i} r={r!} id={id} play={clock.play} view={view} R={R} gl={gl} />)}</div><PlayBar clock={clock} view={view} setView={setView} /></>; };
  const ready = r && !main.busy;
  return <div className="lab-mission">
    <ol className="lab-chapters">{CHAPTERS.map((c, i) => <li key={c}><button aria-current={i === step ? "step" : undefined} onClick={() => go(i)}><i>{i + 1}</i>{c}</button></li>)}</ol>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {!ready ? <p className="lab-empty" role="status">Flying every strategy through the full simulation…</p> : <section aria-label={CHAPTERS[step]} className="lab-chapter">
      {step === 0 && <><div className="lab-story"><h2>A fragment is coming</h2><p>AEGIS-01 watches the Earth from 550 km. A piece of an old satellite, ten centimetres across, is on a crossing orbit. It has no engine and cannot steer; it simply follows its own path at the same speed.</p>
        <p>Neither spacecraft nor camera can see it yet. Ground tracking predicts they will pass <b>{metres(r.baseline.miss_km)}</b> apart at <b>{r.baseline.relative_speed_km_s.toFixed(1)} km/s</b>. Because both positions are uncertain, the chance of a collision is <b>{odds(r.baseline.pc)}</b>, above the allowed {odds(r.params.target_pc)}.</p>
        <dl className="lab-kv"><dt>Altitude</dt><dd>550 km</dd><dt>Orbit</dt><dd>{r.baseline.period_min.toFixed(1)} min</dd><dt>Mass</dt><dd>{CRAFT.mass_kg} kg</dd><dt>Propellant</dt><dd>{CRAFT.propellant_kg} kg</dd><dt>Battery</dt><dd>{CRAFT.battery_wh / 1000} kWh</dd></dl>
        <p className="lab-muted">VYOMA's trained risk models are not used here: they learned from real warning messages, and this encounter has none.</p></div><div>{show("none")}</div></>}
      {step === 1 && <div className="lab-wide"><h2>One spacecraft, {r.strategies.length + 1} futures</h2><p>The same starting point is copied. Each copy tries one answer, {short(commit)}, and is flown through the full physics. Nothing forces them to succeed.</p>
        <div className="lab-universes"><article className="bad"><small>Universe A</small><h3>Do nothing</h3><b>{odds(r.baseline.pc)}</b><span>passes at {metres(r.baseline.miss_km)}</span></article>
          {r.strategies.map((s, i) => <article key={s.id} className={OUTCOMES[s.outcome].tone}><small>Universe {String.fromCharCode(66 + i)}</small><h3>{s.name}</h3><span className={`lab-pill ${OUTCOMES[s.outcome].tone}`}>{OUTCOMES[s.outcome].label}</span>{s.pc != null && <b>{odds(s.pc)}</b>}<span>{s.pc == null ? s.reasons[0] : `${grams(s.propellant_g)} propellant · ${s.energy_wh.toFixed(0)} Wh`}</span></article>)}</div></div>}
      {step === 2 && <div className="lab-wide"><h2>The propulsion dilemma</h2><p>Both engines give the same push here, {speed(by(r, "hall")!.delta_v_m_s)}. Plasma needs <b>{grams(by(r, "hall")!.propellant_g)}</b> of propellant, the chemical engine <b>{grams(by(r, "chemical")!.propellant_g)}</b>. But plasma takes {duration(by(r, "hall")!.detail.thrusting_s)} and 1.47 kW of electricity; the chemical engine takes {duration(by(r, "chemical")!.detail.thrusting_s)} and none.</p>{show("hall", "chemical")}</div>}
      {step === 3 && <div className="lab-wide"><h2>The Sun disappears</h2><p>Now imagine only 90 minutes remain, and the spacecraft is flying into the Earth's shadow. The plasma engine must live off the battery. It may use only 30 % of it; the rest is reserve.</p>
        <div className="lab-actions" role="group" aria-label="Battery"><button aria-pressed={!weak} onClick={() => setWeak(false)}>Healthy battery, 1.2 kWh</button><button aria-pressed={weak} onClick={() => setWeak(true)}>Worn-out battery, 0.12 kWh</button></div>
        {dark.busy || !dark.data ? <p className="lab-empty" role="status">Flying into the shadow…</p> : <Shadow r={dark.data} />}</div>}
      {step === 4 && <div className="lab-wide"><h2>The best moment to act</h2><p>Early, a tiny push is enough, but the forecast is vague and the threat may turn out harmless. Late, you know more, but must push harder.</p>
        {timing.busy || !timing.data ? <p className="lab-empty" role="status">Playing out 20,000 possible futures…</p> : <Moments t={timing.data} />}
        <p className="lab-muted">This chapter uses its own forecast error, which shrinks as the encounter nears. The other chapters keep one fixed error, so that the engines can be compared fairly.</p>
        <h3>Your decision: act</h3><div className="lab-actions" role="group" aria-label="When to act">{TIMES.map((h) => <button key={h} aria-pressed={commit === h} onClick={() => setCommit(h)}>{short(h)}</button>)}</div></div>}
      {step === 5 && <div className="lab-wide"><h2>The encounter</h2>{usable.length ? <><p>You act {short(commit)}. Choose the answer, then approve it. Nothing moves without your approval.</p>
        <div className="lab-actions" role="group" aria-label="Strategy">{usable.map((s) => <button key={s.id} aria-pressed={chosen?.id === s.id} onClick={() => { setPick(s.id); setApproved(false); }}>{s.id === r.selection.chosen ? "★ " : ""}{s.name}</button>)}
          <button className="primary" disabled={approved || !chosen} onClick={() => { setApproved(true); clock.seek(0); clock.setPlaying(true); }}>{approved ? "✓ Approved (simulation only)" : "Approve simulated manoeuvre"}</button></div>
        {approved && chosen ? <>{show("none", chosen.id)}<p className="lab-muted">Left: the ghost, what would have happened without you. Right: the revised flight.</p><SeparationChart r={r} pair={[null, chosen]} /></> : <p className="lab-wait">Waiting for your approval. Without it, the chance of collision stays at {odds(r.baseline.pc)}.</p>}</>
        : <p className="lab-wait">Acting {short(commit)}, no strategy brings the risk below the target. Go back one chapter and act earlier.</p>}</div>}
      {step === 6 && <div className="lab-wide"><h2>Back to work</h2>{!approved || !chosen ? <p className="lab-wait">First approve a manoeuvre in chapter 6.</p> : !canUndo ? <p>{chosen.name} used no propellant. The spacecraft {chosen.id === "ducking" ? "turns back to its normal attitude and carries on" : `is now ${metres(Math.abs(chosen.displacement_rtn_m[1]) / 1000)} from its old place and can drift back the same way`}.</p>
        : back.busy || !back.data ? <p className="lab-empty" role="status">Flying home…</p> : <><Home b={back.data} />
          <div className="lab-summary"><h3>Mission report</h3><dl className="lab-kv"><dt>Chance of collision</dt><dd>{odds(r.baseline.pc)} → {odds(chosen.pc)}</dd><dt>Miss distance</dt><dd>{metres(r.baseline.miss_km)} → {metres(chosen.miss_km)}</dd><dt>Avoid and return fully</dt><dd>{grams(back.data.avoidance_g + back.data.options[1].propellant_g)} of {CRAFT.propellant_kg} kg</dd><dt>New close approaches</dt><dd>{chosen.secondary?.new ?? 0} (against 60 synthetic neighbours)</dd></dl></div></>}</div>}
    </section>}
    <div className="lab-actions lab-next"><button disabled={step === 0} onClick={() => go(step - 1)}>← Back</button>{step < 6 ? <button className="primary" onClick={() => go(step + 1)}>Next: {CHAPTERS[step + 1]} →</button> : <button className="primary" onClick={onArena}>Design your own encounter →</button>}</div>
  </div>;
}

function Shadow({ r }: { r: LabResult }) {
  const hall = r.strategies.find((s) => s.id === "hall")!, chem = r.strategies.find((s) => s.id === "chemical")!, b = hall.battery;
  const pts = b ? b.soc.map((x, i) => [b.start_h + (i + 1) * b.step_h, 100 * x] as [number, number]) : [];
  return <><div className="lab-universes">{[hall, chem].map((s: Strategy) => <article key={s.id} className={OUTCOMES[s.outcome].tone}><h3>{s.name}</h3><span className={`lab-pill ${OUTCOMES[s.outcome].tone}`}>{OUTCOMES[s.outcome].label}</span><b>{odds(s.pc)}</b><span>{speed(s.delta_v_m_s)} · {grams(s.propellant_g)} · {s.energy_wh.toFixed(0)} Wh</span><span>{s.reasons[0] ?? (s.id === "hall" ? "The battery was enough: no pause needed." : "Needs no electricity to push.")}</span></article>)}</div>
    {pts.length > 8 && <section className="lab-card"><h3>Battery while the plasma engine works</h3><LineChart label="Battery charge over time" x={(v) => `${v.toFixed(2)} h`} y={(v) => `${v.toFixed(0)} %`} yMax={100} bands={r.replay.eclipses_h.map(([a, c]) => [Math.max(a, pts[0][0]), Math.min(c, pts[pts.length - 1][0])] as [number, number]).filter(([a, c]) => c > a)} bandName="Earth's shadow" series={[{ name: "Battery", color: PAIR[0], points: pts }, { name: "Reserve for the thruster", color: "#d28e05", dash: "5 4", points: [[pts[0][0], 70], [pts[pts.length - 1][0], 70]] }]} /></section>}</>;
}

export function Moments({ t }: { t: Timing }) {
  const line = (f: (e: Timing["epochs"][number]) => number): [number, number][] => t.epochs.map((e) => [-e.hours, f(e)]), h = (v: number) => `${Math.abs(v).toFixed(0)} h`;
  const s = (name: string, color: string, f: (e: Timing["epochs"][number]) => number): Series[] => [{ name, color, points: line(f) }];
  const times = t.adaptive.acts_at.map((p, i) => [p, t.epochs[i].hours]).filter(([p]) => p > 0.005);
  return <><div className="lab-two"><section className="lab-card"><h3>Push needed, if you act then</h3><LineChart label="Speed change needed against time" x={h} y={(v) => `${+v.toFixed(1)} mm/s`} series={s("Push needed", PAIR[0], (e) => e.dv_if_act_mm_s)} /></section>
    <section className="lab-card"><h3>Chance that the alarm still stands</h3><LineChart label="Chance of a continued alarm against time" x={h} y={(v) => `${v.toFixed(0)} %`} yMax={100} series={s("Alarm still stands", PAIR[1], (e) => 100 * e.alarm_chance)} /></section></div>
    <p><b>Advice at {t.epochs[0].hours} h: {t.advice_now === "wait" ? "wait and keep watching" : "act now"}.</b> In {Math.round(100 * (1 - t.still_needed))} of 100 possible futures the alarm goes away by itself.{" "}
      {times.length > 0 && <>Following the adaptive rule, the spacecraft acts {times.map(([p, hours]) => `${hours} h before in ${Math.round(100 * p)} %`).join(", ")}, and never in {Math.round(100 * t.adaptive.never)} % of them.</>}</p></>;
}

function Home({ b }: { b: Recovery }) {
  const [stop, ret] = b.options;
  return <><p>The spacecraft is safe but off its planned path. It can simply stop drifting, or fly all the way back.</p>
    <section className="lab-card"><h3>Distance from its original place</h3><LineChart label="Offset from the original position over time" x={(v) => `${v.toFixed(0)} h`} y={(v) => metres(v / 1000)} series={[{ name: "Stop drifting", color: PAIR[0], points: stop.t_h.map((t, i) => [t, Math.abs(stop.offset_m[i])]) }, { name: "Return to its place", color: PAIR[1], dash: "7 4", points: ret.t_h.map((t, i) => [t, Math.abs(ret.offset_m[i])]) }]} /></section>
    <div className="lab-scroll"><table><thead><tr><th>Choice</th><th>Extra propellant</th><th>Finished</th><th>Final distance from its place</th></tr></thead><tbody>{b.options.map((o) => <tr key={o.id}><td>{o.id === "stop" ? "Stop drifting" : "Return to its place"}</td><td>{grams(o.propellant_g)}</td><td>{duration(o.done_h * 3600)} after the encounter</td><td>{metres(Math.abs(o.final_offset_m) / 1000)}</td></tr>)}</tbody></table></div></>;
}
