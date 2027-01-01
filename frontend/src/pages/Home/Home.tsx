import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useMission } from "../../providers/MissionProvider";
import { sessionLabel } from "../../utils/format";
import { beside, ORDER, PLACES, type PlanetKey } from "./places";
import "./home.css";

const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Home: three planets, three places. The featured planet fills the background; the other two stand beside the button. */
export function Home() {
  const { connection, stale } = useMission();
  const [now, setNow] = useState<PlanetKey>("earth");
  const [wanted, setWanted] = useState<PlanetKey[]>(["earth"]); // films fetched so far: one until the visitor shows interest in another
  const [broken, setBroken] = useState<string[]>([]);
  const [menu, setMenu] = useState(false), [sheet, setSheet] = useState<null | "about" | "status">(null);
  const [motion, setMotion] = useState(() => (reduced() ? "" : "anim"));
  const films = useRef<Partial<Record<PlanetKey, HTMLVideoElement | null>>>({}), burger = useRef<HTMLButtonElement>(null), nav = useRef<HTMLDivElement>(null);
  const still = reduced(), p = PLACES[now], sides = beside(now), ok = connection === "open" && !stale;
  const warm = (k: PlanetKey) => setWanted((w) => (w.includes(k) ? w : [...w, k]));
  const fail = (url: string) => setBroken((b) => (b.includes(url) ? b : [...b, url]));

  useEffect(() => { // the entrance plays once, after the fonts are ready, and then leaves nothing running
    if (!motion) return;
    let done = false; const timers: ReturnType<typeof setTimeout>[] = [];
    const start = () => { if (done) return; done = true; setMotion("anim play"); timers.push(setTimeout(() => setMotion(""), 2250)); };
    timers.push(setTimeout(start, 500)); document.fonts?.ready?.then(start).catch(() => undefined);
    return () => { done = true; timers.forEach(clearTimeout); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    ORDER.forEach((k) => { const v = films.current[k]; if (!v) return; if (k === now) { try { void v.play()?.catch?.(() => undefined); } catch { /* no video support */ } } else { try { v.pause(); } catch { /* same */ } } });
  }, [now, wanted]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key !== "Escape") return; setSheet(null); if (menu) { setMenu(false); burger.current?.focus(); } };
    const out = (e: MouseEvent) => { if (menu && !nav.current?.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("keydown", key); document.addEventListener("click", out);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("click", out); };
  }, [menu]);

  const open = (s: "about" | "status") => { setMenu(false); setSheet(s); };
  return (
    <main className={`vy ${motion}`} data-planet={now} style={{ "--glow": p.colours.glow, "--land": p.colours.land } as CSSProperties}>
      <div className="stage">
        <div className="sky" aria-hidden="true">
          {ORDER.filter((k) => wanted.includes(k)).map((k) => <img key={k} className={`still${k === now && !broken.includes(PLACES[k].still) ? " is-active" : ""}`} src={PLACES[k].still} alt="" onError={() => fail(PLACES[k].still)} />)}
          {!still && ORDER.filter((k) => wanted.includes(k)).map((k) => <video key={k} ref={(v) => { films.current[k] = v; }} className={k === now && !broken.includes(PLACES[k].film) ? "is-active" : ""} src={PLACES[k].film} muted loop playsInline preload="auto" onError={() => fail(PLACES[k].film)} />)}
          <div className="shadeb" />
        </div>
        <div className="ui">
          <header className="navbar"><div className="navrow" data-open={menu} ref={nav}>
            <Link className="logo" to="/" aria-label="VYOMA home"><img className="mark" src="/branding/orbis-mark.png" alt="" /><img className="word" src="/branding/vyoma-wordmark-light.svg" alt="" /></Link>
            <nav className="links" id="site-nav" aria-label="Primary navigation">
              <Link to="/" aria-current="page" onClick={() => setMenu(false)}>Home</Link><Link to="/ground-station">Ground Station</Link><Link to="/simulator">Simulator</Link>
              <button type="button" onClick={() => open("about")}>About</button>
              <button type="button" className="enroll" onClick={() => open("status")}><i className={`dot ${ok ? "ok" : connection === "connecting" ? "" : "bad"}`} aria-hidden />Status</button>
            </nav>
            <button ref={burger} className="burger" type="button" aria-label={menu ? "Close navigation" : "Open navigation"} aria-expanded={menu} aria-controls="site-nav" onClick={() => setMenu((m) => !m)}><span /><span /><span /></button>
          </div></header>
          <div className="copy">
            <div className="col eyebrow"><span className="ent-mask"><span className="ent-line">{p.eyebrow}</span></span></div>
            <h1 className="col title"><span className="ent-mask"><span className="ent-line">{p.title}</span></span></h1>
            <div className="col rule"><span /></div>
            <p className="col lede" aria-live="polite">{p.lede}</p>
            <div className="col cta">
              {sides.map((k, i) => <button key={i} type="button" className={`planet planet-${i ? "r" : "l"}`} aria-label={`Show ${PLACES[k].title.toLowerCase()}`} style={{ "--a": PLACES[k].colours.a, "--b": PLACES[k].colours.b } as CSSProperties}
                onPointerEnter={() => warm(k)} onFocus={() => warm(k)} onClick={() => { warm(k); setNow(k); }}>
                <span className="ball" />{!broken.includes(PLACES[k].ball) && <img key={k} className="is-shown" alt="" src={PLACES[k].ball} onError={() => fail(PLACES[k].ball)} />}
              </button>)}
              <Link to={p.route}>{p.cta}</Link>
              {sides.map((k, i) => <span key={k} className={`label label-${i ? "r" : "l"}`} aria-hidden>{PLACES[k].title}</span>)}
            </div>
          </div>
        </div>
        <button className="scroll" type="button" aria-label="What is VYOMA?" title="What is VYOMA?" onClick={() => open("about")}>
          <svg viewBox="0 0 26 33" fill="none" aria-hidden="true"><path d="M13 1.5 V31.5 M1.9 20.4 L13 31.5 L24.1 20.4" stroke="#fff" strokeWidth="3" strokeLinecap="square" /></svg>
        </button>
        {sheet && <Sheet kind={sheet} onClose={() => setSheet(null)} />}
      </div>
    </main>
  );
}

