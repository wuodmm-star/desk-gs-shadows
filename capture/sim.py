"""Synthetic desk-shadow simulator (ground truth for the "move an object, fix its shadow" experiment).

World: desk top = plane z = 0, a square of side TABLE metres centred at the origin, seen top-down (orthographic texture
space, RES pixels per side). Objects stand on the desk: boxes (w, d, h, yaw) and vertical cylinders (radius, h).
Lights: rectangular ceiling panels facing down (area lights, Lambertian emitters), plus one large dim panel that stands
in for the soft indirect light from the ceiling/walls. Irradiance at a desk point x:
    E(x) = sum_lights  L * integral over the panel of  V(x, s) * h^2 / |x - s|^4  dA(s)
(cos at the desk times cos at the panel over distance squared; both cosines = h / |x - s|), estimated with
SxS stratified samples per panel. V = 1 if the segment x -> s hits no object.
Image (top-down, linear RGB) = albedo(x) * E(x); object footprints get the object colour. Sensor noise + 8-bit option.

IMPORTANT for the experiment: this forward model (area lights, dense sampling, ambient panel) is deliberately NOT the
model a solver should assume (e.g. a grid of light directions) -> no "inverse crime".

usage: python sim.py <out_dir> [--scene NAME] [--seed N]      (writes <out_dir>/<scene>.npz and a preview png)
"""
import argparse
import json
import os

import numpy as np

TABLE = 1.0          # desk square side, metres
RES = 250            # pixels per side (4 mm / pixel)
EPS = 1e-6


# ---------------------------------------------------------------- geometry -----------------------------------------
def desk_points():
    c = (np.arange(RES) + 0.5) / RES * TABLE - TABLE / 2
    X, Y = np.meshgrid(c, -c)                  # row 0 = +y (top of the picture), col 0 = -x
    return np.stack([X, Y, np.zeros_like(X)], -1)  # (RES, RES, 3)


def hit_box(o, d, box):
    """segments o + t d, t in (EPS, 1): True where the segment hits the box. o: (N,3), d: (M,3) broadcast as (N,M,3)."""
    cx, cy, w, dep, h, yaw = box["x"], box["y"], box["w"], box["d"], box["h"], box["yaw"]
    c, s = np.cos(-yaw), np.sin(-yaw)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])           # world -> box local (undo yaw)
    ol = (o - np.array([cx, cy, 0.0])) @ R.T                     # (N,3)
    dl = d @ R.T                                                 # (N,M,3) or (M,3)
    lo = np.array([-w / 2, -dep / 2, 0.0]); hi = np.array([w / 2, dep / 2, h])
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = 1.0 / dl
        t0 = (lo - ol[:, None, :]) * inv
        t1 = (hi - ol[:, None, :]) * inv
    tmin = np.nanmax(np.minimum(t0, t1), -1); tmax = np.nanmin(np.maximum(t0, t1), -1)
    return (tmax >= np.maximum(tmin, EPS)) & (tmin <= 1.0)


def hit_cyl(o, d, cyl):
    """vertical cylinder centred (x, y), radius r, z in [0, h]; side wall + top cap"""
    p = o[:, None, :2] - np.array([cyl["x"], cyl["y"]]); v = d[..., :2] if d.ndim == 3 else np.broadcast_to(d[None, :, :2], p.shape)
    a = (v ** 2).sum(-1); b = 2 * (p * v).sum(-1); cc = (p ** 2).sum(-1) - cyl["r"] ** 2
    disc = b * b - 4 * a * cc
    ok = disc >= 0
    sq = np.sqrt(np.where(ok, disc, 0)); a2 = np.where(a > 0, 2 * a, 1)
    dz = d[..., 2] if d.ndim == 3 else np.broadcast_to(d[None, :, 2], a.shape)
    oz = o[:, None, 2]
    hit = np.zeros(a.shape, bool)
    for t in ((-b - sq) / a2, (-b + sq) / a2):              # side wall
        z = oz + t * dz
        hit |= ok & (t > EPS) & (t <= 1) & (z >= 0) & (z <= cyl["h"])
    with np.errstate(divide="ignore", invalid="ignore"):    # top cap
        t = (cyl["h"] - oz) / dz
    q = p + t[..., None] * v
    hit |= (t > EPS) & (t <= 1) & ((q ** 2).sum(-1) <= cyl["r"] ** 2)
    return hit


def footprint(P, obj):
    x, y = P[..., 0] - obj["x"], P[..., 1] - obj["y"]
    if obj["type"] == "cyl":
        return x * x + y * y <= obj["r"] ** 2
    c, s = np.cos(-obj["yaw"]), np.sin(-obj["yaw"])
    u, v = c * x - s * y, s * x + c * y
    return (np.abs(u) <= obj["w"] / 2) & (np.abs(v) <= obj["d"] / 2)


