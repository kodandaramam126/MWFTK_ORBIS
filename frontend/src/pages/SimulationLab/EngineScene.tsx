// Inside the plasma engine. The metal is the Blender cutaway; the particles follow the engine's physics in slow motion: neutral xenon
// drifts out of the anode, circling electrons knock an electron off it, and the voltage throws the ion out. Counts and speeds are scaled.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { OrbitLight } from "./SpacecraftScene";
import { Plume, type PlumeLook } from "./Plume";

const URL = "/assets/models/hall-cutaway.glb", K = 20; // shown twenty times larger
const PLUME: PlumeLook = { r0: 0.05 * K, reach: 0.34 * K, spread: 0.24, ring: 0.85, core: "#aebcff", edge: "#4a5cff", power: 0.17, flicker: 0.03 };
export const ENGINE_PARTS: { id: string; name: string; at: [number, number, number]; text: string }[] = [
  { id: "anode", name: "Anode and gas inlet", at: [0.0425, 0.008, 0.004], text: "Lets xenon gas in evenly, and is kept at a high positive voltage." },
  { id: "channel", name: "Ceramic channel", at: [0.0535, 0.024, 0.0], text: "A ring of boron nitride that survives the plasma. Its dark edge is slowly worn away by ions: that ends the engine's life." },
  { id: "coil", name: "Magnet coils", at: [0.0185, 0.018, 0.0], text: "Copper windings make a magnetic field across the channel, about 300 times the Earth's." },
  { id: "magnet", name: "Iron poles", at: [0.066, 0.0475, -0.03], text: "Guide the magnetic field so that it is strongest at the exit." },
  { id: "cathode", name: "Hollow cathode", at: [0, 0.055, -0.115], text: "Gives off electrons: some keep the plasma alive, the rest neutralise the beam." },
];

/** Mean radius 42.5 mm, channel 35-50 mm wide, exit at 46 mm: the geometry of the Blender model. */
function Particles({ run, speed, heavy }: { run: MutableRefObject<number>; speed: number; heavy: number }) {
  const N = { gas: 500, ion: 1100, e: 620, beam: 260 }, total = N.gas + N.ion + N.e + N.beam;
  const s = useMemo(() => {
    const kind = new Uint8Array(total), t = new Float32Array(total), life = new Float32Array(total), a = new Float32Array(total), r = new Float32Array(total), tilt = new Float32Array(total), turn = new Float32Array(total), g = new THREE.BufferGeometry(), color = new Float32Array(total * 3), size = new Float32Array(total);
    for (let i = 0; i < total; i++) {
      kind[i] = i < N.gas ? 0 : i < N.gas + N.ion ? 1 : i < N.gas + N.ion + N.e ? 2 : 3;
      a[i] = Math.random() * 2 * Math.PI; r[i] = 0.0425 + (Math.random() - 0.5) * 0.0115; t[i] = Math.random(); life[i] = [2.6, 1, 2.2, 1.9][kind[i]] * (0.75 + 0.5 * Math.random());
      tilt[i] = ((Math.random() + Math.random() + Math.random()) / 1.5 - 1) * 0.36; turn[i] = Math.random() * 2 * Math.PI; // about 20 deg half-angle
      color.set([[0.62, 0.72, 0.78], [0.62, 0.58, 1], [0.35, 0.95, 1], [0.35, 0.95, 1]][kind[i]], 3 * i); size[i] = [2.6, 3.4, 2.1, 1.8][kind[i]];
    }
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(total * 3), 3)); g.setAttribute("color", new THREE.BufferAttribute(color, 3)); g.setAttribute("size", new THREE.BufferAttribute(size, 1));
    const m = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { px: { value: 1 }, on: { value: 0 } },
      vertexShader: "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute float size; attribute vec3 color; uniform float px; varying vec3 vC; void main(){ vC=color; vec4 q=modelViewMatrix*vec4(position,1.); gl_Position=projectionMatrix*q; gl_PointSize=clamp(size*px*5.5/-q.z,1.,9.*px);\n#include <logdepthbuf_vertex>\n}",
      fragmentShader: "#include <common>\n#include <logdepthbuf_pars_fragment>\nuniform float on; varying vec3 vC; void main(){\n#include <logdepthbuf_fragment>\nfloat d=length(gl_PointCoord-.5)*2.; if(d>1.) discard; gl_FragColor=vec4(vC*exp(-d*d*2.6)*1.25*on,1.); }" });
    const p = new THREE.Points(g, m); p.frustumCulled = false; p.renderOrder = 15;
    return { kind, t, life, a, r, tilt, turn, p, m };
  }, [total]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { s.p.geometry.dispose(); s.m.dispose(); }, [s]);
  const slow = useMemo(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false, []);
  useFrame(({ gl }, raw) => {
    const dt = slow ? 0 : Math.min(raw, 0.05), pos = s.p.geometry.getAttribute("position") as THREE.BufferAttribute, out = pos.array as Float32Array;
    s.m.uniforms.px.value = gl.getPixelRatio(); s.m.uniforms.on.value = run.current;
    for (let i = 0; i < s.kind.length; i++) {
      const k = s.kind[i]; let y = 0, r = s.r[i], a = s.a[i];
      s.t[i] += (dt / s.life[i]) * (k === 1 ? speed : 1);
      if (s.t[i] >= 1) { s.t[i] -= 1; s.a[i] = a = Math.random() * 2 * Math.PI; }
      const t = s.t[i];
      if (k === 0) { y = 0.012 + 0.026 * t; r += 0.0015 * Math.sin(9 * t + s.turn[i]); }
      else if (k === 1) { // accelerated along the last centimetre, then straight on
        const u = t * 1.0, z = 0.31 * u * u * (1.6 - 0.6 * u); y = 0.036 + z; const far = Math.max(0, y - 0.046); r += far * Math.tan(s.tilt[i]); }
      else if (k === 2) { a += t * 11 + performance.now() / 1000 * (slow ? 0 : 2.4) * (0.7 + 0.6 * ((i % 7) / 7)) * heavy; y = 0.037 + 0.009 * Math.sin(s.turn[i] + 5 * t) * 0.8; r += 0.0022 * Math.sin(60 * t + s.turn[i]); s.t[i] = s.t[i] % 1; }
      else { // from the cathode: a third to the channel, the rest out with the ions
        const sx = 0, sy = 0.064, sz = -0.108, inward = i % 3 === 0, aa = s.turn[i], ex = inward ? 0.0425 * Math.cos(aa) : 0.06 * Math.cos(aa) * (1 + t), ey = inward ? 0.046 : 0.10 + 0.24 * t, ez = inward ? 0.0425 * Math.sin(aa) : 0.06 * Math.sin(aa) * (1 + t), u = 1 - (1 - t) ** 1.6;
        out.set([(sx + (ex - sx) * u) * K, (sy + (ey - sy) * u + 0.018 * Math.sin(Math.PI * u)) * K, (sz + (ez - sz) * u) * K], 3 * i); continue; }
      out[3 * i] = r * Math.cos(a) * K; out[3 * i + 1] = y * K; out[3 * i + 2] = r * Math.sin(a) * K;
    }
    pos.needsUpdate = true;
  });
  return <primitive object={s.p} />;
}

