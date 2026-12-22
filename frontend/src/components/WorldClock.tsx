import { useEffect, useState } from "react";
import { useMission } from "../providers/MissionProvider";
import "./world-clock.css";
import { gmst, julianDate } from "../simulation/environment/timeline";

const format = (zone: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { timeZone: zone, hourCycle: "h23", ...o });
const TIME: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit", second: "2-digit" }, DATE: Intl.DateTimeFormatOptions = { weekday: "short", day: "2-digit", month: "short", year: "numeric" };
/** Mission-control cities. Daylight saving comes from the browser's time-zone data. */
const CITIES: [string, string][] = [["Houston", "America/Chicago"], ["Darmstadt", "Europe/Berlin"], ["Moscow", "Europe/Moscow"], ["Beijing", "Asia/Shanghai"], ["Tsukuba", "Asia/Tokyo"]];
export const clockTime = (unix: number, zone: string) => format(zone, TIME).format(unix * 1000);
export const clockDate = (unix: number, zone: string) => format(zone, DATE).format(unix * 1000).replace(",", "");
/** An instant given by the server as ISO text, in both clocks: "13:12:45 IST · 07:42:45 GMT". */
export const bothTimes = (iso: string | null) => { const t = iso ? Date.parse(iso) / 1000 : NaN; return isNaN(t) ? "—" : `${clockTime(t, "Asia/Kolkata")} IST · ${clockTime(t, "UTC")} GMT`; };
const sidereal = (unix: number) => { const s = Math.floor((gmst(unix) / (2 * Math.PI)) * 86400); return [s / 3600, (s / 60) % 60, s % 60].map((x) => String(Math.floor(x)).padStart(2, "0")).join(":"); };

/** The server's live UTC, advanced locally between its 1 Hz samples; null until the first sample. */
export function useLiveUnix(ms = 250): number | null {
  const { live } = useMission();
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), ms); return () => clearInterval(id); }, [ms]);
  return live ? live.payload.unix + (performance.now() - live.receivedAt) / 1000 : null;
}

/** IST and GMT side by side, with more clocks on request. All from the server's time, so every screen agrees. */
export function WorldClock({ compact = false }: { compact?: boolean }) {
  const t = useLiveUnix();
  if (t == null) return <div className="world-clock">Waiting for the live clock…</div>;
  const main = <><div><small>IST</small><b>{clockTime(t, "Asia/Kolkata")}</b>{!compact && <span>{clockDate(t, "Asia/Kolkata")}</span>}</div>
    <div><small>GMT / UTC</small><b>{clockTime(t, "UTC")}</b>{!compact && <span>{clockDate(t, "UTC")}</span>}</div></>;
  if (compact) return <div className="world-clock compact">{main}</div>;
  return <details className="world-clock"><summary title="Show more clocks"><div className="world-main">{main}</div></summary>
    <dl>{CITIES.map(([n, z]) => <div key={n}><dt>{n}</dt><dd>{clockTime(t, z)}</dd></div>)}
      <div><dt>Sidereal (Greenwich)</dt><dd>{sidereal(t)}</dd></div><div><dt>Julian date</dt><dd>{julianDate(t).toFixed(5)}</dd></div></dl>
  </details>;
}
