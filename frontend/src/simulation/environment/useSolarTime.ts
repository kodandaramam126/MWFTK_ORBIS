// The solar-system views' clock and position table. Live by default. A faster rate starts only once its positions have arrived.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { MissionState } from "../../types/mission";
import { span, ViewClock, type EphemerisTable } from "./timeline";

/** The time the session is on: the server's live UTC, or the practice copy's simulated time. */
export function sessionUnix(m: MissionState): number {
  if (m.session?.operating_mode === "live_monitoring") return m.live ? m.live.payload.unix + (performance.now() - m.live.receivedAt) / 1000 : Date.now() / 1000;
  return m.session?.scenario && m.clock ? Date.parse(m.session.scenario.epoch_utc) / 1000 + m.clock.sim_time : Date.now() / 1000;
}

export interface SolarTime { clock: ViewClock; table: EphemerisTable | null; rate: number; busy: boolean; error: string | null; setRate: (rate: number) => void }

export function useSolarTime(active: boolean, mission: MissionState): SolarTime {
  const ref = useRef(mission);
  ref.current = mission;
  const clock = useMemo(() => new ViewClock(() => sessionUnix(ref.current)), []);
  const [state, setState] = useState<{ table: EphemerisTable | null; rate: number; busy: boolean; error: string | null }>({ table: null, rate: 1, busy: false, error: null });
  const table = useRef<EphemerisTable | null>(null), request = useRef(0), pending = useRef(false);

  const load = useCallback(async (rate: number) => {
    const id = ++request.current, s = span(rate), live = sessionUnix(ref.current);
    const offset = ((rate === 1 ? live : clock.now()) - live) / 86400 - s.before;
    pending.current = true;
    setState((o) => ({ ...o, busy: rate !== o.rate, error: null }));
    try {
      const r = await fetch(`/api/environment/ephemeris?offset_days=${offset.toFixed(4)}&days=${s.days}&step_days=${s.step}`), b = await r.json().catch(() => null);
      if (!r.ok || !b?.bodies) throw new Error(typeof b?.detail === "string" ? b.detail : r.status === 422 ? "the end of the available dates was reached" : `HTTP ${r.status}`);
      if (id !== request.current) return; // a newer choice replaced this one
      table.current = b;
      if (clock.rate !== rate) clock.setRate(rate);
      setState({ table: b, rate, busy: false, error: null });
    } catch (e) {
      if (id !== request.current) return;
      if (rate !== 1 && clock.rate === rate) clock.setRate(1); // cannot continue: back to live rather than frozen
      setState((o) => ({ ...o, rate: clock.rate, busy: false, error: (e as Error).message }));
    } finally { if (id === request.current) pending.current = false; }
  }, [clock]);

  useEffect(() => {
    if (!active) { request.current++; pending.current = false; clock.setRate(1); setState((o) => ({ ...o, rate: 1, busy: false })); return; }
    void load(1);
    let retry = 0;
    const id = setInterval(() => { // fetch the next stretch before this one runs out
      const t = table.current, now = clock.now();
      if (pending.current || performance.now() < retry) return;
      const s = span(clock.rate), end = t ? t.start_unix + t.step_s * (t.bodies.earth.length / 3 - 1) : 0, margin = (clock.rate === 1 ? 0.5 : (s.days - s.before) * 0.3 + (s.before - 1)) * 86400;
      if (!t || now < t.start_unix || now > end - margin) { retry = performance.now() + 10_000; void load(clock.rate); }
    }, 1000);
    return () => clearInterval(id);
  }, [active, clock, load]);
  return { clock, ...state, setRate: load };
}
