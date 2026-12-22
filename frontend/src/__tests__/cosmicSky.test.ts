// @ts-expect-error node types are not installed in this project; vitest runs in Node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { decodeStars } from "../rendering/CosmicSky";
import { eciDirToScene } from "../simulation/orbit";

describe("cosmic background stars", () => {
  const b = readFileSync("public/assets/cosmos/stars.bin");
  const d = decodeStars(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer);
  it("holds unit directions, with Sirius brightest at its true place", () => {
    expect(d.size.length).toBe(16000);
    const [ra, dec] = [101.287, -16.716].map((x) => (x * Math.PI) / 180);
    const sirius = eciDirToScene([Math.cos(dec) * Math.cos(ra), Math.cos(dec) * Math.sin(ra), Math.sin(dec)]);
    expect(sirius[0] * d.position[0] + sirius[1] * d.position[1] + sirius[2] * d.position[2]).toBeGreaterThan(Math.cos((0.1 * Math.PI) / 180));
    expect(d.size[0]).toBe(Math.max(...d.size));
  });
});
