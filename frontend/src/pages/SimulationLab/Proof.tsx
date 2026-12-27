// Every key number against something independent, failures included. Data: scripts/physics-audit.py.
import { useEffect, useState } from "react";
import type { Audit } from "./types";

const KIND: Record<string, string> = { measured: "Real data", reference: "Trusted model", formula: "Exact formula", statistics: "Random trials", geometry: "3D model" };
const n = (x: number) => (Math.abs(x) >= 1000 ? Math.round(x).toLocaleString("en-US") : String(+x.toPrecision(4)));

export function Proof() {
  const [a, setA] = useState<Audit | null>(null), [error, setError] = useState<string | null>(null), [area, setArea] = useState("All");
  useEffect(() => { let on = true; fetch("/api/aegis/proof").then(async (r) => { const b = await r.json().catch(() => null); if (!r.ok) throw new Error(b?.detail ?? `the server answered ${r.status}`); return b; }).then((x) => on && setA(x)).catch((e) => on && setError((e as Error).message)); return () => { on = false; }; }, []);
  if (!a) return <p className="lab-empty" role="status">{error ? `No proof available: ${error}` : "Collecting the evidence…"}</p>;
  const good = a.rows.filter((r) => r.ok).length, real = a.rows.filter((r) => r.kind === "measured").length, areas = ["All", ...new Set(a.rows.map((r) => r.area))];
  return <><section className="lab-verdict"><div><small>Checked against something independent</small><h2>{good} of {a.rows.length} numbers agree</h2></div><p>{real} of them are compared with real flight or measurement data. The limits were set before looking at the result, and what does not agree stays in the list. Last checked {a.generated_utc.slice(0, 10)}.</p></section>
    <div className="lab-actions lab-tabs" role="group" aria-label="Area">{areas.map((x) => <button key={x} aria-pressed={area === x} onClick={() => setArea(x)}>{x}</button>)}</div>
    <section className="lab-card"><div className="lab-scroll"><table><thead><tr><th>What was checked</th><th>Ours</th><th>Independent</th><th>Difference</th><th>Compared with</th><th>Result</th></tr></thead><tbody>{a.rows.filter((r) => area === "All" || r.area === area).map((r) => <tr key={r.what}><td>{r.what}</td><td>{n(r.ours)} {r.unit}</td><td>{n(r.reference)} {r.unit}</td><td>{r.relative ? (r.error < 5e-5 ? "none" : `${(100 * r.error).toFixed(r.error < 0.01 ? 2 : 1)} %`) : `${n(r.error)} ${r.unit}`}</td><td>{KIND[r.kind]}<small>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.source}</a> : r.source}</small></td><td><span className={`lab-pill ${r.ok ? "good" : "warn"}`}>{r.ok ? "✓ agrees" : "≠ differs"}</span></td></tr>)}</tbody></table></div></section>
    <section className="lab-card"><h2>What we do not know well enough</h2><div className="lab-scroll"><table><thead><tr><th>Topic</th><th>The gap</th><th>What it means</th></tr></thead><tbody>{a.gaps.map((g) => <tr key={g.topic}><td>{g.topic}</td><td className="wrap">{g.what}</td><td className="wrap">{g.effect}</td></tr>)}</tbody></table></div></section></>;
}
