// Cosmic background from measured data only: NASA's Milky Way layer (Gaia DR2) with its colours unchanged, and every
// Hipparcos star to magnitude 8 at its true place, with its measured brightness order and the colour of its temperature.
// Built by scripts/build-cosmos.py. In space stars do not twinkle, and at this scale they do not move.
import { useEffect, useRef, useState } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";

const RADIUS = 2500; // beyond every body in the views; the sky follows the camera, so it is never reached
const RECORD = 12;
/** Background brightness. drei's Environment also sets this value on the scene, so OrbitalScene passes it there too. */
export const COSMIC_INTENSITY = 0.22;

/** Decode stars.bin (layout in scripts/build-cosmos.py) into scene directions, display sizes and colours. */
export function decodeStars(buf: ArrayBuffer): { position: Float32Array; size: Float32Array; color: Float32Array } {
  const v = new DataView(buf), n = Math.floor(buf.byteLength / RECORD);
  const position = new Float32Array(3 * n), color = new Float32Array(3 * n), size = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const o = i * RECORD, x = v.getInt16(o, true), y = v.getInt16(o + 2, true), z = v.getInt16(o + 4, true), k = 1 / (Math.hypot(x, y, z) || 1);
    position.set([x * k, z * k, -y * k], 3 * i); // ECI -> scene axes
    const mag = v.getUint8(o + 6) / 25 - 2;
    // A screen cannot show the true 1:6000 range: brightness follows the square root of the light, and stars too bright for that grow instead.
    const light = Math.min(1, 7 * 10 ** (-0.2 * mag));
    size[i] = 2.1 + 1.2 * Math.max(0, 4 - mag);
    for (let c = 0; c < 3; c++) color[3 * i + c] = (v.getUint8(o + 7 + c) / 255) * light;
  }
  return { position, size, color };
}

const VS = /* glsl */ `
attribute float size; attribute vec3 color; uniform float px; varying vec3 vC; varying float vS;
void main(){ vC = color; vS = size;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  gl_PointSize = max(size * px, 1.5);
  #include <logdepthbuf_vertex>
}`.replace("attribute float", "#include <common>\n#include <logdepthbuf_pars_vertex>\nattribute float");
const FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
varying vec3 vC; varying float vS;
void main(){
  #include <logdepthbuf_fragment>
  vec2 p = gl_PointCoord * 2.0 - 1.0; float r2 = dot(p, p);
  if (r2 > 1.0) discard;
  gl_FragColor = vec4(vC * exp(-r2 * (1.2 + vS * 0.35)), 1.0);
}`;

export function CosmicSky() {
  const { scene, gl } = useThree();
  const group = useRef<THREE.Group>(null);
  const [stars, setStars] = useState<THREE.Points | null>(null);
  useEffect(() => {
    let alive = true, tex: THREE.Texture | null = null, points: THREE.Points | null = null;
    const before = scene.backgroundIntensity;
    new THREE.TextureLoader().load("/assets/cosmos/milkyway_4k.jpg", (t) => {
      if (!alive) return t.dispose();
      t.mapping = THREE.EquirectangularReflectionMapping; t.colorSpace = THREE.SRGBColorSpace;
      tex = t; scene.background = t; scene.backgroundIntensity = COSMIC_INTENSITY;
    });
    fetch("/assets/cosmos/stars.bin").then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(`HTTP ${r.status}`)))).then((b) => {
      if (!alive) return;
      const d = decodeStars(b), g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(d.position, 3));
      g.setAttribute("size", new THREE.BufferAttribute(d.size, 1));
      g.setAttribute("color", new THREE.BufferAttribute(d.color, 3));
      points = new THREE.Points(g, new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: FS, uniforms: { px: { value: gl.getPixelRatio() } },
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
      points.frustumCulled = false; points.renderOrder = -20; points.scale.setScalar(RADIUS);
      setStars(points);
    }).catch((e) => console.warn("star list unavailable:", (e as Error).message)); // the Milky Way still shows
    return () => {
      alive = false;
      if (scene.background === tex) { scene.background = null; scene.backgroundIntensity = before; }
      tex?.dispose(); points?.geometry.dispose(); (points?.material as THREE.Material | undefined)?.dispose();
      setStars(null);
    };
  }, [scene, gl]);
  useFrame(({ camera }) => {
    // world position of the camera, whatever group this is mounted in
    const g = group.current;
    if (g?.parent) g.position.copy(g.parent.worldToLocal(camera.getWorldPosition(g.position)));
  });
  return <group ref={group}>{stars && <primitive object={stars} />}</group>;
}
