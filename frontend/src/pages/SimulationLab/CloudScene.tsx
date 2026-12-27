// The debris cloud. Each dot's position is computed from that fragment's own orbital elements at the shown time: nothing is animated for effect.
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { CosmicSky } from "../../rendering/CosmicSky";
import { EnhancedEarth } from "../../rendering/environment/EnhancedEarth";
import { eciToScene } from "../../simulation/orbit";
import type { Vec3 } from "../../types/mission";
import type { Cloud } from "./types";

export interface Epoch { k: number; tau: number; hold: number }
const MU = 398600.4418, SPEED = 600; // orbital motion is shown 600 times faster than real

/** Position [km, ECI] from elements; mean anomaly advanced by tau seconds. */
export function position(a: number, e: number, i: number, raan: number, argp: number, M: number, tau: number): Vec3 {
  const m = (M + Math.sqrt(MU / a ** 3) * tau) % (2 * Math.PI);
  let E = m + e * Math.sin(m);
  for (let n = 0; n < 6; n++) E -= (E - e * Math.sin(E) - m) / (1 - e * Math.cos(E));
  const x = a * (Math.cos(E) - e), y = a * Math.sqrt(1 - e * e) * Math.sin(E), cw = Math.cos(argp), sw = Math.sin(argp), cO = Math.cos(raan), sO = Math.sin(raan), ci = Math.cos(i), si = Math.sin(i);
  const p = x * cw - y * sw, q = x * sw + y * cw;
  return [p * cO - q * sO * ci, p * sO + q * cO * ci, q * si];
}

function Fragments({ c, epoch, playing }: { c: Cloud; epoch: MutableRefObject<Epoch>; playing: boolean }) {
  const n = c.fragments.i.length, still = useMemo(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false, []);
  const pts = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    const p = new THREE.Points(g, new THREE.PointsMaterial({ color: "#ffb26b", size: 4.5, sizeAttenuation: false, toneMapped: false, transparent: true, opacity: 0.95 }));
    p.frustumCulled = false;
    return p;
  }, [n]);
  useEffect(() => () => { pts.geometry.dispose(); pts.material.dispose(); }, [pts]);
  useFrame((_, dt) => {
    const s = epoch.current, last = c.times_s.length - 1, step = Math.min(dt, 0.1);
    s.k = Math.min(s.k, last);
    if (playing || !still) s.tau += step * SPEED;
    if (playing) {
      const gap = c.times_s[Math.min(last, s.k + 1)] - c.times_s[s.k];
      s.hold += step;
      if (gap < 0.6 * c.period_s ? s.tau >= gap : s.hold > 1.1) { s.tau = gap < 0.6 * c.period_s ? s.tau - gap : 0; s.hold = 0; s.k = s.k >= last ? 0 : s.k + 1; if (s.k === 0) s.tau = 0; }
    }
    const f = c.fragments, at = pts.geometry.getAttribute("position") as THREE.BufferAttribute;
    for (let j = 0; j < n; j++) {
      const a = f.a[s.k][j];
      if (a == null) { at.setXYZ(j, 0, 0, 0); continue; } // came down: hidden inside the Earth
      at.setXYZ(j, ...eciToScene(position(a, f.e[s.k][j]!, f.i[j], f.raan[s.k][j]!, f.argp[s.k][j]!, f.M[s.k][j]!, s.tau)));
    }
    at.needsUpdate = true;
  });
  return <primitive object={pts} />;
}

export function CloudScene({ c, epoch, playing }: { c: Cloud; epoch: MutableRefObject<Epoch>; playing: boolean }) {
  const orbit = useMemo(() => Array.from({ length: 129 }, (_, k) => new THREE.Vector3(...eciToScene(position(6378.137 + c.params.altitude_km, 0, (c.params.inclination_deg * Math.PI) / 180, Math.PI / 6, 0, (k / 128) * 2 * Math.PI, 0)))), [c]);
  const orientation = useRef({ gmst: 0, sun: new THREE.Vector3(1, 0.35, 0.8) });
  return <Canvas dpr={[1, 1.5]} gl={{ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" }} camera={{ fov: 42, near: 0.01, far: 6000, position: [15, 7, 15] }} style={{ background: "#04070e" }}>
    <CosmicSky /><EnhancedEarth radius={6.371} segments={72} orientation={orientation} layers={{ atmosphere: true, clouds: true, lights: true }} />
    <Line points={orbit} color="#9fb4d8" lineWidth={1} transparent opacity={0.45} /><Fragments c={c} epoch={epoch} playing={playing} />
    <OrbitControls makeDefault enablePan={false} minDistance={7.5} maxDistance={70} />
  </Canvas>;
}
