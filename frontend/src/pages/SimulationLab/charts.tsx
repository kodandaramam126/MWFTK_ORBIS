import { useEffect, useRef, useState } from "react";
import { PARTS, metres, type LabResult, type Ranked, type Strategy } from "./types";

export const PAIR = ["#338ced", "#e76624"]; // left, right
const L = 62, B = 26;
/** Drawing width = width on the page, so that text keeps its size. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null), [w, setW] = useState(760);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    o.observe(ref.current);
    return () => o.disconnect();
  }, []);
  return [ref, w] as const;
}
const ticks = (max: number, n = 4) => { const raw = max / n, p = 10 ** Math.floor(Math.log10(raw || 1)), s = [1, 2, 5, 10].map((k) => k * p).find((k) => k >= raw) ?? raw; return Array.from({ length: Math.floor(max / s + 1e-9) + 1 }, (_, i) => i * s); };
const line = (pts: [number, number][]) => pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");

/** Distance from the original path over the warning time, with the Earth's shadow and the moments of thrust. */
export function SeparationChart({ r, pair }: { r: LabResult; pair: (Strategy | null)[] }) {
  const [hover, setHover] = useState<number | null>(null), [ref, W] = useWidth();
  const series = pair.map((s, i) => ({ s, i })).filter((x) => x.s?.separation_km) as { s: Strategy; i: number }[];
  const t = r.replay.grid_h, end = r.baseline.tca_h;
  if (!series.length || end <= 0) return <div ref={ref}><p className="lab-muted">Neither of the two strategies on screen moves the spacecraft.</p></div>;
  const H = 210, max = Math.max(...series.flatMap((x) => x.s.separation_km!)) * 1.08 || 1e-3, x = (h: number) => L + ((W - L - 14) * h) / end, y = (km: number) => 10 + (H - B - 10) * (1 - km / max);
  const k = hover, lanes = H + 8;
  return <div className="lab-chart" ref={ref}><svg viewBox={`0 0 ${W} ${lanes + series.length * 16 + 4}`} role="img" aria-label="Distance from the original path over time"
    onPointerLeave={() => setHover(null)} onPointerMove={(e) => { const b = e.currentTarget.getBoundingClientRect(), h = ((((e.clientX - b.left) / b.width) * W - L) / (W - L - 14)) * end; setHover(h < 0 || h > end ? null : Math.round((h / end) * (t.length - 1))); }}>
    {r.replay.eclipses_h.map(([a, b], i) => <rect key={i} x={x(a)} width={Math.max(0.5, x(b) - x(a))} y={10} height={H - B - 10} fill="#8ea2c8" opacity={0.1} />)}
    {ticks(max).map((v) => <g key={v}><line x1={L} x2={W - 14} y1={y(v)} y2={y(v)} stroke="#24304a" /><text x={L - 8} y={y(v) + 4} textAnchor="end">{metres(v)}</text></g>)}
    {ticks(end, 6).map((h) => <text key={h} x={x(h)} y={H - 8} textAnchor="middle">{+h.toFixed(2)} h</text>)}
    {series.map(({ s, i }) => <path key={i} d={line(s.separation_km!.map((v, n) => [x(t[n]), y(v)]))} fill="none" stroke={PAIR[i]} strokeWidth={2} strokeDasharray={i ? "7 4" : undefined} />)}
    {series.map(({ s, i }, n) => <g key={i}><text x={L - 8} y={lanes + n * 16 + 10} textAnchor="end">{s.id === "differential_drag" ? "drag" : "thrust"}</text><rect x={L} y={lanes + n * 16 + 2} width={W - L - 14} height={9} fill="#172036" rx={2} />
      {s.intervals_h.map(([a, b], q) => <rect key={q} x={x(a)} width={Math.max(3, x(b) - x(a))} y={lanes + n * 16 + 2} height={9} fill={PAIR[i]} rx={2} />)}</g>)}
    {k != null && <g><line x1={x(t[k])} x2={x(t[k])} y1={10} y2={H - B} stroke="#9fb0cf" />{series.map(({ s, i }) => <circle key={i} cx={x(t[k])} cy={y(s.separation_km![k])} r={4.5} fill={PAIR[i]} stroke="#0e1420" strokeWidth={2} />)}</g>}
  </svg>
    <div className="lab-legend">{series.map(({ s, i }) => <span key={i}><i style={{ background: PAIR[i] }} />{s.name}{k != null && <b> {metres(s.separation_km![k])}</b>}</span>)}
      {r.replay.eclipses_h.length > 0 && <span><i style={{ background: "#8ea2c8", opacity: 0.35 }} />Earth's shadow</span>}{k != null && <span>at {t[k].toFixed(2)} h</span>}</div></div>;
}

/** Weighted cost of every strategy that meets the target, split into its five parts. */
export function CostChart({ ranking }: { ranking: Ranked[] }) {
  const [tip, setTip] = useState<string | null>(null);
  const max = Math.max(...ranking.map((r) => r.cost), 1e-9);
  return <div><div className="lab-legend">{PARTS.map((p) => <span key={p.key} title={p.hint}><i style={{ background: p.color }} />{p.label}</span>)}</div>
    <div className="lab-bars">{ranking.map((r, i) => <div key={r.id}><span>{i === 0 ? "★ " : ""}{r.name}</span><div className="bar">{PARTS.map((p) => (r.parts[p.key] / max > 0.002 ? <i key={p.key} style={{ width: `calc(${(100 * r.parts[p.key]) / max}% - 2px)`, background: p.color }}
      onPointerEnter={() => setTip(`${r.name} · ${p.label}: ${r.parts[p.key].toFixed(3)} (${p.hint} × weight)`)} onPointerLeave={() => setTip(null)} /> : null))}</div><b>{r.cost.toFixed(2)}</b></div>)}</div>
    <p className="lab-muted" aria-live="polite">{tip ?? "Lower is better. Point at a bar for its parts."}</p></div>;
}

/** Largest particle the shield stops, against impact speed. */
export function ShieldChart({ s }: { s: Strategy }) {
  const [ref, W] = useWidth();
  const d = s.detail, c = d.curve as [number, number][], H = 220, max = Math.max(...c.map((p) => p[1]), Math.min(d.debris_mm, 30)) * 1.15;
  const x = (v: number) => L + ((W - L - 14) * (v - 1)) / 14, y = (mm: number) => 10 + (H - B - 10) * (1 - mm / max);
  const inside = d.debris_mm <= max;
  return <div className="lab-chart" ref={ref}><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`The shield stops particles up to ${d.critical_diameter_mm.toFixed(1)} millimetres at ${d.impact_km_s.toFixed(1)} kilometres per second`}>
    <path d={`${line(c.map(([v, mm]) => [x(v), y(mm)]))}L${x(15)},${y(0)}L${x(1)},${y(0)}Z`} fill="#338ced" opacity={0.12} />
    {ticks(max).map((v) => <g key={v}><line x1={L} x2={W - 14} y1={y(v)} y2={y(v)} stroke="#24304a" /><text x={L - 8} y={y(v) + 4} textAnchor="end">{+v.toFixed(2)} mm</text></g>)}
    {(W > 460 ? [1, 3, 5, 7, 9, 11, 13, 15] : [1, 5, 10, 15]).map((v) => <text key={v} x={x(v)} y={H - 8} textAnchor={v === 15 ? "end" : "middle"}>{v} km/s</text>)}
    <path d={line(c.map(([v, mm]) => [x(v), y(mm)]))} fill="none" stroke="#338ced" strokeWidth={2} />
    <text x={x(4.6)} y={y(max * 0.12)} fill="#dfe7f3">stopped</text><text x={x(9.2)} y={y(max * 0.86)} fill="#dfe7f3">goes through</text>
    {inside && <g><circle cx={x(Math.min(15, d.impact_km_s))} cy={y(d.debris_mm)} r={6} fill="#e76624" stroke="#0e1420" strokeWidth={2} /><text x={x(Math.min(15, d.impact_km_s)) + 11} y={y(d.debris_mm) + 4} fill="#dfe7f3">this particle</text></g>}
  </svg>{!inside && <p className="lab-muted">This object, {d.debris_mm.toLocaleString("en-US")} mm across, is far above the top of the chart.</p>}</div>;
}

