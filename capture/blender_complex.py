"""COMPLEX desk scenes (Blender Cycles), same npz format as sim.py / blender_scene.py.
What is harder than the simple scenes:
  * 3-5 objects (mug WITH handle, bottle, book, tissue box); object 0 is moved (+ rotated), the others stay and cast
    their own shadows, which can overlap the moved object's old / new shadow
  * the solver only gets PROXY geometry (what a GS reconstruction + primitive fit would give): mug without handle,
    every size scaled by ~N(1, 5 %), position off by ~3 mm, yaw off by ~3 deg  (true geometry stored as *_TRUE, hidden)
  * glossy desk (random roughness 0.25-0.8 -> specular highlights, not pure Lambertian), tinted lights, room bounce
  * footprints come from a rendered object mask (handles included), not from the proxy
E_empty = scene WITHOUT the moved object (static objects present), so ratio_oracle stays exact.
usage: blender --background --factory-startup --python blender_complex.py -- <out_dir> <seed>
"""
import json
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_scene as bs  # noqa: E402
import sim  # noqa: E402

LIM = 0.38          # objects stay inside |x|, |y| < LIM (desk image is +-0.5 m)


# ------------------------------------------------------------------ random scene ----------------------------------------
def radius(o):
    if o["type"] == "cyl":
        return o["r"] + (0.035 if o.get("handle") else 0.0)
    return 0.5 * math.hypot(o["w"], o["d"])


def free(o, others, gap=0.02):
    if max(abs(o["x"]), abs(o["y"])) + radius(o) > LIM + 0.05:
        return False
    return all(math.hypot(o["x"] - q["x"], o["y"] - q["y"]) > radius(o) + radius(q) + gap for q in others)


def new_object(rng, kind):
    col = [float(c) for c in rng.uniform(0.15, 0.9, 3)]
    if kind == "mug":
        return dict(type="cyl", r=float(rng.uniform(0.035, 0.05)), h=float(rng.uniform(0.08, 0.12)), handle=float(rng.uniform(-np.pi, np.pi)), color=col)
    if kind == "bottle":
        return dict(type="cyl", r=float(rng.uniform(0.03, 0.045)), h=float(rng.uniform(0.18, 0.26)), color=col)
    if kind == "book":
        return dict(type="box", w=float(rng.uniform(0.15, 0.25)), d=float(rng.uniform(0.10, 0.18)), h=float(rng.uniform(0.02, 0.05)), yaw=float(rng.uniform(-np.pi, np.pi)), color=col)
    return dict(type="box", w=float(rng.uniform(0.10, 0.20)), d=float(rng.uniform(0.08, 0.14)), h=float(rng.uniform(0.06, 0.12)), yaw=float(rng.uniform(-np.pi, np.pi)), color=col)


def random_complex(rng):
    lights = []
    for _ in range(rng.integers(1, 4)):
        tint = rng.uniform(-0.12, 0.12)                                    # warm (+) / cool (-)
        lights.append(dict(x=float(rng.uniform(-1.2, 1.2)), y=float(rng.uniform(-1.2, 1.2)), z=float(rng.uniform(1.0, 2.2)),
                           sx=float(rng.uniform(0.2, 0.8)), sy=float(rng.uniform(0.2, 0.8)), power=float(rng.uniform(0.4, 1.0)),
                           color=[1 + tint, 1.0, 1 - tint]))
    n = int(rng.integers(3, 6)); objs = []
    kinds = ["mug", "book", "box"]                                         # the moved one is never the bottle
    for i in range(n):
        kind = kinds[rng.integers(3)] if i == 0 else ["mug", "bottle", "book", "box"][rng.integers(4)]
        for _ in range(200):
            o = new_object(rng, kind); o["x"], o["y"] = [float(v) for v in rng.uniform(-LIM, LIM, 2)]
            if free(o, objs):
                objs.append(o); break
    for _ in range(500):                                                   # move object 0
        a = dict(objs[0]); ang = rng.uniform(0, 2 * np.pi); dist = rng.uniform(0.15, 0.35)
        a["x"], a["y"] = float(objs[0]["x"] + dist * np.cos(ang)), float(objs[0]["y"] + dist * np.sin(ang))
        if "yaw" in a:
            a["yaw"] = float(a["yaw"] + rng.uniform(-0.8, 0.8))
        if "handle" in a:
            a["handle"] = float(a["handle"] + rng.uniform(-1.0, 1.0))
        if free(a, objs[1:]):
            break
    else:
        raise RuntimeError("could not place the moved object")
    return dict(lights=lights, before=objs, after=[a] + objs[1:], desk_rough=float(rng.uniform(0.25, 0.8)))


def proxies(objs_true, rng, moved_after=None):
    """primitive fit with GS-like errors; the SAME error for the moved object before / after"""
    out = []
    for o in objs_true:
        p = {k: v for k, v in o.items() if k not in ("handle", "color")}
        for k in ("r", "h", "w", "d"):
            if k in p:
                p[k] = float(p[k] * (1 + rng.normal(0, 0.05)))
        p["x"] = float(p["x"] + rng.normal(0, 0.003)); p["y"] = float(p["y"] + rng.normal(0, 0.003))
        if "yaw" in p:
            p["yaw"] = float(p["yaw"] + rng.normal(0, 0.05))
        out.append(p)
    return out


def shift(proxy0, true_b, true_a):
    """after-proxy of the moved object = before-proxy moved by the COMMANDED edit (true displacement / rotation)"""
    p = dict(proxy0); p["x"] += true_a["x"] - true_b["x"]; p["y"] += true_a["y"] - true_b["y"]
    if "yaw" in p:
        p["yaw"] += true_a["yaw"] - true_b["yaw"]
    return p


