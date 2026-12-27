// The xenon veil in 3D. Metres, floating origin. Flyby: the origin is AEGIS-01 or the dead object. A day later: the origin is the place
// where the two dead objects would have met. The gas is drawn from the same density formula as backend/app/aegis/veil.py.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Line, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { unfold, useCraft } from "./craft";
import { Label } from "./LabScene";
import { World } from "./LaunchScene";
import { HALL_PLUME, Plume } from "./Plume";
import { Lens, type Zoom } from "./Space";
import { OrbitLight } from "./SpacecraftScene";
import type { VeilStudy } from "./types";

export type VeilView = "aegis" | "object";
export interface VeilClock { u: number; view: VeilView }
/** The show: seconds on screen, and the real moment (seconds from the passage) at the end of each scene. */
const PLAN: [number, number][] = [[0, -600], [5, -3], [9, -0.9], [12.5, -0.05], [20, 0.05], [23, 1.3]];
export const FLYBY = 23, SHOW = 35;
export function moment(u: number) { let i = 1; while (i < PLAN.length - 1 && u > PLAN[i][0]) i++; const [a, b] = [PLAN[i - 1], PLAN[i]], k = (Math.min(u, FLYBY) - a[0]) / (b[0] - a[0]); return { t: a[1] + (b[1] - a[1]) * k, rate: (b[1] - a[1]) / (b[0] - a[0]) }; }
export const guideView = (u: number): VeilView => (u > 12 && u < 20 ? "object" : "aegis");
const Y = new THREE.Vector3(0, 1, 0), smooth = THREE.MathUtils.smoothstep;

/** Path of the dead object as AEGIS sees it, and the way the jet points. AEGIS flies along +X. */
export function paths(s: VeilStudy) {
  const b = THREE.MathUtils.degToRad(s.params.angle_deg), p = new THREE.Vector3(Math.cos(b) - 1, 0, Math.sin(b)).normalize();
  return { p, j: new THREE.Vector3().crossVectors(p, Y).normalize() };
}
/** Density of the gas at distance r from the nozzle, angle with cosine c, relative to the middle of the jet at the object's distance. */
export function veilDensity(s: VeilStudy, r: number, c: number, t: number) {
  const { k, open_s, speed_m_s: U, lead } = s.jet, D = s.params.distance_m; if (c <= 0 || r <= 0) return 0;
  return Math.abs(t - r / U + (D * lead) / U) <= open_s / 2 ? (c ** k * D * D) / (r * r) : 0;
}