# ---------------------------------------------------------------- lighting -----------------------------------------
def panel_samples(L, S, rng):
    """stratified jittered samples on a rectangular downward panel; returns points (S*S,3) and dA"""
    g = (np.arange(S) + rng.random((S, S))) / S
    gx, gy = g, ((np.arange(S)[:, None] + rng.random((S, S))) / S)
    px = L["x"] + (gx.ravel() - 0.5) * L["sx"]; py = L["y"] + (gy.ravel() - 0.5) * L["sy"]
    return np.stack([px, py, np.full_like(px, L["z"])], -1), L["sx"] * L["sy"] / (S * S)


def irradiance(P, objects, lights, seed, chunk=4096):
    """same light samples for every call with the same seed -> E_empty / E_before / E_after differ only by occlusion"""
    rng = np.random.default_rng(seed)
    pts = P.reshape(-1, 3); E = np.zeros(len(pts))
    for L in lights:
        sp, dA = panel_samples(L, L.get("S", 12), rng)
        for i in range(0, len(pts), chunk):
            o = pts[i:i + chunk]; d = sp[None, :, :] - o[:, None, :]          # (n, m, 3)
            dist2 = (d ** 2).sum(-1); h = d[..., 2]
            g = L["power"] * h * h / dist2 ** 2 * dA                           # cos*cos/r^2 per sample
            vis = np.ones(dist2.shape, bool)
            for ob in objects:
                vis &= ~(hit_cyl(o, d, ob) if ob["type"] == "cyl" else hit_box(o, d, ob))
            E[i:i + chunk] += (g * vis).sum(-1)
    return E.reshape(P.shape[:2])


# ---------------------------------------------------------------- scene ----------------------------------------------
def albedo_map(rng):
    """wood-like procedural albedo, linear RGB, smooth noise + grain"""
    yy, xx = np.mgrid[0:RES, 0:RES] / RES
    n = np.zeros((RES, RES))
    for f, a in ((3, 0.5), (7, 0.25), (17, 0.12)):
        ph = rng.random(4) * 6.28
        n += a * np.sin(2 * np.pi * f * xx + ph[0] + 2 * np.sin(2 * np.pi * yy * 1.3 + ph[1])) * np.cos(2 * np.pi * f * 0.2 * yy + ph[2])
    grain = 0.5 + 0.5 * np.sin(2 * np.pi * 60 * (yy + 0.03 * n))
    base = np.array([0.42, 0.28, 0.16])
    return np.clip(base[None, None] * (0.85 + 0.12 * n[..., None] + 0.06 * grain[..., None]), 0, 1)


SCENES = {
    # two ceiling panels + dim ceiling-wide indirect panel; a mug moved 25 cm to the right
    "mug_two_panels": dict(
        lights=[dict(x=-0.6, y=0.4, z=1.95, sx=0.6, sy=0.6, power=1.0, S=14),
                dict(x=0.9, y=-0.2, z=1.95, sx=0.6, sy=0.6, power=0.7, S=14),
                dict(x=0.0, y=0.0, z=1.95, sx=6.0, sy=6.0, power=0.04, S=12)],
        before=[dict(type="cyl", x=-0.15, y=0.05, r=0.045, h=0.11, color=[0.6, 0.62, 0.65])],
        after=[dict(type="cyl", x=0.10, y=-0.05, r=0.045, h=0.11, color=[0.6, 0.62, 0.65])]),
    # a book-sized box, rotated and moved; one strong panel close to the desk -> harder, sharper shadow
    "box_one_panel": dict(
        lights=[dict(x=0.3, y=0.6, z=1.2, sx=0.4, sy=0.25, power=1.0, S=14),
                dict(x=0.0, y=0.0, z=1.95, sx=6.0, sy=6.0, power=0.05, S=12)],
        before=[dict(type="box", x=-0.1, y=-0.1, w=0.20, d=0.14, h=0.06, yaw=0.3, color=[0.15, 0.25, 0.55])],
        after=[dict(type="box", x=0.15, y=0.05, w=0.20, d=0.14, h=0.06, yaw=-0.4, color=[0.15, 0.25, 0.55])]),
}


