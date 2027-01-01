import { useEffect, useState } from "react";
import { api } from "./api";
import { EnvelopeChart } from "./EnvelopeChart";
import { before, chance, km, LEVEL, OUTCOME, push, SOURCE, span, STATUS, utc, type Assessment, type Candidate } from "./response";

const TONE = { ok: "pass", warn: "warn", bad: "fail", info: "info" } as const;

/** Now, the last moment for each step, and the encounter, on one line. The headline is the deadline that also holds with errors. */
function Timeline({ a }: { a: Assessment }) {
  const w = a.window, r = w.robust ?? null, now = -a.encounter.seconds_to_tca;
  if (!w.found || w.last_burn_s == null || w.decision_by_s == null) return <p className="rv-none">No burn in this search passes, so there is no deadline to show.</p>;
  const d = r ?? { last_burn_s: w.last_burn_s, last_burn_utc: w.last_burn_utc!, decision_by_s: w.decision_by_s, decision_by_utc: w.decision_by_utc!, time_left_to_decide_s: w.time_left_to_decide_s ?? 0, resolution_s: w.resolution_s ?? null, meaning: w.meaning ?? "", steps: w.steps ?? [] };
  const pos = (t: number) => `${Math.max(0, Math.min(100, ((t - now) / -now) * 100))}%`;
  return (
    <div className="rv-time">
      <p className="rv-deadline">{d.time_left_to_decide_s <= 0 ? <>The time to decide has <b>already passed</b> for the last burn found.</> : <>You have <b>{span(d.time_left_to_decide_s)}</b> to decide.</>}
        <span>{r ? "For the latest burn found that also passes with burn and position errors." : "As calculated only: no burn was shown to hold up with errors, so treat this time with caution."}</span></p>
      <div className="rv-bar" aria-hidden><i className="rv-free" style={{ left: 0, width: pos(d.decision_by_s) }} /><i className="rv-prep" style={{ left: pos(d.decision_by_s), width: `calc(${pos(d.last_burn_s)} - ${pos(d.decision_by_s)})` }} />
        <b style={{ left: pos(d.decision_by_s) }} /><b style={{ left: pos(d.last_burn_s) }} /></div>
      <ul className="rv-key"><li><i className="rv-free" />Time to think</li><li><i className="rv-prep" />Needed to prepare and send the burn</li><li><i className="rv-gone" />Too late</li></ul>
      <div className="rv-two">
        <div><small>Also passes with errors</small>{r ? <><b>Decide by {utc(r.decision_by_utc)}</b>Burn starts {before(r.last_burn_s)} the encounter. A later one may exist.</> : <><b>None found</b>No listed burn holds up with burn and position errors.</>}</div>
        <div><small>As calculated, without errors</small><b>Decide by {utc(w.decision_by_utc!)}</b>Burn starts {before(w.last_burn_s)} the encounter. Not a deadline to rely on.</div>
      </div>
      <details className="note"><summary>ⓘ Latest time for each step</summary><table className="log-table"><tbody>{d.steps.map((s) => <tr key={s.step}><td>{s.step}</td><td className="mono">{utc(s.latest_start_utc)}</td><td className="mono">{s.minutes.toFixed(0)} min</td></tr>)}
        <tr><td>Burn starts</td><td className="mono">{utc(d.last_burn_utc)}</td><td className="mono">found to within {span(Math.max(1, d.resolution_s ?? 0))}</td></tr></tbody></table><p className="muted small">{d.meaning}</p></details>
    </div>
  );
}

