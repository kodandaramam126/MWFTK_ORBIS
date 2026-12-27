// The AEGIS-01 model for three.js: finds the named parts, unfolds the wings, and switches looks. Same file for the showroom and the launch.
import { useEffect, useMemo } from "react";
import { useGLTF } from "@react-three/drei";
import * as THREE from "three";

export const CRAFT_URL = "/assets/models/aegis-01.glb", MANTA_URL = "/assets/models/aegis-02.glb";
interface Fold { node: THREE.Object3D; axis: "x"; angle: number }
export interface Craft { root: THREE.Group; parts: Map<string, THREE.Object3D>; home: Map<string, THREE.Vector3>; explode: Map<string, THREE.Vector3>; folds: Fold[]; wings: THREE.Object3D[]; meshes: { mesh: THREE.Mesh; part: string; solid: THREE.MeshStandardMaterial }[] }

export function useCraft(url = CRAFT_URL): Craft {
  const { scene } = useGLTF(url);
  const craft = useMemo(() => {
    const root = scene.clone(true) as THREE.Group, c: Craft = { root, parts: new Map(), home: new Map(), explode: new Map(), folds: [], wings: [], meshes: [] };
    root.traverse((o) => {
      if (o.name === "AEGIS_02") o.position.set(0, 0, 0); // Blender keeps the models side by side
      if (o.name.startsWith("part_") && !(o as THREE.Mesh).isMesh) { const id = o.name.slice(5); c.parts.set(id, o); c.home.set(id, o.position.clone()); c.explode.set(id, new THREE.Vector3(...((o.userData.explode as number[]) ?? [0, 0, 0]))); }
      if (o.name.startsWith("wing_")) c.wings.push(o);
      if (o.name.startsWith("yoke_")) c.folds.push({ node: o, axis: "x", angle: Number(o.userData.fold ?? (o.name.endsWith("L") ? 90 : -90)) });
      if (o.name.startsWith("hinge_")) c.folds.push({ node: o, axis: "x", angle: Number(o.userData.fold ?? 0) });
    });
    root.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return;
      let p: THREE.Object3D | null = o;
      while (p && ((p as THREE.Mesh).isMesh || !p.name.startsWith("part_"))) p = p.parent;
      const solid = (o.material as THREE.MeshStandardMaterial).clone();
      o.material = solid; o.castShadow = o.receiveShadow = true;
      c.meshes.push({ mesh: o, part: p?.name.slice(5) ?? "", solid });
    });
    return c;
  }, [scene]);
  useEffect(() => () => craft.meshes.forEach((m) => m.solid.dispose()), [craft]);
  return craft;
}
useGLTF.preload(CRAFT_URL);

/** 0 = folded for launch, 1 = fully open. The yoke swings out first, then the panels unroll together. */
export function unfold(c: Craft, open: number) {
  for (const f of c.folds) {
    const yoke = f.node.name.startsWith("yoke"), u = yoke ? THREE.MathUtils.smoothstep(open, 0, 0.4) : THREE.MathUtils.smoothstep(open, 0.25, 1);
    f.node.rotation.x = THREE.MathUtils.degToRad(f.angle) * (1 - u);
    if (yoke && f.node.userData.lift) f.node.position.y = Number(f.node.userData.lift) * (1 - THREE.MathUtils.smoothstep(open, 0.15, 0.4));
  }
}
/** Turn both wings about their shoulders, degrees. twist: extra angle of the left wing, taken from the right one. */
export function turnWings(c: Craft, deg: number, twist = 0) { for (const w of c.wings) w.rotation.z = -THREE.MathUtils.degToRad(deg + (w.name.endsWith("L") ? twist : -twist)); }
/** Blend a value towards its target at the same pace on every frame rate. */
export const glide = (now: number, to: number, dt: number, speed = 4) => (Math.abs(to - now) < 1e-4 ? to : now + (to - now) * (1 - Math.exp(-speed * dt)));
