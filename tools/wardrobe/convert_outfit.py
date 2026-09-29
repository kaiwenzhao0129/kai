"""Convert one Booth outfit (FBX rigged to Manuka) into a web-loadable GLB.

    blender -b --python convert_outfit.py -- spec.json

spec.json (written by build_sets.py):
    {
      "fbx": "/abs/Casual2.fbx",
      "out_glb": "/abs/out/manukaji2/outfit.glb",
      "tex_dir": "/abs/out/manukaji2/tex",
      "max_tex": 1024,
      "bake": {"Casual2_A-ffffff":
                {"texture": "/abs/Casual2_A.png", "tint": [1,1,1]}, ...},
      "meshes": {"Casual2_Tops": ["Casual2_A-ffffff"], ...}     # baked key per slot
    }

Every texture a set can show - its default and every colourway - is "baked"
here: the base texture multiplied by the Unity material's _Color, downscaled,
saved as .webp. A material with no texture becomes a small swatch of its
colour. So the runtime never tints anything; a colourway is just a list of
files. The GLB itself carries the default colourway, embedded.

Materials are plain glTF with the baked texture; the runtime replaces them with
a clone of Manuka's own MToon costume material, so every set shades like the
uniform she ships in. Each material is named "<mesh>#<slot>" so the runtime
knows which slot a primitive came from.
"""

import json
import os
import sys

import bpy
import numpy as np

with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
    spec = json.load(fh)
os.makedirs(spec["tex_dir"], exist_ok=True)
os.makedirs(os.path.dirname(spec["out_glb"]), exist_ok=True)
MAX = int(spec.get("max_tex", 1024))

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=spec["fbx"], use_anim=False)

# A pack's prefab may move the whole accessory from where its FBX has it (the
# Quest Gear hat's root sits 11.87 cm lower in Unity). Blender axes, metres.
if spec.get("offset"):
    for o in bpy.data.objects:
        if o.parent is None:
            o.location.x += spec["offset"][0]
            o.location.y += spec["offset"][1]
            o.location.z += spec["offset"][2]
    bpy.context.view_layer.update()


def graft_onto_body(base_fbx: str, attach_to: str) -> None:
    """Give an accessory a body to hang from.

    A hair or earring rig has none of Manuka's body bones (Lemon hair: 178
    bones, zero shared), so the runtime could neither place it nor make it
    follow her head. Import the base Manuka armature from the same pack
    family, merge the accessory's armature into it with its roots under
    `attach_to`, and point the meshes at the merged rig. The GLB then carries
    Hips...Head like any outfit, and the runtime binds it the same way.
    """
    # A rigid accessory (the Quest Gear hat) has no armature at all: its mesh
    # is modelled where it sits on the avatar, and Unity parents it to the head.
    # It is bound whole to `attach_to` below instead of being merged.
    accessory = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    # Where the accessory's meshes really are, taken BEFORE the join: joining
    # reparents them onto the body armature keeping their local transform, so
    # an accessory armature with a unit scale (the earrings': 0.001) leaves
    # them 1000x too big the moment it is merged away.
    placed = {
        o.name: o.matrix_world.copy() for o in bpy.data.objects if o.type == "MESH"
    }
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=base_fbx, use_anim=False)
    added = [o for o in bpy.data.objects if o not in before]
    body = next(o for o in added if o.type == "ARMATURE")
    for o in added:
        if o.type == "MESH":
            bpy.data.objects.remove(o, do_unlink=True)  # only its skeleton is wanted
    if accessory is None:
        for o in bpy.data.objects:
            if o.type == "MESH" and o.name in placed:
                group = o.vertex_groups.new(name=attach_to)
                group.add(range(len(o.data.vertices)), 1.0, "REPLACE")
                o.modifiers.new("Armature", "ARMATURE").object = body
        accessory = body  # nothing to merge
        roots, shared = [], set()
    else:
        roots = [b.name for b in accessory.data.bones if b.parent is None]
        # Bones the body already has (an earring rig's own `Head`) keep the
        # body's; the accessory's copy would be renamed by the join and left
        # dangling.
        shared = {b.name for b in accessory.data.bones} & {
            b.name for b in body.data.bones
        }
        bpy.ops.object.select_all(action="DESELECT")
        accessory.select_set(True)
        body.select_set(True)
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.join()
    bpy.ops.object.mode_set(mode="EDIT")
    edit = body.data.edit_bones
    anchor = edit.get(attach_to)
    for name in roots:
        bone = edit.get(name)
        if bone is None and name in shared:
            bone = edit.get(f"{name}.001")
        if bone is not None and bone != anchor and bone.parent is None:
            bone.parent = anchor
            bone.use_connect = False
    for name in shared:
        dup = edit.get(f"{name}.001")
        if dup is not None:
            for child in list(dup.children):
                child.parent = edit.get(name)
            edit.remove(dup)
    bpy.ops.object.mode_set(mode="OBJECT")
    for o in bpy.data.objects:
        if o.type == "MESH":
            for mod in o.modifiers:
                if mod.type == "ARMATURE":
                    mod.object = body
            o.parent = body
            if o.name in placed:
                o.matrix_world = placed[o.name]

    # Bake object transforms into the data - the armature first, then the
    # meshes. The packs' FBXs carry unit scales on their objects (the earrings'
    # armature is scale 0.001, the meshes inherit it), which Blender honours
    # but glTF's skinned-mesh export only half does: the earrings came out
    # 1000x too big beside a metre-scale skeleton. Applied, bones and vertices
    # simply are where Blender shows them.
    def apply(objs):
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        if objs:
            bpy.context.view_layer.objects.active = objs[0]
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    apply([body])
    apply([o for o in bpy.data.objects if o.type == "MESH"])


