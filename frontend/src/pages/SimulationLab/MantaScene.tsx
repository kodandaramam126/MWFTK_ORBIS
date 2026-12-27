// AEGIS-02 dodging, and AEGIS-02 in the wind. Metres; the origin is the satellite's old place. +X flight, +Y up.
// The dots are possible places of the debris, drawn from the server's 14 million futures. The jump follows the calculated path.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { glide, MANTA_URL, turnWings, unfold, useCraft } from "./craft";
import { CHEMICAL_PLUME, Plume } from "./Plume";
import { DeepSky, Lens, type Zoom } from "./Space";
import { Label } from "./LabScene";
import { EarthBelow, OrbitLight } from "./SpacecraftScene";
import type { Futures } from "./types";

export interface TrialClock { u: number }
/** Scenes of the show, in seconds on screen. */
export const T = { calm: 4, snap: 8, think: 15, jump: 22, pass: 27, back: 36 };
const smooth = THREE.MathUtils.smoothstep;
/** Where the satellite is [m] at second u: up, ahead. */
export function trialPlace(f: Futures, u: number): [number, number] {
  if (!f.path || !f.jump) return [0, 0];
  const at = (t: number): [number, number] => { const p = f.path!, x = (t / f.jump!.return_s) * (p.length - 1), i = Math.min(p.length - 2, Math.max(0, Math.floor(x))), k = x - i, s = Math.sign(f.best_m ?? 1); return [s * (p[i].up + (p[i + 1].up - p[i].up) * k), s * (p[i].ahead + (p[i + 1].ahead - p[i].ahead) * k)]; }, meet = f.jump.start_s;
  if (u <= T.think) return [0, 0];
  if (u < T.jump) return at(meet * ((u - T.think) / (T.jump - T.think)) ** 1.2);
  if (u < T.pass) return at(meet);
  const w = Math.min(1, (u - T.pass) / (T.back - T.pass)); return at(meet + (f.jump.return_s - meet) * w * w * (3 - 2 * w));
}

