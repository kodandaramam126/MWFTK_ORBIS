// The launch, drawn from the calculated flight. The scene hangs on the vehicle (floating origin, metres): +Y is up, +X is the flight
// direction. Stages, nose cone and satellite separate at the calculated times and fall behind by the thrust the rest still has.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { EnhancedEarth } from "../../rendering/environment/EnhancedEarth";
import { CRAFT_URL, MANTA_URL, unfold, useCraft } from "./craft";
import { HALL_PLUME, Plume, type PlumeLook } from "./Plume";
import { DeepSky, LAUNCH_DAY, Lens, skyTurn, sunAt, type Zoom } from "./Space";
import { OrbitLight, overPlace, type CraftId } from "./SpacecraftScene";
import type { LaunchRow, LaunchStudy } from "./types";

export const END = 960;
const R = 6371000, G0 = 9.80665, URL = "/assets/models/launcher.glb", OPEN = [830, 880], PLASMA = 895;
export interface Clock { t: number; rate: number; view: "chase" | "ground" }

/** State at any moment: between the server's samples by interpolation, after them on the circular orbit that was reached. */
export function stateAt(s: LaunchStudy, t: number): LaunchRow {
  const r = s.rows, last = r[r.length - 1];
  if (t >= last.t) return { ...last, t, down_km: last.down_km + ((t - last.t) * (last.v_m_s / (1 + last.h_km / 6378.137) - 319)) / 1000, thrust_kn: 0, g: 0 };
  let lo = 0, hi = r.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (r[m].t <= t) lo = m; else hi = m; }
  const a = r[lo], b = r[hi], u = Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t || 1))), out = { ...a, t };
  for (const k of ["h_km", "down_km", "v_m_s", "air_m_s", "vr_m_s", "pitch_deg", "thrust_kn", "q_kpa", "mach", "g"] as const) out[k] = a[k] + (b[k] - a[k]) * u;
  if (a.stage !== b.stage) out.mass_kg = a.mass_kg; else out.mass_kg = a.mass_kg + (b.mass_kg - a.mass_kg) * u;
  return out;
}

/** How far something dropped at `t0` has fallen behind along the axis by `t`: spring push plus the vehicle's own acceleration. */
function behind(s: LaunchStudy, t0: number, t: number, spring: number) {
  let v = spring, d = 0, x = t0;
  const h = Math.max(0.1, (t - t0) / 200);
  while (x < t && d < 6000) { const q = Math.min(h, t - x), a = Math.max(0, stateAt(s, x + q / 2).g) * G0; d += v * q + (a * q * q) / 2; v += a * q; x += q; }
  return d;
}

export const STAGE_PLUME: PlumeLook[] = [{ r0: 0.78, reach: 150, spread: 0.42, core: "#fff0cf", edge: "#ff7a22", power: 1.25, flicker: 0.42 }, { r0: 0.5, reach: 46, spread: 0.62, core: "#fff3df", edge: "#c9793f", power: 0.22, flicker: 0.2 }, { r0: 0.42, reach: 40, spread: 0.7, core: "#fff3df", edge: "#b98a6a", power: 0.26, flicker: 0.2 }];
const NOZZLE = [0.0, 23.5, 27.45], FOCUS = [13, 28, 30, 31.7], SPAN = [62, 21, 15, 9.5];

