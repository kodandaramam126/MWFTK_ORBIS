// Phase 11 Earth: NASA day/night maps, cloud layer with shadows, sun glint, and a single-scattering atmosphere.
// Visual approximation only: these scale heights and coefficients must never be used for density or drag.
// All shader positions are in Earth radii relative to the Earth's centre, so the same code serves every scene scale.
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { useOptionalTexture } from "../Earth";

export interface EarthLayers { atmosphere: boolean; clouds: boolean; lights: boolean }

// Sea-level coefficients (Bruneton & Neyret 2008; ozone after Bruneton 2017) times the Earth's radius (6371 km).
const ATMOSPHERE = /* glsl */ `
const float R_TOP = 1.0157;               // 100 km
const float H_R = 8.0 / 6371.0, H_M = 1.2 / 6371.0;
const vec3 B_R = vec3(36.96, 86.38, 210.9);
const float B_M = 25.46, B_MX = 28.28;    // Mie scattering, extinction
const vec3 B_O = vec3(4.14, 11.98, 0.54);
const float SUN_E = 4.2;                  // display exposure, not W/m2
// Schueler's approximation of the Chapman function (relative column along the ray to the Sun)
float chapman(float X, float h, float mu){
  float c = sqrt(X + h);
  if (mu >= 0.0) return c / (c * mu + 1.0) * exp(-h);
  float x0 = sqrt(max(0.0, 1.0 - mu * mu)) * (X + h);
  return 2.0 * sqrt(x0) * exp(min(X - x0, 40.0)) - c / (1.0 - c * mu) * exp(-h);
}
vec3 sunTransmittance(float r, float mu){
  float h = max(r - 1.0, 0.0);
  vec3 tau = B_R * H_R * chapman(1.0 / H_R, h / H_R, mu) + B_MX * H_M * chapman(1.0 / H_M, h / H_M, mu)
           + B_O * (15.0 / 6371.0) * min(1.0 / (max(mu, 0.0) + 0.06), 14.0) * smoothstep(40.0 / 6371.0, 20.0 / 6371.0, h);
  float q = r * sqrt(max(0.0, 1.0 - mu * mu));
  float lit = mu >= 0.0 ? 1.0 : smoothstep(0.9985, 1.0005, q); // the solid Earth blocks the Sun
  return exp(-tau) * lit;
}`;

const VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
uniform float invR; varying vec3 vP; varying vec3 vL; varying vec2 vUv;
void main(){
  vUv = uv; vL = position;
  vP = mat3(modelMatrix) * position * invR;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  #include <logdepthbuf_vertex>
}`;
const FS_HEAD = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 sunDir; uniform vec3 cam; varying vec3 vP; varying vec3 vL; varying vec2 vUv;
${ATMOSPHERE}`;
const FS_TAIL = /* glsl */ `
  #include <tonemapping_fragment>
  #include <colorspace_fragment>`;

