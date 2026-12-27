// The proposed satellite: turn it, open it, run it. Every number comes from backend/app/aegis/spacecraft.py, which also shaped the model.
import { useEffect, useMemo, useRef, useState } from "react";
import { ErrorBoundary, webglAvailable } from "../../components/ErrorBoundary";
import { PARTS as COST } from "./types";
import { Slider } from "./controls";
import { ENGINE_PARTS, EngineScene } from "./EngineScene";
import { useZoom, ZoomButtons } from "./Space";
import { INSIDE, SpacecraftScene, type Look } from "./SpacecraftScene";
import { hall, type Spacecraft } from "./types";

const TONE: Record<string, string> = { operational: "good", demonstrated: "info", concept: "warn" }, WORD: Record<string, string> = { operational: "Proven in space", demonstrated: "Tested in space", concept: "Our proposal" };
const START: Look = { explode: 0, xray: false, open: 1, engine: "off", edge: false, spin: true, selected: null };

export function Showroom() {
  const [d, setD] = useState<Spacecraft | null>(null), [error, setError] = useState<string | null>(null), [tab, setTab] = useState<"craft" | "engine" | "numbers">("craft");
  useEffect(() => { let on = true; fetch("/api/aegis/spacecraft").then(async (r) => { if (!r.ok) throw new Error(`the server answered ${r.status}`); return r.json(); }).then((x) => on && setD(x)).catch((e) => on && setError((e as Error).message)); return () => { on = false; }; }, []);
  if (!d) return <p className="lab-empty" role="status">{error ? `The design cannot be loaded: ${error}.` : "Rolling out the spacecraft…"}</p>;
  return <><div className="lab-actions lab-tabs" role="group" aria-label="Views of the spacecraft">{([["craft", "The satellite"], ["engine", "How the plasma engine works"], ["numbers", "Size, mass and power"]] as const).map(([id, n]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{n}</button>)}<span className="lab-muted">A design study by team MWFTK. It has not been built.</span></div>
    {tab === "craft" ? <Satellite d={d} /> : tab === "engine" ? <Engine d={d} /> : <Numbers d={d} />}</>;
}

function Satellite({ d }: { d: Spacecraft }) {
  const [look, setLook] = useState<Look>({ ...START, open: 0 }), live = useRef(look), turn = useRef<{ az: number; set: number | null }>({ az: 0, set: null }), nodes = useRef<Record<string, HTMLElement | null>>({}), [az, setAz] = useState(0), [gl] = useState(webglAvailable), zoom = useZoom();
  live.current = look;
  const set = (p: Partial<Look>) => setLook((o) => ({ ...o, ...p })), part = d.parts.find((p) => p.id === look.selected) ?? null;
  const still = useMemo(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false, []);
  useEffect(() => { const t = setTimeout(() => set({ open: 1, spin: !still }), still ? 0 : 900); return () => clearTimeout(t); }, [still]);
  useEffect(() => { const id = setInterval(() => setAz(Math.round((turn.current.az * 180) / Math.PI)), 120); return () => clearInterval(id); }, []);
  const pick = (id: string | null) => { zoom.current = 1; set({ selected: id, spin: false, ...(id && INSIDE.has(id) && !live.current.xray && live.current.explode < 0.35 ? { xray: true } : {}) }); };
  const groups = [...new Set(d.parts.map((p) => p.group))], i = d.parts.findIndex((p) => p.id === look.selected), step = (n: number) => pick(d.parts[(i + n + d.parts.length) % d.parts.length].id);
  return <div className="show-grid"><section className="show-stage" aria-label="AEGIS-01, 360 degree view">
    {gl ? <ErrorBoundary fallback={(e) => <div className="lab-flat"><p>3D view failed: {e.message}</p></div>}><SpacecraftScene look={live} spots={d.parts} nodes={nodes} onPick={pick} onTouch={() => look.spin && set({ spin: false })} turn={turn} zoom={zoom} /></ErrorBoundary> : <div className="lab-flat"><p>WebGL is not available. All parts are described in the list.</p></div>}
    {gl && <div className="show-spots">{d.parts.map((p) => <button key={p.id} ref={(el) => { nodes.current[p.id] = el; }} className={p.id === look.selected ? "on" : ""} onClick={() => pick(p.id === look.selected ? null : p.id)} aria-label={p.name}><i /><span>{p.name}</span></button>)}</div>}
    {gl && <ZoomButtons zoom={zoom} />}<div className="show-title"><h2>AEGIS-01</h2><p>{d.sizing.span_m.toFixed(1)} m across · {d.budget.total_kg} kg · {(d.sizing.array_w / 1000).toFixed(1)} kW</p></div>
    <div className="show-bar"><div role="group" aria-label="What to see"><button aria-pressed={look.xray} onClick={() => set({ xray: !look.xray })}>See inside</button><button aria-pressed={look.explode > 0} onClick={() => set({ explode: look.explode > 0 ? 0 : 1, open: 1, edge: false })}>Take apart</button><button aria-pressed={look.open < 0.5} onClick={() => set({ open: look.open < 0.5 ? 1 : 0 })}>{look.open < 0.5 ? "Unfold wings" : "Fold wings"}</button>
      <button aria-pressed={look.engine === "hall"} onClick={() => set({ engine: look.engine === "hall" ? "off" : "hall" })}>Plasma engine</button><button aria-pressed={look.engine === "chemical"} onClick={() => set({ engine: look.engine === "chemical" ? "off" : "chemical" })}>Chemical engine</button><button aria-pressed={look.edge} onClick={() => set({ edge: !look.edge, explode: 0 })}>Duck</button></div>
      <label className="show-turn"><button aria-pressed={look.spin} onClick={() => set({ spin: !look.spin, selected: null })} aria-label={look.spin ? "Stop turning" : "Turn automatically"}>{look.spin ? "❚❚" : "⟳"}</button><input type="range" min={0} max={360} value={az} aria-label="Turn the satellite, degrees" onChange={(e) => { turn.current.set = (+e.target.value * Math.PI) / 180; setAz(+e.target.value); if (look.spin) set({ spin: false }); }} /><b>{az}°</b></label></div></section>
    <aside className="lab-card show-info" aria-live="polite">{part ? <><div className="show-head"><span className={`lab-pill ${TONE[part.maturity]}`}>{WORD[part.maturity]}</span><button onClick={() => pick(null)} aria-label="Close">×</button></div><h2>{part.name}</h2><p>{part.does}</p><p className="show-why">{part.why}</p><dl className="lab-kv"><dt>Group</dt><dd>{part.group}</dd><dt>Mass</dt><dd>{part.mass_kg} kg</dd></dl><div className="lab-actions"><button onClick={() => step(-1)}>← Previous</button><button onClick={() => step(1)}>Next →</button></div></>
      : <><h2>A satellite that can protect itself</h2><p>AEGIS-01 watches the Earth and looks after its own safety. It has a thrifty plasma engine for normal days, a strong one for emergencies, a shield for what nobody can see, and a sail to clean up after itself.</p><p className="lab-muted">Drag to turn it, scroll to zoom. Click a dot or a part to learn what it does.</p></>}
      <div className="show-list">{groups.map((g) => <div key={g}><h3>{g}</h3>{d.parts.filter((p) => p.group === g).map((p) => <button key={p.id} aria-pressed={p.id === look.selected} onClick={() => pick(p.id)}>{p.name}</button>)}</div>)}</div></aside></div>;
}

function Engine({ d }: { d: Spacecraft }) {
  const [power, setPower] = useState(d.hall.power_w), [volts, setVolts] = useState(Math.round(d.hall.volts)), [gas, setGas] = useState("xenon"), [on, setOn] = useState(true), [chosen, setChosen] = useState<string | null>(null), nodes = useRef<Record<string, HTMLElement | null>>({}), [gl] = useState(webglAvailable);
  const e = hall(d.hall, power, volts, gas), ref = d.hall.check, part = ENGINE_PARTS.find((p) => p.id === chosen);
  const day = e.thrust_n * 86400 / d.budget.total_kg;
  return <div className="show-grid"><section className="show-stage" aria-label="Cutaway of the plasma engine">{gl ? <ErrorBoundary fallback={(x) => <div className="lab-flat"><p>3D view failed: {x.message}</p></div>}><EngineScene on={on} power={Math.min(1, power / 1800)} speed={e.ion_speed_m_s / ref.ion_speed_m_s} heavy={volts / d.hall.volts} chosen={chosen} nodes={nodes} /></ErrorBoundary> : <div className="lab-flat"><p>WebGL is not available. The calculation beside it is complete.</p></div>}
    {gl && <div className="show-spots always">{ENGINE_PARTS.map((p) => <button key={p.id} ref={(el) => { nodes.current[p.id] = el; }} className={p.id === chosen ? "on" : ""} onClick={() => setChosen(p.id === chosen ? null : p.id)}><i /><span>{p.name}</span></button>)}</div>}
    <div className="show-title"><h2>Hall-effect thruster</h2><p>{part ? part.text : "A quarter is cut away. The real one is 15 cm wide."}</p></div>
    <div className="show-bar"><div className="lab-legend"><span><i style={{ background: "#9fb8c7" }} />Xenon gas</span><span><i style={{ background: "#59f2ff" }} />Electrons</span><span><i style={{ background: "#9e94ff" }} />Ions (plasma beam)</span></div><button aria-pressed={on} onClick={() => setOn(!on)}>{on ? "Switch off" : "Switch on"}</button></div></section>
    <aside className="lab-card show-info"><h2>Run the engine</h2><Slider f={{ key: "p", label: "Electric power", unit: "W", step: 10 }} value={power} limits={[300, 1800]} onChange={setPower} /><Slider f={{ key: "v", label: "Voltage", unit: "V", step: 1 }} value={volts} limits={[150, 450]} onChange={setVolts} />
      <div className="lab-actions" role="group" aria-label="Gas">{Object.keys(d.hall.gases).map((g) => <button key={g} aria-pressed={gas === g} onClick={() => setGas(g)}>{g[0].toUpperCase() + g.slice(1)}</button>)}</div>
      <dl className="lab-kv"><dt>Push</dt><dd>{(e.thrust_n * 1000).toFixed(0)} mN (the weight of {(e.thrust_n / 0.00980665).toFixed(1)} g)</dd><dt>Exhaust speed</dt><dd>{(e.ion_speed_m_s / 1000).toFixed(1)} km/s</dd><dt>Gas used</dt><dd>{e.flow_mg_s.toFixed(1)} mg/s</dd><dt>Specific impulse</dt><dd>{Math.round(e.isp_s)} s</dd><dt>Current</dt><dd>{e.amps.toFixed(1)} A</dd><dt>Ions per second</dt><dd>{(e.ions_per_s / 1e18).toFixed(0)} billion billion</dd><dt>Speed gained in a day</dt><dd>{day.toFixed(0)} m/s</dd></dl>
      <ol className="show-steps"><li>Xenon gas seeps in at the back of the ring.</li><li>Electrons race around the ring, trapped by a magnetic field. They hit the xenon and turn it into plasma.</li><li>The voltage pulls the xenon ions out at enormous speed. That pushes the satellite the other way.</li><li>The cathode adds electrons to the beam, so the satellite stays neutral.</li></ol>
      <p className="lab-muted">Higher voltage uses less gas but gives less push for the same power. {gas !== "xenon" && "For krypton and argon this is the best case: real engines turn less of these gases into plasma. "}Motion is slowed down and particles are symbolic. The formulas are those of <a href={d.source.url} target="_blank" rel="noreferrer">JPL's textbook</a>; for the flight-proven SPT-100 they give 80 mN, as measured.</p></aside></div>;
}

function Numbers({ d }: { d: Spacecraft }) {
  const g = Object.entries(d.budget.groups).sort((a, b) => b[1] - a[1]), max = g[0][1], z = d.sizing;
  const rows: [string, string, string][] = [["Solar power", `${(z.array_w / 1000).toFixed(2)} kW from ${z.array_m2.toFixed(1)} m²`, `${((d.hall.power_w + 300) / 1000).toFixed(2)} kW needed with the plasma engine on`], ["Heat to remove", `${z.waste_w.toFixed(0)} W`, `${z.radiator_m2.toFixed(2)} m² of radiator needed`], ["Speed change, plasma", `${z.delta_v_hall_m_s.toFixed(0)} m/s`, "from 4 kg of xenon"], ["Speed change, chemical", `${z.delta_v_chemical_m_s.toFixed(1)} m/s`, "from 1 kg of hydrazine"],
    ["Area seen from the front", `${z.area_front_m2.toFixed(2)} m²`, "when ducking"], ["Area seen from above", `${z.area_top_m2.toFixed(1)} m²`, "as an air brake"], ["Shield", `${z.shield_m2.toFixed(2)} m², ${z.shield_kg.toFixed(1)} kg`, "1 mm + 2 mm plates, 50 mm apart"], ["Plasma engine on battery", `${z.full_thrust_min_on_battery.toFixed(0)} min`, "using 30 % of the charge"], ["Turning to duck", `${(1000 * z.duck_torque_n_m).toFixed(1)} mN·m`, "a quarter turn in 10 minutes"]];
  return <div className="lab-two"><section className="lab-card"><h2>Mass: {d.budget.total_kg} kg</h2><div className="lab-bars mass">{g.map(([n, v]) => <div key={n}><span>{n}</span><div className="bar"><i style={{ width: `${(100 * v) / max}%`, background: n === "Margin" ? "#5b6b8c" : COST[0].color }} /></div><b>{v.toFixed(1)}</b></div>)}</div><p className="lab-muted">{(100 * d.budget.margin_share).toFixed(0)} % is kept as margin, because early designs always grow.</p></section>
    <section className="lab-card"><h2>How it was sized</h2><div className="lab-scroll"><table><thead><tr><th>Quantity</th><th>Value</th><th>Why</th></tr></thead><tbody>{rows.map(([a, b, c]) => <tr key={a}><td>{a}</td><td>{b}</td><td>{c}</td></tr>)}</tbody></table></div><p className="lab-muted">Typical values were assumed for solar cells (30 % efficient), batteries (150 Wh/kg) and part masses. A real project would replace them with measured ones.</p></section></div>;
}
