"""Physically based version of the desk-shadow scenes, rendered with Blender Cycles (path tracing).
Same random scene parameters as sim.random_scene (lights, object, move), but rendered with:
  real area lights, a room (floor, 4 walls, ceiling) that bounces light, object colour bleeding onto the desk,
  a procedural wood texture, path-tracing noise (+ the same sensor noise as sim.py).
Output npz has exactly the format of sim.py, so evaluate.py / bench.py / solver_ref.py work unchanged.
  I_* = top-down orthographic linear render (desk square of side TABLE = 1 m, RES x RES pixels)
  albedo = emission-only render of the same colour graph (exact per-pixel albedo); E_* = I / albedo (luminance)
usage: blender --background --factory-startup --python blender_scene.py -- <out_dir> <seed> [--samples 256]
"""
import json
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim  # noqa: E402  (random_scene, desk_points, footprint, TABLE, RES)

SAMPLES = 256
NOISE = 0.005


# ------------------------------------------------------------------ scene setup ---------------------------------------
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"; prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    sc.cycles.device = "GPU"
    sc.cycles.samples = SAMPLES; sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6; sc.cycles.diffuse_bounces = 4
    sc.render.resolution_x = sc.render.resolution_y = sim.RES; sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "OPEN_EXR"; sc.render.image_settings.color_depth = "32"
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
    cam = bpy.data.cameras.new("cam"); cam.type = "ORTHO"; cam.ortho_scale = sim.TABLE
    co = bpy.data.objects.new("cam", cam); co.location = (0, 0, 1.5); co.rotation_euler = (0, 0, 0)
    sc.collection.objects.link(co); sc.camera = co
    return sc


def material(name, color_fn):
    """principled diffuse material; color_fn(nodes, links) -> colour output socket. Returns (mat, bsdf link, emission node)"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.8
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = 1.0
    col = color_fn(nt.nodes, nt.links)
    nt.links.new(col, bsdf.inputs["Base Color"]); nt.links.new(col, em.inputs["Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def to_albedo_mode(mats, on):
    """swap every material's output between the BSDF (normal render) and its emission (albedo render)"""
    for m in mats:
        nt = m.node_tree; out = nt.nodes["Material Output"]
        src = nt.nodes["Emission"].outputs[0] if on else nt.nodes["Principled BSDF"].outputs[0]
        nt.links.new(src, out.inputs["Surface"])


def wood(seed):
    def fn(nodes, links):
        tc = nodes.new("ShaderNodeTexCoord"); mp = nodes.new("ShaderNodeMapping")
        mp.inputs["Location"].default_value = (seed * 0.37 % 1, seed * 0.61 % 1, 0)
        wave = nodes.new("ShaderNodeTexWave"); wave.inputs["Scale"].default_value = 6.0
        wave.inputs["Distortion"].default_value = 4.0; wave.inputs["Detail"].default_value = 3.0
        noise = nodes.new("ShaderNodeTexNoise"); noise.inputs["Scale"].default_value = 3.0
        mix = nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.inputs["Factor"].default_value = 0.35
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (0.30, 0.18, 0.09, 1); ramp.color_ramp.elements[1].color = (0.52, 0.36, 0.20, 1)
        links.new(tc.outputs["Object"], mp.inputs["Vector"]); links.new(mp.outputs["Vector"], wave.inputs["Vector"])
        links.new(mp.outputs["Vector"], noise.inputs["Vector"])
        links.new(wave.outputs["Fac"], mix.inputs["A"]); links.new(noise.outputs["Fac"], mix.inputs["B"])
        links.new(mix.outputs["Result"], ramp.inputs["Fac"])
        return ramp.outputs["Color"]
    return fn


def flat(rgb):
    def fn(nodes, links):
        n = nodes.new("ShaderNodeRGB"); n.outputs[0].default_value = (*rgb, 1); return n.outputs[0]
    return fn


def add_mesh(name, mat, op, **kw):
    op(**kw); o = bpy.context.active_object; o.name = name
    o.data.materials.append(mat); return o