const SURFACE_FS = /* glsl */ `${FS_HEAD}
uniform sampler2D dayMap, nightMap, cloudMap; uniform float hasDay, hasNight, hasClouds; uniform vec3 sunLocal;
vec2 toUv(vec3 p){ return vec2(atan(p.z, -p.x) / (2.0 * PI), asin(clamp(p.y, -1.0, 1.0)) / PI + 0.5); }
void main(){
  #include <logdepthbuf_fragment>
  vec3 n = normalize(vP), v = normalize(cam - vP);
  float mu = dot(n, sunDir), day = max(mu, 0.0);
  vec3 albedo = hasDay > 0.5 ? texture2D(dayMap, vUv).rgb : vec3(0.02, 0.05, 0.11);
  float ocean = hasDay > 0.5 ? smoothstep(0.02, 0.0, albedo.g - albedo.b * 0.75) : 1.0;
  // the map tints the sea floor by depth; from orbit deep water is a dark blue, so most of that tint is removed
  albedo = mix(albedo, vec3(0.010, 0.030, 0.072) + 0.16 * albedo, ocean * 0.85);
  vec3 T = sunTransmittance(1.0, mu);
  float shade = 1.0;
  if (hasClouds > 0.5 && mu > 0.02) { // cloud shadow: where the ray to the Sun crosses the 8 km cloud layer
    vec3 q = normalize(normalize(vL) + sunLocal * min(8.0 / 6371.0 / max(mu, 0.08), 0.02));
    vec2 cuv = toUv(q);
    shade = 1.0 - 0.55 * textureLod(cloudMap, cuv, 1.0).r;
  }
  vec3 direct = T * day * shade;
  vec3 skylight = vec3(0.35, 0.55, 1.0) * 0.07 * smoothstep(-0.12, 0.35, mu);
  vec3 col = albedo * (direct + skylight) * SUN_E / PI * 1.55;
  // sun glint on water: GGX lobe with an average sea roughness
  vec3 h = normalize(sunDir + v);
  float nh = max(dot(n, h), 0.0), nv = max(dot(n, v), 0.05), a2 = 0.0144;
  float D = a2 / (PI * pow(nh * nh * (a2 - 1.0) + 1.0, 2.0));
  float F = 0.02 + 0.98 * pow(1.0 - max(dot(v, h), 0.0), 5.0);
  col += min(D * F / (4.0 * nv), 3.0) * ocean * T * shade * step(0.0, mu) * SUN_E * 0.22;
  if (hasNight > 0.5) { // city lights only once the Sun is well below the horizon; the map's dark tint is removed
    vec3 c = texture2D(nightMap, vUv).rgb;
    float lum = dot(c, vec3(0.3, 0.5, 0.2));
    col += c * smoothstep(0.035, 0.2, lum) * 1.7 * smoothstep(0.02, -0.14, mu);
  }
  gl_FragColor = vec4(col, 1.0);${FS_TAIL}
}`;

const CLOUD_FS = /* glsl */ `${FS_HEAD}
uniform sampler2D cloudMap;
void main(){
  #include <logdepthbuf_fragment>
  float mu = dot(normalize(vP), sunDir);
  float c = texture2D(cloudMap, vUv).r;
  vec3 col = (sunTransmittance(1.0 + 8.0 / 6371.0, mu) * max(mu, 0.0) + vec3(0.35, 0.55, 1.0) * 0.06 * smoothstep(-0.12, 0.35, mu)) * 0.78 * SUN_E / PI * 1.15;
  gl_FragColor = vec4(col, smoothstep(0.03, 0.72, c) * 0.95);${FS_TAIL}
}`;

const AIR_FS = /* glsl */ `${FS_HEAD}
const int STEPS = 14;
void main(){
  #include <logdepthbuf_fragment>
  vec3 d = normalize(vP - cam);
  float b = dot(vP, d);
  vec3 p0 = vP - d * b;                      // point of the ray closest to the Earth's centre (stable from any distance)
  float h2 = dot(p0, p0);
  if (h2 >= R_TOP * R_TOP) discard;
  float s1 = sqrt(R_TOP * R_TOP - h2);
  float s0 = max(-s1, dot(cam - p0, d));
  if (h2 < 1.0) s1 = -sqrt(1.0 - h2);        // ends at the ground
  float ds = (s1 - s0) / float(STEPS);
  if (ds <= 0.0) discard;
  float odR = 0.0, odM = 0.0, odO = 0.0;
  vec3 sumR = vec3(0.0), sumM = vec3(0.0);
  for (int i = 0; i < STEPS; i++) {
    vec3 p = p0 + d * (s0 + (float(i) + 0.5) * ds);
    float r = length(p), alt = max(r - 1.0, 0.0);
    float dR = exp(-alt / H_R) * ds, dM = exp(-alt / H_M) * ds;
    float dO = max(0.0, 1.0 - abs(alt - 25.0 / 6371.0) * 6371.0 / 15.0) * ds;
    vec3 T = exp(-(B_R * (odR + 0.5 * dR) + B_MX * (odM + 0.5 * dM) + B_O * (odO + 0.5 * dO))) * sunTransmittance(r, dot(p, sunDir) / r);
    sumR += T * dR; sumM += T * dM;
    odR += dR; odM += dM; odO += dO;
  }
  float nu = dot(d, sunDir), g = 0.76;
  float phR = 3.0 / (16.0 * PI) * (1.0 + nu * nu);
  float phM = 3.0 / (8.0 * PI) * (1.0 - g * g) * (1.0 + nu * nu) / ((2.0 + g * g) * pow(1.0 + g * g - 2.0 * g * nu, 1.5));
  vec3 L = (sumR * B_R * phR + sumM * B_M * phM) * SUN_E * 1.25;
  float a = 1.0 - dot(exp(-(B_R * odR + B_MX * odM + B_O * odO)), vec3(1.0 / 3.0));
  gl_FragColor = vec4(L, h2 < 1.0 ? a * 0.75 : a);${FS_TAIL}
}`;

