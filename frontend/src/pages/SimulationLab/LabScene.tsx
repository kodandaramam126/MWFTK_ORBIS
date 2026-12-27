// One half of the split screen. Two views of the same strategy, both from the server's numbers:
//  encounter: the moment of closest approach, seen from the spacecraft's original position, in metres (Earth out of the picture);
//  orbit: the last orbit before the encounter around the Earth, in thousands of km. Spacecraft models are enlarged and say so.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Line, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { CosmicSky } from "../../rendering/CosmicSky";
import { EnhancedEarth } from "../../rendering/environment/EnhancedEarth";
import { gmst } from "../../simulation/environment/timeline";
import { eciDirToScene, eciToScene } from "../../simulation/orbit";
import type { Vec3 } from "../../types/mission";
import { metres, type LabResult, type Strategy } from "./types";

export type View = "encounter" | "orbit";
export interface Play { u: number; playing: boolean }
/** RTN metres -> scene: along-track right, radial up, right-handed. */
export const rtn = (v: Vec3): THREE.Vector3 => new THREE.Vector3(v[1], v[0], -v[2]);

/** Where things stand at the encounter for one strategy [m]. The laser moves the debris; everything else moves the spacecraft. */
export function geometry(r: LabResult, s: Strategy | null) {
  const v = rtn(r.baseline.relative_velocity_rtn_km_s).multiplyScalar(1000), moved = s ? rtn(s.displacement_rtn_m) : new THREE.Vector3();
  const sat = s?.id === "laser" ? new THREE.Vector3() : moved, deb = rtn(r.baseline.debris_offset_rtn_m).add(s?.id === "laser" ? moved : new THREE.Vector3());
  const gap = sat.clone().sub(deb), t = gap.dot(v) / v.lengthSq();
  return { sat, v, deb, near: deb.clone().addScaledVector(v, t), t };
}
/** Half the width of the picture [m]; shared by both halves so that they compare at one scale. */
export function extent(r: LabResult, pair: (Strategy | null)[]) {
  return Math.max(50, 3000 * r.baseline.miss_km, ...pair.map((p) => 0.95 * geometry(r, p).sat.length()));
}

function Craft({ url, size, children }: { url: string; size: number; children?: (g: THREE.Object3D) => void }) {
  const { scene } = useGLTF(url);
  const obj = useMemo(() => {
    const o = scene.clone(true), box = new THREE.Box3().setFromObject(o), k = 1 / Math.max(...box.getSize(new THREE.Vector3()).toArray());
    const g = new THREE.Group();
    o.scale.multiplyScalar(k);
    g.add(o);
    return g;
  }, [scene]);
  useFrame(() => children?.(obj));
  return <primitive object={obj} scale={size} />;
}

/** A name tag of constant size on screen, drawn on a texture (no DOM elements inside the 3D scene). */
export function Label({ at, text, color }: { at: THREE.Vector3; text: string; color: string }) {
  const { size, camera } = useThree();
  const { mat, w, h } = useMemo(() => {
    const c = document.createElement("canvas"), x = c.getContext("2d")!, font = "24px system-ui, 'Segoe UI', sans-serif";
    x.font = font;
    c.width = Math.ceil(x.measureText(text).width) + 28; c.height = 42;
    x.font = font; x.fillStyle = "rgba(6,10,19,.86)"; x.strokeStyle = color; x.lineWidth = 2;
    x.beginPath(); x.roundRect(2, 2, c.width - 4, c.height - 4, 10); x.fill(); x.stroke();
    x.fillStyle = "#fff"; x.textBaseline = "middle"; x.fillText(text, 14, 22);
    const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace;
    return { mat: new THREE.SpriteMaterial({ map, depthTest: false, depthWrite: false, sizeAttenuation: false, toneMapped: false }), w: c.width / 2, h: c.height / 2 };
  }, [text, color]);
  useEffect(() => () => { mat.map?.dispose(); mat.dispose(); }, [mat]);
  const px = (2 * Math.tan(THREE.MathUtils.degToRad((camera as THREE.PerspectiveCamera).fov / 2))) / size.height; // screen pixels at unit distance
  const ref = useRef<THREE.Sprite>(null);
  useFrame(() => { const z = (camera as THREE.PerspectiveCamera).zoom; ref.current?.scale.set((w * px) / z, (h * px) / z, 1); }); // the same size however far the lens zooms in
  return <sprite ref={ref} material={mat} position={at} scale={[w * px, h * px, 1]} renderOrder={50} />;
}