function Jet({ s, now }: { s: VeilStudy; now: MutableRefObject<{ t: number }> }) {
  const ref = useRef<THREE.Mesh>(null), mat = useMemo(() => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.BackSide, blending: THREE.AdditiveBlending, uniforms: { cam: { value: new THREE.Vector3() }, t: { value: 0 }, D: { value: 200 }, U: { value: 308 }, open: { value: 0.3 }, lead: { value: 1.02 }, K: { value: 20 }, amount: { value: 1 } },
    vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nvarying vec3 q; void main(){ q=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);\n#include <logdepthbuf_vertex>\n}",
    fragmentShader: `#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 cam; uniform float t,D,U,open,lead,K,amount; varying vec3 q;
float h(vec3 p){ p=fract(p*.3183099+.1); p*=17.; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
float n(vec3 x){ vec3 i=floor(x),f=fract(x); f=f*f*(3.-2.*f); return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z); }
void main(){
#include <logdepthbuf_fragment>
  vec3 d=normalize(q-cam); float k2=1., R=U*(t+D*lead/U+open*.5+.05); if(R<=0.) discard; // cone of 45 degrees, up to the front of the gas
  float A=dot(d.xz,d.xz)-k2*d.y*d.y, B=dot(cam.xz,d.xz)-k2*cam.y*d.y, C=dot(cam.xz,cam.xz)-k2*cam.y*cam.y, Q=B*B-A*C, a=0., b=1e5;
  if(Q<0.){ if(A>0.) discard; } else { Q=sqrt(Q); float x1=(-B-Q)/A, x2=(-B+Q)/A, lo=min(x1,x2), hi=max(x1,x2); if(A>0.){ a=lo; b=hi; } else if(d.y>0.) a=hi; else b=lo; }
  float bq=dot(cam,d), cq=dot(cam,cam)-R*R, S=bq*bq-cq; if(S<0.) discard; S=sqrt(S); a=max(max(a,0.),-bq-S); b=min(b,-bq+S); if(b<=a) discard;
  const int N=72; float sum=0., j=h(vec3(gl_FragCoord.xy,1.)); float la=log(a+1.), lb=log(b+1.); // steps grow with distance: fine near the nozzle
  for(int i=0;i<N;i++){ float u0=exp(mix(la,lb,(float(i)+j)/float(N)))-1.; vec3 p=cam+d*u0; float r=length(p); if(p.y<=0.||r<.05) continue; float left=t-r/U+D*lead/U; float on=smoothstep(open*.5+.05,open*.5-.05,abs(left)); if(on<=0.) continue;
    float rho=pow(p.y/r,K)*D*D/(r*r); float streak=.72+.56*n(vec3(p.xz/r*34.,r*.02-t*6.)); sum+=pow(rho,.5)*on*streak*(u0+1.)*(lb-la)/float(N)/D; }
  float g=1.-exp(-sum*.62*amount); gl_FragColor=vec4(mix(vec3(.26,.38,.95),vec3(.80,.90,1.),smoothstep(0.,.7,g))*g*.8,1.);
#include <tonemapping_fragment>
#include <colorspace_fragment>
}` }), []);
  useEffect(() => () => mat.dispose(), [mat]);
  useFrame(({ camera }) => { const u = mat.uniforms; u.t.value = now.current.t; u.D.value = s.params.distance_m; u.U.value = s.jet.speed_m_s; u.open.value = s.jet.open_s; u.lead.value = s.jet.lead; u.K.value = s.jet.k; u.amount.value = Math.min(1.6, (s.params.xenon_kg / 1.5) ** 0.42); ref.current!.parent!.worldToLocal(camera.getWorldPosition(u.cam.value)); ref.current!.visible = now.current.t > -(s.params.distance_m * s.jet.lead) / s.jet.speed_m_s - s.jet.open_s / 2; });
  return <mesh ref={ref} material={mat} renderOrder={20} frustumCulled={false}><sphereGeometry args={[2500, 32, 24]} /></mesh>;
}

/** A dead rocket stage, or a dead satellite of the 1960s to 1980s: a drum with solar cells and a long boom. */
function Derelict({ kind, size }: { kind: "stage" | "satellite"; size: number }) {
  const { scene } = useGLTF("/assets/models/secondary-rocket-body.glb");
  const stage = useMemo(() => { const o = scene.clone(true), box = new THREE.Box3().setFromObject(o), g = new THREE.Group(), c = box.getCenter(new THREE.Vector3()), k = 1 / Math.max(...box.getSize(new THREE.Vector3()).toArray()); o.position.sub(c); g.add(o); g.scale.setScalar(k); o.traverse((m) => { if (m instanceof THREE.Mesh) m.castShadow = m.receiveShadow = true; }); return g; }, [scene]);
  if (kind === "stage") return <group scale={size}><primitive object={stage} /></group>;
  return <group scale={size / 3}><mesh castShadow receiveShadow><cylinderGeometry args={[1, 1, 2.6, 24, 1]} /><meshStandardMaterial color="#1a2a55" roughness={0.3} metalness={0.45} /></mesh>{Array.from({ length: 24 }, (_, i) => <mesh key={i} rotation={[0, (i / 24) * 2 * Math.PI, 0]}><boxGeometry args={[2.02, 2.5, 0.02]} /><meshStandardMaterial color="#b9b3a0" roughness={0.5} metalness={0.6} /></mesh>)}
    {[-1, 1].map((e) => <mesh key={e} position={[0, e * 1.34, 0]}><cylinderGeometry args={[0.96, 1.02, 0.1, 32]} /><meshStandardMaterial color="#c89a4a" roughness={0.35} metalness={0.9} /></mesh>)}
    <mesh position={[0, 3.6, 0]}><cylinderGeometry args={[0.035, 0.035, 4.6, 8]} /><meshStandardMaterial color="#cfd3da" metalness={0.8} roughness={0.35} /></mesh><mesh position={[0, 6, 0]}><sphereGeometry args={[0.2, 20, 14]} /><meshStandardMaterial color="#d9d9d9" metalness={0.7} roughness={0.4} /></mesh></group>;
}
const kindOf = (name: string) => (/stage/i.test(name) ? "stage" : "satellite") as "stage" | "satellite";

