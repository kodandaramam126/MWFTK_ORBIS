"""Build the simulator's sky from measured data only. No colour or shape is added.

    python scripts/build-cosmos.py --milkyway <milkyway_2020_4k.exr> --hipparcos <hip.tsv>

Inputs (not in git)
  milkyway_2020_4k.exr  NASA SVS Deep Star Maps 2020, Milky Way layer without point stars, linear light, celestial J2000:
                        https://svs.gsfc.nasa.gov/vis/a000000/a004800/a004851/milkyway_2020_4k.exr
  hip.tsv               Hipparcos main catalogue (ESA 1997, VizieR I/239/hip_main), V < 8, tab separated:
                        https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/239/hip_main
                        &-out=HIP,RAICRS,DEICRS,Vmag,B-V,pmRA,pmDE&Vmag=%3C8.0&-out.max=60000
Outputs in frontend/public/assets/cosmos/
  milkyway_4k.jpg  the NASA layer with one exposure for the whole sky (v = 1 - exp(-E x)) and the sRGB curve.
                   Slightly smoothed (0.14 deg) against grain. Colours unchanged.
  stars.bin        12 bytes a star, little endian, brightest first: int16 x, y, z (direction * 32767, ICRS), uint8 (V + 2) * 25,
                   uint8 r, g, b (sRGB colour of a black body at the star's temperature), 2 unused.
Star temperatures come from B-V (Ballesteros 2012, EPL 97, 34008); proper motion is applied from 1991.25 to EPOCH.
"""
import argparse
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "assets" / "cosmos"
EPOCH = 2027.0
EXPOSURE = 2.2

ap = argparse.ArgumentParser()
ap.add_argument("--milkyway", type=Path, required=True)
ap.add_argument("--hipparcos", type=Path, required=True)
args = ap.parse_args()
OUT.mkdir(exist_ok=True)


def srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.clip(x, 1e-9, None), 1 / 2.4) - 0.055)


with OpenEXR.File(str(args.milkyway)) as f:
    ch = f.channels()
    rgb = np.asarray(ch["RGB"].pixels, np.float32) if "RGB" in ch else np.stack([np.asarray(ch[c].pixels, np.float32) for c in "RGB"], -1)
rgb = np.nan_to_num(np.clip(rgb, 0, None))
print("Milky Way layer", rgb.shape, "linear percentiles 50/90/99/99.9:", np.round(np.percentile(rgb, [50, 90, 99, 99.9]), 4))
# Smooth the grain of unresolved faint stars (sigma 1.6 px = 0.14 deg on the sky; wider in right ascension near the poles,
# where the map is stretched). Light is conserved, colours too.
k = np.exp(-0.5 * (np.arange(-5, 6) / 1.6) ** 2)
k /= k.sum()
sigma = 1.6 / np.maximum(np.cos((np.arange(rgb.shape[0]) + 0.5) / rgb.shape[0] * np.pi - np.pi / 2), 1e-3)
gain = np.exp(-2 * (np.pi * sigma[:, None] * np.fft.rfftfreq(rgb.shape[1])) ** 2)
rgb = np.fft.irfft(np.fft.rfft(rgb, axis=1) * gain[:, :, None], n=rgb.shape[1], axis=1).clip(0)
pad = np.pad(rgb, ((5, 5), (0, 0), (0, 0)), "edge")
rgb = sum(w * pad[5 + i:pad.shape[0] - 5 + i] for i, w in zip(range(-5, 6), k))
img = srgb(1 - np.exp(-EXPOSURE * rgb)) * 255
img = np.clip(img + np.random.default_rng(1).uniform(0, 1, img.shape), 0, 255).astype(np.uint8)  # dither, against banding
Image.fromarray(img).save(OUT / "milkyway_4k.jpg", quality=88, optimize=True)


def blackbody_rgb(t):
    """sRGB (gamma-encoded, brightest channel = 1) of black bodies: Planck law with the CIE 1931 observer (Wyman et al. 2013 fit)."""
    lam = np.arange(380.0, 781.0, 5.0)

    def g(mu, a, b):
        return np.exp(-0.5 * ((lam - mu) / np.where(lam < mu, a, b)) ** 2)
    cmf = np.stack([1.056 * g(599.8, 37.9, 31.0) + 0.362 * g(442.0, 16.0, 26.7) - 0.065 * g(501.1, 20.4, 26.2),
                    0.821 * g(568.8, 46.9, 40.5) + 0.286 * g(530.9, 16.3, 31.1), 1.217 * g(437.0, 11.8, 36.0) + 0.681 * g(459.0, 26.0, 13.8)])
    planck = lam ** -5.0 / (np.exp(1.4387769e7 / (lam * np.asarray(t)[:, None])) - 1)
    m = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]])
    lin = np.clip(planck @ cmf.T @ m.T, 0, None)
    return srgb(lin / lin.max(1, keepdims=True))


rows = []
for line in args.hipparcos.read_text(encoding="utf-8").splitlines():
    c = [x.strip() for x in line.split("\t")]
    if len(c) == 7 and c[0].isdigit() and c[1] and c[2] and c[3]:
        rows.append([float(x) if x else np.nan for x in c])
hip, ra, dec, v, bv, pmra, pmde = np.array(rows).T
bv, pmra, pmde = np.where(np.isnan(bv), 0.6, bv), np.nan_to_num(pmra), np.nan_to_num(pmde)
yr = EPOCH - 1991.25
dec = np.radians(dec + pmde * yr / 3.6e6)
ra = np.radians(ra + pmra * yr / 3.6e6 / np.cos(dec))
b = np.clip(bv, -0.4, 2.5)
temp = 4600 * (1 / (0.92 * b + 1.7) + 1 / (0.92 * b + 0.62))
o = np.argsort(v)
rec = np.zeros(len(v), dtype=[("p", "<i2", 3), ("m", "u1"), ("c", "u1", 3), ("z", "u1", 2)])
rec["p"] = np.round(32767 * np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], 1))[o]
rec["m"], rec["c"] = np.round((v[o] + 2) * 25), np.round(255 * blackbody_rgb(temp[o]))
(OUT / "stars.bin").write_bytes(rec.tobytes())
print(len(rec), "stars, V", v.min(), "to", v.max(), "; brightest HIP", hip[o][:5].astype(int), "; background", (OUT / "milkyway_4k.jpg").stat().st_size, "bytes")