function Vehicle({ s, clock, aboard }: { s: LaunchStudy; clock: MutableRefObject<Clock>; aboard: CraftId }) {
  const manta = aboard === "aegis-02", { scene } = useGLTF(URL), craft = useCraft(manta ? MANTA_URL : CRAFT_URL), { camera, controls } = useThree();
  const m = useMemo(() => {
    const root = scene.clone(true), get = (n: string) => { let x: THREE.Object3D | null = null; root.traverse((o) => { if (o.name === n) x = o; }); return x as unknown as THREE.Object3D; };
    root.traverse((o) => { if (o.name === "LAUNCHER") o.position.set(0, 0, 0); if (o instanceof THREE.Mesh) { o.castShadow = o.receiveShadow = true; o.frustumCulled = false; } });
    return { root, ss1: get("stage_ss1"), ss2: get("stage_ss2"), ss3: get("stage_ss3"), vtm: get("stage_vtm"), L: get("fairing_L"), R: get("fairing_R"), pad: get("pad") };
  }, [scene]);
  const body = useRef<THREE.Group>(null), axis = useRef<THREE.Group>(null), pad = useRef<THREE.Group>(null), sat = useRef<THREE.Group>(null), plumes = [useRef(0), useRef(0), useRef(0)], shape = [useRef({ reach: 60, spread: 0.05 }), useRef({ reach: 40, spread: 0.5 }), useRef({ reach: 36, spread: 0.6 })], hall = useRef(0), focus = useRef(FOCUS[0]), dist = useRef(0), glow = useRef<THREE.PointLight>(null);
  useEffect(() => { pad.current?.add(m.pad); }, [m]);
  useFrame((_, raw) => {
    const dt = Math.min(raw, 0.05), t = clock.current.t, q = stateAt(s, t), ev = (id: string) => s.events.find((e) => e.id === id)!.t, stage = t < ev("ss1_sep") ? 0 : t < ev("ss2_sep") ? 1 : t < ev("ss3_sep") ? 2 : 3;
    const snap = Math.abs(t - (body.current!.userData.t ?? t)) > 3; body.current!.userData.t = t;
    focus.current = snap ? FOCUS[stage] : focus.current + (FOCUS[stage] - focus.current) * (1 - Math.exp(-1.4 * dt));
    body.current!.rotation.z = THREE.MathUtils.degToRad((t < 5 ? 90 : q.pitch_deg) - 90); // the coasting vehicle keeps its nose along the next burn
    axis.current!.position.y = -focus.current;
    const drop = (o: THREE.Object3D, id: string, spring: number, tumble: number) => { const t0 = ev(id), d = t > t0 ? behind(s, t0, t, spring) : 0; o.position.y = -d; o.rotation.z = t > t0 ? tumble * Math.min(1, (t - t0) / 6) * (t - t0) : 0; o.visible = d < 4000; };
    drop(m.ss1, "ss1_sep", 1.5, 0.05); drop(m.ss2, "ss2_sep", 1.2, 0.035); drop(m.ss3, "ss3_sep", 0.9, 0.02);
    const tf = ev("fairing"), open = Math.max(0, t - tf);
    for (const [o, side] of [[m.L, -1], [m.R, 1]] as const) { const d = open ? behind(s, tf, t, 0.4) : 0; o.position.set(0, -d, side * 2.6 * open); o.rotation.x = side * Math.min(2.4, 0.5 * open); o.visible = d < 4000; }
    const tr = ev("release"), free = Math.max(0, t - tr) * 0.5;
    m.vtm.position.y = -free; m.vtm.visible = free < 400;
    unfold(craft, THREE.MathUtils.clamp((t - OPEN[0]) / (OPEN[1] - OPEN[0]), 0, 1));
    const p = Math.exp(-(q.h_km / 7.5)); // outside pressure: a dense plume near the ground, a wide one in space
    for (let k = 0; k < 3; k++) plumes[k].current = (stage === k || (k === 1 && t >= ev("ss2_on") && stage < 2)) && q.thrust_kn > 0.5 ? Math.min(1, q.thrust_kn / [1700, 150, 100][k]) * (k === 0 && t > ev("ss1_out") ? 0 : 1) : 0;
    if (t >= ev("ss2_on") && t < ev("ss1_sep")) plumes[0].current = 0;
    shape[0].current = { reach: 48 + 100 * (1 - p), spread: 0.035 + 0.36 * (1 - p) ** 1.5 };
    hall.current = t > PLASMA ? Math.min(1, (t - PLASMA) / 4) : 0;
    if (glow.current) glow.current.intensity = plumes[0].current * 5200;
    m.pad.position.set(-q.down_km * 1000, -q.h_km * 1000 - focus.current, 0); m.pad.visible = q.h_km < 60;
    const o = controls as any, base = SPAN[stage];
    if (clock.current.view === "ground" && t < 150) { // a tracking camera beside the pad: it zooms in as the rocket climbs away
      if (o) o.enabled = false;
      camera.position.set(-q.down_km * 1000 - 95, -q.h_km * 1000 - focus.current - 2, 175); camera.lookAt(0, -Math.max(0, 14 - q.h_km * 160), 0);
      (camera as THREE.PerspectiveCamera).fov = THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(2 * Math.atan(Math.max(46, 30 + q.h_km * 3) / camera.position.length())), 0.25, 42); camera.updateProjectionMatrix(); dist.current = 0;
    } else {
      if (o) o.enabled = true;
      if ((camera as THREE.PerspectiveCamera).fov !== 40) { (camera as THREE.PerspectiveCamera).fov = 40; camera.updateProjectionMatrix(); }
      if (dist.current !== base) { const len = camera.position.length(), k = dist.current === 0 || snap ? 1 : 1 - Math.exp(-1.3 * dt), to = len + (base - len) * k; if (dist.current === 0) camera.position.set(0.55, 0.1, 0.83); camera.position.setLength(to); if (Math.abs(to - base) < 0.05) dist.current = base; }
    }
  }, -1);
  useEffect(() => { dist.current = -1; }, []);
  return <><group ref={pad} /><group ref={body}><group ref={axis}>
    {[m.ss1, m.ss2, m.ss3, m.vtm, m.L, m.R].map((o, i) => <primitive key={i} object={o} />)}
    <group ref={sat} position={[0, manta ? 32.2 : 31.6, 0]} rotation={[0, 0, Math.PI / 2]}><primitive object={craft.root} /><group position={manta ? [-1.155, 0, 0] : [-0.577, 0.02, 0]} rotation={[0, 0, -Math.PI / 2]}><Plume look={HALL_PLUME} level={hall} /></group></group>
    {STAGE_PLUME.map((look, i) => <group key={i} position={[0, NOZZLE[i], 0]}><Plume look={look} level={plumes[i]} now={shape[i]} /></group>)}
    <pointLight ref={glow} position={[0, -5, 0]} color="#ffb067" distance={260} decay={1.6} />
  </group></group></>;
}