# ------------------------------------------------------------------ blender helpers -------------------------------------
def add_mask(m, value):
    nt = m.node_tree; e = nt.nodes.new("ShaderNodeEmission"); e.name = "Mask"
    e.inputs["Color"].default_value = (value, value, value, 1); e.inputs["Strength"].default_value = 1.0


def set_mode(mats, mode):
    for m in mats:
        nt = m.node_tree; src = {"normal": "Principled BSDF", "albedo": "Emission", "mask": "Mask"}[mode]
        nt.links.new(nt.nodes[src].outputs[0], nt.nodes["Material Output"].inputs["Surface"])


def build_room(sc, seed):
    mats = []
    desk = bs.material("desk", bs.wood(seed)); desk.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = sc["desk_rough"]
    add_mask(desk, 0.0); mats.append(desk)
    bs.add_mesh("desk", desk, bpy.ops.mesh.primitive_plane_add, size=1.6, location=(0, 0, 0))
    room = bs.material("room", bs.flat((0.6, 0.6, 0.58))); add_mask(room, 0.0); mats.append(room)
    bs.add_mesh("room", room, bpy.ops.mesh.primitive_cube_add, size=1.0, location=(0, 0, (2.3 - 0.75) / 2))
    r = bpy.context.active_object; r.scale = (5.0, 5.0, 3.05)
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.flip_normals(); bpy.ops.object.mode_set(mode="OBJECT")
    for i, L in enumerate(sc["lights"]):
        ld = bpy.data.lights.new(f"panel{i}", "AREA"); ld.shape = "RECTANGLE"; ld.size = L["sx"]; ld.size_y = L["sy"]
        ld.energy = 120.0 * L["power"] * L["sx"] * L["sy"] / 0.36; ld.color = L["color"]
        lo = bpy.data.objects.new(f"panel{i}", ld); lo.location = (L["x"], L["y"], L["z"]); bpy.context.scene.collection.objects.link(lo)
    return mats


def add_obj(o, mats, tag):
    m = bs.material(f"m_{tag}", bs.flat(o["color"])); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.4
    add_mask(m, 1.0); mats.append(m); made = []
    if o["type"] == "cyl":
        made.append(bs.add_mesh(tag, m, bpy.ops.mesh.primitive_cylinder_add, vertices=64, radius=o["r"], depth=o["h"], location=(o["x"], o["y"], o["h"] / 2)))
        if "handle" in o:
            R = 0.3 * o["h"]; a = o["handle"]
            c = (o["x"] + (o["r"] + 0.4 * R) * math.cos(a), o["y"] + (o["r"] + 0.4 * R) * math.sin(a), o["h"] / 2)
            made.append(bs.add_mesh(tag + "_h", m, bpy.ops.mesh.primitive_torus_add, major_radius=R, minor_radius=0.007,
                                    location=c, rotation=(math.pi / 2, 0, a)))
    else:
        ob = bs.add_mesh(tag, m, bpy.ops.mesh.primitive_cube_add, size=1.0, location=(o["x"], o["y"], o["h"] / 2))
        ob.scale = (o["w"], o["d"], o["h"]); ob.rotation_euler = (0, 0, o["yaw"]); made.append(ob)
    return made


def remove(objs):
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)


def render_mask(mats, path):
    sc = bpy.context.scene; s0, d0 = sc.cycles.samples, sc.cycles.use_denoising
    sc.cycles.samples, sc.cycles.use_denoising = 16, False
    set_mode(mats, "mask"); m = bs.render(path).mean(-1) > 0.3; set_mode(mats, "normal")
    sc.cycles.samples, sc.cycles.use_denoising = s0, d0
    return m


def main(OUT, SEED):
    rng = np.random.default_rng(20_000 + SEED)
    sc = random_complex(rng)
    pb = proxies(sc["before"], rng); pa = [shift(pb[0], sc["before"][0], sc["after"][0])] + pb[1:]
    name = f"cx_{SEED:03d}"; tmp = os.path.join(OUT, "_exr"); os.makedirs(tmp, exist_ok=True)
    bs.reset(); mats = build_room(sc, SEED)
    static = []
    for i, o in enumerate(sc["before"][1:]):
        static += add_obj(o, mats, f"s{i}")
    I_empty = bs.render(os.path.join(tmp, f"{name}_empty.exr"))
    mv = add_obj(sc["before"][0], mats, "mv_b")
    I_b = bs.render(os.path.join(tmp, f"{name}_before.exr"))
    set_mode(mats, "albedo"); alb = bs.render(os.path.join(tmp, f"{name}_alb.exr")); set_mode(mats, "normal")
    fb = render_mask(mats, os.path.join(tmp, f"{name}_mb.exr"))
    remove(mv); mv = add_obj(sc["after"][0], mats, "mv_a")
    I_a = bs.render(os.path.join(tmp, f"{name}_after.exr"))
    fa = render_mask(mats, os.path.join(tmp, f"{name}_ma.exr"))
    sc_out = dict(lights=sc["lights"], before=pb, after=pa)
    bs.save(OUT, name, SEED, sc_out, alb, I_empty, I_b, I_a, fb, fa,
            extra=dict(objects_before_TRUE=json.dumps(sc["before"]), objects_after_TRUE=json.dumps(sc["after"]),
                       desk_roughness_HIDDEN=sc["desk_rough"]))


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    os.makedirs(argv[0], exist_ok=True)
    main(argv[0], int(argv[1]))
