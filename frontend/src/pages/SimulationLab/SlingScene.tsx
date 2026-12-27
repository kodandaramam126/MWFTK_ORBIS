// The sling launch in 3D: a 100 m kinetic launcher that stands like a wheel on a level plain, from the first turn of the arm to orbit.
// Two frames: near the ground the scene hangs on the middle of the chamber, in flight on the projectile (floating origin, metres).
// +Y is up, +X the way it flies. The wheel stands upright, its axle points at the viewer (+Z). The projectile lets go at the lower right
// and leaves upwards at the release angle.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Lightformer, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { World } from "./LaunchScene";
import { MANTA_URL, unfold, useCraft } from "./craft";
import { Lens, type Zoom } from "./Space";
import { Plume, type PlumeLook } from "./Plume";
import type { SlingRow, SlingStudy } from "./types";

const URL = "/assets/models/sling.glb", G0 = 9.80665, TAU = 2 * Math.PI;
export type SlingView = "site" | "inside" | "chase" | "craft";
export interface SlingClock { t: number; rate: number; view: SlingView }
export const slingEnd = (s: SlingStudy) => s.marks.out2 + 90;

/** Turn of the arm [rad] at time t; it points at the exit exactly at t = 0. The load grows evenly, so the speed grows with a square root. */
export function armAngle(s: SlingStudy, t: number) { return t < 0 ? (-s.omega * 2 * s.spin_s * (1 - Math.max(0, 1 + t / s.spin_s) ** 1.5)) / 3 : s.omega * t; }
export function armSpeed(s: SlingStudy, t: number) { return s.omega * Math.sqrt(Math.min(1, Math.max(0, 1 + t / s.spin_s))); }

export function slingState(s: SlingStudy, t: number): SlingRow {
  const r = s.rows, last = r[r.length - 1];
  if (t <= 0) { const w = armSpeed(s, t); return { ...r[0], t, v_m_s: w * s.arm_m, air_m_s: w * s.arm_m, g: (w * w * s.arm_m) / G0, q_kpa: 0, mach: 0, mass_kg: s.mass_kg, thrust_kn: 0 }; }
  if (t >= last.t) return { ...last, t, down_km: last.down_km + ((t - last.t) * (last.v_m_s / (1 + last.h_km / 6378.137) - 370)) / 1000, thrust_kn: 0, g: 0, pitch_deg: 0 };
  let lo = 0, hi = r.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (r[m].t <= t) lo = m; else hi = m; }
  const a = r[lo], b = r[hi], u = (t - a.t) / (b.t - a.t || 1), out = { ...a, t };
  for (const k of ["h_km", "down_km", "v_m_s", "air_m_s", "pitch_deg", "thrust_kn", "q_kpa", "mach", "g", "mass_kg"] as const) out[k] = a[k] + (b[k] - a[k]) * u;
  if (t < s.tunnel_m / s.rows[0].air_m_s) out.q_kpa = out.g = 0; // still in the airless tunnel
  return out;
}

export const GROUND = -62; // the plain, below the axle
/** From the lying model to the standing wheel: its +X becomes the throw, its +Z the way down to the point of release. */
export function standing(deg: number) {
  const c = Math.cos(THREE.MathUtils.degToRad(deg)), n = Math.sin(THREE.MathUtils.degToRad(deg));
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(c, n, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(n, -c, 0)));
}
/** Projectile relative to the middle of the wheel. */
export function place(s: SlingStudy, t: number, out: THREE.Vector3) {
  const c = Math.cos(THREE.MathUtils.degToRad(s.angle_deg)), n = Math.sin(THREE.MathUtils.degToRad(s.angle_deg));
  if (t <= 0) { const a = armAngle(s, t), l = s.arm_m * Math.sin(a), r = s.arm_m * Math.cos(a); return out.set(l * c + r * n, l * n - r * c, 0); }
  const q = slingState(s, t); return out.set(q.down_km * 1000 + s.arm_m * n, (q.h_km - s.rows[0].h_km) * 1000 - s.arm_m * c, 0);
}