def build_static(sc_def, seed):
    """desk + room + lights (everything except the object)"""
    mats = []
    desk_m = material("desk", wood(seed)); mats.append(desk_m)
    add_mesh("desk", desk_m, bpy.ops.mesh.primitive_plane_add, size=1.6, location=(0, 0, 0))
    room_m = material("room", flat((0.6, 0.6, 0.58))); mats.append(room_m)
    # room: floor 0.75 m below the desk, ceiling 2.3 m above, walls at +-2.5 m (normals inward)
    add_mesh("room", room_m, bpy.ops.mesh.primitive_cube_add, size=1.0, location=(0, 0, (2.3 - 0.75) / 2))
    room = bpy.context.active_object; room.scale = (5.0, 5.0, 2.3 + 0.75)
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.flip_normals(); bpy.ops.object.mode_set(mode="OBJECT")
    for i, L in enumerate(sc_def["lights"]):
        if L["sx"] > 3:                                   # sim's ceiling-wide indirect panel -> the room bounce does this
            continue
        ld = bpy.data.lights.new(f"panel{i}", "AREA"); ld.shape = "RECTANGLE"; ld.size = L["sx"]; ld.size_y = L["sy"]
        ld.energy = 120.0 * L["power"] * L["sx"] * L["sy"] / 0.36
        lo = bpy.data.objects.new(f"panel{i}", ld); lo.location = (L["x"], L["y"], L["z"])   # area lights face -Z by default
        bpy.context.scene.collection.objects.link(lo)
    return mats


def add_object(ob, mats):
    m = material("obj", flat(ob["color"])); mats.append(m)
    if ob["type"] == "cyl":
        o = add_mesh("obj", m, bpy.ops.mesh.primitive_cylinder_add, vertices=64, radius=ob["r"], depth=ob["h"],
                     location=(ob["x"], ob["y"], ob["h"] / 2))
    else:
        o = add_mesh("obj", m, bpy.ops.mesh.primitive_cube_add, size=1.0, location=(ob["x"], ob["y"], ob["h"] / 2))
        o.scale = (ob["w"], ob["d"], ob["h"]); o.rotation_euler = (0, 0, ob["yaw"])
    return o


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path); a = np.array(img.pixels[:], dtype=np.float32).reshape(sim.RES, sim.RES, 4)[::-1, :, :3]
    bpy.data.images.remove(img); return a


# ------------------------------------------------------------------ main ------------------------------------------------
def main(OUT, SEED):
  sc_def = sim.random_scene(np.random.default_rng(10_000 + SEED))
  name = f"bl_{SEED:03d}"; tmp = os.path.join(OUT, "_exr"); os.makedirs(tmp, exist_ok=True)
  reset(); mats = build_static(sc_def, SEED)
  I_empty = render(os.path.join(tmp, f"{name}_empty.exr"))
  to_albedo_mode(mats, True); alb = render(os.path.join(tmp, f"{name}_alb.exr")); to_albedo_mode(mats, False)
  o = add_object(sc_def["before"][0], mats); I_b = render(os.path.join(tmp, f"{name}_before.exr"))
  bpy.data.objects.remove(o, do_unlink=True)
  o = add_object(sc_def["after"][0], mats); I_a = render(os.path.join(tmp, f"{name}_after.exr"))
  save(OUT, name, SEED, sc_def, alb, I_empty, I_b, I_a,
       sim.footprint(sim.desk_points(), sc_def["before"][0]), sim.footprint(sim.desk_points(), sc_def["after"][0]))


def save(OUT, name, SEED, sc_def, alb, I_empty, I_b, I_a, fb, fa, extra=None):
  P = sim.desk_points()
  lum = lambda x: x.mean(-1)
  alum = np.maximum(lum(alb), 1e-4)
  E0, Eb, Ea = lum(I_empty) / alum, lum(I_b) / alum, lum(I_a) / alum
  s = float(max(I_b.max(), I_a.max())); rng = np.random.default_rng(SEED)
  np.savez_compressed(os.path.join(OUT, f"{name}.npz"), P=P, albedo=alb, E_empty=E0, E_before=Eb, E_after=Ea,
                      I_before=(I_b + rng.normal(0, NOISE * s, I_b.shape)) / s, I_after=(I_a + rng.normal(0, NOISE * s, I_a.shape)) / s,
                      I_before_clean=I_b / s, I_after_clean=I_a / s, fp_before=fb, fp_after=fa, scale=s,
                      objects_before=json.dumps(sc_def["before"]), objects_after=json.dumps(sc_def["after"]),
                      lights_HIDDEN=json.dumps(sc_def["lights"]), renderer="blender-cycles-" + bpy.app.version_string,
                      **(extra or {}))
  r = Eb / np.maximum(E0, 1e-6)
  print(f"BLENDER_DONE {name}: shadow ratio min {r[~fb].min():.3f}, <0.95: {(r[~fb] < 0.95).mean() * 100:.1f} %")


if __name__ == "__main__" and "--" in sys.argv and "blender_scene.py" in " ".join(sys.argv):
  argv = sys.argv[sys.argv.index("--") + 1:]
  if "--samples" in argv:
      SAMPLES = int(argv[argv.index("--samples") + 1])
  os.makedirs(argv[0], exist_ok=True)
  main(argv[0], int(argv[1]))
