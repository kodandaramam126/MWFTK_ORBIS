// Phase 11 solar-system views (Earth-Moon, inner planets, all planets). A separate, read-only canvas: the operational
// scene stays mounted but paused behind it, so its camera, selection and tracking are untouched.
// Positions come from the server (/api/environment); satellites are the same SGP4 samples as the main scene.
import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type MutableRefObject, type ReactNode } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { PerfProbe, type PerfSample, type Quality } from "../OrbitalScene";
import { StarMapBackground } from "../Sky";
import { CosmicSky } from "../CosmicSky";
import { PLANETS, POLES, poleToScene, useSunlitBody } from "../SolarSystem";
import { markerMaterial } from "../markers";
import { ErrorBoundary } from "../../components/ErrorBoundary";
import { EnhancedEarth } from "./EnhancedEarth";
import { bodyRadius, earthUnitsPerKm, ECLIPTIC_POLE, geocentricMoonToScene, helioToScene, MOON_RADIUS_KM, shadowRadii, SUN_RADIUS_KM,
  viewDirection, viewDistance, type ScaleMode, type SolarView, type ViewAngle } from "../../simulation/environment/scales";
import type { EnvironmentState, OrbitPaths } from "../../simulation/environment/useEnvironment";
import { eciDirToScene, KM_PER_UNIT } from "../../simulation/orbit";
import { MarkerMotion } from "../../simulation/display";
import type { MissionState, Vec3 } from "../../types/mission";
import "./environment.css";

export interface SolarLayers { atmosphere: boolean; clouds: boolean; lights: boolean; stars: boolean; sun: boolean; moon: boolean; planets: boolean;
  orbits: boolean; ecliptic: boolean; shadow: boolean; satellites: boolean; labels: boolean }
export interface SolarViewState { view: SolarView; angle: ViewAngle; scale: ScaleMode; focus: string }

const COLORS: Record<string, string> = { sun: "#ffd28a", mercury: "#a9a29b", venus: "#e3c08a", earth: "#54e2f9", moon: "#c9ced8", mars: "#e0815c",
  jupiter: "#d9b48f", saturn: "#e2cf9c", uranus: "#9fdde0", neptune: "#7f9cf0" };
export const bodyName = (b: string) => b[0].toUpperCase() + b.slice(1);
/** One body whose model cannot be loaded is left out; its label and position remain, and the rest of the view carries on. */
const Body = ({ children }: { children: ReactNode }) => <ErrorBoundary fallback={() => null}><Suspense fallback={null}>{children}</Suspense></ErrorBoundary>;
const ignore = () => {}; // stable: StarMapBackground reloads its texture when this changes
const v3 = (a: Vec3) => new THREE.Vector3(a[0], a[1], a[2]);

interface Placed { pos: THREE.Vector3; radius: number }
type Layout = Record<string, Placed>;

/** Where every body is drawn, relative to the Sun [scene units]. */
export function layoutBodies(env: EnvironmentState, s: Pick<SolarViewState, "view" | "scale">): Layout {
  const out: Layout = { sun: { pos: new THREE.Vector3(), radius: bodyRadius("sun", SUN_RADIUS_KM, s.scale, s.view) } };
  for (const [b, p] of Object.entries(env.planets)) out[b] = { pos: v3(helioToScene(p.r_au, s.scale, s.view)), radius: bodyRadius(b, b === "earth" ? 6378.137 : p.radius_km, s.scale, s.view) };
  out.moon = { pos: out.earth.pos.clone().add(v3(geocentricMoonToScene(env.moon_eci_km, s.scale, s.view))), radius: bodyRadius("moon", MOON_RADIUS_KM, s.scale, s.view) };
  return out;
}