const noise = (() => { const h = (x: number, y: number) => { const v = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return v - Math.floor(v); }; return (x: number, y: number) => { const i = Math.floor(x), j = Math.floor(y), u = x - i, v = y - j, a = u * u * (3 - 2 * u), b = v * v * (3 - 2 * v); return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b; }; })();
const smooth = THREE.MathUtils.smoothstep;

/** Shadows on the plain (its colour is drawn by World), and the dry scrub around the yard. */
function Plain() {
  const scrub = useMemo(() => {
    const ico = new THREE.IcosahedronGeometry(1, 2); ico.deleteAttribute("normal"); ico.deleteAttribute("uv"); const crown = mergeVertices(ico, 1e-3), cp = crown.getAttribute("position") as THREE.BufferAttribute, cc = new Float32Array(cp.count * 3);
    for (let i = 0; i < cp.count; i++) { const x = cp.getX(i), y = cp.getY(i), z = cp.getZ(i), k = 0.7 + 0.65 * noise(x * 3 + 9, z * 3 + y * 2 + 5); cp.setXYZ(i, x * k, Math.max(-0.35, y * k) * 0.72 + 0.3, z * k); const l = 0.4 + 0.6 * smooth(y, -0.9, 0.8); cc.set([l, l, l], i * 3); }
    crown.setAttribute("color", new THREE.BufferAttribute(cc, 3)); crown.computeVertexNormals();
    const leaves = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95 });
    leaves.onBeforeCompile = (x) => { // foliage: fine light and dark clumps and a ragged surface, fixed to each bush
      x.vertexShader = x.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vTree;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvTree = position * 3.4 + instanceMatrix[3].xyz * 0.37;");
      x.fragmentShader = x.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec3 vTree; float lh(vec3 p){ p=fract(p*.3183+.1); p*=17.; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); } float ln(vec3 x){ vec3 i=floor(x),f=fract(x); f=f*f*(3.-2.*f); return mix(mix(mix(lh(i),lh(i+vec3(1,0,0)),f.x),mix(lh(i+vec3(0,1,0)),lh(i+vec3(1,1,0)),f.x),f.y),mix(mix(lh(i+vec3(0,0,1)),lh(i+vec3(1,0,1)),f.x),mix(lh(i+vec3(0,1,1)),lh(i+vec3(1,1,1)),f.x),f.y),f.z); }")
        .replace("#include <color_fragment>", "#include <color_fragment>\nfloat leaf = .55*ln(vTree*1.6)+.45*ln(vTree*4.1); if (ln(vTree*5.3) < .24) discard; diffuseColor.rgb *= .35 + 1.25*leaf;")
        .replace("#include <normal_fragment_maps>", "#include <normal_fragment_maps>\nnormal = normalize(normal + 1.1*(vec3(ln(vTree*2.7+3.), ln(vTree*2.7+11.), ln(vTree*2.7+23.))-.5));"); };
    const M = 5200, t = new THREE.InstancedMesh(crown, leaves, M), m = new THREE.Matrix4(), q = new THREE.Quaternion(), Y = new THREE.Vector3(0, 1, 0), c = new THREE.Color(); let k = 0, a = 1;
    const rnd = () => { a = (a * 16807) % 2147483647; return a / 2147483647; };
    for (let tries = 0; k < M && tries < 60000; tries++) { const d = 150 + 1750 * rnd() ** 1.5, f = rnd() * TAU, x = d * Math.cos(f), z = d * Math.sin(f);
      if (Math.hypot(x / 205, z / 165) < 1 || Math.hypot(x + 34, z - 92) < 14 || Math.abs(z - 118 - 26 * Math.sin(x / 210)) < 14 || (Math.abs(x + 118) < 12 && z < 118) || noise(x / 70 + 40, z / 70) < 0.42 || (x < -60 && x > -250 && z < 0 && z > -230)) continue;
      const w = 0.5 + 1.9 * rnd() ** 2.4; m.compose(new THREE.Vector3(x, GROUND, z), q.setFromAxisAngle(Y, rnd() * TAU), new THREE.Vector3(w * (0.8 + 0.5 * rnd()), w * (0.7 + 0.5 * rnd()), w)); t.setMatrixAt(k, m); t.setColorAt(k++, c.setHSL(0.15 + 0.09 * rnd(), 0.22 + 0.16 * rnd(), 0.15 + 0.1 * rnd())); }
    t.count = k; t.castShadow = true; t.receiveShadow = true; t.frustumCulled = false; return t;
  }, []);
  useEffect(() => () => { scrub.geometry.dispose(); (scrub.material as THREE.Material).dispose(); scrub.dispose(); }, [scrub]);
  return <><mesh position={[0, GROUND + 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow renderOrder={0}><planeGeometry args={[1400, 1400]} /><shadowMaterial transparent opacity={0.5} color="#1a0b05" /></mesh><primitive object={scrub} /></>;
}

const STAND = new THREE.Vector3(-34, GROUND + 2.5, 92);
/** AEGIS-02 in its true size on a turntable in front of the wheel. */
function Display() {
  const craft = useCraft(MANTA_URL), turn = useRef<THREE.Group>(null);
  useEffect(() => unfold(craft, 1), [craft]);
  useFrame((_, dt) => { if (turn.current) turn.current.rotation.y += 0.16 * Math.min(dt, 0.05); });
  return <group position={STAND}><mesh position={[0, -2.35, 0]} castShadow receiveShadow><cylinderGeometry args={[5.4, 5.7, 0.35, 72]} /><meshStandardMaterial color="#8d8b86" roughness={0.85} /></mesh><mesh position={[0, -2.15, 0]} receiveShadow><cylinderGeometry args={[4.7, 4.7, 0.08, 72]} /><meshStandardMaterial color="#20242e" roughness={0.45} metalness={0.4} /></mesh>
    <group ref={turn} rotation={[0, 0.7, 0]}>{[-1, 1].map((x) => <mesh key={x} position={[x * 0.45, -1.15, 0]} castShadow><cylinderGeometry args={[0.05, 0.09, 2, 20]} /><meshStandardMaterial color="#c9ced6" metalness={0.8} roughness={0.3} /></mesh>)}<primitive object={craft.root} /></group></group>;
}

const FIRST: PlumeLook = { r0: 0.3, reach: 40, spread: 0.55, core: "#fff3df", edge: "#c98a55", power: 0.24, flicker: 0.18 }, SECOND: PlumeLook = { r0: 0.24, reach: 26, spread: 0.62, core: "#eef2ff", edge: "#8f93c4", power: 0.2, flicker: 0.14 };
const parts = ["body", "roof", "arm", "counter", "clamp_L", "clamp_R", "tunnel", "cover", "legs", "town", "shell_L", "shell_R", "one", "two", "cargo"] as const;

/** Distance something has fallen behind since t0, from the spring and the push the rest still gets. */
function behind(s: SlingStudy, t0: number, t: number, spring: number) {
  if (t <= t0) return 0; let v = spring, d = 0; const h = Math.max(0.1, (t - t0) / 160);
  for (let x = t0; x < t && d < 5000; x += h) { const q = Math.min(h, t - x), st = slingState(s, x + q / 2), a = st.thrust_kn > 0.1 ? Math.max(0, st.g) * G0 : 0; d += v * q + (a * q * q) / 2; v += a * q; }
  return d;
}

function Machine({ s, clock, roof, sunDir }: { s: SlingStudy; clock: MutableRefObject<SlingClock>; roof: MutableRefObject<boolean>; sunDir: MutableRefObject<THREE.Vector3> }) {
  const { scene } = useGLTF(URL), { camera, controls } = useThree(), up = useMemo(() => standing(s.angle_deg), [s]), E = s.marks, mouth = s.tunnel_m / s.rows[0].air_m_s;
  const m = useMemo(() => {
    const root = scene.clone(true), o = {} as Record<(typeof parts)[number], THREE.Object3D>;
    root.traverse((x) => { if (x.name === "SLING") x.position.set(0, 0, 0); if (x instanceof THREE.Mesh) { x.castShadow = x.receiveShadow = true; x.frustumCulled = false; } });
    for (const k of parts) root.traverse((x) => { if (x.name === `sling_${k}`) o[k] = x; });
    const fade: THREE.Material[] = []; // the arm turns into a blur when it is too fast to see
    for (const k of ["arm", "counter", "clamp_L", "clamp_R", "shell_L", "shell_R"] as const) o[k].traverse((x) => { if (x instanceof THREE.Mesh) { x.material = (x.material as THREE.Material).clone(); fade.push(x.material as THREE.Material); } });
    o.body.traverse((x) => { if (x instanceof THREE.Mesh && (x.material as THREE.MeshStandardMaterial).name === "lamp") { x.castShadow = false; } });
    return { ...o, fade };
  }, [scene]);
  useEffect(() => () => m.fade.forEach((x) => x.dispose()), [m]);
  const ground = useRef<THREE.Group>(null), arm = useRef<THREE.Group>(null), craft = useRef<THREE.Group>(null), counter = useRef<THREE.Group>(null), blur = useRef<THREE.Mesh>(null), lamps = useRef<THREE.Group>(null), sun = useRef<THREE.DirectionalLight>(null), p1 = useRef(0), p2 = useRef(0), at = useMemo(() => new THREE.Vector3(), []), was = useRef<SlingView | "">(""), look = useMemo(() => new THREE.Vector3(), []), seen = useRef(0), turned = useRef(0), burst = useRef(false);
  const disc = useMemo(() => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, uniforms: { a: { value: 0 }, turn: { value: 0 }, load: { value: 1 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nvarying vec2 p; void main(){ p=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);\n#include <logdepthbuf_vertex>\n}",
    fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float a,turn,load; varying vec2 p; void main(){\n#include <logdepthbuf_fragment>\nfloat r=length(p), th=atan(p.y,p.x)-turn; float streak=.72+.28*sin(th*2.+r*.05)*sin(th*5.-r*.03); float blade=clamp(2.4/(r*.35+1.6),0.,.8)*smoothstep(49.5,48.,r); float rim=load*smoothstep(1.,.35,abs(r-50.)); float d=max(blade*.9,rim*.8)*streak; gl_FragColor=vec4(mix(vec3(.045,.05,.06),vec3(.012),rim),d*a);\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}" }), []);
  const heat = useMemo(() => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide, uniforms: { a: { value: 0 }, time: { value: 0 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nvarying vec3 p, n, v; void main(){ p=position; n=normalize(normalMatrix*normal); vec4 q=modelViewMatrix*vec4(position,1.); v=normalize(-q.xyz); gl_Position=projectionMatrix*q;\n#include <logdepthbuf_vertex>\n}",
    fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float a,time; varying vec3 p,n,v; void main(){\n#include <logdepthbuf_fragment>\nfloat x=clamp(-p.y/16.,0.,1.), rim=pow(1.-abs(dot(n,v)),1.6); float s=.8+.2*sin(p.y*5.+time*90.)*sin(atan(p.z,p.x)*7.+time*13.); vec3 c=mix(vec3(1.,.93,.8),vec3(1.,.42,.12),smoothstep(0.,.18,x)); c=mix(c,vec3(.55,.68,1.),smoothstep(.12,.7,x)); gl_FragColor=vec4(c*a*s*(rim*.75+.12)*(exp(-x*9.)*1.7+.05*(1.-x)*(1.-x)),1.);\n#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}" }), []);
  const shock = useMemo(() => new THREE.LatheGeometry(Array.from({ length: 40 }, (_, i) => { const x = (i / 39) ** 1.7 * 16; return new THREE.Vector2(0.03 + 0.24 * Math.sqrt(x) + 0.135 * x, 0.12 - x); }), 48), []);
  useEffect(() => () => { disc.dispose(); heat.dispose(); shock.dispose(); }, [disc, heat, shock]);
  useFrame(({ clock: k }, raw) => {
    const t = clock.current.t, dt = Math.min(raw, 0.05), view = clock.current.view, q = slingState(s, t), chase = view === "chase" && t > 0, free = t > 0, a = armAngle(s, t);
    place(s, t, at);
    ground.current!.position.copy(chase ? at : look.set(0, 0, 0)).multiplyScalar(-1); if (!chase) ground.current!.position.set(0, 0, 0); ground.current!.visible = at.length() < 60000;
    craft.current!.position.copy(chase ? look.set(0, 0, 0) : at);
    if (!free) craft.current!.quaternion.copy(up).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), a));
    else { const to = THREE.MathUtils.degToRad(q.pitch_deg), jump = t < E.shell || Math.abs(t - turned.current) > 40; craft.current!.rotation.set(0, 0, jump ? to : craft.current!.rotation.z + (to - craft.current!.rotation.z) * (1 - Math.exp(-0.5 * dt * Math.max(1, clock.current.rate)))); } // it swings to the new heading, not in one jump
    turned.current = t;
    arm.current!.rotation.y = a; disc.uniforms.turn.value = k.elapsedTime * 7; disc.uniforms.load.value = free ? 0 : 1;
    const step = armSpeed(s, t) * clock.current.rate * Math.max(raw, 1 / 120), b = clock.current.rate === 0 ? 0 : smooth(step, 0.12, 0.5); seen.current += (b - seen.current) * (1 - Math.exp(-7 * dt));
    const solid = 1 - seen.current; disc.uniforms.a.value = seen.current; blur.current!.visible = seen.current > 0.01;
    m.fade.forEach((x, i) => { const shellPart = i >= m.fade.length - shells; const o = shellPart && free ? 1 : solid; x.transparent = o < 0.995; x.opacity = o; x.depthWrite = o > 0.5; });
    arm.current!.visible = solid > 0.02; craft.current!.visible = (free || solid > 0.02) && at.length() < (chase ? 1e12 : 90000);
    for (const [o, g] of [[m.clamp_L, 1], [m.clamp_R, -1]] as const) o.rotation.x = g * -1.15 * smooth(t, -0.0004, 0.004);
    if (free) { const d = Math.min(47, s.omega * s.counter_m * t); counter.current!.position.set(-d, 0, -s.counter_m); counter.current!.rotation.y = 0; } else { counter.current!.position.set(-s.counter_m * Math.sin(a), 0, -s.counter_m * Math.cos(a)); counter.current!.rotation.y = a; }
    counter.current!.visible = free || solid > 0.02;
    m.cover.visible = t < mouth - 0.003; m.roof.visible = roof.current || view !== "inside" ? roof.current : true;
    if (lamps.current) lamps.current.visible = view === "inside" || !roof.current;
    for (const [o, g] of [[m.shell_L, -1], [m.shell_R, 1]] as const) { const op = Math.max(0, t - E.shell), d = behind(s, E.shell, t, 0.6); o.position.set(-d, 0, g * 2.2 * op); o.rotation.y = g * -Math.min(2.4, 0.45 * op); o.visible = d < 4000 && op < 400; }
    { const d = behind(s, E.sep1, t, 1.3); m.one.position.x = -d; m.one.rotation.z = 0.03 * Math.max(0, t - E.sep1); m.one.visible = d < 4000; }
    { const d = 0.35 * Math.max(0, t - E.out2 - 40); m.two.position.x = -d; m.cargo.rotation.x = 0.02 * Math.max(0, t - E.out2 - 40); }
    p1.current = t >= E.on1 && t < E.out1 ? 1 : 0; p2.current = t >= E.on2 && t < E.out2 ? 1 : 0;
    heat.uniforms.a.value = Math.min(1, (q.q_kpa / s.peak_q_kpa) ** 0.4) * (q.q_kpa > 0.5 ? 1 : 0); heat.uniforms.time.value = k.elapsedTime % 60;
    if (sun.current) { sun.current.position.copy(sunDir.current).multiplyScalar(480); const w = chase && at.length() > 400 ? 14 : view === "craft" ? 110 : 190, c = sun.current.shadow.camera; if (c.right !== w) { c.left = c.bottom = -w; c.right = c.top = w; c.updateProjectionMatrix(); } }
    const o = controls as any, cam = camera as THREE.PerspectiveCamera, fresh = was.current !== view; was.current = view;
    const fov = (f: number) => { if (Math.abs(cam.fov - f) > 1e-3) { cam.fov = f; cam.updateProjectionMatrix(); } };
    if (view === "inside") { if (o) o.enabled = false; const wide = t < -9 || t > 1; fov(wide ? 62 : 68); cam.position.set(wide ? -33 : -14, wide ? 4.0 : 3.75, wide ? -31 : 33.5).applyQuaternion(up); cam.up.set(0, 1, 0).applyQuaternion(up); cam.lookAt((wide ? look.set(6, -3.2, 12) : look.set(20, -1.6, 46)).applyQuaternion(up)); }
    else if (view === "craft") { fov(40); if (fresh) { cam.up.set(0, 1, 0); cam.position.copy(STAND).add(look.set(-7.5, 1.7, 9.5)); if (o) { o.target.copy(STAND).add(look.set(0.8, 0.4, 0)); o.enabled = true; o.maxPolarAngle = 1.72; o.update(); } } }
    else if (view === "site") {
      if (fresh || cam.up.y !== 1) { cam.up.set(0, 1, 0); cam.position.set(-92, -44, 214); if (o) { o.target.set(8, -5, 0); o.enabled = true; o.maxPolarAngle = Math.PI / 2 + 0.2; o.update(); } fov(38); }
      if (t > 0.012) { // from the plain, level with the mouth of the tunnel: the burst, then the projectile through a zoom lens
        if (o) o.enabled = false; cam.position.set(18, -30, 128); const d = at.distanceTo(cam.position), u = smooth(t, 0.15, 0.4);
        cam.lookAt(look.set(76, 12, 0).lerp(at, u)); fov(THREE.MathUtils.lerp(27, THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(2 * Math.atan(26 / d)), 0.4, 27), u)); burst.current = true;
      } else if (burst.current) { burst.current = false; was.current = ""; if (o) o.enabled = true; fov(38); }
    } else { fov(40); if (fresh) { cam.up.set(0, 1, 0); if (o) { o.maxPolarAngle = Math.PI; o.target.set(0, 0, 0); o.enabled = true; } cam.position.set(4, 5, 21); o?.update(); } if (o && !free) o.target.set(0, 0, 0); }
  }, -1);
  const shells = useMemo(() => { let n = 0; for (const k of ["shell_L", "shell_R"] as const) m[k].traverse((x) => { if (x instanceof THREE.Mesh) n++; }); return n; }, [m]);
  return <><group ref={ground}><Plain /><Display /><primitive object={m.legs} /><primitive object={m.town} />
    <group quaternion={up}><primitive object={m.body} /><primitive object={m.roof} /><primitive object={m.tunnel} /><primitive object={m.cover} />
      <group ref={arm}><primitive object={m.arm} /><group position={[0, 0, s.arm_m]}><primitive object={m.clamp_L} /><primitive object={m.clamp_R} /></group></group>
      <group ref={counter}><primitive object={m.counter} /></group>
      <mesh ref={blur} material={disc} rotation={[-Math.PI / 2, 0, 0]} renderOrder={5}><ringGeometry args={[3, 51.5, 160, 1]} /></mesh>
      <group ref={lamps}>{[[0, 3.6, 30], [28, 3.6, 34], [-30, 3.6, 24], [30, 3.6, -14], [-24, 3.6, -26]].map((p, i) => <pointLight key={i} position={p as [number, number, number]} intensity={170} distance={90} decay={1.7} color="#fff4e2" />)}</group>
    </group><Burst s={s} clock={clock} /></group>
    <group ref={craft}>{[m.shell_L, m.shell_R, m.one, m.two, m.cargo].map((o, i) => <primitive key={i} object={o} />)}
      <group position={[-6.5, 0, 0]} rotation={[0, 0, -Math.PI / 2]}><Plume look={FIRST} level={p1} /></group><group position={[1.38, 0, 0]} rotation={[0, 0, -Math.PI / 2]}><Plume look={SECOND} level={p2} /></group>
      <mesh geometry={shock} material={heat} position={[6.75, 0, 0]} rotation={[0, 0, -Math.PI / 2]} renderOrder={21} frustumCulled={false} /></group>
    <directionalLight ref={sun} position={[100, 370, 290]} intensity={3.3} color="#fff3e2" castShadow shadow-mapSize={[2048, 2048]} shadow-camera-near={1} shadow-camera-far={1100} shadow-camera-left={-190} shadow-camera-right={190} shadow-camera-top={190} shadow-camera-bottom={-190} shadow-bias={-0.0006} shadow-normalBias={0.12} /></>;
}

/** The cover bursts: shards and a cone of spray and fog. Everything is a function of time, so scrubbing works. */
function Burst({ s, clock }: { s: SlingStudy; clock: MutableRefObject<SlingClock> }) {
  const N = 170, F = 260, t0 = s.tunnel_m / s.rows[0].air_m_s, up = useMemo(() => standing(s.angle_deg), [s]);
  const r = useMemo(() => Array.from({ length: N + F }, () => Array.from({ length: 6 }, () => Math.random())), []);
  const { shards, fog } = useMemo(() => {
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-0.5, -0.4, 0, 0.6, -0.3, 0.05, 0.1, 0.6, -0.04]), 3)); g.computeVertexNormals();
    const sh = new THREE.InstancedMesh(g, new THREE.MeshStandardMaterial({ color: "#e9e6da", side: THREE.DoubleSide, roughness: 0.7 }), N); sh.frustumCulled = false;
    const q = new THREE.BufferGeometry(); q.setAttribute("position", new THREE.BufferAttribute(new Float32Array(F * 3), 3)); q.setAttribute("look", new THREE.BufferAttribute(new Float32Array(F * 3), 3));
    const mat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { h: { value: 900 } }, vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute vec3 look; uniform float h; varying vec3 v; void main(){ v=look; vec4 q=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*q; gl_PointSize=min(look.x*h*projectionMatrix[1][1]/-q.z,900.);\n#include <logdepthbuf_vertex>\n}",
      fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nvarying vec3 v; float n(vec2 p){ return fract(sin(dot(p,vec2(12.98,78.23)))*43758.5); } float f(vec2 p){ vec2 i=floor(p),q=fract(p); q=q*q*(3.-2.*q); return mix(mix(n(i),n(i+vec2(1,0)),q.x),mix(n(i+vec2(0,1)),n(i+vec2(1,1)),q.x),q.y); } void main(){\n#include <logdepthbuf_fragment>\nvec2 p=gl_PointCoord*2.-1.; float d=length(p)+.4*(f(p*2.4+v.z*31.)-.5)+.2*(f(p*6.+v.z*17.)-.5); float a=smoothstep(1.,.2,d)*v.y; if(a<.004) discard; gl_FragColor=vec4(vec3(.72+.25*(-p.y*.7+p.x*.3)),a); }" });
    const pts = new THREE.Points(q, mat); pts.frustumCulled = false; pts.renderOrder = 10; return { shards: sh, fog: pts };
  }, []);
  useEffect(() => () => { shards.geometry.dispose(); (shards.material as THREE.Material).dispose(); shards.dispose(); fog.geometry.dispose(); (fog.material as THREE.Material).dispose(); }, [shards, fog]);
  const M = useMemo(() => new THREE.Matrix4(), []), Q = useMemo(() => new THREE.Quaternion(), []), v = useMemo(() => new THREE.Vector3(), []), w = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ size, gl }) => {
    const age = clock.current.t - t0, on = age > 0 && age < 14; shards.visible = on; fog.visible = on; if (!on) return;
    (fog.material as THREE.ShaderMaterial).uniforms.h.value = size.height * gl.getPixelRatio() * 0.5;
    const pos = fog.geometry.getAttribute("position") as THREE.BufferAttribute, look = fog.geometry.getAttribute("look") as THREE.BufferAttribute;
    for (let i = 0; i < N + F; i++) {
      const [a, b, c, d, e, f] = r[i], th = a * TAU, small = i < N, spread = small ? 0.16 + 0.75 * b : 0.05 + 0.5 * b * b, v0 = (small ? 90 : 160) * (0.25 + c), k = small ? 1.7 : 3.2, x = (v0 / k) * (1 - Math.exp(-k * age)); // thrown out, then stopped by the air
      v.set(s.tunnel_m + 0.3 + x, Math.cos(th) * (1.9 * Math.sqrt(d) + x * spread), s.arm_m + Math.sin(th) * (1.9 * Math.sqrt(d) + x * spread)).applyQuaternion(up);
      if (small) { v.y -= Math.min(4.9 * age * age, 7 * age); const z = 0.35 + 0.8 * e; Q.setFromAxisAngle(w.set(a - 0.5, b - 0.5, c - 0.5).normalize(), f * 6 + age * 22 * (e + 0.2) * Math.exp(-age * 0.4)); shards.setMatrixAt(i, M.compose(v, Q, w.setScalar(z))); }
      else { const j = i - N; pos.setXYZ(j, v.x + age * 1.5, v.y + age * 0.6, v.z); look.setXYZ(j, 1.6 + 7 * (1 - Math.exp(-age * 2.4)) + age, 0.42 * Math.exp(-age * 0.55) * Math.min(1, age * 160), e); }
    }
    shards.instanceMatrix.needsUpdate = pos.needsUpdate = look.needsUpdate = true;
  });
  return <><primitive object={shards} /><primitive object={fog} /></>;
}

export function SlingScene({ s, clock, roof, zoom }: { s: SlingStudy; clock: MutableRefObject<SlingClock>; roof: MutableRefObject<boolean>; zoom: Zoom }) {
  const sun = useRef(new THREE.Vector3(0.2, 0.77, 0.6)), low = s.arm_m * Math.cos(THREE.MathUtils.degToRad(s.angle_deg)); // the point of release is this much below the axle
  const h0 = s.rows[0].h_km, at = () => { const c = clock.current; if (c.view !== "chase" || c.t <= 0) return { h_km: h0 + low / 1000, down_km: 0, t: Math.max(0, c.t) }; const q = slingState(s, c.t); return { h_km: q.h_km, down_km: q.down_km + low / 1000, t: c.t }; };
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 38, near: 0.1, far: 6e7, position: [-92, -44, 214] }} style={{ background: "#000" }} onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; }}>
    <World at={at} site={s.site} drop={-(h0 * 1000 + low + GROUND)} shore={2600} sun={sun} red /><hemisphereLight args={["#bcd4ff", "#8a5a3c", 0.8]} />
    <Environment resolution={128} frames={1} background={false}><color attach="background" args={["#53657d"]} /><Lightformer form="rect" intensity={1.6} color="#dfe8f7" position={[0, 9, 0]} rotation-x={Math.PI / 2} scale={[20, 20, 1]} /><Lightformer form="circle" intensity={5} color="#fff3e2" position={[-5, 7, 5.5]} scale={2} target={[0, 0, 0]} /></Environment>
    <Suspense fallback={null}><Machine s={s} clock={clock} roof={roof} sunDir={sun} /></Suspense>
    <OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.1} /><Lens zoom={zoom} />
  </Canvas>;
}
useGLTF.preload(URL);