/** The Earth at `radius` scene units, centred on its parent. `orientation` is shared with the rest of the scene. */
export function EnhancedEarth({ radius, segments, orientation, layers }: {
  radius: number; segments: number; layers: EarthLayers; orientation: MutableRefObject<{ gmst: number; sun: THREE.Vector3 }>;
}) {
  const day = useOptionalTexture("/assets/earth/day.jpg");
  const night = useOptionalTexture("/assets/earth/night.jpg");
  const clouds = useOptionalTexture("/assets/earth/clouds_sss_4k.jpg");
  const spin = useRef<THREE.Group>(null);
  const built = useMemo(() => {
    const shared = { sunDir: { value: new THREE.Vector3(1, 0, 0) }, cam: { value: new THREE.Vector3(0, 0, 10) }, invR: { value: 1 } };
    const tex = () => ({ value: null as THREE.Texture | null });
    const cloudMap = tex();
    const u = { ...shared, dayMap: tex(), nightMap: tex(), cloudMap, hasDay: { value: 0 }, hasNight: { value: 0 }, hasClouds: { value: 0 }, sunLocal: { value: new THREE.Vector3() } };
    const surface = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: SURFACE_FS, uniforms: u });
    const cloud = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: CLOUD_FS, uniforms: { ...shared, cloudMap }, transparent: true, depthWrite: false });
    const air = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: AIR_FS, uniforms: shared, transparent: true, depthWrite: false,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor });
    const centre = new THREE.Vector3();
    // exact at draw time: the floating origin moves after React's frame callbacks
    const before = function (this: THREE.Object3D, _r: unknown, _s: unknown, camera: THREE.Camera) {
      const k = 1 / this.parent!.matrixWorld.getMaxScaleOnAxis();
      shared.invR.value = k;
      shared.cam.value.setFromMatrixPosition(camera.matrixWorld).sub(centre.setFromMatrixPosition(this.matrixWorld)).multiplyScalar(k);
      air.side = shared.cam.value.lengthSq() < 1.022 ** 2 ? THREE.BackSide : THREE.FrontSide;
    };
    return { shared, u, surface, cloud, air, before, inverse: new THREE.Quaternion() };
  }, []);
  useEffect(() => () => { built.surface.dispose(); built.cloud.dispose(); built.air.dispose(); }, [built]);
  useEffect(() => {
    const { u } = built;
    u.dayMap.value = day; u.hasDay.value = day ? 1 : 0;
    u.nightMap.value = night; u.hasNight.value = night && layers.lights ? 1 : 0;
    if (clouds) clouds.wrapS = THREE.RepeatWrapping;
    u.cloudMap.value = clouds; u.hasClouds.value = clouds && layers.clouds ? 1 : 0;
  }, [built, day, night, clouds, layers.lights, layers.clouds]);
  useFrame(() => {
    const o = orientation.current;
    built.shared.sunDir.value.copy(o.sun).normalize();
    if (!spin.current) return;
    spin.current.rotation.y = o.gmst;
    built.u.sunLocal.value.copy(built.shared.sunDir.value).applyQuaternion(spin.current.getWorldQuaternion(built.inverse).invert());
  });
  const args: [number, number, number] = [1, segments, segments / 2];
  return (
    <group scale={radius}>
      <group ref={spin}>
        <mesh material={built.surface} onBeforeRender={built.before}><sphereGeometry args={args} /></mesh>
        {layers.clouds && clouds && <mesh material={built.cloud} scale={1 + 8 / 6371} renderOrder={-3}><sphereGeometry args={args} /></mesh>}
      </group>
      {layers.atmosphere && <mesh material={built.air} scale={1.022} renderOrder={-2}><sphereGeometry args={args} /></mesh>}
    </group>
  );
}
