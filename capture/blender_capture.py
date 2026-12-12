"""VIRTUAL version of the desk capture protocol: the same steps the real capture will have, rendered with
Cycles, so every answer is known (lights, object shapes, the picture of any arrangement).

  00_empty            the empty desk                                             (train + test views)
  01_<kind> ... K     ONE object added per step at a random free place, the earlier ones stay   (train + test views)
  T1 ... Tn           held-out arrangements: the same objects at NEW places and turns           (test views only = truth)
  L2_* (--l2)         second lighting (the side lamp switched off): empty desk + the held-out arrangements

Fixed for the whole session, as in the real protocol: lights, exposure (one common scale), the desk.  The train cameras
differ from capture to capture (nobody walks the same path twice); the test cameras are the same in every capture.
Light = 1-2 ceiling panels + one small tilted side lamp (clear shadows) + what the room bounces back.

Output  <out>/cap_<seed>/meta.json  (lights = the hidden truth, object library with true shapes, every capture's poses)
        <out>/cap_<seed>/<capture>.npz : train_img / test_before_img (linear float16, / scale), train_mask / test_before_mask
        (0 = no object, i = library object i), train_c2w / test_c2w (Blender camera matrices), fx fy cx cy res scale,
        top / top_mask = orthographic view from above on the grid of sim.desk_points() (truth of the desk brightness).
Captures that already exist are skipped, so an interrupted run can simply be started again.

usage: blender --background --factory-startup --python blender_capture.py -- <out> <seed> [--res 512] [--objects 6]
                [--tests 3] [--train 80] [--test 20] [--samples 128] [--l2] [--only 00_empty,T1]"""
import colorsys
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_complex as bc  # noqa: E402
import blender_scene as bs  # noqa: E402
import sim  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
OUT, SEED = os.path.abspath(argv[0]), int(argv[1])          # absolute: Blender resolves a relative render path against the drive root


def opt(name, default):
    return type(default)(argv[argv.index(name) + 1]) if name in argv else default


RES, K_OBJ, N_T = opt("--res", 512), opt("--objects", 6), opt("--tests", 3)
N_TRAIN, N_TEST, SAMPLES = opt("--train", 80), opt("--test", 20), opt("--samples", 128)
ONLY = opt("--only", "").split(",") if "--only" in argv else None
LENS, SENSOR = 35.0, 36.0
LIM = 0.38                       # object centres stay inside the central square (the map is +-0.5 m)
KINDS = ["mug", "bottle", "box", "book", "cone", "can", "carton"]
D = os.path.join(OUT, f"cap_{SEED:03d}"); TMP = os.path.join(D, "_exr"); os.makedirs(TMP, exist_ok=True)


# ------------------------------------------------------------------ the session: lights, library, arrangements ----------
def library(rng):
    U = lambda a, b: float(rng.uniform(a, b)); lib = []
    for i in range(K_OBJ):
        kind = KINDS[i % len(KINDS)]
        col = [float(c) for c in colorsys.hsv_to_rgb((0.11 + i * 0.618) % 1.0, U(0.45, 0.8), U(0.45, 0.85))]
        o = dict(id=i + 1, kind=kind, color=col)
        if kind == "mug":
            o.update(r=U(0.035, 0.05), h=U(0.08, 0.12))
        elif kind == "bottle":
            o.update(r=U(0.03, 0.04), h=U(0.18, 0.26))
        elif kind == "box":
            o.update(w=U(0.10, 0.18), d=U(0.08, 0.14), h=U(0.06, 0.12))
        elif kind == "book":
            o.update(w=U(0.15, 0.22), d=U(0.10, 0.16), h=U(0.025, 0.05))
        elif kind == "cone":
            o.update(r=U(0.05, 0.07), h=U(0.14, 0.22))
        elif kind == "can":
            o.update(r=U(0.03, 0.04), h=U(0.09, 0.13))
        else:
            o.update(w=U(0.07, 0.10), d=U(0.07, 0.10), h=U(0.16, 0.24))
        lib.append(o)
    return lib


def reach(o):
    if "r" in o:
        return o["r"] + (0.3 * o["h"] * 1.4 + 0.007 if o["kind"] == "mug" else 0.0)
    return 0.5 * math.hypot(o["w"], o["d"])


def place(rng, lib, ids, fixed=()):
    """random free places (x, y, yaw) for the objects `ids`, clear of the already placed `fixed`"""
    out = list(fixed)
    for i in ids:
        o = lib[i - 1]
        for _ in range(2000):
            p = dict(id=i, x=float(rng.uniform(-LIM, LIM)), y=float(rng.uniform(-LIM, LIM)), yaw=float(rng.uniform(-math.pi, math.pi)))
            if max(abs(p["x"]), abs(p["y"])) + reach(o) < LIM + 0.06 and all(
                    math.hypot(p["x"] - q["x"], p["y"] - q["y"]) > reach(o) + reach(lib[q["id"] - 1]) + 0.025 for q in out):
                out.append(p); break
        else:
            raise RuntimeError(f"no free place for object {i}")
    return out


