// AEGIS, the debris-mitigation laboratory (Phase 12). Hypothetical spacecraft only: it talks to /api/aegis, which keeps no state and
// cannot reach the live mission. Every number shown is the server's or a closed formula in types.ts.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LluviaPanel } from "../../components/Lluvia";
import { Arena } from "./Arena";
import { Debris } from "./Debris";
import { Decisions } from "./Decisions";
import { Launch } from "./Launch";
import { Mission } from "./Mission";
import { Showroom } from "./Showroom";
import { Proof } from "./Proof";
import { Veil } from "./Veil";
import type { LabConfig } from "./types";
import "./lab.css";

const SPACES = [{ id: "spacecraft", name: "The spacecraft", hint: "360° view, inside and out" }, { id: "launch", name: "The launch", hint: "From the pad to orbit, live" }, { id: "veil", name: "The Xenon Veil", hint: "Our idea: stop two dead objects colliding" }, { id: "mission", name: "Mission AEGIS-01", hint: "Protect one spacecraft, step by step" }, { id: "arena", name: "Mitigation Arena", hint: "Nine scenarios, every strategy at once" },
  { id: "decisions", name: "When to act", hint: "Best moment and spacecraft lifetime" }, { id: "debris", name: "Debris Dynamics", hint: "Break-ups, re-entry, chain reactions" }, { id: "proof", name: "Proof", hint: "Our numbers against real data" }] as const;
type Space = (typeof SPACES)[number]["id"];

export function SimulationLab() {
  const [config, setConfig] = useState<LabConfig | null>(null), [error, setError] = useState<string | null>(null);
  const [space, setSpace] = useState<Space>(() => { const q = new URLSearchParams(location.search), v = q.get("view"); return SPACES.some((s) => s.id === v) ? (v as Space) : q.has("scenario") ? "arena" : "spacecraft"; });
  useEffect(() => {
    let alive = true;
    fetch("/api/aegis/config").then(async (x) => { if (!x.ok) throw new Error(x.status === 404 ? "the laboratory is switched off on this server" : `the server answered ${x.status}`); return x.json() as Promise<LabConfig>; })
      .then((c) => alive && setConfig(c)).catch((e) => alive && setError((e as Error).message));
    return () => { alive = false; };
  }, []);
  return <main className="lab">
    <header className="lab-head"><Link to="/">← VYOMA</Link><div><h1>AEGIS <span>Debris Mitigation Laboratory</span></h1><p>What can a spacecraft physically do about debris, and what does each answer cost?</p></div><span className="lab-badge">HYPOTHETICAL · separate from the live mission</span></header>
    <nav className="lab-spaces" aria-label="Workspaces">{SPACES.map((s) => <button key={s.id} aria-pressed={s.id === space} onClick={() => setSpace(s.id)}><b>{s.name}</b><span>{s.hint}</span></button>)}</nav>
    {!config ? <p className="lab-empty" role="status">{error ? `The laboratory cannot start: ${error}.` : "Opening the laboratory…"}</p>
      : space === "spacecraft" ? <Showroom /> : space === "launch" ? <Launch /> : space === "veil" ? <Veil /> : space === "mission" ? <Mission config={config} onArena={() => setSpace("arena")} /> : space === "arena" ? <Arena config={config} /> : space === "decisions" ? <Decisions config={config} /> : space === "proof" ? <Proof /> : <Debris config={config} />}
    <LluviaPanel />
  </main>;
}