function Trial({ f, clock }: { f: Futures; clock: MutableRefObject<TrialClock> }) {
  const craft = useCraft(MANTA_URL), sat = useRef<THREE.Group>(null), old = useRef<THREE.Group>(null), up = useRef(0), down = useRef(0), was = useRef(-1), wing = useRef(40), yaw = useRef(0), { controls } = useThree();
  const az = THREE.MathUtils.degToRad(f.params.azimuth_deg), from = useMemo(() => new THREE.Vector3(Math.cos(az), 0, Math.sin(az)), [az]), side = useMemo(() => new THREE.Vector3(-Math.sin(az), 0, Math.cos(az)), [az]);
  const { dots, streaks } = useMemo(() => {
    const all = f.show.flatMap((s, i) => s.map(([x, z]) => [x, z, i] as const)), n = all.length, p = new Float32Array(3 * n), c = new Float32Array(3 * n), k = new Float32Array(n), q = new Float32Array(6 * n), e = new Float32Array(2 * n), sd = new Float32Array(2 * n), v = new THREE.Vector3(), col = new THREE.Color();
    all.forEach(([x, z, who], i) => { v.copy(side).multiplyScalar(x); v.y = z; v.toArray(p, 3 * i); v.toArray(q, 6 * i); v.toArray(q, 6 * i + 3); e[2 * i + 1] = 1; col.set(who ? "#ffd27a" : "#ff9a6b").toArray(c, 3 * i); k[i] = (i % 97) / 97; sd[2 * i] = sd[2 * i + 1] = ((i * 37) % 101) / 101; });
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setAttribute("color", new THREE.BufferAttribute(c, 3)); g.setAttribute("k", new THREE.BufferAttribute(k, 1));
    const dots = new THREE.Points(g, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { show: { value: 0 }, fade: { value: 1 }, px: { value: 1 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute vec3 color; attribute float k; uniform float show,px; varying vec4 c; void main(){ c=vec4(color,smoothstep(k,k+.06,show)); vec4 q=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*q; gl_PointSize=px*clamp(projectionMatrix[1][1]*900./-q.z,5.,13.);\n#include <logdepthbuf_vertex>\n}",
      fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float fade; varying vec4 c; void main(){\n#include <logdepthbuf_fragment>\nvec2 p=gl_PointCoord*2.-1.; float r=dot(p,p); if(r>1.) discard; gl_FragColor=vec4((c.rgb*exp(-r*2.2)+vec3(.9)*exp(-r*14.))*c.a*fade*1.25,1.); }" })); dots.frustumCulled = false; dots.renderOrder = 12;
    const h = new THREE.BufferGeometry(); h.setAttribute("position", new THREE.BufferAttribute(q, 3)); h.setAttribute("e", new THREE.BufferAttribute(e, 1)); h.setAttribute("sd", new THREE.BufferAttribute(sd, 1));
    const streaks = new THREE.LineSegments(h, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { from: { value: from.clone() }, x: { value: 0 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute float e,sd; uniform vec3 from; uniform float x; varying float a; void main(){ a=1.-e; vec3 p=position+from*((.5-x-sd*.35+.17)*2600.+e*70.); gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);\n#include <logdepthbuf_vertex>\n}",
      fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nvarying float a; void main(){\n#include <logdepthbuf_fragment>\ngl_FragColor=vec4(vec3(1.,.72,.5)*a*.9,1.); }" })); streaks.frustumCulled = false; streaks.renderOrder = 13;
    return { dots, streaks };
  }, [f, side, from]);
  useEffect(() => () => { for (const o of [dots, streaks]) { o.geometry.dispose(); (o.material as THREE.Material).dispose(); } }, [dots, streaks]);
  useEffect(() => unfold(craft, 1), [craft]);
  const track = useMemo(() => (f.path && f.jump ? f.path.map((p) => new THREE.Vector3(Math.sign(f.best_m ?? 1) * p.ahead, Math.sign(f.best_m ?? 1) * p.up, 0)) : []), [f]);
  const far = Math.max(95, 1.9 * Math.abs(f.best_m ?? 0), Math.min(260, 1.6 * f.sigma_up_m)), line = useRef<THREE.Group>(null), tag = useRef<THREE.Group>(null), look = useMemo(() => new THREE.Vector3(), []), dir = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, gl }, raw) => {
    const u = clock.current.u, dt = Math.min(raw, 0.05), [h, x] = trialPlace(f, u), jumpM = f.best_m ?? 0; sat.current!.position.set(x, h, 0);
    wing.current = glide(wing.current, u < T.calm + 0.8 || u > T.back - 1.2 ? 40 : 0, dt, 3.4); turnWings(craft, Math.abs(u - was.current) > 1 ? (u < T.calm + 0.8 || u > T.back - 1.2 ? 40 : 0) : wing.current);
    const face = u > T.calm + 2 && u < T.back - 1.6 ? THREE.MathUtils.degToRad(f.turn_deg) : 0; yaw.current = Math.abs(u - was.current) > 1 ? face : glide(yaw.current, face, dt, 1.7); sat.current!.rotation.y = yaw.current; // a wing tip points at the debris
    const burn = (u > T.think && u < T.think + 0.9) || (u > T.back - 1.6 && u < T.back - 0.7), first = u < T.jump, wantUp = burn && jumpM !== 0 && (jumpM > 0) === first; // the second push stops the motion that the first one started
    up.current = glide(up.current, wantUp ? 1 : 0, dt, 16); down.current = glide(down.current, burn && jumpM !== 0 && !wantUp ? 1 : 0, dt, 16);
    const d = (dots.material as THREE.ShaderMaterial).uniforms, s = (streaks.material as THREE.ShaderMaterial).uniforms; d.show.value = smooth(u, T.snap, T.think - 1.5) * 1.1; d.fade.value = 1 - 0.75 * smooth(u, T.jump + 1, T.jump + 3) - 0.25 * smooth(u, T.pass, T.pass + 2); d.px.value = gl.getPixelRatio(); dots.visible = u > T.snap && u < T.pass + 2;
    streaks.visible = u > T.jump && u < T.pass; s.x.value = (u - T.jump) / (T.pass - T.jump); old.current!.visible = Math.hypot(h, x) > 3; if (line.current) line.current.visible = u > T.think;
    if (tag.current) tag.current.visible = u > T.snap + 1.5 && u < T.back - 1.8;
    // camera: close, then back far enough to see the futures; it follows only the story, a drag by the user stays
    const o = controls as any, wide = smooth(u, T.snap - 0.3, T.snap + 3.2) * (1 - 0.0 * u), back = u > T.pass ? smooth(u, T.back - 2.5, T.back) : 0, dist = THREE.MathUtils.lerp(9.5, far * 1.9, wide) * (1 - back) + 9.5 * back, key = Math.abs(u - was.current) > 1 || was.current < 0;
    if (o) { const aim = look.set(x * (0.5 + 0.5 * back) * (u > T.pass ? 1 : 1), h * (0.5 + 0.5 * back), 0); if (was.current < 0) camera.position.set(5.2, 2.4, 7.6); dir.copy(camera.position).sub(o.target).setLength(dist); if (key) o.target.copy(aim); else o.target.lerp(aim, 1 - Math.exp(-4 * dt)); camera.position.copy(o.target).add(dir); o.update(); }
    was.current = u;
  }, -1);
  return <><group ref={sat}><primitive object={craft.root} />{[-1, 1].map((z) => <group key={z}><group position={[0, -0.17, z * 0.31]}><Plume look={CHEMICAL_PLUME} level={up} /></group><group position={[0, 0.17, z * 0.31]} rotation={[Math.PI, 0, 0]}><Plume look={CHEMICAL_PLUME} level={down} /></group></group>)}<group ref={tag}><Label at={new THREE.Vector3(0, -far * 0.075, 0)} text="Manta" color="#7fe39a" /><mesh renderOrder={14}><sphereGeometry args={[far * 0.012, 20, 14]} /><meshBasicMaterial color="#7fe39a" transparent opacity={0.45} depthWrite={false} blending={THREE.AdditiveBlending} /></mesh></group></group>
    <group ref={old}><Label at={new THREE.Vector3(0, far * 0.07, 0)} text="its old place" color="#8b96ab" /><mesh rotation={[-Math.PI / 2, 0, 0]}><ringGeometry args={[4.2, 4.5, 64]} /><meshBasicMaterial color="#9fb4d8" transparent opacity={0.65} side={THREE.DoubleSide} depthWrite={false} /></mesh></group>
    <primitive object={dots} /><primitive object={streaks} />{track.length > 1 && <group ref={line}><Line points={track} color="#7fe39a" lineWidth={1.6} transparent opacity={0.8} dashed dashSize={6} gapSize={4} /></group>}</>;
}

export function TrialScene({ f, clock, zoom }: { f: Futures; clock: MutableRefObject<TrialClock>; zoom: Zoom }) {
  const sky = useRef(new THREE.Quaternion());
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 42, near: 0.05, far: 40000, position: [5.2, 2.4, 7.6] }} style={{ background: "#000" }} onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; }}>
    <DeepSky turn={sky} /><group scale={120}><EarthBelow turn={sky} /></group><OrbitLight /><Suspense fallback={null}><Trial f={f} clock={clock} /></Suspense>
    <OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.1} /><Lens zoom={zoom} />
  </Canvas>;
}

// ---- the wind test
export interface Air { pitch: number; wing: number; rate: number }
const N = 900;
function Wind({ air }: { air: MutableRefObject<Air> }) {
  const craft = useCraft(MANTA_URL), body = useRef<THREE.Group>(null), now = useRef({ pitch: 0, wing: 0 });
  useEffect(() => unfold(craft, 1), [craft]);
  const { points, state } = useMemo(() => {
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(3 * N), 3)); g.setAttribute("hit", new THREE.BufferAttribute(new Float32Array(N), 1));
    const p = new THREE.Points(g, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute float hit; varying float h; void main(){ h=hit; vec4 q=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*q; gl_PointSize=clamp(46./-q.z*projectionMatrix[1][1],2.,9.);\n#include <logdepthbuf_vertex>\n}", fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nvarying float h; void main(){\n#include <logdepthbuf_fragment>\nvec2 p=gl_PointCoord*2.-1.; float r=dot(p,p); if(r>1.) discard; gl_FragColor=vec4(mix(vec3(.35,.62,1.),vec3(1.,.55,.25),h)*exp(-r*2.2)*(h>.5?1.:.62),1.); }" }));
    p.frustumCulled = false; const rnd = Math.random, state = Array.from({ length: N }, () => ({ p: new THREE.Vector3(8 - 16 * rnd(), 3.4 * (rnd() * 2 - 1), 4.6 * (rnd() * 2 - 1)), v: new THREE.Vector3(-7.7, 0, 0), hit: 0, age: 0 })); return { points: p, state };
  }, []);
  useEffect(() => () => { points.geometry.dispose(); (points.material as THREE.Material).dispose(); }, [points]);
  const a = useMemo(() => new THREE.Vector3(), []), b = useMemo(() => new THREE.Vector3(), []), n = useMemo(() => new THREE.Vector3(), []), q = useMemo(() => new THREE.Quaternion(), []), AX = useMemo(() => new THREE.Vector3(0, 0, 1), []);
  useFrame((_, raw) => {
    const dt = Math.min(raw, 0.04), s = now.current; s.pitch = glide(s.pitch, air.current.pitch, dt, 5); s.wing = glide(s.wing, air.current.wing, dt, 5); body.current!.rotation.z = THREE.MathUtils.degToRad(s.pitch); turnWings(craft, s.wing); q.copy(body.current!.quaternion).invert();
    const w = THREE.MathUtils.degToRad(s.wing), pos = points.geometry.getAttribute("position") as THREE.BufferAttribute, hit = points.geometry.getAttribute("hit") as THREE.BufferAttribute;
    state.forEach((m, i) => { // simplified body: a flat ellipse and two tapered plates that turn like the wings
      a.copy(m.p).applyQuaternion(q); m.p.addScaledVector(m.v, dt); b.copy(m.p).applyQuaternion(q); let struck = false;
      if (m.hit < 0.5) {
        const e = (b.x / 1.1) ** 2 + (b.z / 0.85) ** 2; if (e < 1 && Math.abs(b.y) < 0.16) { struck = true; n.set(e > 0.8 ? b.x / 1.1 : 0, e > 0.8 ? 0 : Math.sign(b.y) || 1, e > 0.8 ? b.z / 0.85 : 0).normalize(); }
        else { const c = Math.cos(w), t = Math.sin(w), side = (v: THREE.Vector3) => (v.x + 0.12) * t + v.y * c, d0 = side(a), d1 = side(b); if (d0 * d1 <= 0 && d0 !== d1) { const k = d0 / (d0 - d1), z = Math.abs(a.z + (b.z - a.z) * k), x = a.x + (b.x - a.x) * k + 0.12, y = a.y + (b.y - a.y) * k, along = x * c - y * t, r = (z - 0.97) / 2.9; if (r > 0 && r < 1 && Math.abs(along + 0.45 * r * r) < 0.5 - 0.27 * r) { struck = true; n.set(t, c, 0).multiplyScalar(Math.sign(d0) || 1); } } }
      }
      if (struck) { n.applyQuaternion(body.current!.quaternion).normalize(); m.p.addScaledVector(m.v, -dt); m.v.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).normalize().add(n).normalize().multiplyScalar(1.5); m.hit = 1; m.age = 0; }
      m.age += dt; if (m.p.x < -8 || (m.hit && m.age > 2.4)) { m.p.set(8, 3.4 * (Math.random() * 2 - 1), 4.6 * (Math.random() * 2 - 1)); m.v.set(-7.7, 0, 0); m.hit = 0; m.age = 0; }
      pos.setXYZ(i, m.p.x, m.p.y, m.p.z); hit.setX(i, m.hit); });
    pos.needsUpdate = hit.needsUpdate = true;
  });
  return <><group ref={body}><primitive object={craft.root} /></group><primitive object={points} /></>;
}
export function AirScene({ air, zoom }: { air: MutableRefObject<Air>; zoom: Zoom }) {
  const sky = useRef(new THREE.Quaternion());
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 40, near: 0.05, far: 6000, position: [3.6, 2.6, 9.2] }} style={{ background: "#000" }} onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; }}>
    <DeepSky turn={sky} /><EarthBelow turn={sky} /><OrbitLight /><Suspense fallback={null}><Wind air={air} /></Suspense><OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.1} /><Lens zoom={zoom} />
  </Canvas>;
}