def lights(rng):
    U = lambda a, b: float(rng.uniform(a, b)); L = []
    for _ in range(int(rng.integers(1, 3))):
        t = U(-0.1, 0.1)
        L.append(dict(kind="ceiling", x=U(-1.2, 1.2), y=U(-1.2, 1.2), z=U(1.6, 2.2), sx=U(0.3, 0.7), sy=U(0.3, 0.7), power=U(0.5, 1.0),
                      color=[1 + t, 1.0, 1 - t], dir=[0.0, 0.0, -1.0]))
    az, dist, z, s = U(0, 2 * math.pi), U(0.85, 1.1), U(0.75, 1.0), U(0.10, 0.18)
    p = np.array([dist * math.cos(az), dist * math.sin(az), z]); dr = -p / np.linalg.norm(p)
    L.append(dict(kind="lamp", x=float(p[0]), y=float(p[1]), z=float(p[2]), sx=s, sy=s, power=U(2.0, 3.5), color=[1.1, 1.0, 0.85],
                  dir=[float(v) for v in dr]))
    return L


def session():
    rng = np.random.default_rng(50_000 + SEED)
    lib = library(rng); S = dict(seed=SEED, lights=lights(rng), desk_rough=float(rng.uniform(0.55, 0.8)), library=lib, captures=[])
    S["captures"].append(dict(name="00_empty", objects=[], train=True, light="L1"))
    placed = []
    for i in range(1, K_OBJ + 1):
        placed = place(rng, lib, [i], placed)
        S["captures"].append(dict(name=f"{i:02d}_{lib[i - 1]['kind']}", objects=list(placed), train=True, light="L1"))
    for t in range(1, N_T + 1):
        ids = list(range(1, K_OBJ + 1)) if t != 2 else sorted(int(v) for v in rng.choice(np.arange(1, K_OBJ + 1), max(2, K_OBJ - 2), replace=False))
        S["captures"].append(dict(name=f"T{t}", objects=place(rng, lib, [int(v) for v in rng.permutation(ids)]), train=False, light="L1"))
    if "--l2" in argv:
        S["captures"].append(dict(name="L2_empty", objects=[], train=True, light="L2"))
        for t in range(1, N_T + 1):
            S["captures"].append(dict(name=f"L2_T{t}", objects=S["captures"][K_OBJ + t]["objects"], train=False, light="L2"))
    return S


# ------------------------------------------------------------------ blender ----------------------------------------------
def code(m, i):
    """object id as a colour the mask render can read back (one bit per channel)"""
    bc.add_mask(m, 0.0); m.node_tree.nodes["Mask"].inputs["Color"].default_value = (i & 1, (i >> 1) & 1, (i >> 2) & 1, 1)


def build(S):
    bs.reset(); sc = bpy.context.scene; mats = []
    desk = bs.material("desk", bs.wood(SEED)); desk.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = S["desk_rough"]
    code(desk, 0); mats.append(desk)
    bs.add_mesh("desk", desk, bpy.ops.mesh.primitive_plane_add, size=1.6, location=(0, 0, 0))
    room = bs.material("room", bs.flat((0.6, 0.6, 0.58))); code(room, 0); mats.append(room)
    bs.add_mesh("room", room, bpy.ops.mesh.primitive_cube_add, size=1.0, location=(0, 0, (2.3 - 0.75) / 2))
    r = bpy.context.active_object; r.scale = (5.0, 5.0, 3.05)
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.flip_normals(); bpy.ops.object.mode_set(mode="OBJECT")
    lamps = []
    for i, L in enumerate(S["lights"]):
        ld = bpy.data.lights.new(f"light{i}", "AREA"); ld.shape = "RECTANGLE"; ld.size = L["sx"]; ld.size_y = L["sy"]
        ld.energy = 120.0 * L["power"] * L["sx"] * L["sy"] / 0.36; ld.color = L["color"]
        lo = bpy.data.objects.new(f"light{i}", ld); lo.location = (L["x"], L["y"], L["z"])
        lo.rotation_euler = Vector(L["dir"]).to_track_quat("-Z", "Y").to_euler(); lo.visible_camera = False
        sc.collection.objects.link(lo); lamps.append((L["kind"], lo))
    top = sc.camera                                                        # bs.reset: orthographic, straight down, sim.TABLE wide
    cd = bpy.data.cameras.new("persp"); cd.lens = LENS; cd.sensor_width = SENSOR
    cam = bpy.data.objects.new("persp", cd); sc.collection.objects.link(cam)
    omats = {}
    for o in S["library"]:
        m = bs.material(f"obj{o['id']}", bs.flat(o["color"])); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6
        code(m, o["id"]); mats.append(m); omats[o["id"]] = m
    return sc, mats, omats, cam, top, lamps


