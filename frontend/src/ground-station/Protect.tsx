import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMission } from "../providers/MissionProvider";
import { api } from "./api";
import { ResponseView } from "./ResponseView";
import { OUTCOME, SOURCE, utc, type Assessment, type ListRow, type Options } from "./response";
import "./response.css";

export function useOptions() {
  const [o, set] = useState<Options | null>(null);
  useEffect(() => { let on = true; api<Options>("/api/response-feasibility/options").then((r) => on && set(r)).catch(() => undefined); return () => { on = false; }; }, []);
  return o;
}

export function CraftSelect({ o, value, onChange }: { o: Options | null; value: string; onChange: (v: string) => void }) {
  const c = o?.spacecraft.find((s) => s.id === value);
  return <label>Spacecraft<select value={value} onChange={(e) => onChange(e.target.value)}><option value="UNKNOWN">Not known</option>{o?.spacecraft.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
    <small>{c ? `${c.wet_mass_kg} kg, ${c.thrust_n} N engine, ${c.usable_propellant_kg.toFixed(2)} kg usable propellant` : "Without engine data no response can be confirmed"}</small></label>;
}

/** PROTECT: what responses are available? Real data only; made-up examples live in Explore. */
export function Protect() {
  const { session } = useMission();
  const [params] = useSearchParams();
  const o = useOptions();
  const [kind, setKind] = useState<"live_pair" | "cdm">(params.get("a") ? "live_pair" : "cdm");
  const [a, setA] = useState(params.get("a") ?? ""), [b, setB] = useState(params.get("b") ?? "");
  const [text, setText] = useState(""), [radius, setRadius] = useState(""), [origin, setOrigin] = useState(""), [replay, setReplay] = useState(""), [mine, setMine] = useState("1");
  const [craft, setCraft] = useState("UNKNOWN"), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<Assessment | null>(null), [old, setOld] = useState<ListRow[]>([]);
  const entries = session?.live?.entries ?? [], name = (id: string) => entries.find((e) => String(e.norad_id) === id)?.name;
  const refresh = () => api<{ assessments: ListRow[] }>("/api/response-feasibility").then((r) => setOld(r.assessments)).catch(() => undefined);
  useEffect(() => { refresh(); }, []);
  const run = async () => {
    setBusy(true); setErr(null);
    const source = kind === "live_pair" ? { kind, a: Number(a), b: Number(b) } : { kind, text, primary: Number(mine), radius_m: radius ? Number(radius) : null, radius_source: origin || null, replay_hours: replay ? Number(replay) : null };
    try { setRes(await api<Assessment>("/api/response-feasibility/assess", { method: "POST", body: JSON.stringify({ source, spacecraft: craft }) })); refresh(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const ready = kind === "live_pair" ? /^\d+$/.test(a) && /^\d+$/.test(b) && a !== b : text.trim().length > 20;
  return (
    <div className="pred orfe">
      <section className="gs-panel"><header className="panel-head"><div><h1>Protect</h1><p className="muted">What can this spacecraft do about a close approach, and until when?</p></div></header>
        <div className="seg" role="group" aria-label="Where the encounter comes from"><button className={kind === "cdm" ? "on" : ""} onClick={() => setKind("cdm")}>Conjunction message (CDM)</button><button className={kind === "live_pair" ? "on" : ""} onClick={() => setKind("live_pair")}>Two satellites from the live catalogue</button></div>
        {kind === "live_pair" ? <>
          <p className="small">Finds their next closest approach within 48 hours. Public orbits carry no uncertainty, so the chance of a hit cannot be calculated here; only distances can.</p>
          <div className="rv-form"><label>Your satellite (catalogue number)<input inputMode="numeric" value={a} onChange={(e) => setA(e.target.value.trim())} placeholder="25544" /><small>{a && (name(a) ?? "not in the live catalogue")}</small></label>
            <label>Other object (catalogue number)<input inputMode="numeric" value={b} onChange={(e) => setB(e.target.value.trim())} /><small>{b && (name(b) ?? "not in the live catalogue")}</small></label><CraftSelect o={o} value={craft} onChange={setCraft} /></div></> : <>
          <p className="small">Paste a Conjunction Data Message (the standard warning format, KVN or XML), or open the file. It is checked against the standard; nothing missing is filled in. VYOMA cannot check who wrote it.</p>
          <textarea className="rv-cdm mono" value={text} onChange={(e) => setText(e.target.value)} placeholder="CCSDS_CDM_VERS = 1.0 …" aria-label="Conjunction Data Message" />
          <div className="rv-form"><label>Open a file<input type="file" accept=".cdm,.kvn,.xml,.txt" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} /></label>
            <label>Your satellite is<select value={mine} onChange={(e) => setMine(e.target.value)}><option value="1">Object 1</option><option value="2">Object 2</option></select></label><CraftSelect o={o} value={craft} onChange={setCraft} />
            <label>Combined size, both objects (m)<input inputMode="decimal" value={radius} onChange={(e) => setRadius(e.target.value)} placeholder="not in the message" /><small>Needed for a probability</small></label><label>Where that size comes from<input value={origin} onChange={(e) => setOrigin(e.target.value)} /></label>
            <label>Replay from (hours before)<input inputMode="decimal" value={replay} onChange={(e) => setReplay(e.target.value)} placeholder="only for past messages" /></label></div></>}
        <div className="panel-tools"><button className="btn primary" disabled={!ready || busy} onClick={run}>{busy ? "Trying about 3,000 burns…" : "Find responses"}</button>{busy && <span className="muted small">This takes 10 to 60 seconds.</span>}</div>
        {err && <p className="warn-text" role="alert">{err}</p>}
        {!res && <p className="small">No message at hand? <Link to="/ground-station/explore">Try a made-up example in Explore</Link>.</p>}
      </section>
      {res && <ResponseView a={res} onChange={setRes} />}
      {old.length > 0 && <section className="gs-panel"><h2>Earlier results</h2><table className="log-table"><thead><tr><th>Objects</th><th>Answer</th><th>Source</th><th>Encounter</th><th></th></tr></thead><tbody>{old.slice(0, 8).map((r) => <tr key={r.assessment_id}>
        <td>{r.primary} and {r.secondary}</td><td>{OUTCOME[r.outcome]?.title ?? r.outcome}{r.stale ? " (out of date)" : ""}{r.reviewed ? " · reviewed" : ""}</td><td>{SOURCE[r.provenance]?.tag.toLowerCase()}</td><td className="mono">{utc(r.tca_utc)}</td>
        <td><button className="btn" onClick={() => api<Assessment>(`/api/response-feasibility/${r.assessment_id}`).then((x) => { setRes(x); window.scrollTo?.({ top: 0 }); }).catch((e) => setErr((e as Error).message))}>Open</button></td></tr>)}</tbody></table></section>}
    </div>
  );
}