function Encounter({ r, s, play, R, color }: { r: LabResult; s: Strategy | null; play: MutableRefObject<Play>; R: number; color: string }) {
  const g = useMemo(() => geometry(r, s), [r, s]);
  const k = 10 / R, span = (2.6 * R) / g.v.length(); // scene is 10 units to the edge; the debris crosses it in `span` seconds
  const debris = useRef<THREE.Group>(null);
  const at = (v: THREE.Vector3) => v.clone().multiplyScalar(k);
  const sig = useMemo(() => [0, 1, 2].map((i) => 2 * Math.hypot(r.params.sigma_debris_rtn_m[i], 0) * k), [r, k]);
  const dir = useMemo(() => g.v.clone().normalize(), [g]);
  // the debris' own along-track axis: its velocity is the relative velocity plus the spacecraft's
  const q = useMemo(() => {
    const speed = r.baseline.relative_speed_km_s * 1000, along = g.v.clone().add(new THREE.Vector3(speed / 2 / Math.max(0.05, Math.sin((r.params.crossing_angle_deg * Math.PI) / 360)), 0, 0)).setY(0).normalize();
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(along, new THREE.Vector3(0, 1, 0), new THREE.Vector3().crossVectors(along, new THREE.Vector3(0, 1, 0))));
  }, [g, r]);
  const wide = useMemo(() => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir), [dir]);
  const edge = useMemo(() => {
    const side = new THREE.Vector3().crossVectors(dir, new THREE.Vector3(0, 1, 0)).normalize();
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3().crossVectors(side, dir).normalize(), side, dir));
  }, [dir]);
  const ducks = s?.id === "ducking" || s?.id === "burn_and_duck";
  useFrame(() => {
    const t = (play.current.u - 0.5) * span;
    debris.current?.position.copy(g.near).addScaledVector(g.v, t).multiplyScalar(k);
  });
  const step = 10 ** Math.floor(Math.log10(R)), cell = R / step >= 5 ? step * 2 : R / step >= 2 ? step : step / 2;
  const moved = g.sat.length() > 0.04 * R;
  const track = [-1.3, 1.3].map((e) => at(g.near.clone().addScaledVector(dir, e * R)));
  return <>
    <gridHelper args={[Math.round(24 * 0.1 * R / cell) * cell * k, Math.round(24 * 0.1 * R / cell), "#33415f", "#1c2740"]} position={[0, -3.2, 0]} />
    <Line points={track} color="#ff8b6b" lineWidth={1.4} transparent opacity={0.8} />
    <Line points={[at(g.sat), at(g.near)]} color="#ffffff" lineWidth={1.4} dashed dashSize={0.25} gapSize={0.16} />
    <Label at={at(g.sat.clone().lerp(g.near, 0.5)).add(new THREE.Vector3(0, 0.5, 0))} text={metres(g.sat.distanceTo(g.near) / 1000)} color="#fff" />
    {moved && <><Line points={[new THREE.Vector3(), at(g.sat)]} color={color} lineWidth={2} />
      <mesh><sphereGeometry args={[0.13, 16, 12]} /><meshBasicMaterial color="#8b96ab" /></mesh><Label at={new THREE.Vector3(0, 0.6, 0)} text="original position" color="#8b96ab" /></>}
    <Suspense fallback={null}>
      <group position={at(g.sat)}><Craft url="/assets/models/aegis-01.glb" size={6.2}>{(o) => {
        o.quaternion.copy(wide);
        if (ducks) o.quaternion.slerp(edge, THREE.MathUtils.smoothstep(play.current.u, 0.05, 0.38));
      }}</Craft></group>
    </Suspense>
    <Label at={at(g.sat).add(new THREE.Vector3(0, -1.5, 0))} text={ducks ? "spacecraft, turned edge-on" : "spacecraft"} color={color} />
    <group ref={debris}>
      {r.params.debris_diameter_m >= 1 ? <Suspense fallback={null}><Craft url="/assets/models/secondary-rocket-body.glb" size={1.1} /></Suspense>
        : <mesh><icosahedronGeometry args={[0.2, 0]} /><meshStandardMaterial color="#c9b8a6" roughness={0.6} metalness={0.4} flatShading /></mesh>}
      {Math.max(...sig) < 14 && <mesh quaternion={q} scale={[sig[1], sig[0], sig[2]]}><sphereGeometry args={[1, 40, 24]} /><meshBasicMaterial color="#ffb347" transparent opacity={0.13} depthWrite={false} /></mesh>}
      <Label at={new THREE.Vector3(0, 0.75, 0)} text="debris" color="#ff8b6b" />
    </group>
    <ambientLight intensity={1.4} /><hemisphereLight args={["#dfe9ff", "#3a4a70", 2.4]} /><directionalLight position={[6, 9, 12]} intensity={4} />
  </>;
}