function Response({ c, on, suggested, onPick }: { c: Candidate; on: boolean; suggested: boolean; onPick: () => void }) {
  return (
    <article className={`rv-card${on ? " on" : ""}`}>
      <button className="rv-head" onClick={onPick} aria-expanded={on}>
        <span className="rv-name"><b>{c.label}</b>{suggested && <span className="chip chip-info">look at this first</span>}</span>
        <span className={`chip chip-${STATUS[c.status].chip}`}>{STATUS[c.status].text}</span>
        <span className="rv-facts"><span><small>Push</small>{push(c.dv_m_s)} {c.direction_text}</span><span><small>Start</small>{before(c.burn_start_s)}</span><span><small>Then they pass</small>{km(c.miss_km)} apart</span>
          <span><small>Chance of a hit</small>{chance(c.pc)}</span><span><small>Propellant</small>{c.propellant_g == null ? "not known" : `${c.propellant_g < 10 ? c.propellant_g.toFixed(1) : Math.round(c.propellant_g)} g`}</span></span>
      </button>
      {on && <div className="rv-more"><p>{c.why}.</p>
        <table className="log-table"><tbody>{c.checks.map((k) => <tr key={k.check}><td><span className={`chip chip-${k.passed ? "pass" : k.passed === null ? "info" : "fail"}`}>{k.passed ? "pass" : k.passed === null ? "not known" : "fail"}</span></td><td><b>{k.check}</b></td><td>{k.detail}</td></tr>)}</tbody></table></div>}
    </article>
  );
}

function ReviewBox({ a, picked, onDone }: { a: Assessment; picked: Candidate | null; onDone: (a: Assessment) => void }) {
  const [token, setToken] = useState(""), [note, setNote] = useState(""), [msg, setMsg] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const good = picked && (picked.status === "ROBUSTLY_FEASIBLE" || picked.status === "NOMINALLY_FEASIBLE");
  const save = async (decision: string) => {
    setBusy(true); setMsg(null);
    try {
      await api(`/api/response-feasibility/${a.assessment_id}/review`, { method: "POST", headers: { "Content-Type": "application/json", "X-Operator-Token": token }, body: JSON.stringify({ decision, note, candidate_id: decision === "ACCEPT_FOR_STUDY" ? picked?.candidate_id : null }) });
      onDone(await api<Assessment>(`/api/response-feasibility/${a.assessment_id}`)); setMsg("Recorded in the event log."); setNote("");
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="gs-panel"><h2>Your decision</h2>
      <p className="muted small">This only records what the operator decided. VYOMA never sends a command to a spacecraft.</p>
      {a.stale && <p className="warn-text">This result is out of date. Run it again before deciding.</p>}
      <div className="rv-form"><label>Operator token<input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} /></label><label className="wide">Note (optional)<input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} /></label></div>
      <div className="panel-tools"><button className="btn primary" disabled={busy || !token || !good || a.stale} onClick={() => save("ACCEPT_FOR_STUDY")}>{picked ? `Accept “${picked.label}” for study` : "Choose a response first"}</button>
        <button className="btn" disabled={busy || !token || a.stale} onClick={() => save("WAIT_FOR_DATA")}>Wait for better data</button><button className="btn" disabled={busy || !token || a.stale} onClick={() => save("REJECT")}>Reject all</button></div>
      {msg && <p className="small" role="status">{msg}</p>}
      {a.reviews.length > 0 && <ul className="small">{a.reviews.map((r) => <li key={r.at_utc}>{utc(r.at_utc)}: {r.decision.replace(/_/g, " ").toLowerCase()} {r.candidate_id ?? ""} {r.note && `“${r.note}”`}</li>)}</ul>}
    </section>
  );
}

