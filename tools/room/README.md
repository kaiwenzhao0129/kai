# Rebuild and integrate the Kai room candidate

The original open Blender window was inspected and left unchanged. It still contained Camera, Cube and Light. The UI reported MCP on localhost:9876, but this Codex session exposed no Blender MCP tools. All authoring, baking and exporting used separate background Blender 5.2.2 LTS processes with factory startup.

## Files and coordinates

- `kai-main-room-v2.blend`: editable, packed Blender source.
- `kai-main-room-v2.glb`: self-contained runtime asset, no external image or buffer requests.
- Collections: Architecture, Furniture, Decor, Lighting, Anchors, Cameras.
- Blender is Z-up, in metres. GLB is Y-up. Three.js floor is Y=0; the back wall is Z=-2.35.
- `interaction-anchors.json` gives both coordinate systems. Desk top is 0.740 m, chair seat 0.414 m, mug bottom 0.740 m. Central walking bounds keep the existing idle/walk motions clear of furniture.
- Desk props move with the desk; books move with the bookcase. Chair and surface anchors follow their parent furniture. Lamp roots are grounded; lamp parts move together.

The existing Sit action now uses `Chair_Seat` in the new indoor scene: Kai walks along a clear approach, sits, and returns to the central area on Stand. The camera follows horizontally so she stays visible in portrait. Other scenes retain the procedural stool. This is an authored route for this layout and Manuka, not a general furniture navigation or collision system. Recalibrate the seat for a differently proportioned avatar, and update the approach if moving the chair.

The native project retains PBR materials and lights. Runtime keeps color/normal/roughness maps and receives a shared baked irradiance atlas through the glTF emissive texture channel on UV1. `room-asset.js` moves that atlas to Three.js `lightMap` and removes transport emission. Use this loader with this GLB: a generic viewer will treat that texture as emission. The `.blend` saves transport emission at zero so Blender renders correctly.

Baked contact/lighting is for the authored layout. Moving furniture remains possible, but baked lighting must be disabled/rebaked for an edited layout. No furniture editing UI was added. The existing controls can be extended using the named objects and anchors; they do not yet provide arbitrary GLB furniture manipulation.

## Rebuild

Blender scripts are provided in `scripts/`. Set `KAI_ROOM_WORKSPACE` to a directory with an `outputs` folder containing the delivered `sources` directory. Run, in order, using Blender 5.2.2 LTS:

```text
blender -b --factory-startup --python scripts/build_room.py
blender -b --python scripts/bake_room.py
blender -b --python scripts/refine_bake.py
blender -b --python scripts/finalize_room.py
```

The initial builder renders landscape and portrait views. Baking creates a second UV atlas and diffuse irradiance; the refinement filters lighting and reduces the atlas to 1024. Finalization groups the editable furniture, adjusts the chair to the measured avatar seat height, and exports metadata and final GLB. Rebuilds write only inside the supplied workspace's outputs directory. Preserve any manually edited source before rebuilding.

## Code integration and release

`code-changes.patch` is against commit `6346955` on the isolated branch `feat/kai-blender-room-20261116`. The separately dirty camera worktree was not modified. The patch adds `indoor` / “Main indoor room”, preserving `cozy` and all other scenes, shares the existing signed-in `/avatar/environments` mount, and adds loading, timeout, fallback, late-load disposal, baked lighting support and a following contact shadow.

For a future authorized release, put the GLB at `$KAI_AVATAR_DIR/environments/kai-main-room-v2.glb`. Do not overwrite `cozy-room-v1.glb`. The existing environment mount is registered at backend startup. The binary assets are intentionally outside Git; archive this entire deliverable separately.

No merge, deployment, production service restart, camera change or persistent Blender add-on configuration change was performed. Before release: reconcile against the then-current main branch, run the full Venus release gate on the final candidate, verify a fresh `kai-backup.sh` data snapshot and protected configuration backup, record the prior deployed revision, archive this new room asset, and deploy only through the project's `~/kai/deploy.sh` workflow. Retain the previous scenes and room binary for rollback. Roll back code through that workflow, select the old room, and leave the new asset unused; do not edit the runtime checkout directly.
