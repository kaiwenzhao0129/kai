import json
import os
import struct
from pathlib import Path

import bpy

OUT = (
    Path(os.environ.get("KAI_ROOM_WORKSPACE", Path(__file__).resolve().parents[1]))
    / "outputs"
)
bpy.ops.wm.open_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))


def parent(child, root):
    o = bpy.data.objects.get(child)
    p = bpy.data.objects.get(root)
    if o and p:
        world = o.matrix_world.copy()
        o.parent = p
        o.matrix_world = world


for child in [
    "Notebook",
    "Notebook pages",
    "Pen",
    "Tea mug",
    "Desk_Surface",
    "Desk lamp",
]:
    parent(child, "Desk")
parent("Tea", "Tea mug")
parent("Mug_Contact", "Tea mug")
parent("Chair_Seat", "Desk chair")
bpy.data.objects["Chair_Seat"].location.z = 0.435
bpy.data.objects["Desk chair"].scale = (0.414 / 0.435,) * 3
bpy.data.objects["Chair_Seat"]["facing"] = (
    "Three.js +Z; seat height fitted to Manuka seated hip/foot measurements"
)
for o in list(bpy.data.objects):
    if o.name.startswith("Book "):
        parent(o.name, "Bookcase")
for lamp in ["Desk lamp", "Floor lamp"]:
    for part in [" diffuser", " practical"]:
        parent(lamp + part, lamp)
for part in ["Print paper", "Abstract print shape", "Abstract print shape.001"]:
    parent(part, "Print frame")
# Remove unused packed bake intermediates from this new project only.
for img in list(bpy.data.images):
    if img.users == 0 and img.name.startswith("Unfiltered irradiance"):
        bpy.data.images.remove(img)
s = bpy.context.scene
s.camera = bpy.data.objects["Landscape 1280x800"]
s.render.resolution_x = 1280
s.render.resolution_y = 800
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
for m in bpy.data.materials:
    if m.get("kaiLightmap"):
        m.node_tree.nodes.get("Principled BSDF").inputs[
            "Emission Strength"
        ].default_value = 1
bpy.ops.object.select_all(action="DESELECT")
for o in s.objects:
    if o.type in {"MESH", "EMPTY"}:
        o.select_set(True)
bpy.ops.export_scene.gltf(
    filepath=str(OUT / "kai-main-room-v2.glb"),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_extras=True,
    export_animations=False,
    export_lights=False,
    export_cameras=False,
)
# External working textures alongside the packed blend/self-contained GLB.
for img in bpy.data.images:
    if img.type == "IMAGE" and img.users and not img.name.startswith("Render"):
        img.save_render(
            str(OUT / "textures" / (Path(img.filepath).name or (img.name + ".png")))
        ) if not img.filepath else None
b = (OUT / "kai-main-room-v2.glb").read_bytes()
j = json.loads(b[20 : 20 + struct.unpack_from("<I", b, 12)[0]])
triangles = sum(
    j["accessors"][p["indices"]]["count"] // 3
    for m in j["meshes"]
    for p in m["primitives"]
    if "indices" in p
)
stats = {
    "glbBytes": len(b),
    "meshes": len(j["meshes"]),
    "triangles": triangles,
    "materials": len(j["materials"]),
    "images": len(j.get("images", [])),
    "nodes": len(j["nodes"]),
    "externalBuffers": any("uri" in q for q in j.get("buffers", [])),
    "externalImages": any("uri" in q for q in j.get("images", [])),
    "blenderCollections": [c.name for c in s.collection.children],
}
(OUT / "build-stats.json").write_text(json.dumps(stats, indent=2))
anchors = {
    o.name: {
        "blender": list(o.matrix_world.translation),
        "three": [
            o.matrix_world.translation.x,
            o.matrix_world.translation.z,
            -o.matrix_world.translation.y,
        ],
        "metadata": dict(o.items()),
    }
    for o in bpy.data.objects
    if o.type == "EMPTY"
    and o.name
    in [
        "Chair_Seat",
        "Desk_Surface",
        "Mug_Contact",
        "Kai_Stand",
        "Walk_Left",
        "Walk_Right",
        "Room_Layout",
    ]
}
(OUT / "interaction-anchors.json").write_text(
    json.dumps(anchors, indent=2, default=list)
)
print(stats)
