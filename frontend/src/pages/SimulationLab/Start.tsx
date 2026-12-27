// The way in: the whole project in four pictures, and a drawer for everything else.
import type { Space } from "./SimulationLab";

const STEPS: { to: Space; image: string; alt: string; title: string; text: string; go: string }[] = [
  { to: "debris", image: "problem", alt: "A cloud of debris around the Earth", title: "The problem", text: "Broken satellites and rocket parts race around the Earth, many times faster than a bullet. One hit can destroy a satellite.", go: "See how debris spreads" },
  { to: "spacecraft", image: "satellite", alt: "The flat satellite Manta above the Earth", title: "Our answer: Manta", text: "A satellite that is only 32 cm thick, with wings that snap flat. Look at it from all sides, inside and out.", go: "Meet Manta" },
  { to: "dodge", image: "dodge", alt: "Debris rushes past while Manta is below", title: "The dodge", text: "It jumps out of the way, lets the debris pass, and its orbit brings it back home by itself.", go: "Watch it dodge" },
  { to: "evidence", image: "proof", alt: "Manta among thousands of possible debris positions", title: "Is it true?", text: "Tested on 13,154 real close approaches. We also show where Manta is not better.", go: "See the evidence" }];

export function Start({ go }: { go: (s: Space) => void }) {
  return <><section className="start-hero"><h2>A satellite that jumps out of the way of space junk</h2><p>Four short steps tell the whole story. Start with the first, or go straight to the dodge.</p><div className="lab-actions"><button className="primary" onClick={() => go("dodge")}>▶ Watch it dodge</button><button onClick={() => go("spacecraft")}>Look at the satellite</button></div></section>
    <ol className="start-steps">{STEPS.map((s, i) => <li key={s.to}><button onClick={() => go(s.to)}><img src={`/assets/lab/${s.image}.jpg`} alt={s.alt} width={960} height={540} loading={i > 1 ? "lazy" : undefined} /><span className="n">{i + 1}</span><b>{s.title}</b><span>{s.text}</span><em>{s.go} →</em></button></li>)}</ol>
    <details className="lab-card more"><summary>Five words that help</summary><dl className="words"><dt>Debris</dt><dd>Junk in space: dead satellites, rocket parts and their pieces.</dd><dt>Close approach</dt><dd>Two objects pass each other dangerously near.</dd><dt>Warning</dt><dd>A message from radar stations on the ground: something may come close.</dd><dt>Orbit</dt><dd>The path around the Earth. One round takes about 96 minutes.</dd><dt>Ducking</dt><dd>Turning so that there is less to hit.</dd></dl></details></>;
}

const MORE: { to: Space; name: string; text: string }[] = [
  { to: "veil", name: "The Xenon Veil", text: "Stop two dead objects from colliding, with a breath of gas." },
  { to: "debris", name: "Debris Dynamics", text: "Break something up and watch the pieces spread for years." },
  { to: "mission", name: "Mission AEGIS-01", text: "Protect a satellite yourself, step by step. You decide." },
  { to: "arena", name: "Mitigation Arena", text: "Nine situations, every way to avoid a hit side by side." },
  { to: "decisions", name: "When to act", text: "For experts: which rule for deciding is best over years?" },
  { to: "proof", name: "Physics checks", text: "For experts: 43 of our numbers against other sources." }];
export function More({ go }: { go: (s: Space) => void }) {
  return <><section className="lab-intro"><h2>More experiments</h2><p>None of these is needed to understand Manta. They are here if you are curious.</p></section><div className="more-grid">{MORE.map((m) => <button key={m.to} onClick={() => go(m.to)}><b>{m.name}</b><span>{m.text}</span></button>)}</div></>;
}
