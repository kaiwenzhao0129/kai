import os
from pathlib import Path

import bpy
import numpy as np

OUT = (
    Path(os.environ.get("KAI_ROOM_WORKSPACE", Path(__file__).resolve().parents[1]))
    / "outputs"
)
bpy.ops.wm.open_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
img = bpy.data.images["Baked room irradiance"]
w, h = img.size
a = np.empty(w * h * 4, dtype=np.float32)
img.pixels.foreach_get(a)
a = a.reshape(h, w, 4)
# Low-frequency lighting benefits from spatial filtering; source PBR detail stays sharp.
for _unused in range(3):
    a = sum(np.roll(a, i, axis=0) for i in range(-2, 3)) / 5
    a = sum(np.roll(a, i, axis=1) for i in range(-2, 3)) / 5
img.pixels.foreach_set(a.ravel())
img.scale(1024, 1024)
img.filepath_raw = str(OUT / "textures/room-irradiance.png")
img.save()
# Force a fresh packed payload; Blender otherwise retains the original packed PNG.
fresh = bpy.data.images.load(
    str(OUT / "textures/room-irradiance.png"), check_existing=False
)
fresh.colorspace_settings.name = "Non-Color"
fresh.pack()
for m in bpy.data.materials:
    if m.use_nodes:
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image == img:
                n.image = fresh
img.name = "Unfiltered irradiance archive"
fresh.name = "Baked room irradiance"
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
for m in bpy.data.materials:
    if m.get("kaiLightmap"):
        m.node_tree.nodes.get("Principled BSDF").inputs[
            "Emission Strength"
        ].default_value = 1
bpy.ops.object.select_all(action="DESELECT")
for o in bpy.context.scene.objects:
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