def random_scene(rng):
    """random office-like scene: 1-3 ceiling panels (height 1.0-2.2 m above the desk), a dim ceiling-wide indirect
    panel, one mug or book-like box moved 15-35 cm (box also rotated)"""
    lights = []
    for _ in range(rng.integers(1, 4)):
        lights.append(dict(x=float(rng.uniform(-1.2, 1.2)), y=float(rng.uniform(-1.2, 1.2)), z=float(rng.uniform(1.0, 2.2)),
                           sx=float(rng.uniform(0.2, 0.8)), sy=float(rng.uniform(0.2, 0.8)), power=float(rng.uniform(0.4, 1.0)), S=12))
    lights.append(dict(x=0.0, y=0.0, z=1.95, sx=6.0, sy=6.0, power=float(rng.uniform(0.02, 0.08)), S=12))
    x0, y0 = rng.uniform(-0.2, 0.2, 2); ang = rng.uniform(0, 2 * np.pi); dist = rng.uniform(0.15, 0.35)
    x1, y1 = np.clip([x0 + dist * np.cos(ang), y0 + dist * np.sin(ang)], -0.3, 0.3)
    if rng.random() < 0.5:
        r, h = rng.uniform(0.03, 0.06), rng.uniform(0.07, 0.15); col = list(rng.uniform(0.3, 0.9, 3))
        before = [dict(type="cyl", x=float(x0), y=float(y0), r=float(r), h=float(h), color=col)]
        after = [dict(type="cyl", x=float(x1), y=float(y1), r=float(r), h=float(h), color=col)]
    else:
        w, d, h = rng.uniform(0.08, 0.25), rng.uniform(0.06, 0.18), rng.uniform(0.03, 0.12); col = list(rng.uniform(0.1, 0.8, 3))
        yaw0 = rng.uniform(-np.pi, np.pi); yaw1 = yaw0 + rng.uniform(-0.8, 0.8)
        before = [dict(type="box", x=float(x0), y=float(y0), w=float(w), d=float(d), h=float(h), yaw=float(yaw0), color=col)]
        after = [dict(type="box", x=float(x1), y=float(y1), w=float(w), d=float(d), h=float(h), yaw=float(yaw1), color=col)]
    return dict(lights=lights, before=before, after=after)


def render(P, alb, objects, E):
    img = alb * E[..., None]
    for ob in objects:
        m = footprint(P, ob)
        img[m] = np.array(ob["color"]) * E.max() * 0.9            # object top (not part of the shadow test)
    return img


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--scene", default="mug_two_panels"); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--noise", type=float, default=0.005, help="Gaussian sensor noise, fraction of the max of the clean image")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    if a.scene.startswith("rand"):                         # e.g. --scene rand_007 --seed 7
        sc = random_scene(np.random.default_rng(10_000 + a.seed))
    else:
        sc = SCENES[a.scene]
    P = desk_points(); alb = albedo_map(rng)
    E0 = irradiance(P, [], sc["lights"], 1000 + a.seed)
    Eb = irradiance(P, sc["before"], sc["lights"], 1000 + a.seed)
    Ea = irradiance(P, sc["after"], sc["lights"], 1000 + a.seed)
    Ib, Ia = render(P, alb, sc["before"], Eb), render(P, alb, sc["after"], Ea)
    s = max(Ib.max(), Ia.max()); nb = rng.normal(0, a.noise * s, Ib.shape); na = rng.normal(0, a.noise * s, Ia.shape)
    fb = np.any([footprint(P, o) for o in sc["before"]], 0); fa = np.any([footprint(P, o) for o in sc["after"]], 0)
    np.savez_compressed(f"{a.out}/{a.scene}.npz", P=P, albedo=alb, E_empty=E0, E_before=Eb, E_after=Ea,
                        I_before=(Ib + nb) / s, I_after=(Ia + na) / s, I_before_clean=Ib / s, I_after_clean=Ia / s,
                        fp_before=fb, fp_after=fa, scale=s,
                        objects_before=json.dumps(sc["before"]), objects_after=json.dumps(sc["after"]), lights_HIDDEN=json.dumps(sc["lights"]))
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        f, ax = plt.subplots(1, 4, figsize=(16, 4.4))
        for k, (im, t) in enumerate(((Ib / s, "before"), (Ia / s, "after (ground truth)"), (Eb / E0, "shadow ratio before  E/E_empty"), (Ea / E0, "shadow ratio after"))):
            ax[k].imshow(np.clip(im, 0, 1) ** (1 / 2.2) if im.ndim == 3 else im, cmap=None if im.ndim == 3 else "gray", vmin=None if im.ndim == 3 else 0.3, vmax=None if im.ndim == 3 else 1.0)
            ax[k].set_title(t); ax[k].axis("off")
        plt.tight_layout(); plt.savefig(f"{a.out}/{a.scene}.png", dpi=80)
    except Exception as e:
        print("preview failed:", e)
    r = Eb / E0
    print(f"{a.scene}: shadow ratio before min {r[~fb].min():.3f}, pixels with ratio < 0.95: {(r[~fb] < 0.95).mean() * 100:.1f} %  -> {a.out}/{a.scene}.npz")


if __name__ == "__main__":
    main()