function Engineering({ a }: { a: Assessment }) {
  const r = a.no_action.risk, e = a.encounter;
  const cov = (c: number[][] | null) => c ? `1σ radial ${km(Math.sqrt(c[0][0]))}, in-track ${km(Math.sqrt(c[1][1]))}, cross-track ${km(Math.sqrt(c[2][2]))}` : "none supplied";
  return (
    <details className="gs-panel rv-eng"><summary><h2>Engineering details</h2><span className="muted small">formulas, inputs, limits and their sources</span></summary>
      <div className="cdm-grid dc-grid">
        <div><h3>Encounter</h3><dl className="kv">
          <dt>Source</dt><dd className="mono">{e.source_id}</dd><dt>Closest approach</dt><dd className="mono">{e.tca_utc.slice(0, 23)}</dd><dt>Distance, no response</dt><dd className="mono">{a.no_action.miss_km.toFixed(4)} km</dd>
          <dt>Pc, calculated here</dt><dd className="mono">{a.no_action.pc?.toExponential(3) ?? "unavailable"}</dd><dt>Pc, stated by provider</dt><dd className="mono">{e.provider_pc?.toExponential(3) ?? "not stated"}</dd><dt>Method</dt><dd>{r.method ?? r.reason}</dd>
          <dt>{e.primary.name}</dt><dd>{cov(e.primary.covariance_rtn_km)}</dd><dt>{e.secondary.name}</dt><dd>{cov(e.secondary.covariance_rtn_km)}</dd><dt>Combined radius</dt><dd>{e.hard_body_radius_km ? `${(e.hard_body_radius_km * 1000).toFixed(1)} m (${e.hard_body_radius_source})` : "not known"}</dd><dt>Frame</dt><dd>{e.primary.frame}</dd></dl>
          {r.checks && <table className="log-table"><tbody>{r.checks.map((c) => <tr key={c.check}><td>{c.passed ? "pass" : "fail"}</td><td>{c.check}</td><td>{c.detail}</td></tr>)}</tbody></table>}
          {[...(r.warnings ?? []), ...(r.assumptions ?? []).map((x) => `Assumed: ${x}`), ...e.notes].length > 0 && <ul className="small">{[...(r.warnings ?? []), ...(r.assumptions ?? []).map((x) => `Assumed: ${x}`), ...e.notes].map((t) => <li key={t}>{t}</li>)}</ul>}
        </div>
        <div><h3>Calculation</h3><dl className="kv"><dt>Forces</dt><dd>{a.force_model}</dd><dt>Search</dt><dd>{a.search.method}; {a.search.evaluations.toLocaleString("en-US")} burns in {a.search.runtime_s} s; not a proven global optimum</dd><dt>Random seed</dt><dd className="mono">{a.search.seed}</dd>
          <dt>Spacecraft</dt><dd>{a.spacecraft ? `${a.spacecraft.name}: ${a.spacecraft.wet_mass_kg} kg, ${a.spacecraft.thrust_n} N, Isp ${a.spacecraft.isp_s} s, ${a.spacecraft.usable_propellant_kg.toFixed(2)} kg usable. ${a.spacecraft.provenance}` : "not known"}</dd>
          <dt>Burn errors (1σ)</dt><dd>{Number(a.execution_error.magnitude) * 100} % size, {a.execution_error.pointing_deg}° pointing, {a.execution_error.timing_s} s timing. {a.execution_error.source}</dd><dt>Other objects</dt><dd>{a.secondary?.description ?? "not checked"}. {a.secondary?.note}</dd><dt>Result fingerprint</dt><dd className="mono small">{a.sha256.slice(0, 24)}…</dd></dl>
          <h3>Limits used</h3><table className="log-table"><thead><tr><th>Limit</th><th>Value</th><th>Where it comes from</th></tr></thead><tbody>{Object.entries(a.policy).map(([k, v]) => <tr key={k}><td>{v.purpose}</td><td className="mono">{v.value < 0.001 ? v.value.toExponential(0) : v.value}</td><td className="small">{v.source}</td></tr>)}</tbody></table></div>
      </div>
      <p><a className="btn rv-dl" href={`/api/response-feasibility/${a.assessment_id}/report`} download>Download the full report</a></p>
    </details>
  );
}

