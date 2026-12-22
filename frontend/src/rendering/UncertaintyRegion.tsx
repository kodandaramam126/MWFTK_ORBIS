// Translucent region around the selected object: where it probably is (95 % estimate), stretched along its path.
import { useEffect, useMemo, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { eciToScene, propagate } from "../simulation/orbit";
import { regionScale, regionStore, regionSurface, SEGMENTS, SIDES } from "../simulation/uncertainty";
import type { Vec3 } from "../types/mission";

const MIN_PX = 11; // half-width of the thin direction on screen

export function UncertaintyRegion({ selected, selState, root }: { selected: number | null; selState: () => { r: Vec3; v: Vec3 } | null; root: MutableRefObject<THREE.Group | null> }) {
  const built = useMemo(() => {
    const pos = new THREE.BufferAttribute(new Float32Array((SEGMENTS + 1) * SIDES * 3), 3).setUsage(THREE.DynamicDrawUsage);
    const faces: number[] = [], lines: number[] = [];
    for (let i = 0; i < SEGMENTS; i++) for (let j = 0; j < SIDES; j++) {
      const a = i * SIDES + j, b = i * SIDES + ((j + 1) % SIDES);
      faces.push(a, b, a + SIDES, b, b + SIDES, a + SIDES);
      if (j % 4 === 0) lines.push(a, a + SIDES);
      if (i % 8 === 0 && i) lines.push(a, b);
    }
    const surface = new THREE.BufferGeometry().setAttribute("position", pos).setIndex(faces), wire = new THREE.BufferGeometry().setAttribute("position", pos).setIndex(lines);
    const shell = new THREE.Mesh(surface, new THREE.MeshBasicMaterial({ color: "#ffb454", transparent: true, opacity: 0.13, side: THREE.DoubleSide, depthWrite: false, toneMapped: false }));
    const cage = new THREE.LineSegments(wire, new THREE.LineBasicMaterial({ color: "#ffd08a", transparent: true, opacity: 0.55, depthWrite: false, toneMapped: false }));
    const group = new THREE.Group();
    shell.frustumCulled = cage.frustumCulled = false; group.visible = false;
    group.add(shell, cage);
    return { group, shell, cage, pos };
  }, []);
  useEffect(() => () => { for (const o of [built.shell, built.cage]) { o.geometry.dispose(); (o.material as THREE.Material).dispose(); } }, [built]);
  useFrame(({ camera, size }) => {
    const { group, pos } = built, g = regionStore.region;
    let r: Vec3 | undefined, v: Vec3 | undefined;
    if (g && g.norad_id === selected) {
      const live = g.hours === 0 ? selState() : null; // "now" sits exactly on the drawn object; later times move on from the server's state
      if (live) ({ r, v } = live);
      else if (g.hours > 0) [r, v] = propagate(g.r_km, g.v_km_s, Math.min(120, (performance.now() - regionStore.loadedAt) / 1000));
    }
    group.visible = !!r;
    if (!g || !r || !v) return;
    group.position.set(...eciToScene(r));
    const depth = group.position.clone().add(root.current?.position ?? new THREE.Vector3()).distanceTo(camera.position);
    const unitsPerPx = (2 * depth * Math.tan(THREE.MathUtils.degToRad((camera as THREE.PerspectiveCamera).fov) / 2)) / size.height;
    regionStore.scale = regionScale(g.half_width_km, MIN_PX * unitsPerPx);
    regionSurface(r, v, g.half_width_km, regionStore.scale, pos.array as Float32Array);
    pos.needsUpdate = true;
  });
  return <primitive object={built.group} />;
}
