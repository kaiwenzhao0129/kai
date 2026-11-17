import os
from pathlib import Path

import bpy

ROOT = Path(os.environ.get("KAI_ROOM_WORKSPACE", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
bpy.ops.wm.open_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
s = bpy.context.scene
meshes = [o for o in s.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
    # Freeze UV choice for the source PBR maps before creating the lightmap UV.
    if not o.data.uv_layers:
        o.data.uv_layers.new(name="UVMap")
    o.data.uv_layers[0].name = "UVMap"
    for m in o.data.materials:
        if not m or not m.use_nodes:
            continue
        n = m.node_tree.nodes
        links = m.node_tree.links
        uv = n.get("Source UV") or n.new("ShaderNodeUVMap")
        uv.name = "Source UV"
        uv.uv_map = "UVMap"
        for tex in [t for t in n if t.type == "TEX_IMAGE"]:
            if not tex.inputs["Vector"].is_linked:
                links.new(uv.outputs["UV"], tex.inputs["Vector"])
    o.data.uv_layers.new(name="Lightmap")
    o.data.uv_layers.active_index = 1
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(island_margin=0.008)
bpy.ops.object.mode_set(mode="OBJECT")
img = bpy.data.images.new(
    "Baked room irradiance", width=2048, height=2048, alpha=False, float_buffer=False
)
img.colorspace_settings.name = "Non-Color"
mats = set(m for o in meshes for m in o.data.materials if m and m.use_nodes)
for m in mats:
    n = m.node_tree.nodes
    for t in n:
        t.select = False
    t = n.new("ShaderNodeTexImage")
    t.name = "Room irradiance"
    t.image = img
    t.select = True
    n.active = t
s.render.engine = "CYCLES"
s.cycles.samples = 16
s.render.bake.use_pass_direct = True
s.render.bake.use_pass_indirect = True
s.render.bake.use_pass_color = False
s.render.bake.margin = 8
bpy.ops.object.bake(type="DIFFUSE")
img.filepath_raw = str(OUT / "textures/room-irradiance.png")
img.file_format = "PNG"
img.save()
# PBR material remains intact; glTF emissive channel transports the irradiance
# atlas. The Kai loader moves it to Three's lightMap (uv1) and clears emission.
for m in mats:
    p = m.node_tree.nodes.get("Principled BSDF")
    if not p or p.inputs["Emission Strength"].default_value > 0:
        continue
    n = m.node_tree.nodes
    links = m.node_tree.links
    t = n.get("Room irradiance")
    uv = n.new("ShaderNodeUVMap")
    uv.uv_map = "Lightmap"
    links.new(uv.outputs["UV"], t.inputs["Vector"])
    links.new(t.outputs["Color"], p.inputs["Emission Color"])
    p.inputs["Emission Strength"].default_value = 1
    m["kaiLightmap"] = True
# Save editable Blender source without the transport-emission affecting renders.
for m in mats:
    if m.get("kaiLightmap"):
        m.node_tree.nodes.get("Principled BSDF").inputs[
            "Emission Strength"
        ].default_value = 0
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "kai-main-room-v2.blend"))
for m in mats:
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
print("BAKE_EXPORT_DONE", (OUT / "kai-main-room-v2.glb").stat().st_size)
