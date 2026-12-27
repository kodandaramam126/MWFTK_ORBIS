// Exhaust as a real volume: a ray is stepped through the plume and the glow is added up. Direction: local -Y (away from the engine).
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";

const VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vP;
void main(){ vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  #include <logdepthbuf_vertex>
}`;
const FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 cam, core, edge; uniform float power, time, r0, spread, reach, ring, flicker, box, tall;
varying vec3 vP;
float hash(vec3 p){ p = fract(p * 0.3183099 + .1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise(vec3 x){ vec3 i = floor(x), f = fract(x); f = f*f*(3.0-2.0*f);
  return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z); }
void main(){
  #include <logdepthbuf_fragment>
  vec3 d = normalize(vP - cam);
  // entry and exit of the box [-box, box] x [-reach, 0] x [-box, box]
  vec3 a = (vec3(-box, -tall, -box) - cam) / d, b = (vec3(box, 0.0, box) - cam) / d, lo = min(a, b), hi = max(a, b);
  float t0 = max(max(lo.x, lo.y), max(lo.z, 0.0)), t1 = min(hi.x, min(hi.y, hi.z));
  float wide = (r0 + spread * reach) * 1.9, A = dot(d.xz, d.xz), B = dot(cam.xz, d.xz), q = B * B - A * (dot(cam.xz, cam.xz) - wide * wide); // only the cylinder that holds the plume now
  if (q <= 0.0) discard;
  q = sqrt(q); t0 = max(t0, (-B - q) / max(A, 1e-6)); t1 = min(t1, (-B + q) / max(A, 1e-6));
  if (t1 <= t0) discard;
  const int N = 56; float dt = (t1 - t0) / float(N), sum = 0.0, hot = 0.0, j = 0.35 + 0.3 * hash(vec3(gl_FragCoord.xy, 1.0));
  for (int i = 0; i < N; i++) {
    vec3 p = cam + d * (t0 + (float(i) + j) * dt);
    float x = -p.y / reach; if (x > 1.0) continue; float rho = length(p.xz), w = r0 + spread * -p.y;
    float ringed = exp(-pow((rho - r0 * ring) / (r0 * 0.28 + spread * -p.y * 0.9), 2.0)), solid = exp(-pow(rho / w, 2.0) * 1.6);
    float s = mix(solid, ringed, ring > 0.0 ? exp(-x * 9.0) : 0.0) * pow(r0 / w, 1.35) * (1.0 - smoothstep(0.55, 1.0, x)) * smoothstep(0.0, 0.004, x);
    s *= 1.0 - flicker * noise(vec3(p.xz / r0 * 1.7, p.y / r0 * 0.9 + time * 34.0));
    sum += s * dt; hot += s * exp(-x * 7.0) * dt;
  }
  sum *= power / r0; hot *= power / r0;
  gl_FragColor = vec4(edge * sum + core * hot * hot * 0.55 + core * hot * 0.35, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export interface PlumeLook { r0: number; reach: number; spread: number; ring?: number; core: string; edge: string; flicker?: number; power?: number }
export const HALL_PLUME: PlumeLook = { r0: 0.05, reach: 1.7, spread: 0.24, ring: 0.85, core: "#aebcff", edge: "#4a5cff", power: 0.36, flicker: 0.05 };
export const CHEMICAL_PLUME: PlumeLook = { r0: 0.04, reach: 1.3, spread: 0.33, core: "#fff4e4", edge: "#b98f86", power: 0.42, flicker: 0.12 };

/** level: 0 off, 1 full; read every frame. now: optional changing length and width, at most those of `look`. */
export function Plume({ look, level, now }: { look: PlumeLook; level: MutableRefObject<number>; now?: MutableRefObject<{ reach: number; spread: number }> }) {
  const ref = useRef<THREE.Mesh>(null), box = look.r0 * 1.6 + look.spread * look.reach * 1.3;
  const mat = useMemo(() => new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: FS, transparent: true, depthWrite: false, side: THREE.BackSide, blending: THREE.AdditiveBlending,
    uniforms: { cam: { value: new THREE.Vector3() }, core: { value: new THREE.Color(look.core) }, edge: { value: new THREE.Color(look.edge) }, power: { value: 0 }, time: { value: 0 }, r0: { value: look.r0 }, spread: { value: look.spread }, reach: { value: look.reach }, ring: { value: look.ring ?? 0 }, flicker: { value: look.flicker ?? 0 }, box: { value: box }, tall: { value: look.reach } } }), [look, box]);
  useEffect(() => () => mat.dispose(), [mat]);
  useFrame(({ camera, clock }) => {
    if (!ref.current) return;
    ref.current.visible = level.current > 0.004;
    mat.uniforms.power.value = level.current * (look.power ?? 1); mat.uniforms.time.value = clock.elapsedTime % 60;
    if (now) { mat.uniforms.reach.value = now.current.reach; mat.uniforms.spread.value = now.current.spread; }
    ref.current.parent!.worldToLocal(camera.getWorldPosition(mat.uniforms.cam.value));
  });
  return <mesh ref={ref} material={mat} renderOrder={20} frustumCulled={false}><primitive object={useMemo(() => new THREE.BoxGeometry(2 * box, look.reach, 2 * box).translate(0, -look.reach / 2, 0), [box, look.reach])} attach="geometry" /></mesh>;
}
