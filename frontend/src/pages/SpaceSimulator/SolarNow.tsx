import { useEffect, useState } from "react";
import { clockDate, clockTime } from "../../components/WorldClock";
import { bodyName, visibleBodies, type SolarViewState } from "../../rendering/environment/SolarSystemView";
import { bodyNow, RATES } from "../../simulation/environment/timeline";
import type { SolarTime } from "../../simulation/environment/useSolarTime";

const ORDER = ["sun", "mercury", "venus", "earth", "moon", "mars", "jupiter", "saturn", "uranus", "neptune"];
const km = (x: number) => Math.round(x).toLocaleString("en-US");
const light = (s: number) => (s < 60 ? `${s.toFixed(2)} s` : s < 3600 ? `${Math.floor(s / 60)}m ${String(Math.floor(s % 60)).padStart(2, "0")}s` : `${Math.floor(s / 3600)}h ${String(Math.floor((s / 60) % 60)).padStart(2, "0")}m`);

/** The solar-system views' clock, speed buttons, and every body's distance and speed at that moment. Calculated, never telemetry. */
export function SolarNow({ time, state, onFocus }: { time: SolarTime; state: SolarViewState; onFocus: (b: string) => void }) {
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), 100); return () => clearInterval(id); }, []);
  const t = time.clock.now(), live = time.rate === 1, rate = RATES.find((r) => r.rate === time.rate);
  const shown = visibleBodies(state, { sun: true, moon: true, planets: true }), bodies = ORDER.filter((b) => shown.includes(b));
  return <section className="hud hud-bl solar-now" aria-label="Planets now">
    <header><span className={`state${live ? "" : " fast"}`}>{live ? "● LIVE" : "▶▶ FAST-FORWARD"}</span>
      <b>{clockTime(t, "Asia/Kolkata")} IST</b><b>{clockTime(t, "UTC")} GMT</b><span className="muted-hud">{clockDate(t, "Asia/Kolkata")}</span></header>
    <div className="rates" role="group" aria-label="Speed of time">{RATES.map((r) => <button key={r.rate} className="hud-btn" disabled={time.busy} aria-pressed={time.rate === r.rate} title={r.say} onClick={() => time.setRate(r.rate)}>{r.label}</button>)}</div>
    {time.table ? <table><thead><tr><th>Body</th><th>From Sun, km</th><th>From Earth, km</th><th>km/s</th><th>Light to Earth</th></tr></thead>
      <tbody>{bodies.map((b) => { const n = bodyNow(time.table!, b, t); return <tr key={b} className={b === state.focus ? "on" : ""}><td><button onClick={() => onFocus(b)}>{bodyName(b)}</button></td>
        <td>{!n || b === "sun" ? "—" : km(n.sunKm)}</td><td>{!n || b === "earth" ? "—" : km(n.earthKm)}</td><td>{!n || b === "sun" ? "—" : n.speed.toFixed(b === "moon" ? 3 : 2)}</td><td>{!n || b === "earth" ? "—" : light(n.light_s)}</td></tr>; })}</tbody></table>
      : <p>{time.error ? `Continuous motion unavailable: ${time.error}` : "Loading positions…"}</p>}
    {time.table && time.error && <p className="env-error">{time.error}</p>}
    <p>{live ? "Moving at real speed. Planets cross the sky too slowly to see, so watch the numbers, or speed up time."
      : `Picture only, ${rate?.say}. Satellites are hidden${time.rate > 86400 ? " and spin is held" : ""}. Nothing in the mission changes.`} Calculated, not telemetry: distances are good to about 0.05 % (Moon 0.2 %). The Moon's speed is around the Earth.</p>
  </section>;
}