def add_object(o, p, m):
    """the object in its own frame (standing on z = 0, centre on the axis), then turned and put in place through a parent"""
    k, parts = o["kind"], []
    A = lambda op, **kw: parts.append(bs.add_mesh(f"o{o['id']}", m, op, **kw))
    if k in ("mug", "can"):
        A(bpy.ops.mesh.primitive_cylinder_add, vertices=64, radius=o["r"], depth=o["h"], location=(0, 0, o["h"] / 2))
        if k == "mug":
            R = 0.3 * o["h"]
            A(bpy.ops.mesh.primitive_torus_add, major_radius=R, minor_radius=0.007, location=(o["r"] + 0.4 * R, 0, o["h"] / 2), rotation=(math.pi / 2, 0, 0))
    elif k == "bottle":
        hb = 0.62 * o["h"]; hs = 0.12 * o["h"]; hn = o["h"] - hb - hs
        A(bpy.ops.mesh.primitive_cylinder_add, vertices=64, radius=o["r"], depth=hb, location=(0, 0, hb / 2))
        A(bpy.ops.mesh.primitive_cone_add, vertices=64, radius1=o["r"], radius2=0.38 * o["r"], depth=hs, location=(0, 0, hb + hs / 2))
        A(bpy.ops.mesh.primitive_cylinder_add, vertices=48, radius=0.38 * o["r"], depth=hn, location=(0, 0, hb + hs + hn / 2))
    elif k == "cone":
        A(bpy.ops.mesh.primitive_cone_add, vertices=64, radius1=o["r"], radius2=0.15 * o["r"], depth=o["h"], location=(0, 0, o["h"] / 2))
    else:
        A(bpy.ops.mesh.primitive_cube_add, size=1.0, location=(0, 0, o["h"] / 2)); parts[-1].scale = (o["w"], o["d"], o["h"])
    root = bpy.data.objects.new(f"root{o['id']}", None); bpy.context.scene.collection.objects.link(root)
    root.location = (p["x"], p["y"], 0); root.rotation_euler = (0, 0, p["yaw"])
    for q in parts:
        q.parent = root
    return [root] + parts


def render(path, res):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path); a = np.array(img.pixels[:], dtype=np.float32).reshape(res, res, 4)[::-1, :, :3]
    bpy.data.images.remove(img); os.remove(path); return a


def ids_of(a):
    b = a > 0.5
    return (b[..., 0] + 2 * b[..., 1] + 4 * b[..., 2]).astype(np.uint8)


def poses(n, rng):
    out = []
    for i in range(n):
        az = 2 * math.pi * ((i * 0.6180339887) % 1.0) + rng.uniform(-0.1, 0.1)
        el = math.radians(rng.uniform(25, 70)); R = rng.uniform(1.2, 1.6)
        out.append(((R * math.cos(el) * math.cos(az), R * math.cos(el) * math.sin(az), R * math.sin(el)), (rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1), 0.03)))
    return out


