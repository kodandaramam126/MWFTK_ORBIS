"""Build the simulator's cosmic background from the NASA star map (Deep Star Maps 2020, linear EXR).

    python scripts/build-cosmos.py

Outputs in frontend/public/assets/cosmos/:
  milkyway_4k.jpg  the map with its point stars removed, contrast raised and COLOURED FOR PRESENTATION: the structure
                   (Milky Way, dust lanes, Magellanic Clouds) is real, the violet/blue/rose tint and the faint coloured
                   wisps along the galactic plane are artistic.
  stars.bin        the brightest stars, measured from the map: true J2000 directions, relative brightness and colour.
                   12 bytes each, little endian: int16 x, y, z (direction * 32767, ECI J2000), uint8 brightness, r, g, b, 2 unused.
Map geometry: plate carree, centre RA 0h, RA increasing to the left.
Credit: NASA/Goddard Space Flight Center Scientific Visualization Studio. Gaia DR2: ESA/Gaia/DPAC.
"""
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "assets"
OUT = ROOT / "cosmos"
N_STARS = 16000

with OpenEXR.File(str(ROOT / "sky" / "starmap_2020_4k.exr")) as f:
    ch = f.channels()
    rgb = np.asarray(ch["RGB"].pixels, np.float32) if "RGB" in ch else np.stack([np.asarray(ch[c].pixels, np.float32) for c in "RGB"], -1)
rgb = np.nan_to_num(np.clip(rgb, 0, None))
H, W, _ = rgb.shape
dec = (0.5 - (np.arange(H) + 0.5) / H) * np.pi
ra = ((0.5 - (np.arange(W) + 0.5) / W) * 2 * np.pi) % (2 * np.pi)

# 1. diffuse light: a low percentile over a small window drops point stars and keeps clouds and dust lanes
half = rgb.reshape(H // 2, 2, W // 2, 2, 3).min(axis=(1, 3))
diff = np.stack([nd.gaussian_filter(nd.percentile_filter(half[..., c], 35, size=5, mode="wrap"), 0.8, mode=("nearest", "wrap")) for c in range(3)], -1)
full = np.stack([nd.zoom(diff[..., c], 2, order=1, mode="nearest", grid_mode=True) for c in range(3)], -1)

# 2. point stars: local maxima of what is left, with their light summed over a window that widens towards the poles
lum = np.clip((rgb - full) @ np.array([0.2126, 0.7152, 0.0722], np.float32), 0, None)
peak = (lum == nd.maximum_filter(lum, size=(7, 9), mode=("nearest", "wrap"))) & (lum > np.percentile(lum, 99))
peak[np.abs(dec) > np.radians(88)] = False
ys, xs = np.nonzero(peak)
order = np.argsort(-(lum[ys, xs] * np.cos(dec[ys])))[: N_STARS * 3]
found = []
for y, x in zip(ys[order], xs[order]):
    k = min(60, int(np.ceil(2 / np.cos(dec[y]))))
    yy, xx = slice(max(0, y - 2), min(H, y + 3)), np.arange(x - k, x + k + 1)
    w = lum[yy][:, xx % W]
    s = w.sum()
    cy, cx = (w.sum(1) @ np.arange(yy.start, yy.stop)) / s, (w.sum(0) @ xx) / s
    d, a = (0.5 - (cy + 0.5) / H) * np.pi, (0.5 - (cx + 0.5) / W) * 2 * np.pi
    col = np.clip(rgb[yy][:, xx % W] - full[yy][:, xx % W], 0, None).sum((0, 1))
    found.append((s * np.cos(d), np.cos(d) * np.cos(a), np.cos(d) * np.sin(a), np.sin(d), *(col / col.max())))
st = np.array(sorted(found, reverse=True))
keep, cell = [], set()  # one entry per star: broad images can have two neighbouring maxima
for s in st:
    c = tuple(np.round(s[1:4] * 150).astype(int))
    if c in cell:
        continue
    cell.update((c[0] + i, c[1] + j, c[2] + k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)) if len(keep) < 400 else cell.add(c)
    keep.append(s)
    if len(keep) == N_STARS:
        break
st = np.array(keep)
mag = -2.5 * np.log10(st[:, 0] / st[0, 0])  # magnitudes below the brightest
rec = np.zeros(len(st), dtype=[("p", "<i2", 3), ("b", "u1"), ("c", "u1", 3), ("z", "u1", 2)])
rec["p"], rec["b"], rec["c"] = np.round(st[:, 1:4] * 32767), np.clip(255 * (1 - mag / 9), 6, 255), np.round(255 * st[:, 4:7])

# 3. presentation grade
x = full @ np.array([0.2126, 0.7152, 0.0722], np.float32)
band = np.clip((x - np.percentile(x, 25)) / (np.percentile(x, 99.7) - np.percentile(x, 25)), 0, 1.3)
rng = np.random.default_rng(11)
D, A = np.meshgrid(dec[::4], ra[::4], indexing="ij")
P = np.stack([np.cos(D) * np.cos(A), np.cos(D) * np.sin(A), np.sin(D)], -1)


def noise(freq, seed_shift):  # seamless value noise on the sphere, 4 octaves
    out, amp = 0, 0.5
    for o in range(4):
        g = np.random.default_rng(11 + seed_shift + o).random((48, 48, 48))
        out = out + amp * nd.map_coordinates(g, ((P * freq * 2**o + 24).reshape(-1, 3).T) % 48, order=1, mode="grid-wrap").reshape(D.shape)
        amp /= 2
    return np.clip((nd.zoom(out, 4, order=1) - 0.30) / 0.38, 0, 1)


n1, n2 = noise(2.2, 0), noise(3.1, 50)
wide = nd.gaussian_filter(band, 60, mode=("nearest", "wrap"))
wide = np.clip(wide / np.percentile(wide, 99), 0, 1)
veil = 0.50 + 0.70 * wide  # artistic colour clouds over the whole sky, strongest along the galaxy
b = band[..., None]
cool, warm = np.array([0.24, 0.30, 0.95]), np.array([1.0, 0.70, 0.74])
hue = full / (full.max(-1, keepdims=True) + 1e-9)
tint = cool * (1 - np.clip(b, 0, 1)) + warm * np.clip(b, 0, 1)
img = 1.05 * b**1.5 * (0.22 * hue + 0.78 * tint)
img += (veil * n1**2.4)[..., None] * np.array([0.30, 0.045, 0.50]) * 0.95   # violet-rose wisps (artistic)
img += (veil * n2**2.6)[..., None] * np.array([0.012, 0.16, 0.46]) * 0.95    # blue-teal wisps (artistic)
img += np.array([0.0012, 0.0017, 0.0055])                                   # deep-space blue floor instead of black
img = 1 - np.exp(-1.15 * img)
s = np.where(img <= 0.0031308, 12.92 * img, 1.055 * np.power(np.clip(img, 1e-9, None), 1 / 2.4) - 0.055)
s = np.clip(s * 255 + rng.uniform(0, 1, s.shape), 0, 255).astype(np.uint8)  # dither: no banding in the dark parts
OUT.mkdir(exist_ok=True)
Image.fromarray(s).save(OUT / "milkyway_4k.jpg", quality=84, optimize=True)
(OUT / "stars.bin").write_bytes(rec.tobytes())
print(len(rec), "stars,", (OUT / "stars.bin").stat().st_size, "bytes; background", (OUT / "milkyway_4k.jpg").stat().st_size, "bytes")
