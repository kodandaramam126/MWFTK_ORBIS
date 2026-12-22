// @ts-expect-error node types are not installed in this project; vitest runs in Node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { decodeStars } from "../rendering/CosmicSky";
import { eciDirToScene } from "../simulation/orbit";

describe("cosmic background stars", () => {
  const b = readFileSync("public/assets/cosmos/stars.bin");
  const d = decodeStars(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer);
  it("holds unit directions, with Sirius brightest at its true place", () => {
    expect(d.size.length).toBeGreaterThan(41000);
    // J2000 position (101.2872, -16.7161) moved to 2027 by its proper motion, -0.546 and -1.223 arcsec a year
    const [ra, dec] = [101.2830, -16.7253].map((x) => (x * Math.PI) / 180);
    const sirius = eciDirToScene([Math.cos(dec) * Math.cos(ra), Math.cos(dec) * Math.sin(ra), Math.sin(dec)]);
    expect(sirius[0] * d.position[0] + sirius[1] * d.position[1] + sirius[2] * d.position[2]).toBeGreaterThan(Math.cos((0.01 * Math.PI) / 180));
    expect(d.size[0]).toBe(d.size.reduce((a, b) => Math.max(a, b)));
  });
  it("gives stars the colour of their temperature: Betelgeuse orange, Rigel blue-white", () => {
    const at = (ra: number, dec: number) => {
      const [a, e] = [ra, dec].map((x) => (x * Math.PI) / 180), u = eciDirToScene([Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)]);
      for (let i = 0; i < 200; i++) if (u[0] * d.position[3 * i] + u[1] * d.position[3 * i + 1] + u[2] * d.position[3 * i + 2] > 0.99999) return [...d.color.slice(3 * i, 3 * i + 3)];
      throw new Error("star not found");
    };
    const betelgeuse = at(88.793, 7.407), rigel = at(78.634, -8.202);
    expect(betelgeuse[0]).toBeGreaterThan(betelgeuse[2] * 1.3);
    expect(rigel[2]).toBeGreaterThan(rigel[0]);
  });
});
