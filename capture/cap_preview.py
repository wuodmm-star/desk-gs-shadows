"""Contact sheet of a virtual capture session (blender_capture.py): per capture one test view, its object mask, the view
from above and the brightness of the desk relative to the empty desk (the true shadows).
usage: python cap_preview.py data/cap/cap_000  ->  <dir>/preview.jpg"""
import glob
import json
import os
import sys

import numpy as np
from PIL import Image

D = sys.argv[1]; meta = json.load(open(os.path.join(D, "meta.json"))); rows = []
PAL = np.array([[0, 0, 0], [230, 60, 60], [60, 200, 60], [60, 90, 240], [240, 220, 60], [220, 60, 220], [60, 220, 220], [250, 250, 250]], np.uint8)
u8 = lambda a: (np.clip(a, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
big = lambda a, n: np.asarray(Image.fromarray(a).resize((n, n), Image.NEAREST))
e = np.load(os.path.join(D, "00_empty.npz")); top0 = e["top"].astype(np.float64); n = 256
for C in meta["captures"]:
    p = os.path.join(D, C["name"] + ".npz")
    if not os.path.exists(p):
        continue
    d = np.load(p); im = d["test_before_img"][0].astype(np.float32); m = d["test_before_mask"][0]
    r = d["top"].astype(np.float64).mean(-1) / np.maximum(top0.mean(-1), 1e-4); r[d["top_mask"] > 0] = 0
    rows.append(np.concatenate([big(u8(im), n), big(PAL[m], n), big(u8(d["top"]), n), big(np.repeat((np.clip(r, 0, 1.2) / 1.2 * 255).astype(np.uint8)[..., None], 3, -1), n)], 1))
    free = d["top_mask"] == 0
    print(f"{C['name']:12s} objects {len(C['objects'])}  train {len(d['train_img']):3d}  desk brightness vs empty: min {r[free].min():.2f}, cells darker than 0.9: {(r[free] < 0.9).mean() * 100:.1f} %, mean of picture {im.mean():.3f}, max {im.max():.2f}")
Image.fromarray(np.concatenate(rows, 0)).save(os.path.join(D, "preview.jpg"), quality=88)
print("lights:", json.dumps(meta["lights"]))
