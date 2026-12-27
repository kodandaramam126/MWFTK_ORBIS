// 360-degree view of AEGIS-01 in orbit: labels, X-ray, exploded view, folding wings, running engines.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Lightformer, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { EnhancedEarth } from "../../rendering/environment/EnhancedEarth";
import { CRAFT_URL, glide, MANTA_URL, turnWings, unfold, useCraft, type Craft } from "./craft";
import { DeepSky, LAUNCH_DAY, Lens, skyTurn, type Zoom } from "./Space";
import { CHEMICAL_PLUME, HALL_PLUME, Plume } from "./Plume";

export interface Look { jump?: boolean; wing?: number; labels?: boolean; explode: number; xray: boolean; open: number; engine: "off" | "hall" | "chemical"; edge: boolean; spin: boolean; selected: string | null }
export interface Spot { id: string; name: string }
/** Parts that hide the inside, and parts that are hidden until something is opened. */
const SHELL = new Set(["structure", "radiators", "whipple_shield", "solar_arrays", "upper_shell", "lower_shell"]);
export const INSIDE = new Set(["xenon_tank", "hydrazine_tank", "ppu", "battery", "computer", "reaction_wheels", "core_deck", "xenon_tanks", "fuel_tank", "batteries", "dodge_brain", "gyros"]);
export type CraftId = "aegis-01" | "aegis-02";
/** What differs between the two satellites: file, places of the engines, distance of the camera, the larger parts. */
const CRAFTS: Record<CraftId, { url: string; hall: [number, number, number]; chemical?: [number, number, number]; jump?: [number, number]; wide: string[]; away: number }> = { "aegis-01": { url: CRAFT_URL, hall: [-0.577, 0.02, 0], chemical: [-0.645, -0.3, 0], wide: ["solar_arrays"], away: 6.6 }, "aegis-02": { url: MANTA_URL, hall: [-1.155, 0, 0], jump: [0.17, 0.31], wide: ["wings", "upper_shell", "lower_shell", "rim_shield", "core_deck", "halo"], away: 6.2 } };
const FACING: Record<string, [number, number, number]> = { hall_thruster: [-1, 0, 0], cathode: [-1, 0.3, 0], chemical_thruster: [-1, 0, 0], grapple: [-1, 0, 0], drag_sail: [0, 1, 0], star_trackers: [0.3, 1, 0], gnss: [0, 1, 0], sentinel: [1, 0, 0], whipple_shield: [1, 0, 0], telescope: [0, -1, 0], retroreflector: [0, -1, 0], antennas: [0, -1, 0], radiators: [0, 0, 1], upper_shell: [0, 1, 0], lower_shell: [0, -1, 0], laser_link: [0, 1, 0], docking: [-1, 0, 0] };
const ANCHOR: Record<string, [number, number, number]> = { solar_arrays: [0, 0.03, -3.0], structure: [-0.1, 0.5, 0.42], radiators: [-0.3, -0.28, 0.54], whipple_shield: [0.58, -0.3, 0.1], rcs: [-0.48, 0.47, 0.5], array_drives: [0, 0, 0.6], cathode: [-0.58, 0.15, 0.08], telescope: [0.12, -0.6, 0.1], antennas: [-0.27, -0.56, 0.24], gnss: [-0.02, 0.52, -0.33], star_trackers: [0.36, 0.62, 0.2], retroreflector: [0.4, -0.52, 0.4], reaction_wheels: [0.07, 0.38, 0.1] };
const ANCHOR2: Record<string, [number, number, number]> = { upper_shell: [-0.45, 0.16, -0.25], lower_shell: [-0.5, -0.17, -0.3], core_deck: [-0.05, -0.07, 0.1], rim_shield: [0.32, 0, 0.8], wings: [-0.15, 0.02, -2.0], wing_drives: [-0.12, 0.04, 0.78], jump_engines: [0, 0.17, 0.31], xenon_tanks: [-0.5, 0.02, 0.33], batteries: [0.43, 0.02, 0.4], dodge_brain: [0.24, 0.02, 0.65], gyros: [-0.72, 0.03, -0.42], halo: [0.98, 0, 0.24], telescope: [0.24, -0.16, 0], antennas: [-0.3, -0.17, -0.4], star_trackers: [0.62, 0.15, 0.24], gnss: [-0.98, 0.1, 0.26], jets: [0.72, 0, 0.5], drag_sail: [-1.12, 0, 0.27], docking: [-1.13, 0, -0.28], hall_thruster: [-1.16, 0.0, 0] };

