import { useState } from "react";
import { before, chance, km, push, WHY_NOT, type Assessment, type Cell } from "./response";

const W = 820, H = 330, L = 78, R = 16, T = 20, B = 46;
const FILL = { ok: "#2a78d6", goal: "#eb6834", craft: "#4a3aa7" } as const;
const RAMP = ["#e8f1fc", "#c3dbf7", "#94bff0", "#5f9de6", "#2a78d6", "#1a56a3", "#0f3870"]; // one hue, light to dark = safer
const LEGEND = [["ok", "Passes as calculated"], ["goal", "Still too close"], ["craft", "Spacecraft cannot do it"], ["late", "No time to prepare"]] as const;

/** Burn time against burn size. Every square is one tried burn (its best direction). */
export function EnvelopeChart({ a, picked, onPick }: { a: Assessment; picked: string | null; onPick: (id: string) => void }) {
  const [mode, setMode] = useState<"result" | "distance">("result");
  const [hover, setHover] = useState<Cell | null>(null);
  const [table, setTable] = useState(false);
  const { times_s: ts, sizes_m_s: vs, cells } = a.envelope, w = a.window;
  const t0 = ts[0], dt = ts[1] - ts[0], n = vs.length;
  const x = (t: number) => L + ((t - t0 + dt / 2) / (ts.length * dt)) * (W - L - R), cw = (W - L - R) / ts.length, ch = (H - T - B) / n;
  const lv = Math.log(vs[0]), dv = Math.log(vs[1]) - lv;
  const y = (v: number) => H - B - ((Math.log(Math.max(v, vs[0] * 0.5)) - lv) / dv + 0.5) * ch;
  const group = (c: Cell) => (c.ok ? "ok" : WHY_NOT[c.reason ?? "goal_not_met"]?.group ?? "goal");
  const miss = cells.map((c) => c.miss_km), lo = Math.log(Math.max(0.01, Math.min(...miss))), hi = Math.log(Math.max(...miss, 0.02));
  const shade = (m: number) => RAMP[Math.max(0, Math.min(6, Math.floor(((Math.log(Math.max(m, 0.01)) - lo) / (hi - lo || 1)) * 7)))];
  const fill = (c: Cell) => (mode === "distance" ? shade(c.miss_km) : group(c) === "late" ? "url(#late)" : FILL[group(c) as keyof typeof FILL]);
  const hours = -t0 / 3600, step = [0.25, 0.5, 1, 2, 3, 4, 6, 12, 24].find((s) => hours / s <= 8) ?? 24;
  const ticks = Array.from({ length: Math.floor(hours / step) + 1 }, (_, i) => i * step).filter((h) => h === 0 || x(0) - x(-h * 3600) > 70);
  const say = (c: Cell) => `${before(c.t_s)}, push of ${push(c.dv_m_s)}: ${c.ok ? "passes as calculated" : WHY_NOT[c.reason ?? "goal_not_met"]?.text.toLowerCase()}. They would pass ${km(c.miss_km)} apart${c.pc == null ? "" : `, chance of a hit ${chance(c.pc)}`}.`;
  return (
    <div className="env">
      <div className="env-tools">
        <div className="seg" role="group" aria-label="What the colours show">
          <button className={mode === "result" ? "on" : ""} onClick={() => setMode("result")}>What works</button>
          <button className={mode === "distance" ? "on" : ""} onClick={() => setMode("distance")}>Passing distance</button>
        </div>
        {mode === "result" ? <ul className="env-legend">{LEGEND.map(([k, t]) => <li key={k}><i className={`k-${k}`} />{t}</li>)}</ul>
          : <p className="env-legend"><span>closer ({km(Math.exp(lo))})</span>{RAMP.map((c) => <i key={c} style={{ background: c }} />)}<span>farther ({km(Math.exp(hi))})</span></p>}
        <button className="btn" onClick={() => setTable((v) => !v)}>{table ? "Show chart" : "Show as table"}</button>
      </div>
      {table ? (
        <div className="table-scroll env-table"><table className="log-table"><thead><tr><th>When</th><th>Smallest push that passes</th><th>Direction</th><th>Distance then</th><th>Otherwise</th></tr></thead>
          <tbody>{ts.map((t, i) => {
            const col = cells.slice(i * n, (i + 1) * n), best = col.find((c) => c.ok), last = col[col.length - 1];
            return <tr key={t}><td>{before(t)}</td><td className="mono">{best ? push(best.dv_m_s) : "none"}</td><td className="mono">{best?.direction ?? "—"}</td><td className="mono">{best ? km(best.miss_km) : "—"}</td>
              <td>{best ? "" : WHY_NOT[last.reason ?? "goal_not_met"]?.text}</td></tr>;
          })}</tbody></table></div>
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Map of ${a.counts.tried} tried burns; ${a.counts.worked} pass as calculated. Use the table for the numbers.`} onMouseLeave={() => setHover(null)}>
          <defs><pattern id="late" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#eef0f4" /><line x1="0" x2="0" y1="0" y2="6" stroke="#c6ccd8" strokeWidth="2" /></pattern></defs>
          {cells.map((c, k) => <rect key={k} x={x(c.t_s) - cw / 2 + 0.5} y={H - B - ((k % n) + 1) * ch + 0.5} width={cw - 1} height={ch - 1} rx={1.5} fill={fill(c)} opacity={hover && hover !== c ? 0.82 : 1}
            onMouseEnter={() => setHover(c)}><title>{say(c)}</title></rect>)}
          {vs.map((v, i) => i % 2 === 1 && <text key={v} x={L - 8} y={H - B - (i + 0.5) * ch + 4} textAnchor="end">{push(v)}</text>)}
          {ticks.map((h) => <g key={h}><line x1={x(-h * 3600)} x2={x(-h * 3600)} y1={H - B} y2={H - B + 4} stroke="#8b93a7" /><text x={x(-h * 3600)} y={H - B + 17} textAnchor={h ? "middle" : "end"}>{h ? `${h} h` : "encounter"}</text></g>)}
          <text x={(L + W - R) / 2} y={H - 8} textAnchor="middle" className="ax">When the burn starts, before the encounter</text>
          <text x={14} y={(T + H - B) / 2} textAnchor="middle" className="ax" transform={`rotate(-90 14 ${(T + H - B) / 2})`}>Size of the push</text>
          {w.found && w.last_burn_s != null && <g><line x1={x(w.last_burn_s)} x2={x(w.last_burn_s)} y1={T - 4} y2={H - B} className="env-last" /><text x={Math.min(x(w.last_burn_s) - 5, W - R)} y={T - 7} textAnchor="end" className="env-note">last burn, as calculated</text></g>}
          {w.robust && <line x1={x(w.robust.last_burn_s)} x2={x(w.robust.last_burn_s)} y1={T - 4} y2={H - B} className="env-robust" />}
          {a.candidates.map((c) => <g key={c.candidate_id} className="env-mark" role="button" tabIndex={0} aria-label={`Response ${c.candidate_id}, ${c.label}`} onClick={() => onPick(c.candidate_id)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(c.candidate_id); } }}>
            <circle cx={x(c.burn_start_s)} cy={y(Math.min(c.dv_m_s, vs[n - 1]))} r={14} fill="transparent" />
            <circle cx={x(c.burn_start_s)} cy={y(Math.min(c.dv_m_s, vs[n - 1]))} r={picked === c.candidate_id ? 8 : 5.5} fill={c.status === "ROBUSTLY_FEASIBLE" ? "#071426" : "#fff"} stroke={picked === c.candidate_id ? "#f2a600" : "#071426"} strokeWidth={picked === c.candidate_id ? 3.5 : 2} />
          </g>)}
        </svg>)}
      <p className="env-read" aria-live="polite">{hover ? say(hover) : "Point at a square to read it. Circles are the responses listed below; filled circles also pass with burn and position errors."}</p>
    </div>
  );
}