/** Glow around the object while xenon hits it. Drawn: how much of the gas lights up is not calculated. */
function Sheath({ level, size, dir }: { level: MutableRefObject<number>; size: number; dir: THREE.Vector3 }) {
  const ref = useRef<THREE.Mesh>(null), lamp = useRef<THREE.PointLight>(null), q = useMemo(() => new THREE.Quaternion().setFromUnitVectors(Y, dir), [dir]);
  const mat = useMemo(() => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { a: { value: 0 }, time: { value: 0 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nvarying vec3 p,n,v; void main(){ p=position; n=normalize(normalMatrix*normal); vec4 q=modelViewMatrix*vec4(position,1.); v=normalize(-q.xyz); gl_Position=projectionMatrix*q;\n#include <logdepthbuf_vertex>\n}",
    fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float a,time; varying vec3 p,n,v; void main(){\n#include <logdepthbuf_fragment>\nfloat x=clamp(1.-p.y,0.,4.), rim=pow(1.-abs(dot(n,v)),1.5); float s=.75+.25*sin(p.y*9.+time*40.)*sin(atan(p.z,p.x)*6.+time*7.); vec3 c=mix(vec3(.93,.95,1.),vec3(.42,.40,1.),smoothstep(0.,1.1,x)); gl_FragColor=vec4(c*a*s*(rim*.9+.10)*exp(-x*1.25)*.62,1.);\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}" }), []);
  const shape = useMemo(() => new THREE.LatheGeometry(Array.from({ length: 40 }, (_, i) => { const x = (i / 39) ** 1.6 * 4; return new THREE.Vector2(0.02 + 0.78 * Math.sqrt(x) + 0.05 * x, 1 - x); }), 48), []);
  useEffect(() => () => { mat.dispose(); shape.dispose(); }, [mat, shape]);
  useFrame(({ clock }) => { const a = level.current; mat.uniforms.a.value = a; mat.uniforms.time.value = clock.elapsedTime % 60; ref.current!.visible = a > 0.004; if (lamp.current) lamp.current.intensity = a * size * size * 2.2; });
  return <group quaternion={q}><mesh ref={ref} geometry={shape} material={mat} scale={size * 0.62} renderOrder={22} frustumCulled={false} /><pointLight ref={lamp} position={[0, size * 0.8, 0]} color="#a9a4ff" distance={size * 9} decay={1.6} /></group>;
}

function Flyby({ s, clock, now }: { s: VeilStudy; clock: MutableRefObject<VeilClock>; now: MutableRefObject<{ t: number }> }) {
  const craft = useCraft(), { camera, controls } = useThree(), { p, j } = useMemo(() => paths(s), [s]), root = useRef<THREE.Group>(null), sat = useRef<THREE.Group>(null), body = useRef<THREE.Group>(null), object = useRef<THREE.Group>(null), spin = useRef<THREE.Group>(null), hall = useRef(0), glow = useRef(0), was = useRef(""), D = s.params.distance_m;
  const kind = kindOf(s.case.nudged.name), size = kind === "stage" ? 8 : Math.max(1.6, 1.25 * Math.sqrt(s.case.nudged.area_m2)), jet = useMemo(() => new THREE.Quaternion().setFromUnitVectors(Y, j), [j]), aim = useMemo(() => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(-1, 0, 0), j), [j]), at = useMemo(() => new THREE.Vector3(), []), none = useMemo(() => new THREE.Quaternion(), []);
  useEffect(() => unfold(craft, 1), [craft]);
  useFrame(({ clock: k }) => {
    const { u, view } = clock.current, on = u < FLYBY; root.current!.visible = on; if (!on) { was.current = ""; return; }
    const t = now.current.t; at.copy(p).multiplyScalar(s.speed_m_s * t).addScaledVector(j, D);
    root.current!.position.copy(view === "object" ? at : at.clone().set(0, 0, 0)).multiplyScalar(-1);
    object.current!.position.copy(at); object.current!.visible = at.length() < 60000; spin.current!.rotation.set(0.5 + 0.02 * k.elapsedTime, 0.9, 1.1 + 0.05 * k.elapsedTime);
    const turned = smooth(t, -480, -60); body.current!.quaternion.slerpQuaternions(none, aim, turned); hall.current = 1 - smooth(t, -560, -470);
    const r = Math.hypot(D, s.speed_m_s * t); glow.current = Math.min(1, veilDensity(s, r, D / r, t) * (s.params.xenon_kg / 1.5) * (200 / D) ** 1.2) * smooth(r, 0, 1);
    const key = view + s.params.case + s.params.angle_deg, o = controls as any;
    if (was.current !== key) { was.current = key; const side = new THREE.Vector3().crossVectors(j, Y);
      if (view === "aegis") { camera.position.copy(j).multiplyScalar(-8).addScaledVector(side, -10.5).addScaledVector(Y, 3.4); o?.target.copy(j).multiplyScalar(4.5).addScaledVector(side, 0.8).addScaledVector(Y, 0.4); }
      else { camera.position.copy(j).multiplyScalar(1.15 * size).addScaledVector(p, 1.7 * size).addScaledVector(Y, 0.85 * size); o?.target.set(0, 0, 0); }
      camera.up.set(0, 1, 0); o?.update(); }
  }, -1);
  return <group ref={root}>
    <group ref={sat}><group ref={body}><primitive object={craft.root} /><group position={[-0.577, 0.02, 0]} rotation={[0, 0, -Math.PI / 2]}><Plume look={HALL_PLUME} level={hall} /></group>
      <mesh position={[-0.62, 0.32, -0.26]} rotation={[0, 0, Math.PI / 2]} castShadow><cylinderGeometry args={[0.03, 0.1, 0.22, 32, 1, true]} /><meshStandardMaterial color="#b98b4d" metalness={0.9} roughness={0.3} side={THREE.DoubleSide} /></mesh></group></group>
    <group quaternion={jet}><Jet s={s} now={now} /></group>
    <group ref={object}><group ref={spin}><Derelict kind={kind} size={size} /></group><Sheath level={glow} size={size} dir={p} /></group>
  </group>;
}

/** The two dead objects at the time of the collision, hours after the flyby. Models are drawn far larger than life; places are to scale. */
function Encounter({ s, clock }: { s: VeilStudy; clock: MutableRefObject<VeilClock> }) {
  const { camera, controls } = useThree(), root = useRef<THREE.Group>(null), a = useRef<THREE.Group>(null), ghost = useRef<THREE.Group>(null), b = useRef<THREE.Group>(null), flash = useRef<THREE.Mesh>(null), was = useRef(false);
  const g = useMemo(() => {
    const [R, T, N] = s.moved_rtn_m, c = THREE.MathUtils.degToRad(s.meet_deg), d = new THREE.Vector3(T, R, -N), va = new THREE.Vector3(1, 0, 0), vb = new THREE.Vector3(Math.cos(c), 0, Math.sin(c)), side = new THREE.Vector3(0, (R >= 0 ? 1 : -1) * s.gap_before_m, 0), rel = va.clone().sub(vb).normalize();
    const near = d.clone().sub(side); const along = near.dot(rel); near.addScaledVector(rel, -along); // shortest line between the two at closest approach
    const tau = -along / (s.orbit_m_s * va.clone().sub(vb).length()), pb = vb.clone().multiplyScalar(s.orbit_m_s * tau).add(side), pa = va.clone().multiplyScalar(s.orbit_m_s * tau).add(d), k = 10 / Math.max(300, 1.15 * Math.max(d.length(), near.length()));
    return { d, va, vb, side, pa, pb, tau, k, gap: near.length() };
  }, [s]);
  const at = (v: THREE.Vector3) => v.clone().multiplyScalar(g.k), far = 60;
  useFrame(() => {
    const u = clock.current.u, on = u >= FLYBY; root.current!.visible = on; if (!on) { was.current = false; return; }
    const span = 26 / g.k / s.orbit_m_s, x = (u - FLYBY) / (SHOW - FLYBY), w = 2 * x - 1, tau = span * (0.25 * w + 0.75 * w ** 3) + g.tau * smooth(x, 0.2, 0.8), v = s.orbit_m_s * tau; // slow around the meeting
    a.current!.position.copy(g.va).multiplyScalar(v).add(g.d).multiplyScalar(g.k); ghost.current!.position.copy(g.va).multiplyScalar(v * g.k); b.current!.position.copy(g.vb).multiplyScalar(v).add(g.side).multiplyScalar(g.k);
    const f = Math.abs(v * g.k); flash.current!.visible = f < 1.4; flash.current!.scale.setScalar(0.4 + 1.4 * Math.max(0, 1 - f)); (flash.current!.material as THREE.MeshBasicMaterial).opacity = 0.55 * Math.max(0, 1 - f / 1.4);
    if (!was.current) { was.current = true; camera.up.set(0, 1, 0); camera.position.set(9, 13, 24); const o = controls as any; o?.target.copy(at(g.pa)).multiplyScalar(0.4); o?.update(); }
  }, -1);
  const line = (c: THREE.Vector3, v: THREE.Vector3) => [at(c).addScaledVector(v, -far), at(c).addScaledVector(v, far)];
  return <group ref={root}>
    <Line points={line(new THREE.Vector3(), g.va)} color="#ffffff" lineWidth={1} dashed dashSize={0.5} gapSize={0.35} transparent opacity={0.4} /><Line points={line(g.d, g.va)} color="#5fd08a" lineWidth={1.6} transparent opacity={0.85} /><Line points={line(g.side, g.vb)} color="#ff8b6b" lineWidth={1.6} transparent opacity={0.85} />
    <Line points={[at(g.pa), at(g.pb)]} color="#fff" lineWidth={1.8} dashed dashSize={0.28} gapSize={0.18} /><Label at={at(g.pa.clone().lerp(g.pb, 0.5)).add(new THREE.Vector3(0, 0.7, 0))} text={s.gap_after_m >= 1000 ? `${(s.gap_after_m / 1000).toFixed(1)} km apart` : `${Math.round(s.gap_after_m)} m apart`} color="#5fd08a" />
    <group ref={a}><group rotation={[0.4, 0.6, 1.2]}><Derelict kind={kindOf(s.case.nudged.name)} size={2.1} /></group><Label at={new THREE.Vector3(0, 1.7, 0)} text={s.case.nudged.name} color="#5fd08a" /></group>
    <group ref={b}><group rotation={[1.1, 0.2, 0.5]}><Derelict kind={kindOf(s.case.other.name)} size={2.1} /></group><Label at={new THREE.Vector3(0, 1.7, 0)} text={s.case.other.name} color="#ff8b6b" /></group>
    <group ref={ghost}><mesh><sphereGeometry args={[0.28, 20, 14]} /><meshBasicMaterial color="#fff" transparent opacity={0.5} /></mesh><Label at={new THREE.Vector3(0, -1.0, 0)} text="without the veil" color="#8b96ab" /></group>
    <mesh ref={flash}><sphereGeometry args={[1, 24, 16]} /><meshBasicMaterial color="#ffb27a" transparent depthWrite={false} blending={THREE.AdditiveBlending} /></mesh>
  </group>;
}

function Clockwork({ clock, now }: { clock: MutableRefObject<VeilClock>; now: MutableRefObject<{ t: number }> }) { useFrame(() => { now.current.t = moment(clock.current.u).t; }, -3); return null; }

export function VeilScene({ s, clock, zoom }: { s: VeilStudy; clock: MutableRefObject<VeilClock>; zoom: Zoom }) {
  const sun = useRef(new THREE.Vector3(0.2, 0.77, 0.6)), now = useRef({ t: -600 }), site = useMemo(() => ({ lat_deg: 10, lon_deg: 74, azimuth_deg: 58 }), []);
  const at = () => { const later = clock.current.u >= FLYBY, t = later ? (clock.current.u - FLYBY) * 0.5 : now.current.t; return { h_km: s.case.h_km, down_km: (t * s.orbit_m_s) / 1000 / (1 + s.case.h_km / 6371), t: later ? 0 : t }; };
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 44, near: 0.05, far: 6e7, position: [9, 4, 9] }} style={{ background: "#000" }} onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; }}>
    <Clockwork clock={clock} now={now} /><World at={at} site={site} sun={sun} /><OrbitLight sun={[12, 46, 36]} follow={sun} />
    <Suspense fallback={null}><Flyby s={s} clock={clock} now={now} /><Encounter s={s} clock={clock} /></Suspense>
    <OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.1} /><Lens zoom={zoom} />
  </Canvas>;
}
useGLTF.preload("/assets/models/secondary-rocket-body.glb");