function Engine({ on, power, speed, heavy, chosen, nodes }: { on: boolean; power: number; speed: number; heavy: number; chosen: string | null; nodes: MutableRefObject<Record<string, HTMLElement | null>> }) {
  const { scene } = useGLTF(URL), run = useRef(0), glow = useRef(0), { camera, size } = useThree(), p = useMemo(() => new THREE.Vector3(), []);
  const model = useMemo(() => { const g = scene.clone(true); g.scale.setScalar(K); const m: { mat: THREE.MeshStandardMaterial; id: string }[] = []; g.traverse((o) => { if (o instanceof THREE.Mesh) { o.material = (o.material as THREE.MeshStandardMaterial).clone(); o.castShadow = o.receiveShadow = true; let q: THREE.Object3D | null = o; while (q && ((q as THREE.Mesh).isMesh || !q.name.startsWith("engine_"))) q = q.parent; m.push({ mat: o.material, id: q?.name.slice(7) ?? "" }); } }); g.position.set(0, 0, 0); g.traverse((o) => { if (o.name === "HALL_ENGINE") o.position.set(0, 0, 0); }); return { g, m }; }, [scene]);
  useEffect(() => () => model.m.forEach((x) => x.mat.dispose()), [model]);
  useFrame((_, dt) => {
    const to = on ? 1 : 0; run.current += (to - run.current) * (1 - Math.exp(-3 * dt)); glow.current = run.current * (0.35 + 0.65 * power);
    for (const x of model.m) { x.mat.emissive.set(x.id === chosen ? "#7a68ff" : x.id === "anode" ? "#ff6a2a" : "#000"); x.mat.emissiveIntensity = x.id === chosen ? 0.4 : x.id === "anode" ? 0.25 * run.current : 0; }
    for (const q of ENGINE_PARTS) {
      const el = nodes.current[q.id]; if (!el) continue;
      p.set(...q.at).multiplyScalar(K).project(camera);
      el.style.visibility = p.z < 1 ? "visible" : "hidden"; el.style.transform = `translate(${(((p.x + 1) / 2) * size.width).toFixed(1)}px, ${(((1 - p.y) / 2) * size.height).toFixed(1)}px)`; el.classList.toggle("left", p.x > 0.45);
    }
  });
  return <><primitive object={model.g} /><Particles run={run} speed={speed} heavy={heavy} /><group position={[0, 0.0475 * K, 0]} rotation={[Math.PI, 0, 0]}><Plume look={PLUME} level={glow} /></group><pointLight position={[0, 1.7, 0]} color="#8b8dff" intensity={on ? 5 : 0} distance={8} /></>;
}

export function EngineScene(props: { on: boolean; power: number; speed: number; heavy: number; chosen: string | null; nodes: MutableRefObject<Record<string, HTMLElement | null>> }) {
  return <Canvas shadows dpr={[1, 1.75]} gl={{ antialias: true, logarithmicDepthBuffer: true, alpha: true, powerPreference: "high-performance" }} camera={{ fov: 36, near: 0.02, far: 200, position: [3.0, 3.9, 4.6] }} style={{ background: "radial-gradient(ellipse at 50% 40%, #111830 0%, #05070d 70%)" }}
    onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; gl.setClearColor(0x000000, 0); }}>
    <OrbitLight sun={[5, 8, 6]} /><Suspense fallback={null}><Engine {...props} /></Suspense>
    <OrbitControls makeDefault enablePan={false} target={[0, 1.05, 0]} minDistance={2.6} maxDistance={16} enableDamping />
  </Canvas>;
}
useGLTF.preload(URL);
