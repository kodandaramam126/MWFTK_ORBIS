import { useEffect, useRef, useState } from "react";
import { eciToScene } from "../../simulation/orbit";
import { usePolled } from "../../simulation/environment/useEnvironment";
import { explain, regionStore, type Region, type Scale } from "../../simulation/uncertainty";

const TIMES: [number, string][] = [[0, "Now"], [24, "+1 day"], [72, "+3 days"], [120, "+5 days"]];
const km = (x: number) => (x < 1 ? `${Math.round(x * 1000)} m` : x < 100 ? `${x.toFixed(1)} km` : `${Math.round(x).toLocaleString("en-US")} km`);

const x = (n: number) => `${Math.round(n).toLocaleString("en-US")}×`;
const drawn = (s: Scale) => s.width < 1.5 ? "Drawn at real size." : s.length < 1.5 ? `Drawn at its real length, but ${x(s.width)} thicker than real.` : `Drawn ${x(s.length)} longer and ${x(s.width)} thicker than real, so that it can be seen.`;

/** "Where it could be": the estimated region around the predicted position, and why it is uncertain. */
export function UncertaintyPanel({ norad, debris }: { norad: number; debris: boolean }) {
  const [show, setShow] = useState(debris);
  const [hours, setHours] = useState(0);
  const { data, error } = usePolled<Region>(show ? `/api/live/uncertainty/${norad}?hours=${hours}` : null, 60_000);
  const [scale, setScale] = useState(regionStore.scale);
  useEffect(() => {
    regionStore.region = show ? data : null; regionStore.loadedAt = performance.now();
    return () => { regionStore.region = null; };
  }, [show, data]);
  useEffect(() => { if (!show) return; const t = setInterval(() => setScale(regionStore.scale), 400); return () => clearInterval(t); }, [show]);
  const turn = useRef(false); // after choosing a time, turn the view to where the object will be then
  useEffect(() => {
    if (!data || !turn.current || data.hours !== hours) return;
    turn.current = false;
    window.dispatchEvent(new CustomEvent("orbis:look", { detail: eciToScene(data.r_km) }));
  }, [data, hours]);
  const h = data?.half_width_km;
  return <section className="ctx-uncertain">
    <div className="ctx-row"><small>Where it could be</small><button aria-pressed={show} onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button></div>
    {show && <>
      <div className="ctx-times" role="group" aria-label="Time">{TIMES.map(([t, n]) => <button key={t} aria-pressed={hours === t} onClick={() => { turn.current = true; setHours(t); }}>{n}</button>)}</div>
      {error && !data && <p role="alert">Not available: {error}</p>}
      {!data && !error && <p>Estimating…</p>}
      {data && h && <>
        <dl><dt>Along its path</dt><dd>± {km(h.along)}</dd><dt>Early or late</dt><dd>± {data.timing_s < 10 ? data.timing_s.toFixed(1) : Math.round(data.timing_s)} s</dd>
          <dt>Sideways</dt><dd>± {km(h.sideways)}</dd><dt>Height</dt><dd>± {km(h.height)}</dd></dl>
        {explain(data).map((t) => <p key={t}>{t}</p>)}
        <p className="ctx-fine">95 % estimate, measured from how recent published orbits differed from older predictions. Orbit data {data.age_days.toFixed(1)} days old at this time.
          Not a collision probability.{` ${drawn(scale)}`}</p>
      </>}
    </>}
  </section>;
}