/** Smoke: each puff is born where the rocket was, so scrubbing back in time shows the same trail. */
function Smoke({ s, clock }: { s: LaunchStudy; clock: MutableRefObject<Clock> }) {
  const N = 900, LAST = 80, pts = useMemo(() => {
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N * 3), 3)); g.setAttribute("look", new THREE.BufferAttribute(new Float32Array(N * 3), 3));
    const m = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { h: { value: 900 }, sky: { value: 1 } },
      vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute vec3 look; uniform float h; varying vec3 v; void main(){ v=look; vec4 q=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*q; gl_PointSize=min(look.x*h*projectionMatrix[1][1]/-q.z,900.);\n#include <logdepthbuf_vertex>\n}",
      fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nvarying vec3 v; float n(vec2 p){ return fract(sin(dot(p,vec2(12.98,78.23)))*43758.5); } float f(vec2 p){ vec2 i=floor(p),q=fract(p); q=q*q*(3.-2.*q); return mix(mix(n(i),n(i+vec2(1,0)),q.x),mix(n(i+vec2(0,1)),n(i+vec2(1,1)),q.x),q.y); } void main(){\n#include <logdepthbuf_fragment>\nvec2 p=gl_PointCoord*2.-1.; float d=length(p)+.38*(f(p*2.4+v.z*31.)-.5)+.2*(f(p*6.+v.z*17.)-.5); float a=smoothstep(1.,.25,d)*v.y; if(a<.004) discard; float l=.62+.34*(-p.y*.7+p.x*.35)+.18*(f(p*3.+v.z*9.)-.5); gl_FragColor=vec4(vec3(l)*vec3(1.,.985,.96),a); }" });
    const p = new THREE.Points(g, m); p.frustumCulled = false; p.renderOrder = 10; return p;
  }, []);
  const seed = useMemo(() => Array.from({ length: N }, () => [Math.random(), Math.random(), Math.random(), Math.random()]), []);
  const born = useMemo(() => seed.map((r, i) => { const t = (i / N) ** 1.35 * LAST; return { t, q: stateAt(s, t), ground: t < 3.2 }; }), [s, seed]);
  useEffect(() => () => { pts.geometry.dispose(); (pts.material as THREE.Material).dispose(); }, [pts]);
  useFrame(({ size, gl }) => {
    const t = clock.current.t, q = stateAt(s, t), pos = pts.geometry.getAttribute("position") as THREE.BufferAttribute, look = pts.geometry.getAttribute("look") as THREE.BufferAttribute;
    pts.visible = t > 0.05 && t < 130; if (!pts.visible) return;
    (pts.material as THREE.ShaderMaterial).uniforms.h.value = size.height * gl.getPixelRatio() * 0.5;
    for (let i = 0; i < N; i++) {
      const b = born[i], [r1, r2, r3, r4] = seed[i], age = t - b.t, life = b.ground ? 55 : 34;
      if (age <= 0 || age > life) { look.setXYZ(i, 0, 0, 0); continue; }
      let x = (b.q.down_km - q.down_km) * 1000, y = (b.q.h_km - q.h_km) * 1000 - 14, z = 0, w = 3.4 + 2.7 * age ** 0.8;
      if (b.ground) { const a = r1 * 2 * Math.PI, d = (7 + 24 * r2) * (1 - Math.exp(-age / 5)) * 2.4; x = -q.down_km * 1000 + Math.cos(a) * d; z = Math.sin(a) * d; y = -q.h_km * 1000 - 17 + 7 * r3 + 0.9 * age * r4; w = 9 + 2.6 * age ** 0.8; }
      else { x += (r1 - 0.5) * 1.1 * age ** 0.7 + 1.4 * age * (0.4 + 0.3 * Math.sin(b.q.h_km)); z += (r2 - 0.5) * 1.1 * age ** 0.7; }
      pos.setXYZ(i, x, y, z); look.setXYZ(i, w, (b.ground ? 0.5 : 0.42) * Math.min(1, age * 3) * (1 - age / life) ** 1.2 * Math.max(0, 1 - b.q.h_km / 45), r3);
    }
    pos.needsUpdate = look.needsUpdate = true;
  });
  return <primitive object={pts} />;
}

