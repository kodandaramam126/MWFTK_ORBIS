// The sky behind the laboratory's spacecraft, and the lens they are seen through.
// Sky: measured stars (Hipparcos) and Milky Way (NASA, Gaia) at their true places for one date. It turns as the spacecraft flies
// around the Earth. The faint noise of the photograph is removed by averaging, and the sky between the stars is kept black.
// Zoom: a lens. It enlarges everything on screen together, so spacecraft, Earth and stars stay in proportion.
import { useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { decodeStars } from "../../rendering/CosmicSky";
import { gmst } from "../../simulation/environment/timeline";

/** The day the lab's launches are drawn for: 26 January 2027, 12:45 in India. */
export const LAUNCH_DAY = Date.UTC(2027, 0, 26, 7, 15) / 1000;
const Y = new THREE.Vector3(0, 1, 0);

/** Direction of the Sun at a Unix time, in scene axes (Y = north). Low-precision formula of the Astronomical Almanac, good to 0.01 degrees. */
export function sunAt(unix: number, out = new THREE.Vector3()) {
  const n = unix / 86400 + 2440587.5 - 2451545, r = Math.PI / 180, g = (357.528 + 0.9856003 * n) * r, l = (280.46 + 0.9856474 * n + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * r, e = (23.439 - 4e-7 * n) * r;
  return out.set(Math.cos(l), Math.sin(e) * Math.sin(l), -Math.cos(e) * Math.sin(l));
}
/** Turns the sky into the scene. earth: how the Earth itself is turned in the scene. */
export function skyTurn(earth: THREE.Quaternion, unix: number, out = new THREE.Quaternion()) { return out.setFromAxisAngle(Y, -gmst(unix)).premultiply(earth); }

const DOME_VS = "varying vec3 d; void main(){ d=position; vec4 p=projectionMatrix*mat4(mat3(modelViewMatrix))*vec4(position,1.); gl_Position=p.xyww; }";
const DOME_FS = /* glsl */ `
uniform sampler2D map; uniform float show; varying vec3 d;
vec4 w(float a){ return vec4(a*(a*(-a+3.)-3.)+1., a*a*(3.*a-6.)+4., a*(a*(-3.*a+3.)+3.)+1., a*a*a)/6.; }
vec3 smoothMap(vec2 uv, float lod){ // cubic filter: no visible pixels, however far the lens zooms in
  vec2 n=vec2(textureSize(map,int(lod))), q=uv*n-.5, f=fract(q); q-=f; vec4 a=w(f.x), b=w(f.y);
  vec2 s=vec2(a.x+a.y,a.z+a.w), t=vec2(b.x+b.y,b.z+b.w), x=q.x+vec2(-.5+a.y/s.x,1.5+a.w/s.y), y=q.y+vec2(-.5+b.y/t.x,1.5+b.w/t.y);
  return (textureLod(map,vec2(x.x,y.x)/n,lod).rgb*s.x+textureLod(map,vec2(x.y,y.x)/n,lod).rgb*s.y)*t.x+(textureLod(map,vec2(x.x,y.y)/n,lod).rgb*s.x+textureLod(map,vec2(x.y,y.y)/n,lod).rgb*s.y)*t.y; }
void main(){
  vec3 v=normalize(d); vec2 uv=vec2(atan(v.z,v.x)/6.2831853+.5, asin(clamp(v.y,-1.,1.))/3.1415927+.5);
  vec3 wide=smoothMap(uv,3.), fine=smoothMap(uv,1.); float l=dot(wide,vec3(.3,.55,.15));
  vec3 c=mix(wide,fine,smoothstep(.05,.2,l)); // fine detail only where the Milky Way is bright enough to have any
  c=max(c-.016,0.)*smoothstep(.012,.13,l)*.42;
  gl_FragColor=vec4(c*show,1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
  gl_FragColor.rgb+=(fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-.5)/255.; // against banding, below what the eye sees
}`;
const STAR_VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
attribute float size; attribute vec3 color; uniform float px, lens; varying vec3 vC; varying float vS;
void main(){ float l=max(color.r,max(color.g,color.b)); vC=color*min(1./max(l,.001),pow(lens,.7)); vS=size;
  gl_Position=projectionMatrix*mat4(mat3(modelViewMatrix))*vec4(position,1.); gl_Position.z=gl_Position.w*.99999; gl_PointSize=max(size*px*(1.+.12*log2(max(lens,1.))),1.6);
}`;
const STAR_FS = /* glsl */ `
uniform float show; varying vec3 vC; varying float vS;
void main(){ vec2 p=gl_PointCoord*2.-1.; float r=dot(p,p); if(r>1.) discard; gl_FragColor=vec4(vC*show*exp(-r*(1.6+vS*.4)),1.); }`;

/** turn: rotation of the sky, read every frame. show: 0 (daylight) to 1 (space). */
export function DeepSky({ turn, show }: { turn: MutableRefObject<THREE.Quaternion>; show?: MutableRefObject<number> }) {
  const { gl } = useThree(), ref = useRef<THREE.Group>(null), [stars, setStars] = useState<THREE.Points | null>(null);
  const dome = useMemo(() => new THREE.ShaderMaterial({ vertexShader: DOME_VS, fragmentShader: DOME_FS, side: THREE.BackSide, depthWrite: false, depthTest: false, uniforms: { map: { value: null }, show: { value: 0 } } }), []);
  const point = useMemo(() => new THREE.ShaderMaterial({ vertexShader: STAR_VS, fragmentShader: STAR_FS, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { px: { value: gl.getPixelRatio() }, lens: { value: 1 }, show: { value: 1 } } }), [gl]);
  const loaded = useRef(0);
  useEffect(() => {
    let on = true, tex: THREE.Texture | null = null, geo: THREE.BufferGeometry | null = null;
    new THREE.TextureLoader().load("/assets/cosmos/milkyway_4k.jpg", (t) => { if (!on) return t.dispose(); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = THREE.RepeatWrapping; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; tex = t; dome.uniforms.map.value = t; loaded.current = 1; });
    fetch("/assets/cosmos/stars.bin").then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(`HTTP ${r.status}`)))).then((b) => { if (!on) return; const d = decodeStars(b); geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.BufferAttribute(d.position, 3)); geo.setAttribute("size", new THREE.BufferAttribute(d.size, 1)); geo.setAttribute("color", new THREE.BufferAttribute(d.color, 3)); const p = new THREE.Points(geo, point); p.frustumCulled = false; p.renderOrder = -39; setStars(p); }).catch((e) => console.warn("star list unavailable:", (e as Error).message));
    return () => { on = false; tex?.dispose(); geo?.dispose(); setStars(null); };
  }, [dome, point]);
  useEffect(() => () => { dome.dispose(); point.dispose(); }, [dome, point]);
  useFrame(({ camera }) => { const s = show ? show.current : 1; ref.current!.quaternion.copy(turn.current); ref.current!.visible = s > 0.002; dome.uniforms.show.value = s * loaded.current; point.uniforms.show.value = s; point.uniforms.lens.value = (camera as THREE.PerspectiveCamera).zoom; });
  return <group ref={ref}><mesh material={dome} renderOrder={-40} frustumCulled={false}><sphereGeometry args={[1, 64, 48]} /></mesh>{stars && <primitive object={stars} />}</group>;
}

/** The same sky for scenes that are drawn in fixed star directions already. */
export function StillSky() { const turn = useRef(new THREE.Quaternion()); return <DeepSky turn={turn} />; }

export const NEAREST = 12, WIDEST = 0.5;
/** Magnification: where it is going. 1 = normal. */
export type Zoom = MutableRefObject<number>;
export const useZoom = (): Zoom => useRef(1);
const limit = (z: number) => Math.min(NEAREST, Math.max(WIDEST, z));

/** Wheel and pinch change the lens of the camera, not its place. Needs OrbitControls with enableZoom={false}. */
export function Lens({ zoom }: { zoom: Zoom }) {
  const { gl } = useThree();
  useEffect(() => {
    const el = gl.domElement, fingers = new Map<number, [number, number]>(); let gap = 0;
    const span = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };
    const wheel = (e: WheelEvent) => { e.preventDefault(); const d = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY; zoom.current = limit(zoom.current * Math.exp(-THREE.MathUtils.clamp(d, -240, 240) * (e.ctrlKey ? 0.01 : 0.0016))); };
    const down = (e: PointerEvent) => { if (e.pointerType !== "touch") return; fingers.set(e.pointerId, [e.clientX, e.clientY]); if (fingers.size === 2) gap = span(); };
    const move = (e: PointerEvent) => { if (!fingers.has(e.pointerId)) return; fingers.set(e.pointerId, [e.clientX, e.clientY]); if (fingers.size === 2) { const n = span(); if (gap > 0) zoom.current = limit((zoom.current * n) / gap); gap = n; } };
    const up = (e: PointerEvent) => { fingers.delete(e.pointerId); gap = 0; };
    el.addEventListener("wheel", wheel, { passive: false }); el.addEventListener("pointerdown", down); window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
    return () => { el.removeEventListener("wheel", wheel); el.removeEventListener("pointerdown", down); window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up); };
  }, [gl, zoom]);
  useFrame(({ camera, controls }, dt) => { // a tall, narrow screen gets a wider lens, so that nothing is cut off at the sides
    const c = camera as THREE.PerspectiveCamera, to = Math.log(zoom.current * Math.min(1, c.aspect)), now = Math.log(c.zoom), next = Math.abs(to - now) < 1e-3 ? to : now + (to - now) * (1 - Math.exp(-11 * Math.min(dt, 0.05)));
    if (next !== now) { c.zoom = Math.exp(next); c.updateProjectionMatrix(); }
    if (controls) (controls as any).rotateSpeed = 1 / Math.max(1, c.zoom); // a strong lens needs a calm hand
  }, -2);
  return null;
}

/** Buttons for people without a wheel, and the current magnification. */
export function ZoomButtons({ zoom }: { zoom: Zoom }) {
  const [z, setZ] = useState(1);
  useEffect(() => { const id = setInterval(() => setZ(zoom.current), 150); return () => clearInterval(id); }, [zoom]);
  const by = (k: number) => { zoom.current = limit(k ? zoom.current * k : 1); setZ(zoom.current); };
  return <div className="lens" role="group" aria-label="Zoom"><button aria-label="Zoom out" disabled={z <= WIDEST * 1.001} onClick={() => by(1 / 1.4)}>−</button><button aria-label="Normal size" title="Back to normal size" onClick={() => by(0)}>{z < 9.95 ? z.toFixed(1) : z.toFixed(0)}×</button><button aria-label="Zoom in" disabled={z >= NEAREST * 0.999} onClick={() => by(1.4)}>+</button></div>;
}
