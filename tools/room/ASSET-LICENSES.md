# Kai main indoor room — source and license manifest

Verified on 2026-11-16 before downloading. All three imported models are CC0 1.0; no account, payment, or attribution is required. Credit is retained here voluntarily. Poly Haven explicitly permits modification and redistribution of its assets: https://polyhaven.com/license . Legal dedication: https://creativecommons.org/publicdomain/zero/1.0/ .

| Asset | Author | Exact source page / license | Original downloaded file | Use and changes |
|---|---|---|---|---|
| Wooden Table 02 | Serhii Khromov | https://polyhaven.com/a/wooden_table_02 — CC0-1.0 | `sources/wooden_table_02/wooden_table_02_1k.gltf` + BIN and 1K maps | Desk at 0.740 m top height; grounded origin, separate mesh, original PBR textures retained. |
| Painted Wooden Chair 02 | Kirill Sannikov | https://polyhaven.com/a/painted_wooden_chair_02 — CC0-1.0 | `sources/painted_wooden_chair_02/painted_wooden_chair_02_1k.gltf` + BIN and 1K maps | Desk chair facing the room; scaled for Manuka, 0.414 m seat contact anchor; separate mesh. |
| Steel Frame Shelves 01 | James Ray Cock | https://polyhaven.com/a/steel_frame_shelves_01 — CC0-1.0 | `sources/steel_frame_shelves_01/steel_frame_shelves_01_1k.gltf` + BIN and 1K maps | 1.85 m bookcase. Corrected imported units, grounded origin; books parented to shelf. |
| Desk Lamp Arm 01 — evaluated, not downloaded | Kuutti Siitonen (model/textures), Yann Kervran (rig) | https://polyhaven.com/a/desk_lamp_arm_01 — CC0-1.0 | None | Replaced by original simple brass/linen lamps. Its 26K-triangle articulated industrial design was unnecessary for this room. |
| Architecture, lamps, rug, books, plant, mug, notebook, abstract print and oak grain | Original project work created for Kai in this task | No third-party source | `scripts/build_room.py` | Editable Blender geometry and materials; no third-party attribution obligation. |
| Room irradiance atlas | Original bake from the above scene | Derived from the listed CC0 and original scene elements | `textures/room-irradiance.png` | 1024-square filtered irradiance, second UV set; source PBR color, roughness and normal maps remain separate. |

Each imported asset directory contains its original Poly Haven `info.json` (author and dimensions) and `files.json` (download URLs, sizes and upstream MD5s). `source-files.json` records local SHA-256 hashes. Textures under each `sources/*/textures` directory are the original downloads; `textures/` contains the new project textures. The `.blend` packs its images and the GLB embeds all runtime images.

The existing Manuka VRM and motion clips were read from the user's Venus installation for local preview only. They are **not** included in this deliverable or the source asset manifest as redistributable assets. Their existing licenses remain separate.