if spec.get("base_armature"):
    graft_onto_body(spec["base_armature"], spec.get("attach_to", "Head"))


def to_srgb(x):
    return np.where(
        x <= 0.0031308,
        x * 12.92,
        1.055 * np.power(np.clip(x, 0, None), 1 / 2.4) - 0.055,
    )


def to_linear(x):
    return np.where(
        x <= 0.04045, x / 12.92, np.power((np.clip(x, 0, None) + 0.055) / 1.055, 2.4)
    )


def rgb_hsv(c):
    mx, mn = c.max(axis=1), c.min(axis=1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-6
    r, g, b = c[:, 0], c[:, 1], c[:, 2]
    rm = nz & (mx == r)
    gm = nz & (mx == g) & ~rm
    bm = nz & ~rm & ~gm
    h[rm] = ((g - b)[rm] / d[rm]) % 6
    h[gm] = (b - r)[gm] / d[gm] + 2
    h[bm] = (r - g)[bm] / d[bm] + 4
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0)
    return np.stack([h / 6.0, s, mx], axis=1)


def hsv_rgb(hsv):
    h, s, v = hsv[:, 0] * 6.0, hsv[:, 1], hsv[:, 2]
    i = np.floor(h).astype(int) % 6
    f = h - np.floor(h)
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    out = np.empty((len(h), 3), dtype=np.float32)
    for k, (a, b_, c_) in enumerate(
        [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)]
    ):
        m = i == k
        out[m, 0], out[m, 1], out[m, 2] = a[m], b_[m], c_[m]
    return out


def bleed(rgb, alpha, width, height):
    """Fill transparent texels with the colour of their opaque neighbours.

    Unity's importer does this ("Alpha Is Transparency"), so an opaque lilToon
    material never shows what a paint program left under alpha 0 - which is
    usually white, and came out as white blotches all over K-Style's jacket.
    Push-pull: average down a pyramid by alpha weight, then fill each empty
    texel from the coarser level.
    """
    img = rgb.reshape(height, width, 3)
    w = (alpha.reshape(height, width) > 0.5).astype(np.float32)
    if w.all() or not w.any():
        return rgb
    levels = []
    col, wt = img * w[..., None], w
    while min(col.shape[:2]) > 1:
        levels.append((col, wt))
        hh, ww = col.shape[0] // 2 * 2, col.shape[1] // 2 * 2
        c, t = col[:hh, :ww], wt[:hh, :ww]
        col = c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]
        wt = t[0::2, 0::2] + t[1::2, 0::2] + t[0::2, 1::2] + t[1::2, 1::2]
    fill = col / np.maximum(wt, 1e-6)[..., None]
    for col, wt in reversed(levels):
        up = np.repeat(np.repeat(fill, 2, axis=0), 2, axis=1)
        up = np.pad(
            up,
            ((0, col.shape[0] - up.shape[0]), (0, col.shape[1] - up.shape[1]), (0, 0)),
            mode="edge",
        )
        have = wt > 0
        fill = np.where(have[..., None], col / np.maximum(wt, 1e-6)[..., None], up)
    out = np.where(w[..., None] > 0, img, fill)
    return out.reshape(-1, 3).astype(np.float32)


