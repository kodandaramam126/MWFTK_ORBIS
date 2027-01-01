import { sessionLabel } from "../../utils/format";
import { Guard } from "../../components/ErrorBoundary";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMission } from "../../providers/MissionProvider";
import { useReadiness } from "../../hooks/useReadiness";
import "../../ground-station/gs.css";
import "../../ground-station/response.css";
import { LinkBadge, PairingGate } from "../../components/MissionLink";
import { WorldClock } from "../../components/WorldClock";
import { LluviaPanel } from "../../components/Lluvia";

/** The four questions an operator asks. Everything else is one level down, under "Engineering details". */
export const GS_MAIN = [
  { path: "", label: "Overview", icon: "◎", ask: "What is happening?" },
  { path: "watch", label: "Watch", icon: "◉", ask: "What is around the spacecraft?" },
  { path: "protect", label: "Protect", icon: "◇", ask: "What can be done?" },
  { path: "explore", label: "Explore", icon: "∿", ask: "What if things were different?" },
] as const;
export const GS_MODULES = [
  { path: "live", label: "Live Monitoring", icon: "◉" },
  { path: "cdm", label: "CDM Intelligence", icon: "≡" },
  { path: "current-cdm", label: "Current Conjunctions", icon: "⚠" },
  { path: "prediction", label: "AI Risk Prediction", icon: "∿" },
  { path: "decision", label: "Decision Center", icon: "◇" },
  { path: "digital-twin", label: "Orbital Digital Twin", icon: "⊕" },
  { path: "analytics", label: "Risk Analytics", icon: "▤" },
  { path: "logs", label: "Event Logs", icon: "☰" },
  { path: "settings", label: "System Settings", icon: "⚙" },
] as const;

/** Top status bar — every value is read from the mission connection or /api/ready. */
function TopBar() {
  const { connection, stale, session, presence, latencyMs } = useMission();
  const ready = useReadiness();
  const live = connection === "open" && !stale;
  const models = ready && ready !== "error" ? ready.components.models?.status : null;
  const item = (label: string, value: React.ReactNode, tone?: "ok" | "bad" | "warn") => (
    <div className="tb-item"><span>{label}</span><b className={tone}>{value}</b></div>
  );
  return (
    <header className="gs-topbar" aria-label="Mission status">
      <div className="tb-title">VYOMA Ground Station</div>
      <div className="tb-item"><LinkBadge /></div>
      {item("Session", sessionLabel(session?.session_id))}
      {item("Server", connection === "open" ? (stale ? "stale" : "connected") : connection, live ? "ok" : "bad")}
      {item("Simulator", connection !== "open" ? "unknown" : presence.simulator ? "online" : "offline", connection === "open" && presence.simulator ? "ok" : "warn")}
      {item("Latency", latencyMs == null ? "N/A" : <span className="mono">{latencyMs.toFixed(1)} ms</span>)}
      {item("Models", models === null ? (ready === "error" ? "unknown" : "…") : models === "ok" ? "ready" : "not available", models === "ok" ? "ok" : "warn")}
      {session?.operating_mode === "live_monitoring" && <WorldClock compact />}
      {item("Mode", session?.operating_mode === "live_monitoring" ? "Live monitoring" : "Waiting for live catalogue", session?.operating_mode === "live_monitoring" ? "ok" : "warn")}
    </header>
  );
}

/** Agent-initiated workspace navigation (UI_NAVIGATE from the server, validated there). */
function useAgentNavigation() {
  const { navigate: req } = useMission();
  const nav = useNavigate();
  useEffect(() => {
    if (req) nav(`/ground-station/${req.page === "overview" ? "" : req.page}`.replace(/\/$/, ""));
  }, [req?.at]); // eslint-disable-line react-hooks/exhaustive-deps
}

export function GroundStationLayout() {
  const path = useLocation().pathname;
  useAgentNavigation();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("orbis.gsNav") === "collapsed");
  const inside = GS_MODULES.some((m) => path === `/ground-station/${m.path}`);
  const [more, setMore] = useState<boolean | null>(() => { const v = localStorage.getItem("orbis.gsMore"); return v === null ? null : v === "open"; });
  const details = more ?? inside; // opens by itself on one of its pages, until the user chooses
  useEffect(() => { if (more !== null) localStorage.setItem("orbis.gsMore", more ? "open" : "closed"); }, [more]);
  useEffect(() => { localStorage.setItem("orbis.gsNav", collapsed ? "collapsed" : "open"); }, [collapsed]);
  return (
    <div className={`gs${collapsed ? " is-collapsed" : ""}`}>
      <aside className="gs-nav">
        <div className="gs-nav-head">
          <NavLink to="/" className="gs-brand" title="Back to homepage" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <img src="/branding/orbis-mark.png" alt="VYOMA" style={{ width: 28, height: 24, objectFit: "contain" }} />
            {!collapsed && <img src="/branding/vyoma-wordmark.svg" alt="VYOMA" style={{ height: 16, width: "auto", objectFit: "contain" }} />}
          </NavLink>
          <button className="gs-collapse" onClick={() => setCollapsed((c) => !c)} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
            {collapsed ? "»" : "«"}
          </button>
        </div>
        <nav aria-label="Ground station modules">
          {GS_MAIN.map((m) => (
            <NavLink key={m.path} end to={`/ground-station/${m.path}`.replace(/\/$/, "")} title={`${m.label}: ${m.ask}`}>
              <i aria-hidden>{m.icon}</i><span>{m.label}</span>
            </NavLink>
          ))}
          <button className="gs-more" aria-expanded={details} onClick={() => setMore(!details)} title="Engineering details">{collapsed ? "⋯" : `${details ? "▾" : "▸"} Engineering details`}</button>
          {details && GS_MODULES.map((m) => (
            <NavLink key={m.path} end to={`/ground-station/${m.path}`.replace(/\/$/, "")} title={m.label}>
              <i aria-hidden>{m.icon}</i><span>{m.label}</span>
            </NavLink>
          ))}
        </nav>
        <p className="gs-nav-foot">SW-5 · live public data · no real spacecraft are commanded</p>
      </aside>
      <div className="gs-body">
        <PairingGate role="ground_station" />
        <Guard name="LLUVIA assistant"><LluviaPanel /></Guard>
        <TopBar />
        <main className="gs-main"><Guard name="This page" resetKey={path}><Outlet /></Guard></main>
      </div>
    </div>
  );
}

export function ModulePlaceholder({ title, phase }: { title: string; phase: string }) {
  return (
    <section className="gs-panel">
      <h1>{title}</h1>
      <p className="muted">Not yet available — implemented in {phase}.</p>
    </section>
  );
}