/** Bodies drawn in a view. The compressed Earth-Moon view leaves out the other planets: they would appear between Earth and Moon. */
export function visibleBodies(s: Pick<SolarViewState, "view" | "scale">, l: Pick<SolarLayers, "sun" | "moon" | "planets">): string[] {
  const planets = s.view === "full" ? PLANETS : s.view === "inner" || s.scale === "true" ? ["mercury", "venus", "mars"] : [];
  return ["earth", ...(l.sun ? ["sun"] : []), ...(l.moon ? ["moon"] : []), ...(l.planets ? planets : [])];
}

function Planet({ body, at, sun }: { body: string; at: Placed; sun: THREE.Vector3 }) {
  const { obj, sunDir } = useSunlitBody(body);
  const tilt = useMemo(() => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), poleToScene(POLES[body])), [body]);
  useLayoutEffect(() => { sunDir.value.copy(sun).sub(at.pos).normalize(); }, [sunDir, sun, at]);
  return <primitive object={obj} position={at.pos} quaternion={tilt} scale={at.radius} />;
}

function MoonBody({ at, earth, sunDirection }: { at: Placed; earth: THREE.Vector3; sunDirection: THREE.Vector3 }) {
  const { obj, sunDir } = useSunlitBody("moon");
  const q = useMemo(() => { // tidal lock: longitude 0 (+X) faces the Earth
    const x = earth.clone().sub(at.pos).normalize(), z = new THREE.Vector3().crossVectors(x, new THREE.Vector3(0, 1, 0)).normalize();
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, new THREE.Vector3().crossVectors(z, x), z));
  }, [at, earth]);
  useLayoutEffect(() => { sunDir.value.copy(sunDirection); }, [sunDir, sunDirection]);
  return <primitive object={obj} position={at.pos} quaternion={q} scale={at.radius} />;
}