def shoot(sc, cam, views, mats, tag):
    sc.camera = cam; sc.render.resolution_x = sc.render.resolution_y = RES; imgs, masks, c2w = [], [], []
    for mode in ("normal", "mask"):
        bc.set_mode(mats, mode)
        sc.cycles.samples, sc.cycles.use_denoising = (SAMPLES, True) if mode == "normal" else (16, False)
        for i, (eye, tgt) in enumerate(views):
            cam.location = eye; cam.rotation_euler = (Vector(tgt) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
            bpy.context.view_layer.update()
            a = render(os.path.join(TMP, f"{tag}_{mode}_{i:03d}.exr"), RES)
            if mode == "normal":
                imgs.append(a); c2w.append(np.array(cam.matrix_world))
            else:
                masks.append(ids_of(a))
    bc.set_mode(mats, "normal")
    return np.stack(imgs), np.stack(masks), np.stack(c2w)


def shoot_top(sc, top, mats, tag):
    sc.camera = top; sc.render.resolution_x = sc.render.resolution_y = sim.RES
    sc.cycles.samples, sc.cycles.use_denoising = 256, True
    a = render(os.path.join(TMP, f"{tag}_top.exr"), sim.RES)
    bc.set_mode(mats, "mask"); sc.cycles.samples, sc.cycles.use_denoising = 16, False
    m = ids_of(render(os.path.join(TMP, f"{tag}_topm.exr"), sim.RES)); bc.set_mode(mats, "normal")
    return a, m


def main():
    S = session(); sc, mats, omats, cam, top, lamps = build(S)
    with open(os.path.join(D, "meta.json"), "w") as f:
        json.dump(dict(S, res=RES, lens=LENS, sensor=SENSOR, n_train=N_TRAIN, n_test=N_TEST, samples=SAMPLES,
                       renderer="blender-cycles-" + bpy.app.version_string), f, indent=1)
    te_views = poses(N_TEST, np.random.default_rng(777 + SEED)); p0 = os.path.join(D, "00_empty.npz")
    scale = float(np.load(p0)["scale"]) if os.path.exists(p0) else None
    if "--orbit" in argv:
        # truth for a VIDEO: one smooth round about the desk for the arrangement of one capture  ->  orbit_<name>.npz (img, c2w)
        name, nf = opt("--orbit", ""), opt("--frames", 120); C = [c for c in S["captures"] if c["name"] == name][0]
        for kind, lo in lamps:
            lo.hide_render = (C["light"] == "L2" and kind == "lamp")
        for p in C["objects"]:
            add_object(S["library"][p["id"] - 1], p, omats[p["id"]])
        sc.camera = cam; sc.render.resolution_x = sc.render.resolution_y = RES; sc.cycles.samples, sc.cycles.use_denoising = SAMPLES, True; imgs, c2w = [], []
        for i in range(nf):
            az = 2 * math.pi * i / nf; el = math.radians(38 + 10 * math.sin(2 * az)); R = 1.45
            cam.location = (R * math.cos(el) * math.cos(az), R * math.cos(el) * math.sin(az), R * math.sin(el))
            cam.rotation_euler = (Vector((0, 0, 0.03)) - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler(); bpy.context.view_layer.update()
            imgs.append((render(os.path.join(TMP, f"orb_{i:03d}.exr"), RES) / scale).astype(np.float16)); c2w.append(np.array(cam.matrix_world))
        np.savez_compressed(os.path.join(D, f"orbit_{name}.npz"), img=np.stack(imgs), c2w=np.stack(c2w), fx=LENS / SENSOR * RES, fy=LENS / SENSOR * RES, cx=RES / 2, cy=RES / 2, res=RES, scale=scale)
        print(f"ORBIT_DONE {name}: {nf} frames", flush=True); return
    for ci, C in enumerate(S["captures"]):
        path = os.path.join(D, C["name"] + ".npz")
        if os.path.exists(path) or (ONLY is not None and C["name"] not in ONLY):
            continue
        if scale is None and C["name"] != "00_empty":
            raise SystemExit("the empty desk must be captured first (it fixes the exposure)")
        t0 = time.time()
        for kind, lo in lamps:
            lo.hide_render = (C["light"] == "L2" and kind == "lamp")
        made = []
        for p in C["objects"]:
            made += add_object(S["library"][p["id"] - 1], p, omats[p["id"]])
        Z = np.zeros((0, RES, RES, 3), np.float32), np.zeros((0, RES, RES), np.uint8), np.zeros((0, 4, 4))
        tr = shoot(sc, cam, poses(N_TRAIN, np.random.default_rng(1000 * SEED + ci)), mats, "tr") if C["train"] else Z
        te = shoot(sc, cam, te_views, mats, "te"); tp, tm = shoot_top(sc, top, mats, "tp")
        for q in made:
            bpy.data.objects.remove(q, do_unlink=True)
        if scale is None:
            scale = 1.25 * float(np.percentile(tr[0], 99.9))
        f16 = lambda x: (x / scale).astype(np.float16)
        np.savez_compressed(path + ".tmp.npz", train_img=f16(tr[0]), train_mask=tr[1], train_c2w=tr[2], test_before_img=f16(te[0]), test_before_mask=te[1],
                            test_c2w=te[2], top=(tp / scale).astype(np.float32), top_mask=tm, fx=LENS / SENSOR * RES, fy=LENS / SENSOR * RES,
                            cx=RES / 2, cy=RES / 2, res=RES, scale=scale, objects=json.dumps(C["objects"]), light=C["light"])
        os.replace(path + ".tmp.npz", path)
        n = len(tr[0]) + len(te[0])
        print(f"CAPTURE_DONE {C['name']}: {len(C['objects'])} objects, {len(tr[0])} train + {len(te[0])} test views, {time.time() - t0:.0f} s ({(time.time() - t0) / max(n, 1):.1f} s per view)", flush=True)
    print("SESSION_DONE", D, flush=True)


main()