/** One assessment, answer first. Used by Protect (real data) and Explore (made-up examples). */
export function ResponseView({ a, onChange, review = true }: { a: Assessment; onChange: (a: Assessment) => void; review?: boolean }) {
  const [id, setId] = useState<string | null>(a.suggested ?? a.candidates[0]?.candidate_id ?? null);
  useEffect(() => { setId(a.suggested ?? a.candidates[0]?.candidate_id ?? null); }, [a.assessment_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const o = OUTCOME[a.outcome] ?? { title: a.outcome, tone: "info" as const, next: "" }, src = SOURCE[a.encounter.provenance], picked = a.candidates.find((c) => c.candidate_id === id) ?? null;
  const works = a.candidates.filter((c) => c.status !== "NOT_FEASIBLE"), fails = a.candidates.filter((c) => c.status === "NOT_FEASIBLE");
  return (
    <div className="rv">
      <section className={`gs-panel rv-answer tone-${o.tone}`}>
        <div className="rv-top"><span className="tag">{src?.tag}</span>{a.stale && <span className="chip chip-warn">out of date</span>}<span className="muted small">{a.encounter.primary.name} and {a.encounter.secondary.name}, {utc(a.encounter.tca_utc)}</span></div>
        <h1>{o.title}</h1><p className="rv-sum">{a.summary}</p>
        <dl className="rv-four">
          <div><dt>How close, if nothing is done?</dt><dd>{km(a.no_action.miss_km)}</dd></div>
          <div><dt>Chance of a hit</dt><dd>{chance(a.no_action.pc)}</dd><small>{LEVEL[a.level]}</small></div>
          <div><dt>Is anything missing?</dt><dd>{a.missing.length ? "Yes" : "No"}</dd>{a.missing.map((m) => <small key={m}>{m}</small>)}</div>
          <div><dt>What to do next</dt><dd className="rv-next">{review ? o.next : o.next.replace(", then record your decision", "")}</dd></div>
        </dl>
      </section>
      {a.response_needed && <section className="gs-panel"><h2>How long is there to decide?</h2><Timeline a={a} /></section>}
      {!a.response_needed && a.candidates.length === 0 ? <section className="gs-panel"><h2>Which burns pass?</h2><p>The objects already pass {a.goal === "distance" ? `more than ${a.policy.separation_km?.value} km apart` : "with a risk below the level that calls for a response"}, so there is no burn to compare.</p></section>
        : <section className="gs-panel"><h2>Which burns pass?</h2>{a.response_risk === "RESPONSE_RISK_UNSUPPORTED" && <p className="warn-text">The objects meet slowly. VYOMA can calculate the risk now, but not after a burn. The map shows distance for orientation only; no response can be confirmed.</p>}<p className="muted small">{a.counts.worked.toLocaleString("en-US")} of {a.counts.tried.toLocaleString("en-US")} tried burns pass as calculated. An earlier burn usually needs a smaller push.</p><EnvelopeChart a={a} picked={id} onPick={setId} /></section>}
      {a.wait && <section className="gs-panel"><h2>What if you wait {a.wait.hours} h for new data?</h2><p>Chance of a hit now: <b>{chance(a.wait.pc_now)}</b>. With the values you assumed: <b>{chance(a.wait.pc_then)}</b>. {a.wait.text}</p><p className="muted small">{a.wait.assumption}</p></section>}
      {a.candidates.length > 0 && <section className="gs-panel"><h2>Responses to compare</h2><div className="rv-list">{[...works, ...fails].map((c) => <Response key={c.candidate_id} c={c} on={id === c.candidate_id} suggested={a.suggested === c.candidate_id} onPick={() => setId(id === c.candidate_id ? null : c.candidate_id)} />)}</div>
        {a.secondary && <p className="muted small">Preliminary check for new encounters, only among {a.secondary.description ?? `${a.secondary.objects} objects`}. This does not clear the orbit: objects VYOMA does not have were not checked. {a.secondary.note}</p>}</section>}
      {review && <ReviewBox a={a} picked={picked} onDone={onChange} />}
      <Engineering a={a} />
      <p className="muted small">{a.disclaimer}</p>
    </div>
  );
}