function Sheet({ kind, onClose }: { kind: "about" | "status"; onClose: () => void }) {
  const { connection, session, presence, latencyMs } = useMission();
  const [ready, setReady] = useState<Record<string, { status: string }> | null>(null), [err, setErr] = useState(false);
  const x = useRef<HTMLButtonElement>(null);
  useEffect(() => { x.current?.focus(); }, []);
  useEffect(() => { let on = true; if (kind === "status") fetch("/api/ready").then((r) => r.json()).then((b) => on && setReady(b.components)).catch(() => on && setErr(true)); return () => { on = false; }; }, [kind]);
  return (
    <div className="sheet" role="dialog" aria-modal="true" aria-label={kind === "about" ? "About VYOMA" : "System status"} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sheet-in"><button ref={x} className="x" type="button" aria-label="Close" onClick={onClose}>×</button>
        {kind === "about" ? <><h2>What is VYOMA?</h2><p>Thousands of satellites share the sky with debris. When two objects may meet, someone has to decide: move, or wait?</p>
          <p>VYOMA helps with that decision. It is a research project by team MWFTK for STAR FORGE (SW-5).</p>
          <ol><li><b>Watch</b> real satellites and debris, from public orbit data.</li><li><b>Protect</b> one: see every response that still works, until when, and why the others fail.</li><li><b>Explore</b> made-up examples to learn what changes the answer.</li></ol>
          <p>An operator always decides. No real spacecraft is ever commanded.</p></> : <><h2>Status</h2>
          <ul><li><span>Server</span>{connection === "open" ? "connected" : connection}</li><li><span>Session</span>{sessionLabel(session?.session_id)}</li><li><span>Simulator</span>{connection !== "open" ? "unknown" : presence.simulator ? "online" : "offline"}</li>
            <li><span>Ground Station</span>{connection !== "open" ? "unknown" : presence.ground_station ? "online" : "offline"}</li><li><span>Delay</span>{latencyMs == null ? "not measured" : `${latencyMs.toFixed(1)} ms`}</li>
            {err && <li><span>Services</span>the server does not answer</li>}{ready && Object.entries(ready).map(([k, v]) => <li key={k}><span>{k.replace(/_/g, " ")}</span>{v.status.replace(/_/g, " ")}</li>)}</ul></>}
      </div>
    </div>
  );
}