function Orbit({ r, s, play, color }: { r: LabResult; s: Strategy | null; play: MutableRefObject<Play>; color: string }) {
  const p = r.replay, sat = useRef<THREE.Group>(null), deb = useRef<THREE.Group>(null);
  const lines = useMemo(() => ({ sat: p.sat_km.map((x) => new THREE.Vector3(...eciToScene(x))), deb: p.deb_km.map((x) => new THREE.Vector3(...eciToScene(x))) }), [p]);
  const acts = useMemo(() => (s?.intervals_h ?? []).map(([a, b]) => {
    const near = (h: number) => Math.min(p.path_h.length - 1, Math.max(0, Math.round((h / Math.max(p.path_h[p.path_h.length - 1], 1e-9)) * (p.path_h.length - 1))));
    const i = near(a), j = near(b), last = Math.min(j, i + 95); // one orbit at most: longer actions would only draw over themselves
    return p.path_km.slice(i, last + 1).map((x) => new THREE.Vector3(...eciToScene(x)));
  }).slice(0, 40), [p, s]);
  const orientation = useRef({ gmst: 0, sun: new THREE.Vector3(1, 0, 0) });
  useMemo(() => { orientation.current.sun.set(...eciDirToScene(p.sun_unit)); }, [p]);
  const encounter = lines.sat.length ? lines.sat[Math.max(0, p.t_h.findIndex((h) => h >= r.baseline.tca_h - 1e-6))] : null;
  useFrame(() => {
    const x = play.current.u * (p.t_h.length - 1), i = Math.min(p.t_h.length - 2, Math.floor(x));
    sat.current?.position.lerpVectors(lines.sat[i], lines.sat[i + 1], x - i);
    deb.current?.position.lerpVectors(lines.deb[i], lines.deb[i + 1], x - i);
    orientation.current.gmst = gmst(Date.parse(r.epoch_utc) / 1000 + (p.t_h[i] + (p.t_h[i + 1] - p.t_h[i]) * (x - i)) * 3600);
  });
  return <>
    <CosmicSky />
    <EnhancedEarth radius={6.371} segments={72} orientation={orientation} layers={{ atmosphere: true, clouds: true, lights: true }} />
    <Line points={lines.sat} color="#9fb4d8" lineWidth={1.2} transparent opacity={0.65} /><Line points={lines.deb} color="#ff8b6b" lineWidth={1.2} transparent opacity={0.65} />
    {acts.map((a, i) => (a.length > 1 ? <Line key={i} points={a} color={color} lineWidth={5} /> : null))}
    {acts[0]?.[0] && <><mesh position={acts[0][0]}><sphereGeometry args={[0.11, 16, 12]} /><meshBasicMaterial color={color} /></mesh>
      <Label at={acts[0][0].clone().multiplyScalar(1.06)} text={s?.id === "ducking" ? "turns here" : s?.id === "differential_drag" ? "starts here" : "burn starts here"} color={color} /></>}
    {encounter && <Label at={encounter.clone().multiplyScalar(1.05)} text="encounter" color="#fff" />}
    <group ref={sat}><mesh><sphereGeometry args={[0.1, 16, 12]} /><meshBasicMaterial color="#fff" /></mesh></group>
    <group ref={deb}><mesh><sphereGeometry args={[0.08, 16, 12]} /><meshBasicMaterial color="#ff8b6b" /></mesh></group>
  </>;
}

function Camera({ view, at }: { view: View; at: THREE.Vector3 }) {
  const { camera, controls } = useThree();
  useEffect(() => {
    if (view === "encounter") camera.position.set(9, 8, 15); else camera.position.copy(at).setLength(19).add(new THREE.Vector3(0, 4, 0));
    camera.lookAt(0, 0, 0);
    (controls as any)?.target.set(0, 0, 0); (controls as any)?.update();
  }, [view, camera, controls, at]);
  return null;
}

export function LabScene({ r, s, play, view, R, color }: { r: LabResult; s: Strategy | null; play: MutableRefObject<Play>; view: View; R: number; color: string }) {
  const at = useMemo(() => new THREE.Vector3(...eciToScene(r.replay.path_km[r.replay.path_km.length - 1])), [r]);
  return <Canvas dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 42, near: 0.01, far: 6000, position: [9, 8, 15] }} style={{ background: "#04070e" }}>
    {view === "encounter" ? <Encounter r={r} s={s} play={play} R={R} color={color} /> : <Orbit r={r} s={s} play={play} color={color} />}
    <OrbitControls makeDefault enablePan={false} minDistance={view === "encounter" ? 4 : 7.5} maxDistance={view === "encounter" ? 45 : 60} />
    <Camera view={view} at={at} />
  </Canvas>;
}
useGLTF.preload("/assets/models/aegis-01.glb");