const SUN_VS = `#include <common>
#include <logdepthbuf_pars_vertex>
varying vec2 vUv; varying vec3 vN; varying vec3 vV;
void main(){ vUv = uv; vec4 mv = modelViewMatrix * vec4(position,1.0); vN = normalize(normalMatrix*normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv;
#include <logdepthbuf_vertex>
}`;
const SUN_FS = `#include <common>
#include <logdepthbuf_pars_fragment>
uniform sampler2D map; varying vec2 vUv; varying vec3 vN; varying vec3 vV;
void main(){
  #include <logdepthbuf_fragment>
  float mu = max(dot(normalize(vN), normalize(vV)), 0.0);
  vec3 limb = 1.0 - vec3(0.45, 0.6, 0.75) * (1.0 - mu); // linear limb darkening, stronger towards blue
  gl_FragColor = vec4(texture2D(map, vUv).rgb * limb * 3.2, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

function SunBody({ radius }: { radius: number }) {
  const { scene } = useGLTF("/assets/planets/sun.glb");
  const built = useMemo(() => {
    let map: THREE.Texture | null = null;
    scene.traverse((o) => { if (o instanceof THREE.Mesh) map = (o.material as THREE.MeshStandardMaterial).emissiveMap; });
    const mat = new THREE.ShaderMaterial({ vertexShader: SUN_VS, fragmentShader: SUN_FS, uniforms: { map: { value: map } } });
    const obj = scene.clone(true);
    obj.traverse((o) => { if (o instanceof THREE.Mesh) o.material = mat; });
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const x = c.getContext("2d");
    if (x) { // glow starts at the limb (40 % of the sprite's half width)
      const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
      ([[0, 0.5], [0.38, 0.5], [0.46, 0.2], [0.62, 0.06], [1, 0]] as const).forEach(([r, a]) => g.addColorStop(r, `rgba(255,190,110,${a})`));
      x.fillStyle = g; x.fillRect(0, 0, 256, 256);
    }
    const glow = new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
    return { obj, mat, glow };
  }, [scene]);
  useEffect(() => () => { built.mat.dispose(); built.glow.map?.dispose(); built.glow.dispose(); }, [built]);
  return <group scale={radius}><primitive object={built.obj} /><sprite material={built.glow} scale={5} /></group>;
}

function Path({ points, color, opacity }: { points: THREE.Vector3[]; color: string; opacity: number }) {
  const line = useMemo(() => {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false }));
    l.frustumCulled = false;
    return l;
  }, [points, color, opacity]);
  useEffect(() => () => { line.geometry.dispose(); line.material.dispose(); }, [line]);
  return <primitive object={line} />;
}

/** Reference circles in the ecliptic plane at whole astronomical units, with 30 degree spokes. */
function EclipticGrid({ state }: { state: SolarViewState }) {
  const lines = useMemo(() => {
    const p = v3(ECLIPTIC_POLE), a = v3(eciDirToScene([1, 0, 0])), b = new THREE.Vector3().crossVectors(p, a).normalize();
    const at = (au: number, t: number) => {
      const r = v3(helioToScene([au, 0, 0], state.scale, state.view)).length();
      return a.clone().multiplyScalar(Math.cos(t) * r).addScaledVector(b, Math.sin(t) * r);
    };
    const rings = state.view === "full" ? [1, 5, 10, 20, 30] : [0.5, 1, 1.5, 2], out: THREE.Vector3[] = [];
    for (const au of rings) for (let k = 0; k < 96; k++) out.push(at(au, (k / 96) * 2 * Math.PI), at(au, ((k + 1) / 96) * 2 * Math.PI));
    for (let k = 0; k < 12; k++) out.push(at(rings[0], (k / 6) * Math.PI), at(rings[rings.length - 1], (k / 6) * Math.PI));
    const l = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(out), new THREE.LineBasicMaterial({ color: "#7f8fb0", transparent: true, opacity: 0.16, depthWrite: false, toneMapped: false }));
    l.frustumCulled = false;
    return l;
  }, [state.scale, state.view]);
  useEffect(() => () => { lines.geometry.dispose(); lines.material.dispose(); }, [lines]);
  return <primitive object={lines} />;
}

/** Earth's umbra and penumbra as faint volumes, out to 1.4 Moon distances, with the true radii at each distance. */
function EarthShadow({ env, layout, state }: { env: EnvironmentState; layout: Layout; state: SolarViewState }) {
  const { q, mid, length, end } = useMemo(() => {
    const away = layout.earth.pos.clone().normalize(), span = 1.4;
    const length = v3(geocentricMoonToScene(env.moon_eci_km, state.scale, state.view)).length() * span;
    return { q: new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), away), length,
      mid: layout.earth.pos.clone().addScaledVector(away, length / 2), end: shadowRadii(env.earth_moon_km * span, env.shadow_km.umbra, env.shadow_km.penumbra_apex) };
  }, [env, layout, state.scale, state.view]);
  const R = layout.earth.radius;
  return <group position={mid} quaternion={q}>
    {([["#6a5cff", end.umbra, 0.13], ["#93a7d6", end.penumbra, 0.05]] as const).map(([color, r1, opacity]) => (
      <mesh key={color} renderOrder={1}><cylinderGeometry args={[R * r1, R, length, 64, 1, true]} />
        <meshBasicMaterial color={color} transparent opacity={opacity} side={THREE.DoubleSide} depthWrite={false} toneMapped={false} /></mesh>))}
  </group>;
}

/** The live catalogue around the drawn Earth: same samples and display motion as the main scene, one draw call. */
function Catalogue({ mission, unitsPerKm }: { mission: MutableRefObject<MissionState>; unitsPerKm: number }) {
  const live = mission.current.session?.live, entries = live?.entries ?? [], colors = live?.class_colors, selected = live?.selected;
  const motion = useMemo(() => new MarkerMotion(entries.length), [entries.length]);
  const pts = useMemo(() => {
    const g = new THREE.BufferGeometry(), n = Math.max(1, entries.length);
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    g.setAttribute("size", new THREE.BufferAttribute(new Float32Array(n), 1));
    const p = new THREE.Points(g, markerMaterial());
    p.frustumCulled = false;
    return p;
  }, [entries.length]);
  useEffect(() => () => { pts.geometry.dispose(); pts.material.dispose(); }, [pts]);
  useEffect(() => {
    const col = pts.geometry.getAttribute("color") as THREE.BufferAttribute, size = pts.geometry.getAttribute("size") as THREE.BufferAttribute, c = new THREE.Color();
    entries.forEach((e, i) => {
      const on = e.norad_id === selected;
      c.set(on ? "#ffffff" : colors?.[e.class] ?? "#9aa3b8");
      col.setXYZ(i, c.r, c.g, c.b); size.setX(i, on ? 9 : 3);
    });
    col.needsUpdate = size.needsUpdate = true;
  }, [pts, entries, colors, selected]);
  useFrame(() => {
    const m = mission.current, p = m.live?.payload;
    pts.visible = !!p && p.catalogue_version === m.session?.live?.catalogue_version;
    if (!pts.visible || !p) return;
    motion.prepare(p);
    const pos = pts.geometry.getAttribute("position") as THREE.BufferAttribute;
    motion.render(Math.min(30, (performance.now() - (m.live?.receivedAt ?? 0)) / 1000), pos.array as Float32Array);
    pos.needsUpdate = true;
    pts.geometry.setDrawRange(0, motion.count);
  });
  return <group scale={unitsPerKm * KM_PER_UNIT}><primitive object={pts} /></group>;
}

const ease = (u: number) => (u < 0.5 ? 4 * u ** 3 : 1 - (-2 * u + 2) ** 3 / 2);

/** Camera: orbits the focused body at the scene origin (floating origin). A new focus or angle is a smooth flight; a new
 *  scale is a cut, because every distance changes at once. Any input stops a flight. */
function Rig({ state, layout, sunDir, root }: { state: SolarViewState; layout: Layout; sunDir: Vec3; root: MutableRefObject<THREE.Group | null> }) {
  const { camera, gl } = useThree();
  const centre = useRef(new THREE.Vector3());
  const flight = useRef<{ t0: number; from: THREE.Vector3; to: THREE.Vector3; c0: THREE.Vector3 } | null>(null);
  const seen = useRef<SolarViewState | null>(null);
  const controls = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const target = layout[state.focus] ?? layout.earth;
  useLayoutEffect(() => { // before OrbitControls is created: it reads camera.up once
    camera.up.set(...ECLIPTIC_POLE);
    const prev = seen.current;
    seen.current = state;
    if (prev && prev.view === state.view && prev.angle === state.angle && prev.scale === state.scale && prev.focus === state.focus) return;
    const home = state.focus === (state.view === "earth_moon" ? "earth" : "sun");
    const d = home ? viewDistance(state.view, state.scale, state.angle) : target.radius * (state.focus === "saturn" ? 9 : 6);
    const p = target.pos, toSun: Vec3 = state.focus === "sun" ? sunDir : [-p.x, -p.y, -p.z];
    const to = v3(viewDirection(state.angle, toSun, !home)).multiplyScalar(d);
    const still = !prev || prev.scale !== state.scale || prev.view !== state.view || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (still) { flight.current = null; centre.current.copy(target.pos); camera.position.copy(to); camera.lookAt(0, 0, 0); }
    else flight.current = { t0: performance.now(), from: camera.position.clone().add(centre.current).sub(target.pos), to, c0: centre.current.clone() };
    setReady(true);
  }, [state, target]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = gl.domElement, stop = () => { flight.current = null; };
    el.addEventListener("pointerdown", stop); el.addEventListener("wheel", stop, { passive: true });
    return () => { el.removeEventListener("pointerdown", stop); el.removeEventListener("wheel", stop); };
  }, [gl]);
  useFrame(() => {
    const f = flight.current;
    if (f) {
      const u = Math.min(1, (performance.now() - f.t0) / 1500), e = ease(u);
      const d0 = Math.max(f.from.length(), 1e-9), d1 = f.to.length();
      const turn = new THREE.Quaternion().slerp(new THREE.Quaternion().setFromUnitVectors(f.from.clone().divideScalar(d0), f.to.clone().divideScalar(d1)), e);
      camera.position.copy(f.from).divideScalar(d0).applyQuaternion(turn).multiplyScalar(Math.exp(Math.log(d0) + Math.log(d1 / d0) * e));
      if (u >= 1) flight.current = null;
    }
    centre.current.copy(target.pos); // the camera always orbits the focused body
    if (controls.current) controls.current.enabled = !f;
    camera.lookAt(0, 0, 0);
    root.current?.position.copy(centre.current).negate();
    (window as any).__orbisSolar = { ...state, distance: camera.position.length(), flying: !!f };
  }, -1);
  const far = viewDistance(state.view === "full" ? "full" : "inner", state.scale, "top") * 4;
  return ready ? <OrbitControls ref={controls} makeDefault enablePan={false} enableDamping={false} minDistance={target.radius * 1.3} maxDistance={far} zoomSpeed={1.6} /> : null;
}

/** Positions the DOM labels; a label is hidden when a more important one is already there, or the body is behind the camera. */
function LabelPlacer({ layout, order, nodes, root }: { layout: Layout; order: string[]; nodes: MutableRefObject<Record<string, HTMLElement | null>>; root: MutableRefObject<THREE.Group | null> }) {
  const p = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    const used: [number, number][] = [], fov = Math.tan(THREE.MathUtils.degToRad((camera as THREE.PerspectiveCamera).fov) / 2);
    for (const b of order) {
      const el = nodes.current[b], at = layout[b];
      if (!el || !at || !root.current) continue;
      p.copy(at.pos).add(root.current.position);
      const dist = p.distanceTo(camera.position);
      p.project(camera);
      const x = ((p.x + 1) / 2) * size.width, y = ((1 - p.y) / 2) * size.height, r = (at.radius / (dist * fov)) * (size.height / 2);
      const show = p.z < 1 && x > -20 && x < size.width + 20 && y > -20 && y < size.height + 20 && !used.some(([a, c]) => Math.abs(a - x) < 62 && Math.abs(c - y) < 22);
      el.style.visibility = show ? "visible" : "hidden";
      if (!show) continue;
      used.push([x, y]);
      el.classList.toggle("far", r < 2.5);
      el.style.transform = `translate(${x}px, ${y}px) translate(-50%, ${-Math.min(r, size.height * 0.4) - 26}px)`;
      el.style.setProperty("--drop", `${Math.min(r, size.height * 0.4) + 26 - 20}px`);
    }
  });
  return null;
}

export function SolarSystemView({ mission, env, paths, state, layers, quality, perf, onFocus, onFail, cosmic }: {
  cosmic: boolean;
  mission: MissionState; env: EnvironmentState; paths: OrbitPaths | null; state: SolarViewState; layers: SolarLayers; quality: Quality;
  perf: MutableRefObject<PerfSample>; onFocus: (body: string) => void; onFail: (why: string) => void;
}) {
  const ref = useRef(mission);
  ref.current = mission;
  const root = useRef<THREE.Group>(null), nodes = useRef<Record<string, HTMLElement | null>>({});
  const { view, scale, focus } = state;
  const layout = useMemo(() => layoutBodies(env, { view, scale }), [env, view, scale]);
  const sunDir = useMemo(() => eciDirToScene(env.sun_eci_km), [env]);
  const sunV = useMemo(() => v3(sunDir).normalize(), [sunDir]);
  const bodies = visibleBodies(state, layers), order = [focus, ...["sun", "earth", "jupiter", "saturn", "moon"], ...bodies].filter((b, i, a) => bodies.includes(b) && a.indexOf(b) === i);
  const orbit = useMemo(() => Object.fromEntries(Object.entries(paths?.orbits ?? {}).map(([b, p]) => [b, p.map((r) => v3(helioToScene(r, scale, view)))])), [paths, scale, view]);
  const moonPath = useMemo(() => (paths?.moon_path_km ?? []).map((r) => v3(geocentricMoonToScene(r, scale, view))), [paths, scale, view]);
  return (
    <div className="scene-wrap env-scene">
      <Canvas dpr={[1, quality.dpr]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }}
        camera={{ fov: 42, near: 1e-6, far: 6000 }} style={{ background: "#000" }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping; gl.toneMappingExposure = 1.05;
          gl.domElement.addEventListener("webglcontextlost", () => { if (gl.domElement.isConnected) onFail("the graphics context was lost"); });
        }}>
        {layers.stars && (cosmic ? <CosmicSky /> : <StarMapBackground onStatus={ignore} />)}
        <group ref={root}>
          {layers.sun && <Body><SunBody radius={layout.sun.radius} /></Body>}
          <EarthBody mission={ref} at={layout.earth} sun={sunV} layers={layers} segments={quality.segments} />
          {bodies.filter((b) => b !== "sun" && b !== "earth" && b !== "moon").map((b) => <Body key={b}><Planet body={b} at={layout[b]} sun={layout.sun.pos} /></Body>)}
          {layers.moon && <Body><MoonBody at={layout.moon} earth={layout.earth.pos} sunDirection={sunV} /></Body>}
          {layers.orbits && [...bodies].filter((b) => orbit[b] && !(view === "earth_moon" && scale === "educational")).map((b) => <Path key={b} points={orbit[b]} color={COLORS[b]} opacity={b === focus ? 0.65 : b === "earth" ? 0.6 : 0.36} />)}
          {layers.orbits && layers.moon && moonPath.length > 0 && (view === "earth_moon" || focus === "earth" || focus === "moon") &&
            <group position={layout.earth.pos}><Path points={moonPath} color="#aab6d6" opacity={0.5} /></group>}
          {layers.ecliptic && <EclipticGrid state={state} />}
          {layers.shadow && view === "earth_moon" && focus !== "moon" && <EarthShadow env={env} layout={layout} state={state} />}
          {layers.satellites && mission.session?.operating_mode === "live_monitoring" && (view === "earth_moon" || focus === "earth") &&
            <group position={layout.earth.pos}><Catalogue mission={ref} unitsPerKm={earthUnitsPerKm(scale, view)} /></group>}
        </group>
        <Rig state={state} layout={layout} sunDir={sunDir} root={root} />
        <LabelPlacer layout={layout} order={order} nodes={nodes} root={root} />
        <PerfProbe out={perf} />
      </Canvas>
      {layers.labels && <div className="env-labels">{order.map((b) => (
        <button key={b} ref={(el) => { nodes.current[b] = el; }} className={b === focus ? "on" : ""} style={{ ["--c" as string]: COLORS[b] }} onClick={() => onFocus(b)}>{bodyName(b)}</button>))}</div>}
    </div>
  );
}

function EarthBody({ mission, at, sun, layers, segments }: { mission: MutableRefObject<MissionState>; at: Placed; sun: THREE.Vector3; layers: SolarLayers; segments: number }) {
  const orientation = useRef({ gmst: 0, sun });
  orientation.current.sun = sun;
  useFrame(() => { // the same authoritative Earth rotation as the main scene
    const m = mission.current, live = m.session?.operating_mode === "live_monitoring" ? m.live : null;
    if (live) orientation.current.gmst = live.payload.gmst_rad + 7.2921159e-5 * Math.min(30, (performance.now() - live.receivedAt) / 1000);
    else if (m.orientation) orientation.current.gmst = m.orientation.gmst_rad;
  }, -2);
  return <group position={at.pos}><EnhancedEarth radius={at.radius} segments={segments} orientation={orientation} layers={layers} /></group>;
}