export interface Series { name: string; color: string; points: [number, number][]; dash?: string }
/** Lines over one x and one y axis, with a crosshair. bands: shaded x ranges; steps: marks under the axis. */
export function LineChart({ series, x, y, label, logX = false, bands = [], bandName, yMax, yMin = 0, H = 220 }: { series: Series[]; x: (v: number) => string; y: (v: number) => string; label: string; logX?: boolean; bands?: [number, number][]; bandName?: string; yMax?: number; yMin?: number; H?: number }) {
  const [ref, W] = useWidth(), [at, setAt] = useState<number | null>(null);
  const all = series.flatMap((s) => s.points), f = (v: number) => (logX ? Math.log10(v) : v);
  if (!all.length) return <div ref={ref} />;
  const lo = Math.min(...all.map((p) => f(p[0]))), hi = Math.max(...all.map((p) => f(p[0]))), top = yMax ?? (Math.max(...all.map((p) => p[1])) * 1.08 || 1), span = hi - lo || 1, tall = top - yMin || 1;
  const X = (v: number) => L + ((W - L - 14) * (f(v) - lo)) / span, Y = (v: number) => 10 + (H - B - 10) * (1 - (Math.min(top, Math.max(yMin, v)) - yMin) / tall);
  const near = (s: Series, v: number) => s.points.reduce((a, b) => (Math.abs(f(b[0]) - v) < Math.abs(f(a[0]) - v) ? b : a));
  const xt = logX ? Array.from({ length: Math.floor(hi) - Math.ceil(lo) + 1 }, (_, i) => 10 ** (Math.ceil(lo) + i)) : ticks(span, W > 520 ? 6 : 3).map((v) => v + lo);
  return <div className="lab-chart" ref={ref}><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onPointerLeave={() => setAt(null)}
    onPointerMove={(e) => { const b = e.currentTarget.getBoundingClientRect(), v = lo + ((((e.clientX - b.left) / b.width) * W - L) / (W - L - 14)) * span; setAt(v < lo || v > hi ? null : v); }}>
    {bands.map(([a, b], i) => <rect key={i} x={X(a)} width={Math.max(0.5, X(b) - X(a))} y={10} height={H - B - 10} fill="#8ea2c8" opacity={0.12} />)}
    {ticks(tall).map((v) => <g key={v}><line x1={L} x2={W - 14} y1={Y(v + yMin)} y2={Y(v + yMin)} stroke="#24304a" /><text x={L - 8} y={Y(v + yMin) + 4} textAnchor="end">{y(v + yMin)}</text></g>)}
    {xt.map((v) => <text key={v} x={X(v)} y={H - 8} textAnchor={X(v) > W - 40 ? "end" : "middle"}>{x(v)}</text>)}
    {series.map((s) => <path key={s.name} d={line(s.points.map((p) => [X(p[0]), Y(p[1])]))} fill="none" stroke={s.color} strokeWidth={2} strokeDasharray={s.dash} strokeLinejoin="round" />)}
    {at != null && <g><line x1={X(logX ? 10 ** at : at)} x2={X(logX ? 10 ** at : at)} y1={10} y2={H - B} stroke="#9fb0cf" />{series.map((s) => { const p = near(s, at); return <circle key={s.name} cx={X(p[0])} cy={Y(p[1])} r={4.5} fill={s.color} stroke="#0e1420" strokeWidth={2} />; })}</g>}
  </svg><div className="lab-legend">{(series.length > 1 || at != null) && series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}{at != null && <b> {y(near(s, at)[1])}</b>}</span>)}{bands.length > 0 && bandName && <span><i style={{ background: "#8ea2c8", opacity: 0.4 }} />{bandName}</span>}{at != null && <span>at {x(near(series[0], at)[0])}</span>}</div></div>;
}