function anchors(c: Craft, places: typeof ANCHOR) {
  const out = new Map<string, THREE.Vector3>(), box = new THREE.Box3();
  c.root.updateMatrixWorld(true);
  for (const [id, o] of c.parts) out.set(id, places[id] ? new THREE.Vector3(...places[id]) : box.setFromObject(o).getCenter(new THREE.Vector3()));
  return out;
}

function Model({ look, spots, nodes, onPick, turn, id: craft }: { id: CraftId; look: MutableRefObject<Look>; spots: Spot[]; nodes: MutableRefObject<Record<string, HTMLElement | null>>; onPick: (id: string | null) => void; turn: MutableRefObject<{ az: number; set: number | null }> }) {
  const K = CRAFTS[craft], c = useCraft(K.url), at = useMemo(() => anchors(c, craft === "aegis-02" ? ANCHOR2 : ANCHOR), [c, craft]), jumpUp = useRef(0), now = useRef({ explode: 0, open: 0, xray: 0, edge: 0, wing: 0 }), hall = useRef(0), chem = useRef(0), body = useRef<THREE.Group>(null);
  const { camera, size, controls } = useThree(), p = useMemo(() => new THREE.Vector3(), []), flight = useRef<{ id: string | null; t: number; from: THREE.Vector3; aim: THREE.Vector3 } | null>(null), seen = useRef<string | null>(null);
  const tint = useMemo(() => new THREE.Color("#8f7bff"), []);
  useFrame((_, raw) => {
    const dt = Math.min(raw, 0.05), L = look.current, s = now.current, o = controls as any;
    s.explode = glide(s.explode, L.explode, dt); s.open = glide(s.open, L.open, dt, 1.6); s.xray = glide(s.xray, L.xray ? 1 : 0, dt, 6); s.edge = glide(s.edge, L.edge ? 1 : 0, dt, 1.4);
    hall.current = glide(hall.current, L.engine === "hall" ? 1 : 0, dt, 2.5); chem.current = glide(chem.current, L.engine === "chemical" ? 1 : 0, dt, 9);
    unfold(c, s.open); s.wing = glide(s.wing, (L.wing ?? 0) * (s.open > 0.98 ? 1 : 0), dt, 3.2); if (craft === "aegis-02") turnWings(c, s.wing); jumpUp.current = glide(jumpUp.current, L.jump ? 1 : 0, dt, 14);
    for (const [id, node] of c.parts) node.position.copy(c.home.get(id)!).addScaledVector(c.explode.get(id)!, s.explode);
    for (const m of c.meshes) {
      const on = L.selected === m.part, ghost = SHELL.has(m.part) && !on ? s.xray : 0, dim = L.selected && !on && s.xray > 0.5 && INSIDE.has(L.selected) ? 0.75 : 1;
      if (m.solid.transparent !== ghost > 0.01) { m.solid.transparent = ghost > 0.01; m.solid.needsUpdate = true; } m.solid.opacity = 1 - 0.92 * ghost; m.solid.depthWrite = ghost < 0.5;
      m.mesh.castShadow = ghost < 0.5;
      m.solid.emissive.copy(tint); m.solid.emissiveIntensity = on ? 0.16 + 0.07 * Math.sin(performance.now() / 260) : 0; m.solid.envMapIntensity = dim;
    }
    if (body.current) body.current.rotation.z = (-Math.PI / 2) * s.edge; // ducking: nose towards the debris that comes from above
    if (o) { // turntable: automatic, by the slider, or a flight to the chosen part
      const key = `${L.selected}${L.explode > 0}`;
      if (seen.current !== key) { seen.current = key; flight.current = { id: L.selected, t: 0, from: camera.position.clone(), aim: o.target.clone() }; }
      const f = flight.current;
      if (f) {
        f.t = Math.min(1, f.t + dt / 1.1);
        const u = f.t * f.t * (3 - 2 * f.t), goal = f.id ? at.get(f.id)!.clone().addScaledVector(c.explode.get(f.id)!, s.explode) : new THREE.Vector3(), out = f.id && FACING[f.id] ? new THREE.Vector3(...FACING[f.id]) : f.id ? goal.clone().setY(goal.y * 0.4) : new THREE.Vector3(0.75, 0.42, 0.62);
        const side = new THREE.Vector3(0.35, 0.3, 0.45), to = goal.clone().add(out.normalize().add(f.id ? side : new THREE.Vector3()).normalize().multiplyScalar(f.id && K.wide.includes(f.id) ? (f.id === "solar_arrays" ? 5.5 : 4.2) : f.id ? 1.75 : L.explode > 0 ? 7.6 : K.away));
        camera.position.lerpVectors(f.from, to, u); o.target.lerpVectors(f.aim, goal, u);
        if (f.t >= 1) flight.current = null;
      } else if (turn.current.set != null || L.spin) {
        const r = camera.position.clone().sub(o.target), a = Math.atan2(r.x, r.z), want = turn.current.set != null ? turn.current.set : a + dt * 0.16, h = Math.hypot(r.x, r.z);
        camera.position.set(o.target.x + h * Math.sin(want), camera.position.y, o.target.z + h * Math.cos(want)); turn.current.set = null;
      }
      o.update();
      const r = camera.position.clone().sub(o.target); turn.current.az = (Math.atan2(r.x, r.z) + 2 * Math.PI) % (2 * Math.PI);
    }
    const open = s.xray > 0.5 || s.explode > 0.35, taken: [number, number][] = [];
    for (const { id } of [...spots].sort((a, b) => Number(b.id === L.selected) - Number(a.id === L.selected))) {
      const el = nodes.current[id], home = at.get(id);
      if (!el || !home) continue;
      p.copy(home).addScaledVector(c.explode.get(id)!, s.explode);
      if (id === "solar_arrays" || id === "wings") p.multiplyScalar(0.25 + 0.75 * s.open);
      body.current?.localToWorld(p);
      const n = FACING[id], away = n && s.explode < 0.3 ? new THREE.Vector3(...n).applyQuaternion(body.current!.quaternion).dot(p.clone().sub(camera.position)) > 0 : false;
      p.project(camera);
      const x = ((p.x + 1) / 2) * size.width, y = ((1 - p.y) / 2) * size.height;
      const show = p.z < 1 && x > 8 && x < size.width - 8 && y > 8 && y < size.height - 8 && !away && (open || !INSIDE.has(id)) && !taken.some(([a, b]) => Math.abs(a - x) < (L.labels ? 170 : 24) && Math.abs(b - y) < 24);
      el.style.visibility = show ? "visible" : "hidden";
      if (show) { taken.push([x, y]); el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`; el.classList.toggle("left", x > size.width * 0.72); }
    }
  });
  return <group ref={body} onClick={(e) => { e.stopPropagation(); if (e.delta > 4) return; const m = c.meshes.find((q) => q.mesh === e.object); if (m?.part) onPick(m.part); }}>
    <primitive object={c.root} />
    <group position={K.hall} rotation={[0, 0, -Math.PI / 2]}><Plume look={HALL_PLUME} level={hall} /></group>
    {K.chemical && <group position={K.chemical} rotation={[0, 0, -Math.PI / 2]}><Plume look={CHEMICAL_PLUME} level={chem} /></group>}
    {K.jump && [-1, 1].map((z) => <group key={z} position={[0, -K.jump![0], z * K.jump![1]]}><Plume look={CHEMICAL_PLUME} level={jumpUp} /></group>)}
    <group position={[K.hall[0] + 0.577, 0, 0]}><HallGlow level={hall} /></group>
  </group>;
}

function HallGlow({ level }: { level: MutableRefObject<number> }) {
  const l = useRef<THREE.PointLight>(null);
  useFrame(() => { if (l.current) l.current.intensity = 1.3 * level.current; });
  return <pointLight ref={l} position={[-0.72, 0.02, 0]} color="#8ea0ff" distance={3} decay={2} />;
}

const Z = new THREE.Vector3(0, 0, 1);
/** Rotation that brings a place on the Earth to the top (+Y), with the given compass heading along +X. */
export function overPlace(lat: number, lon: number, heading: number) {
  const [f, l, a] = [lat, lon, heading].map(THREE.MathUtils.degToRad), v = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
  const up = v(Math.cos(f) * Math.cos(l), Math.sin(f), -Math.cos(f) * Math.sin(l)), north = v(-Math.sin(f) * Math.cos(l), Math.cos(f), Math.sin(f) * Math.sin(l)), east = v(-Math.sin(l), 0, -Math.cos(l));
  const ahead = north.multiplyScalar(Math.cos(a)).addScaledVector(east, Math.sin(a));
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(ahead, up, new THREE.Vector3().crossVectors(ahead, up))).invert();
}

/** Light of low Earth orbit: a hard Sun, the bright Earth below, and dark space. Built in the scene, nothing is downloaded. */
/** follow: a direction that moves with the flight; without it the Sun stays at `sun`. */
export function OrbitLight({ sun = [6, 7, 5] as [number, number, number], follow }: { sun?: [number, number, number]; follow?: MutableRefObject<THREE.Vector3> }) {
  const light = useRef<THREE.DirectionalLight>(null);
  useFrame(() => { if (follow) light.current?.position.copy(follow.current).multiplyScalar(60); });
  return <><directionalLight ref={light} position={sun} intensity={3.4} color="#fff6ea" castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6} shadow-camera-bottom={-6} shadow-bias={-0.0004} shadow-normalBias={0.015} />
    <Environment resolution={256} frames={1} background={false}>
      <color attach="background" args={["#05070c"]} />
      <Lightformer form="circle" intensity={9} color="#fff3e2" position={sun} scale={2.2} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={1.05} color="#a9bfdc" position={[0, -6, 0]} rotation-x={-Math.PI / 2} scale={[26, 26, 1]} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={0.8} color="#dfe8ff" position={[-7, 3, 4]} scale={[5, 3, 1]} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={0.55} color="#ffffff" position={[0, 7, -5]} scale={[9, 1.6, 1]} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={0.95} color="#dfe6f5" position={[-2, 9, 1]} rotation-x={Math.PI / 2} scale={[12, 7, 1]} target={[0, 0, 0]} />
    </Environment></>;
}

export function EarthBelow({ turn }: { turn?: MutableRefObject<THREE.Quaternion> }) { // seen from 550 km: the true size on the sky, 60 units instead of 6371 km
  const o = useRef({ gmst: 0, sun: new THREE.Vector3(6, 7, 5) }), g = useRef<THREE.Group>(null), start = useMemo(() => overPlace(13, 74, 58), []), roll = useRef(0);
  useFrame((_, dt) => { roll.current += dt * 0.0022; g.current?.quaternion.setFromAxisAngle(Z, roll.current).multiply(start); if (g.current && turn) skyTurn(g.current.quaternion, LAUNCH_DAY, turn.current); }); // twice the real pace; the stars turn with it
  return <group ref={g} position={[0, -60 * (6921 / 6371), 0]}><EnhancedEarth radius={60} segments={128} orientation={o} layers={{ atmosphere: true, clouds: true, lights: true }} /></group>;
}

function Wake({ turn }: { turn: MutableRefObject<{ az: number; set: number | null }> }) { // the page can switch off automatic turning
  const { gl } = useThree();
  useEffect(() => { const stop = () => { turn.current.set = null; }; gl.domElement.addEventListener("pointerdown", stop); return () => gl.domElement.removeEventListener("pointerdown", stop); }, [gl, turn]);
  return null;
}

export function SpacecraftScene({ look, spots, nodes, onPick, onTouch, turn, zoom, craft }: { craft: CraftId; zoom: Zoom; look: MutableRefObject<Look>; spots: Spot[]; nodes: MutableRefObject<Record<string, HTMLElement | null>>; onPick: (id: string | null) => void; onTouch: () => void; turn: MutableRefObject<{ az: number; set: number | null }> }) {
  const sky = useRef(new THREE.Quaternion());
  return <Canvas shadows dpr={[1, 1.75]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance", preserveDrawingBuffer: false }} camera={{ fov: 38, near: 0.02, far: 6000, position: [4.95, 2.8, 4.1] }} style={{ background: "#03050a" }}
    onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; gl.toneMappingExposure = 1.02; }} onPointerMissed={(e) => { if (e.type === "click") onPick(null); }}>
    <DeepSky turn={sky} /><OrbitLight /><EarthBelow turn={sky} /><Lens zoom={zoom} />
    <Suspense fallback={null}><Model look={look} spots={spots} nodes={nodes} onPick={onPick} turn={turn} id={craft} /></Suspense>
    <OrbitControls makeDefault enablePan={false} enableZoom={false} enableDamping dampingFactor={0.09} onStart={onTouch} /><Wake turn={turn} />
  </Canvas>;
}