def load_px(path, w=None, h=None):
    """RGBA float pixels in sRGB (as an artist sees them), optionally resized."""
    img = bpy.data.images.load(path)
    if w and (img.size[0], img.size[1]) != (w, h):
        img.scale(w, h)
    elif not w:
        W, H = img.size
        if max(W, H) > MAX:
            s = MAX / max(W, H)
            img.scale(max(1, int(W * s)), max(1, int(H * s)))
    W, H = img.size
    px = np.empty(W * H * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    # 8-bit images hand back their stored (sRGB-encoded) values - measured:
    # a 128 grey reads 0.502, not 0.216 - which is the space lilToon's colour
    # maths assumes. Only float images (EXR/HDR) hold linear data.
    if img.is_float:
        px[:, :3] = to_srgb(px[:, :3])
    return img, px, W, H


def bake(key: str, entry: dict) -> str:
    """lilToon's colour, flattened: HSVG-adjusted base x _Color, then its 2nd
    and 3rd texture layers composited on top -> tex_dir/<key>.webp."""
    dst = os.path.join(spec["tex_dir"], key + ".webp")
    tint = entry.get("tint") or [1.0, 1.0, 1.0]
    src = entry.get("texture")
    if src and os.path.exists(src):
        img, px, w, h = load_px(src)
        c = px[:, :3]
        if entry.get("alpha", "opaque") == "opaque":
            c = bleed(c, px[:, 3], w, h)
        hh, ss, vv, gg = (entry.get("hsvg") or [0, 1, 1, 1])[:4]
        if abs(hh) > 1e-3 or abs(ss - 1) > 1e-3 or abs(vv - 1) > 1e-3:
            hsv = rgb_hsv(c)
            hsv[:, 0] = (hsv[:, 0] + hh) % 1.0
            hsv[:, 1] = np.clip(hsv[:, 1] * ss, 0, 1)
            hsv[:, 2] = np.clip(hsv[:, 2] * vv, 0, 1)
            c = hsv_rgb(hsv)
        if abs(gg - 1) > 1e-3 and gg > 0:
            c = np.power(np.clip(c, 0, 1), gg)
        c = c * np.array(tint[:3], dtype=np.float32)
        for layer in entry.get("layers") or []:
            if not os.path.exists(layer["texture"]):
                continue
            _, lp, _, _ = load_px(layer["texture"], w, h)
            col = layer.get("color") or [1, 1, 1, 1]
            lc = lp[:, :3] * np.array(col[:3], dtype=np.float32)
            la = (lp[:, 3] * col[3])[:, None]
            mode = layer.get("blend", 0)
            if mode == 1:  # add
                c = c + lc * la
            elif mode == 2:  # screen
                c = 1 - (1 - c) * (1 - lc * la)
            elif mode == 3:  # multiply
                c = c * (1 - la + lc * la)
            else:  # normal
                c = c * (1 - la) + lc * la
        sheen = entry.get("sheen")
        if sheen:
            # lilToon's reflection, flattened: screened over the cloth at the
            # strength a matte view of it shows (build_sets.py `sheen`).
            c = 1 - (1 - np.clip(c, 0, 1)) * (1 - np.array(sheen, dtype=np.float32))
        c = np.clip(c, 0, 1)
        px[:, :3] = to_linear(c) if img.is_float else c
        mask = entry.get("alpha_mask")
        if mask and os.path.exists(mask["texture"]):
            # lilToon's _AlphaMask (red channel): 1 replace, 2 multiply,
            # 3 add, 4 subtract - each after scale and offset.
            _, mp, _, _ = load_px(mask["texture"], w, h)
            m = np.clip(
                mp[:, 0] * mask.get("scale", 1.0) + mask.get("value", 0.0), 0, 1
            )
            a = px[:, 3]
            px[:, 3] = {1: m, 2: a * m, 3: a + m, 4: a - m}.get(mask["mode"], m).clip(
                0, 1
            )
        elif entry.get("alpha", "opaque") == "opaque":
            # Opaque in Unity: the alpha channel is a mask, not transparency.
            px[:, 3] = 1.0
        img.pixels.foreach_set(px.ravel())
    else:
        # A colour-only material: a swatch. 4x4 is plenty; UVs sample one colour.
        # A byte image, so its pixels are the sRGB values themselves.
        img = bpy.data.images.new(key, 4, 4, alpha=True)
        img.pixels.foreach_set(
            np.tile(np.array([*tint[:3], 1.0], dtype=np.float32), 16)
        )
    img.filepath_raw = dst
    img.file_format = "WEBP"
    img.save()
    return dst


baked = {key: bake(key, entry) for key, entry in spec["bake"].items()}

meshes = spec["meshes"]
for ob in list(bpy.data.objects):
    if ob.type == "MESH" and ob.name not in meshes:
        bpy.data.objects.remove(ob, do_unlink=True)  # not part of this set

for ob in bpy.data.objects:
    if ob.type != "MESH":
        continue
    keys = meshes[ob.name]
    slots = max(1, len(ob.material_slots))
    new = []
    for i in range(slots):
        key = keys[i] if i < len(keys) else keys[-1]
        mat = bpy.data.materials.new(f"{ob.name}#{i}")
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        bsdf = nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = 1.0
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(baked[key], check_existing=True)
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        mat.use_backface_culling = False
        new.append(mat)
    if ob.material_slots:
        for i, slot in enumerate(ob.material_slots):
            slot.material = new[i]
    else:
        ob.data.materials.append(new[0])

# Drop shape keys no variant uses (build_sets.py `keep_shapes`).
if "keep_shapes" in spec:
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data.shape_keys:
            continue
        wanted = set(spec["keep_shapes"].get(o.name, ()))
        blocks = o.data.shape_keys.key_blocks
        for kb in list(blocks)[1:]:
            if kb.name not in wanted:
                o.shape_key_remove(kb)
        if len(o.data.shape_keys.key_blocks) == 1:
            o.shape_key_remove(o.data.shape_keys.key_blocks[0])  # just the basis

# Bones re-parented for Kai's pose (see build_sets.py `reparent`).
if spec.get("reparent"):
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is not None:
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        edit = rig.data.edit_bones
        for child, parent in spec["reparent"].items():
            if edit.get(child) and edit.get(parent):
                edit[child].parent = edit[parent]
                edit[child].use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")

# Draco: Alluring was 12.8 MB and Inuinubone 26 MB, almost all geometry, which
# is what made them slow to put on. The page decodes it (outfits.js).
bpy.ops.export_scene.gltf(
    filepath=spec["out_glb"],
    export_draco_mesh_compression_enable=bool(spec.get("draco", True)),
    export_draco_mesh_compression_level=6,
    export_draco_position_quantization=14,
    export_draco_normal_quantization=10,
    export_draco_texcoord_quantization=12,
    export_draco_color_quantization=10,
    export_draco_generic_quantization=12,
    export_format="GLB",
    export_skins=True,
    export_morph=True,
    export_morph_normal=False,
    export_animations=False,
    export_image_format="WEBP",
    export_yup=True,
)
print(
    "RESULT "
    + json.dumps(
        {
            "glb": spec["out_glb"],
            "size": os.path.getsize(spec["out_glb"]),
            "textures": len(baked),
        }
    )
)
