import json
import math
import os
import random
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(os.environ.get("KAI_ROOM_WORKSPACE", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
TEX = OUT / "textures"
TEX.mkdir(exist_ok=True)
random.seed(12)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
collections = {}
for name in ["Architecture", "Furniture", "Decor", "Lighting", "Anchors", "Cameras"]:
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    collections[name] = c


def move(o, coll):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    collections[coll].objects.link(o)
    return o


def mat(name, color, rough=0.65, metal=0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    return m


plaster = mat("Warm lime plaster", (0.66, 0.60, 0.49))
trim = mat("Ivory painted wood", (0.75, 0.70, 0.60))
oak = mat("Oiled oak", (0.31, 0.17, 0.075))
brass = mat("Brushed brass", (0.38, 0.23, 0.08), 0.32, 0.72)
sage = mat("Sage linen", (0.18, 0.27, 0.21), 0.95)
cream = mat("Natural linen shade", (0.8, 0.69, 0.49), 0.9)
ink = mat("Charcoal", (0.025, 0.033, 0.032))
ceramic = mat("Glazed celadon", (0.25, 0.43, 0.37), 0.26)
soil = mat("Potting soil", (0.032, 0.019, 0.01))
leafmat = mat("Leaves", (0.055, 0.18, 0.075))


def box(name, loc, size, material, coll="Architecture", bevel=0.012):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("Soft manufactured edges", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        o.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    o.data.materials.append(material)
    return move(o, coll)


def cyl(name, loc, r, depth, material, r2=None, coll="Decor"):
    bpy.ops.mesh.primitive_cone_add(
        vertices=32,
        radius1=r,
        radius2=r if r2 is None else r2,
        depth=depth,
        location=loc,
    )
    o = bpy.context.object
    o.name = name
    o.data.materials.append(material)
    for p in o.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    return move(o, coll)


def empty(name, loc, coll="Anchors"):
    o = bpy.data.objects.new(name, None)
    collections[coll].objects.link(o)
    o.location = loc
    o.empty_display_size = 0.12
    return o


def anchor(name, loc, **props):
    o = empty(name, loc)
    for k, v in props.items():
        o[k] = v
    return o


def imported(asset, name, height, loc, angle=0):
    bpy.ops.import_scene.gltf(
        filepath=str(OUT / "sources" / asset / (asset + "_1k.gltf"))
    )
    meshes = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    o = meshes[0]
    o.name = name
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    pts = [o.matrix_world @ Vector(v) for v in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    scale = height / (hi.z - lo.z)
    center = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    for v in o.data.vertices:
        v.co = (o.matrix_world @ v.co - center) * scale
    o.matrix_world.identity()
    o.location = loc
    o.rotation_euler.z = angle
    o["source"] = "https://polyhaven.com/a/" + asset
    o["license"] = "CC0-1.0"
    o["customizable"] = True
    move(o, "Furniture")
    return o


# Real floor is z=0; glTF exports to Three.js Y=0. Back wall becomes Z=-2.35.
floor = box("Floor | oak boards", (0, -0.35, -0.065), (5.4, 6.0, 0.13), oak, bevel=0)
box("Back wall left pier", (-2.0, 2.35, 1.4), (1.4, 0.15, 2.8), plaster)
box("Back wall right", (1.2, 2.35, 1.4), (3.0, 0.15, 2.8), plaster)
box("Ceiling", (0, -0.35, 2.85), (5.4, 6, 0.1), trim)
box("Window wall below", (-0.8, 2.35, 0.48), (1, 0.15, 0.96), plaster)
box("Window wall header", (-0.8, 2.35, 2.64), (1, 0.15, 0.32), plaster)
box("Left wall", (-2.7, -0.35, 1.4), (0.14, 6, 2.8), plaster)
box("Right wall", (2.7, -0.35, 1.4), (0.14, 6, 2.8), plaster)
for x in [-2.63, 2.63]:
    box("Side skirting", (x, -0.35, 0.055), (0.035, 6, 0.11), trim)
box("Back skirting", (0, 2.25, 0.055), (5.3, 0.035, 0.11), trim)
# Window is an actual opening, with inset sash, sill and a luminous dusk panel.
sky = mat("Late afternoon sky", (0.42, 0.62, 0.7))
p = sky.node_tree.nodes.get("Principled BSDF")
p.inputs["Emission Color"].default_value = (0.42, 0.62, 0.7, 1)
p.inputs["Emission Strength"].default_value = 0.5
box("Beyond window", (-0.8, 2.46, 1.72), (0.98, 0.015, 1.52), sky, bevel=0)
for x in [-1.32, -0.28]:
    box("Window jamb", (x, 2.23, 1.72), (0.065, 0.13, 1.57), trim)
for z in [0.96, 2.48]:
    box("Window rail", (-0.8, 2.23, z), (1.1, 0.13, 0.065), trim)
box("Window sill", (-0.8, 2.12, 0.94), (1.2, 0.4, 0.055), oak)
box("Window center mullion", (-0.8, 2.20, 1.72), (0.035, 0.08, 1.5), trim)
box("Window transom", (-0.8, 2.20, 1.72), (1.04, 0.08, 0.035), trim)

desk = imported("wooden_table_02", "Desk", 0.74, (-1.25, 1.65, 0))
chair = imported(
    "painted_wooden_chair_02", "Desk chair", 0.94, (-1.3, 0.82, 0), math.pi
)
shelf = imported("steel_frame_shelves_01", "Bookcase", 1.85, (1.65, 2.00, 0))
anchor("Desk_Surface", (-1.25, 1.65, 0.74), surface="desk", height=0.74)
anchor(
    "Chair_Seat",
    (-1.3, 0.82, 0.44),
    surface="seat",
    facing="back wall; calibrate animation before use",
)
anchor("Kai_Stand", (0, 0, 0), radius=0.55)
anchor("Walk_Left", (-0.55, 0, 0))
anchor("Walk_Right", (0.55, 0, 0))
anchor(
    "Room_Layout",
    (0, 0, 0),
    units="meters",
    walkBounds=[-0.55, 0.55, -0.3, 0.3],
    floorHeight=0,
)

# Restrained personal effects, each editable and rooted at its supporting surface.
bookcolors = [
    (0.22, 0.32, 0.29),
    (0.43, 0.20, 0.13),
    (0.67, 0.58, 0.4),
    (0.2, 0.26, 0.33),
]
for i in range(7):
    h = random.uniform(0.18, 0.25)
    box(
        f"Book {i:02d}",
        (1.34 + i * 0.075, 1.98, 0.974 + h / 2),
        (0.06, 0.18, h),
        mat(f"Book cloth {i:02d}", bookcolors[i % 4]),
        "Decor",
        0.003,
    )
box("Notebook", (-1.30, 1.53, 0.754), (0.24, 0.18, 0.028), sage, "Decor", 0.004)
box("Notebook pages", (-1.30, 1.53, 0.755), (0.23, 0.17, 0.018), cream, "Decor", 0.002)
box("Pen", (-1.28, 1.52, 0.774), (0.13, 0.009, 0.009), brass, "Decor", 0.003)
# Open lathed mug with handle and liquid below the lip.
profile = [
    (0.032, 0),
    (0.039, 0.008),
    (0.043, 0.082),
    (0.041, 0.09),
    (0.035, 0.09),
    (0.035, 0.015),
    (0.0, 0.015),
]
verts = []
faces = []
for r, z in profile:
    for i in range(32):
        verts.append(
            (r * math.cos(i * math.tau / 32), r * math.sin(i * math.tau / 32), z)
        )
for j in range(len(profile) - 1):
    for i in range(32):
        a = j * 32 + i
        b = j * 32 + (i + 1) % 32
        faces.append((a, b, b + 32, a + 32))
mesh = bpy.data.meshes.new("Mug vessel")
mesh.from_pydata(verts, [], faces)
mesh.update()
mug = bpy.data.objects.new("Tea mug", mesh)
collections["Decor"].objects.link(mug)
mug.location = (-0.95, 1.42, 0.74)
mesh.materials.append(ceramic)
for p in mesh.polygons:
    p.use_smooth = True
bpy.ops.mesh.primitive_torus_add(
    major_segments=24,
    minor_segments=8,
    location=(-0.899, 1.42, 0.785),
    major_radius=0.025,
    minor_radius=0.006,
    rotation=(math.pi / 2, 0, 0),
)
handle = bpy.context.object
handle.name = "Mug handle"
handle.data.materials.append(ceramic)
move(handle, "Decor")
handle.parent = mug
handle.matrix_parent_inverse = mug.matrix_world.inverted()
cyl("Tea", (-0.95, 1.42, 0.813), 0.034, 0.002, mat("Tea", (0.10, 0.045, 0.012), 0.18))
anchor("Mug_Contact", (-0.95, 1.42, 0.74), surface="desk", prop="Tea mug")

# Two practical lamps, original models chosen for simple silhouettes and few triangles.
for name, x, y, base, stem in [
    ("Desk lamp", -1.6, 1.8, 0.74, 0.29),
    ("Floor lamp", 0.93, 1.8, 0, 1.38),
]:
    parent = empty(name, (x, y, base), "Furniture")
    parent["customizable"] = True
    parts = [
        cyl(
            name + " base",
            (x, y, base + 0.016),
            0.10 if base else 0.17,
            0.032,
            brass,
            coll="Furniture",
        ),
        cyl(
            name + " stem",
            (x, y, base + stem / 2),
            0.012,
            stem,
            brass,
            coll="Furniture",
        ),
        cyl(
            name + " shade",
            (x, y, base + stem + 0.10),
            0.18 if base else 0.25,
            0.23,
            cream,
            r2=0.105 if base else 0.16,
            coll="Furniture",
        ),
    ]
    for o in parts:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    glow = mat(name + " warm diffuser", (1, 0.72, 0.35))
    p = glow.node_tree.nodes.get("Principled BSDF")
    p.inputs["Emission Color"].default_value = (1, 0.53, 0.19, 1)
    p.inputs["Emission Strength"].default_value = 0.8
    cyl(
        name + " diffuser",
        (x, y, base + stem - 0.011),
        0.17 if base else 0.24,
        0.004,
        glow,
    )
    data = bpy.data.lights.new(name + " practical", "POINT")
    data.energy = 18 if base else 45
    data.color = (1, 0.66, 0.35)
    data.shadow_soft_size = 0.18
    light = bpy.data.objects.new(name + " practical", data)
    collections["Lighting"].objects.link(light)
    light.location = (x, y, base + stem - 0.05)

# Rounded rug below the feet, no raised geometry through the avatar soles.
box("Woven rug", (0, -0.12, -0.001), (1.65, 1.65, 0.004), sage, "Furniture", 0.002)
# Plant in the window; restrained organic shapes.
cyl(
    "Terracotta planter",
    (-1.13, 2.10, 1.02),
    0.072,
    0.16,
    mat("Terracotta", (0.43, 0.18, 0.10)),
    r2=0.09,
)
cyl("Soil", (-1.13, 2.10, 1.101), 0.079, 0.005, soil)
for i in range(9):
    a = i * 2.4
    z = 1.16 + i * 0.018
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=12,
        ring_count=6,
        location=(-1.13 + math.cos(a) * 0.065, 2.10 + math.sin(a) * 0.065, z),
    )
    o = bpy.context.object
    o.name = "Plant leaf"
    o.scale = (0.065, 0.023, 0.018)
    o.rotation_euler = (0, 0.3, a)
    o.data.materials.append(leafmat)
    move(o, "Decor")
# Framed original abstract print, calm colors and no text competing with Kai.
box("Print frame", (0.27, 2.23, 1.81), (0.55, 0.045, 0.66), oak, "Decor", 0.008)
box("Print paper", (0.27, 2.202, 1.81), (0.49, 0.009, 0.60), cream, "Decor", 0)
for i, (x, z, r) in enumerate([(0.18, 1.9, 0.10), (0.32, 1.75, 0.13)]):
    o = cyl(
        "Abstract print shape",
        (x, 2.19, z),
        r,
        0.003,
        mat("Print pigment" + str(i), [(0.45, 0.25, 0.12), (0.23, 0.35, 0.29)][i]),
    )
    o.rotation_euler.x = math.pi / 2

# Small repeating original texture, also exported as PBR base color.
N = 512
rng = np.random.default_rng(5)
yy, xx = np.mgrid[0:N, 0:N]
grain = np.sin(xx * 0.19 + np.sin(yy * 0.015) * 2) * 0.025 + rng.normal(
    0, 0.008, (N, N)
)
pixels = np.ones((N, N, 4), dtype=np.float32)
for c, base in enumerate([0.48, 0.32, 0.17]):
    pixels[:, :, c] = np.clip(base + grain, 0, 1)
img = bpy.data.images.new("Original oak grain", width=N, height=N)
img.pixels.foreach_set(pixels.ravel())
img.filepath_raw = str(TEX / "oak-grain.png")
img.file_format = "PNG"
img.save()
node = oak.node_tree.nodes.new("ShaderNodeTexImage")
node.image = img
oak.node_tree.links.new(
    node.outputs["Color"],
    oak.node_tree.nodes.get("Principled BSDF").inputs["Base Color"],
)
# Floor boards with subtle seams are kept as one mesh for the runtime.
for i in range(19):
    box(
        "Board seam",
        (-2.565 + i * 0.285, -0.35, 0.0003),
        (0.0025, 6, 0.0005),
        mat(f"Seam {i:02d}", (0.15, 0.09, 0.045)),
        bevel=0,
    )
bpy.ops.object.select_all(action="DESELECT")
for o in list(collections["Architecture"].objects):
    if o.name.startswith("Board seam"):
        o.select_set(True)
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
bpy.context.object.name = "Floor board joints"


def area(name, loc, target, power, color, size):
    d = bpy.data.lights.new(name, "AREA")
    d.energy = power
    d.color = color
    d.shape = "DISK"
    d.size = size
    o = bpy.data.objects.new(name, d)
    collections["Lighting"].objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()


area("Window soft daylight", (-0.8, 1.9, 2), (0, 0, 0.5), 160, (0.76, 0.87, 1), 1.3)
area("Front bounce", (0, -2, 2.5), (0, 1, 1), 220, (1, 0.83, 0.65), 4)
scene.world = bpy.data.worlds.new("Warm ambient")
scene.world.color = (0.22, 0.22, 0.22)


def camera(name, loc, target, lens):
    d = bpy.data.cameras.new(name)
    d.lens = lens
    o = bpy.data.objects.new(name, d)
    collections["Cameras"].objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()
    return o


cam = camera("Landscape 1280x800", (0, -3.05, 1.05), (0, 1, 1.05), 26)
camera("Portrait 800x1280", (0, -3.05, 0.86), (0, 1, 0.86), 26)
scene.camera = cam
scene.render.engine = "CYCLES"
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.resolution_x = 1280
scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = "AgX"
scene["runtime"] = (
    "Three.js; meters; floor Y=0; +Z toward viewer; authored Blender Z-up"
)
scene["interaction_note"] = (
    "Indoor Sit follows Chair_Seat; other scenes retain the procedural stool."
)
# Export meshes + empties only. Runtime light rig remains owned by Kai.
bpy.ops.object.select_all(action="DESELECT")
for o in scene.objects:
    if o.type in {"MESH", "EMPTY"}:
        o.select_set(True)
bpy.ops.export_scene.gltf(
    filepath=str(OUT / "kai-main-room-v2.glb"),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_extras=True,
    export_cameras=False,
    export_lights=False,
    export_animations=False,
    export_image_format="AUTO",
)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
scene.render.filepath = str(OUT / "blender-landscape.png")
bpy.ops.render.render(write_still=True)
scene.camera = bpy.data.objects["Portrait 800x1280"]
scene.render.resolution_x = 800
scene.render.resolution_y = 1280
scene.render.filepath = str(OUT / "blender-portrait.png")
bpy.ops.render.render(write_still=True)
stats = {
    "objects": len(scene.objects),
    "triangles": sum(len(o.data.polygons) for o in scene.objects if o.type == "MESH"),
    "glbBytes": (OUT / "kai-main-room-v2.glb").stat().st_size,
}
(OUT / "build-stats.json").write_text(json.dumps(stats, indent=2))
print("BUILD_DONE", stats)
