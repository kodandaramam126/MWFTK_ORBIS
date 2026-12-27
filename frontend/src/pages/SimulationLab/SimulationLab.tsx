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
import { Dodge, Evidence } from "./Manta";
import { Showroom } from "./Showroom";
import { More, Start } from "./Start";
import { Proof } from "./Proof";
import { Veil } from "./Veil";
import type { LabConfig } from "./types";
import "./lab.css";

/** Five places in the menu tell one story; the rest waits under "More experiments". */
const MENU = [{ id: "start", name: "Start here" }, { id: "spacecraft", name: "The satellite" }, { id: "dodge", name: "The dodge" }, { id: "evidence", name: "Is it true?" }, { id: "launch", name: "The launch" }, { id: "more", name: "More experiments" }] as const;
const OTHERS = { veil: "The Xenon Veil", mission: "Mission AEGIS-01", arena: "Mitigation Arena", decisions: "When to act", debris: "Debris Dynamics", proof: "Physics checks" } as const;
export type Space = (typeof MENU)[number]["id"] | keyof typeof OTHERS;
const known = (v: string | null): v is Space => !!v && (MENU.some((m) => m.id === v) || v in OTHERS);

export function SimulationLab() {
  const [config, setConfig] = useState<LabConfig | null>(null), [error, setError] = useState<string | null>(null);
  const [space, setSpace] = useState<Space>(() => { const q = new URLSearchParams(location.search), v = q.get("view"); return known(v) ? v : q.has("scenario") ? "arena" : "start"; });
  const go = (to: Space) => { setSpace(to); window.history.replaceState({}, "", `/simulation-lab?view=${to}`); window.scrollTo?.(0, 0); };
  useEffect(() => {
    let alive = true;
    fetch("/api/aegis/config").then(async (x) => { if (!x.ok) throw new Error(x.status === 404 ? "the laboratory is switched off on this server" : `the server answered ${x.status}`); return x.json() as Promise<LabConfig>; })
      .then((c) => alive && setConfig(c)).catch((e) => alive && setError((e as Error).message));
    return () => { alive = false; };
  }, []);
  return <main className="lab">
    <header className="lab-head"><Link to="/">← VYOMA</Link><div><h1>AEGIS <span>Debris Mitigation Laboratory</span></h1><p>How can a satellite avoid space junk?</p></div><span className="lab-badge">HYPOTHETICAL · separate from the live mission</span></header>
    <nav className="lab-spaces" aria-label="Workspaces">{MENU.map((s) => <button key={s.id} aria-pressed={s.id === space || (s.id === "more" && space in OTHERS)} onClick={() => go(s.id)}>{s.name}</button>)}</nav>
    {space in OTHERS && <p className="crumb"><button onClick={() => go("more")}>← More experiments</button><b>{OTHERS[space as keyof typeof OTHERS]}</b></p>}
    {!config ? <p className="lab-empty" role="status">{error ? `The laboratory cannot start: ${error}.` : "Opening the laboratory…"}</p>
      : space === "start" ? <Start go={go} /> : space === "more" ? <More go={go} /> : space === "dodge" ? <Dodge onEvidence={() => go("evidence")} /> : space === "evidence" ? <Evidence onPhysics={() => go("proof")} /> : space === "spacecraft" ? <Showroom onDodge={() => go("dodge")} /> : space === "launch" ? <Launch /> : space === "veil" ? <Veil /> : space === "mission" ? <Mission config={config} onArena={() => go("arena")} /> : space === "arena" ? <Arena config={config} /> : space === "decisions" ? <Decisions config={config} /> : space === "proof" ? <Proof /> : <Debris config={config} />}
    <LluviaPanel />
  </main>;
}
