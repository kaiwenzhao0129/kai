"""blender -b --python fbx_slots.py -- out.json a.fbx [b.fbx ...]

Per FBX: {mesh: {"slots": [material names], "size": [x,y,z] sorted desc, metres}}.
`size` matches Unity's m_AABB (2 x extent) up to axis order, which is how
build_sets.py tells meshes apart when a prefab names them only by hashed ID.
"""

import json
import sys

import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :]
out = {}
for path in args[1:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=path, use_anim=False)
    info = {}
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        pts = [o.matrix_world @ v.co for v in o.data.vertices]
        if pts:
            lo = Vector(
                (min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))
            )
            hi = Vector(
                (max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))
            )
            size = sorted((hi - lo), reverse=True)
        else:
            size = [0, 0, 0]
        keys = o.data.shape_keys.key_blocks[1:] if o.data.shape_keys else []
        info[o.name] = {
            "slots": [
                s.material.name if s.material else None for s in o.material_slots
            ],
            "size": [round(float(s), 5) for s in size],
            # Faces per material slot: when a slot's name says nothing
            # ("Material.006"), size is what tells cloth from its metal trim.
            "slot_faces": [
                sum(1 for f in o.data.polygons if f.material_index == i)
                for i in range(len(o.material_slots))
            ],
            # Unity's m_BlendShapeWeights index into these, in this order
            # (Basis excluded - Unity has no basis shape).
            "shapes": [k.name for k in keys],
        }
    out[path] = info
with open(args[0], "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
