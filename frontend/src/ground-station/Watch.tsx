import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { api } from "./api";
import { km, span, utc } from "./response";
import "./response.css";

interface Official { age_s: number; stale: boolean; events: { event_id: string; object_a: { name: string }; object_b: { name: string }; tca: string; time_state: string; latest_pc: number | null; n_updates: number }[] }

/** WATCH: what is happening around the spacecraft? Distances from public orbits and official messages are never mixed. */
export function Watch() {
  const m = useMission(), send = useMissionCommand(), live = m.session?.live, sel = live?.selected_entry ?? null, scr = live?.screening, near = m.live?.payload.nearest ?? [];
  const [q, setQ] = useState(""), [busy, setBusy] = useState(false), [msg, setMsg] = useState<string | null>(null), [off, setOff] = useState<Official | null>(null), [offErr, setOffErr] = useState<string | null>(null);
  useEffect(() => { let on = true; api<Official>("/api/spacetrack/cdm").then((r) => on && setOff(r)).catch((e) => on && setOffErr((e as Error).message)); return () => { on = false; }; }, []);
  const act = async (type: Parameters<typeof send>[0], payload: Record<string, unknown>) => { setBusy(true); setMsg(null); const r = await send(type, payload); setBusy(false); if (!r.ok) setMsg(r.reason ?? "refused"); };
  const t = q.trim().toLowerCase(), found = t.length > 1 ? (live?.entries ?? []).filter((e) => e.name.toLowerCase().includes(t) || String(e.norad_id) === t).slice(0, 8) : [];
  const mine = scr && sel && scr.selected === sel.norad_id ? scr : null, up = (off?.events ?? []).filter((e) => e.time_state === "UPCOMING").slice(0, 8);
  return (
    <div className="pred orfe">
      <section className="gs-panel"><h1>Watch</h1><p className="muted">What is happening around the spacecraft?</p>
        <div className="rv-form"><label>Find a satellite<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or catalogue number" /></label></div>
        {found.length > 0 && <div className="constraints">{found.map((e) => <button key={e.norad_id} className="btn" onClick={() => { setQ(""); act("LIVE_SELECT", { norad_id: e.norad_id }); }}>{e.name}</button>)}</div>}
        {!live?.entries?.length && <p className="muted">The live catalogue is not loaded yet.</p>}{msg && <p className="warn-text">{msg}</p>}
        {sel ? <p className="ex-diff">Watching <b>{sel.name}</b>. Its published orbit is {sel.epoch_age_days.toFixed(1)} days old. {near[0] && <>Nearest object now: {near[0].name}, {km(near[0].distance_km)}.</>}</p> : <p>Choose a satellite to begin.</p>}
      </section>
      <section className="gs-panel"><header className="panel-head"><h2>Next close passes</h2><span className="tag">PRELIMINARY · ESTIMATE FROM PUBLIC ORBITS</span></header>
        <p className="muted small">A short distance here is a reason to look closer, not a warning: public orbits can be a kilometre or more off.</p>
        <div className="panel-tools"><button className="btn primary" disabled={!sel || busy} onClick={() => act("LIVE_SCREEN", { hours: 24 })}>{busy ? "Checking…" : "Check the next 24 hours"}</button></div>
        {mine && (mine.events.length ? <table className="log-table"><thead><tr><th>Object</th><th>When</th><th>Distance</th><th></th></tr></thead><tbody>{mine.events.slice(0, 10).map((e, i) => <tr key={i}><td>{e.name}</td><td className="mono">{utc(e.tca_utc)}</td><td className="mono">{km(e.miss_km)}</td>
          <td><Link className="btn" to={`/ground-station/protect?a=${sel!.norad_id}&b=${e.norad_id}`}>See responses</Link></td></tr>)}</tbody></table> : <p>No catalogued object comes within {mine.report_threshold_km} km in the next {mine.window_hours} hours.</p>)}
      </section>
      <section className="gs-panel"><header className="panel-head"><h2>Official warnings</h2><span className="tag">SPACE-TRACK · PUBLISHED VALUES</span></header>
        {offErr ? <p className="muted">Not available: {offErr}</p> : !off ? <p className="muted">Loading…</p> : <><p className="muted small">Fetched {span(off.age_s)} ago{off.stale ? "; the last attempt failed, so this is an older copy" : ""}. These numbers are Space-Track's, not VYOMA's.</p>
          {up.length ? <table className="log-table"><thead><tr><th>Objects</th><th>When</th><th>Chance of a hit (published)</th><th>Updates</th></tr></thead><tbody>{up.map((e) => <tr key={e.event_id}><td>{e.object_a.name} and {e.object_b.name}</td><td className="mono">{utc(e.tca)}</td><td className="mono">{e.latest_pc?.toExponential(1) ?? "not stated"}</td><td className="mono">{e.n_updates}</td></tr>)}</tbody></table> : <p>No upcoming encounter in the stored messages.</p>}</>}
      </section>
      <p className="small">More detail: <Link to="/ground-station/live">Live Monitoring</Link> · <Link to="/ground-station/current-cdm">all official messages</Link></p>
    </div>
  );
}