/** Earth, sky and coast around the vehicle. at: where it is now, and the seconds since the launch. sun: gets the direction of the Sun. red: a plain of red earth instead of green land. drop: metres from the scene's origin down to the ground. shore: distance of the coast. */
export function World({ at, site: where, drop = 20, shore = 420, sun, red = false }: { at: () => { h_km: number; down_km: number; t: number }; sun?: MutableRefObject<THREE.Vector3>; red?: boolean; site: { lat_deg: number; lon_deg: number; azimuth_deg: number }; drop?: number; shore?: number }) {
  const earth = useRef<THREE.Group>(null), ground = useRef<THREE.Mesh>(null), turn = useRef(new THREE.Quaternion()), show = useRef(0), sky = useRef<THREE.Mesh>(null), site = useMemo(() => overPlace(where.lat_deg, where.lon_deg, where.azimuth_deg), [where]), o = useRef({ gmst: 0, sun: new THREE.Vector3(-4, 6, 7) }), Z = useMemo(() => new THREE.Vector3(0, 0, 1), []);
  const mat = useMemo(() => new THREE.ShaderMaterial({ transparent: true, uniforms: { fade: { value: 1 }, high: { value: 0 }, shore: { value: shore }, red: { value: red ? 1 : 0 } }, // the coast near the pad: symbolic, the satellite map is too coarse from close by
    vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nvarying vec2 p; void main(){ p=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);\n#include <logdepthbuf_vertex>\n}",
    fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float fade, high, shore, red; varying vec2 p; float n(vec2 q){ return fract(sin(dot(q,vec2(12.98,78.23)))*43758.5); } float f(vec2 q){ vec2 i=floor(q),u=fract(q); u=u*u*(3.-2.*u); return mix(mix(n(i),n(i+vec2(1,0)),u.x),mix(n(i+vec2(0,1)),n(i+vec2(1,1)),u.x),u.y); } float b(vec2 q){ return .5*f(q)+.25*f(q*2.1)+.13*f(q*4.3)+.07*f(q*8.7); } void main(){\n#include <logdepthbuf_fragment>\nfloat r=length(p); float c=p.x-(shore+260.*(b(p/900.)-.5)+p.y*.18); float land=smoothstep(12.,-12.,c); vec3 g=mix(vec3(.13,.19,.075),vec3(.30,.27,.16),smoothstep(.2,.8,b(p/420.))); g=mix(g,vec3(.62,.55,.40),smoothstep(-60.,-6.,c)); g*=.8+.5*b(p/22.); if(red>.5){ float w1=fwidth(p.x)+fwidth(p.y); vec3 e=mix(vec3(.40,.145,.065),vec3(.50,.235,.12),smoothstep(.25,.7,b(p/310.+4.))); e*=.72+.62*b(p/37.); e*=mix(1.,.72+.6*f(p*1.7),clamp(1.-w1*1.2,0.,1.)); e*=mix(1.,.8+.4*n(floor(p*7.)),clamp(1.-w1*9.,0.,1.)); float scrub=smoothstep(.56,.66,b(p/9.+20.))*smoothstep(.34,.62,b(p/240.))*smoothstep(150.,240.,length(p)); e=mix(e,vec3(.17,.17,.075),scrub*.8); float bend=26.*sin(p.x/210.); float road=1.-smoothstep(5.,6.2+w1,abs(p.y+118.+bend*smoothstep(150.,500.,abs(p.x)))); float road2=(1.-smoothstep(4.,5.2+w1,abs(p.x+118.)))*step(-118.,p.y); road=max(road,road2); e=mix(e,vec3(.30,.235,.19)*(.9+.25*f(p*.8)),road); float yard=1.-smoothstep(.92,1.05,length(p/vec2(190.,150.))+.12*b(p/14.)); e=mix(e,vec3(.47,.29,.19)*(.8+.4*b(p/6.)),yard*.75*(1.-road)); e*=.74; g=mix(e,vec3(.56,.46,.32),smoothstep(-90.,-10.,c)); } vec3 w=mix(vec3(.05,.20,.25),vec3(.015,.075,.16),smoothstep(0.,900.,c))*(.85+.35*b(p/70.)); w+=.5*smoothstep(.0,1.,1.-abs(c-7.)/7.); vec3 col=mix(w,g,land); float haze=1.-exp(-r/mix(26000.,150000.,smoothstep(2000.,16000.,high))); gl_FragColor=vec4(mix(col*1.5,vec3(.50,.66,.82)*mix(.25,1.,exp(-high/9000.)),haze*.96),fade);\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}" }), [shore, red]);
  const dome = useMemo(() => new THREE.ShaderMaterial({ transparent: false, blending: THREE.CustomBlending, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneMinusSrcAlphaFactor, depthWrite: false, depthTest: false, side: THREE.BackSide, uniforms: { alt: { value: 0 }, sun: { value: new THREE.Vector3(-4, 6, 7).normalize() } }, // blue sky that thins out to black with height
    vertexShader: "varying vec3 d; void main(){ d=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "uniform float alt; uniform vec3 sun; varying vec3 d; void main(){ vec3 v=normalize(d); float up=max(v.y,0.), air=exp(-alt/9.); vec3 zen=vec3(.055,.17,.44), hor=vec3(.50,.66,.82); vec3 c=mix(hor,zen,pow(up,.42))*mix(.25,1.,air); float s=max(dot(v,sun),0.); c+=vec3(1.,.86,.66)*(pow(s,900.)*3.+pow(s,14.)*.16)*air; float a=mix(1.-smoothstep(20.,46.,alt),1.,0.)*mix(1.,air,.35+.5*up); gl_FragColor=vec4(c,clamp(a,0.,1.));\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}" }), []);
  useEffect(() => () => { mat.dispose(); dome.dispose(); }, [mat, dome]);
  useFrame(() => {
    const q = at(), h = q.h_km * 1000, unix = LAUNCH_DAY + q.t;
    earth.current!.position.y = -(R + h + drop); earth.current!.quaternion.setFromAxisAngle(Z, (q.down_km * 1000) / R).multiply(site);
    skyTurn(earth.current!.quaternion, unix, turn.current); sunAt(unix, o.current.sun).applyQuaternion(turn.current); dome.uniforms.sun.value.copy(o.current.sun); sun?.current.copy(o.current.sun);
    show.current = THREE.MathUtils.smoothstep(q.h_km, 30, 75);
    earth.current!.visible = q.h_km > 21; dome.uniforms.alt.value = q.h_km; if (sky.current) sky.current.visible = q.h_km < 46;
    ground.current!.position.set(-q.down_km * 1000, -h - drop - 0.3, 0); ground.current!.visible = q.h_km < 30; mat.uniforms.high.value = h; mat.uniforms.fade.value = 1 - THREE.MathUtils.smoothstep(q.h_km, 21, 30);
  }, -1);
  return <><mesh ref={sky} material={dome} renderOrder={-30} frustumCulled={false} scale={5e6}><sphereGeometry args={[1, 48, 32]} /></mesh><DeepSky turn={turn} show={show} /><group ref={earth}><EnhancedEarth radius={R} segments={256} orientation={o} layers={{ atmosphere: true, clouds: true, lights: true }} /></group>
    <mesh ref={ground} material={mat} rotation={[-Math.PI / 2, 0, 0]} receiveShadow renderOrder={-1}><circleGeometry args={[260000, 128]} /></mesh></>;
}

export function LaunchScene({ s, clock, zoom, aboard }: { aboard: CraftId; s: LaunchStudy; clock: MutableRefObject<Clock>; zoom: Zoom }) {
  const sun = useRef(new THREE.Vector3(0.2, 0.77, 0.6));
  const site = useMemo(() => ({ ...s.site, lon_deg: 80.23 }), [s]);
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 40, near: 0.05, far: 6e7, position: [34, 6, 51] }} style={{ background: "#000" }} onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; }}>
    <World at={() => stateAt(s, clock.current.t)} site={site} sun={sun} /><OrbitLight sun={[12, 46, 36]} follow={sun} /><hemisphereLight args={["#bcd4ff", "#3b4250", 0.5]} />
    <Suspense fallback={null}><Vehicle key={aboard} s={s} clock={clock} aboard={aboard} /></Suspense><Smoke s={s} clock={clock} />
    <OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.1} /><Lens zoom={zoom} />
  </Canvas>;
}
useGLTF.preload(URL);
