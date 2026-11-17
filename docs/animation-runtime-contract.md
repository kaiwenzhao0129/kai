# Kai 3D Animation Runtime Export Contract

This document defines the interface and data contract between **Blender animation authoring** (Codex) and the **Kai 3D Avatar Runtime** (Three.js / three-vrm).

---

## 1. Supported Formats & Skeleton Mapping

### 1.1 Format Matrix

| Format | Runtime Support Status | Parser / Loader | Notes |
|---|---|---|---|
| **`.vrma`** (VRM Animation) | **Fully Supported** | `@pixiv/three-vrm-animation` via `GLTFLoader` | **Recommended**. Built on glTF 2.0; native humanoid retargeting, handles VRM 0.x/1.0 bone axes automatically. |
| **`.glb` / `.gltf`** (Humanoid) | **Supported (Refined Runtime)** | `GLTFLoader` with humanoid bone resolver | Direct glTF animations with humanoid bone names (`hips`, `spine`, `leftUpperLeg`, etc.). |
| **`.fbx`** (Binary 30 fps) | **Supported** | `three/addons/loaders/FBXLoader.js` | Supports Mixamo skeleton (`mixamorig*`) and canonical VRM humanoid names. Must be exported **Without Skin** at 30 fps. |

### 1.2 Skeleton & Humanoid Bone Mapping

All skeletal animation must map to the canonical **VRM Humanoid specification** bones:

| VRM Humanoid Bone | Manuka Internal Bone Node | Mixamo Bone Name | Description |
|---|---|---|---|
| `hips` | `Hips` | `mixamorigHips` | Pelvis / Root Humanoid Bone |
| `spine` | `Spine` | `mixamorigSpine` | Lower spine |
| `chest` | `Chest` | `mixamorigSpine1` | Mid spine / ribcage |
| `upperChest` | `UpperChest` (if present) | `mixamorigSpine2` | Upper chest |
| `neck` | `Neck` | `mixamorigNeck` | Neck |
| `head` | `Head` | `mixamorigHead` | Head |
| `leftUpperLeg` / `rightUpperLeg` | `UpperLeg_L` / `UpperLeg_R` | `mixamorigLeftUpLeg` / `RightUpLeg` | Thigh |
| `leftLowerLeg` / `rightLowerLeg` | `LowerLeg_L` / `LowerLeg_R` | `mixamorigLeftLeg` / `RightLeg` | Shin / Knee |
| `leftFoot` / `rightFoot` | `Foot_L` / `Foot_R` | `mixamorigLeftFoot` / `RightFoot` | Ankle / Heel |
| `leftToes` / `rightToes` | `Toe_L` / `Toe_R` | `mixamorigLeftToeBase` / `RightToeBase` | Ball of foot |
| `leftShoulder` / `rightShoulder` | `Shoulder_L` / `Shoulder_R` | `mixamorigLeftShoulder` / `RightShoulder` | Clavicle |
| `leftUpperArm` / `rightUpperArm` | `UpperArm_L` / `UpperArm_R` | `mixamorigLeftArm` / `RightArm` | Shoulder to elbow |
| `leftLowerArm` / `rightLowerArm` | `LowerArm_L` / `LowerArm_R` | `mixamorigLeftForeArm` / `RightForeArm`| Forearm / wrist |
| `leftHand` / `rightHand` | `Hand_L` / `Hand_R` | `mixamorigLeftHand` / `RightHand` | Wrist to palm |
| Hand fingers | `Thumb*`, `Index*`, `Middle*`, `Ring*`, `Little*` | Mixamo finger hierarchy | Fingers and thumb chains |

> [!IMPORTANT]
> **Secondary Bones Excluded**: Hair bones (`hair_*`), skirt/cloth bones, bust bones, and tail bones (`Manuka_tail`) must **not** be keyed in body clips. These are dynamically driven by three-vrm's VRM SpringBone physics simulation runtime.

---

## 2. Coordinate System, Units, Rest Pose & Orientation

### 2.1 Coordinate Conventions

| Property | Blender Authoring Space | Three.js Runtime Space | Conversion Rule |
|---|---|---|---|
| **Up Axis** | $+Z$ | $+Y$ | Standard glTF/VRM conversion: $(x, y, z) \mapsto (x, z, -y)$ |
| **Forward Axis** | $-Y$ (or $+Y$ with 180° root) | $+Z$ (towards camera) | Actor faces viewer at default orientation |
| **Right Axis** | $+X$ | $+X$ | Direct match |
| **Units** | Metres ($1.0 = 1\text{ m}$) | Metres ($1.0 = 1\text{ m}$) | Scale factor: $1.0$ (no scaling) |
| **Framerate** | 30.0 fps | Frame-rate independent (`dt` delta) | Keyframe samples at 30 fps |

### 2.2 Rest Pose

- **Canonical Rest Pose**: **T-Pose** (arms horizontal, palms down, thumbs forward, feet pointed forward, legs straight).
- **Manuka Model Note**: Manuka is a VRM 0.x avatar. Three-vrm automatically inverts the forward vector so the model faces $+Z$ in Three.js world space. Authored `.vrma` clips handle this natively. For `.fbx` clips, rotations are retargeted via rest quaternions.

---

## 3. Treatment of Pelvis Translation vs World Root Movement

To ensure animations blend cleanly with procedural navigation and avoid double-counting travel:

```
[World Movement / Travel]  ──> Owned exclusively by Runtime Navigation Controller (s.x, s.z, s.yaw)
[Pelvis Local Translation] ──> Owned by Clip Hips Position Track (relative to standing rest hip height ~0.85m)
```

1. **Locomotion Cycles (`walk_loop`)**:
   - **MUST be exported strictly IN-PLACE**.
   - Hips $X$ and $Z$ displacement across the loop must equal $0$ ($x(T) = x(0)$, $z(T) = z(0)$).
   - Hips $Y$ (vertical bounce, gait bobbing) is **preserved and respected** by the runtime.
   - World travel across the floor is driven by the navigation system at runtime.
2. **Transition Clips (`sit_down`, `stand_up`, `start_walk`, `stop_walk`)**:
   - Authored in-place relative to the action reference point.
   - For `sit_down`, the character starts standing directly in front of the chair and sits backward/downward into the seat. Hips translation in $Y$ descends to the chair seat height ($0.414\text{ m}$ target).
   - If an explicit root bone (`root` or `CTRL_World_Travel`) exists, runtime isolates local pelvis deformation from root travel.

---

## 4. Action Names, Loop Behavior & Transitions

### 4.1 Standard Action Manifest

Clips are registered in `avatar/clips/index.json`. The runtime recognizes the following actions:

| Action Identifier | Type | Loop? | Typical Duration | Role |
|---|---|---|---|---|
| `idle` | Base State | **Yes** | 2.0 – 6.0 s | Standing relaxed idle with subtle weight shifts |
| `start_walk` (`walk_start`) | Transition | **No** | 0.4 – 0.6 s | Weight transfer into forward stride |
| `walk` (`walk_loop`) | Locomotion | **Yes** | 0.9 – 1.2 s | In-place forward walk cycle |
| `stop_walk` (`walk_stop`) | Transition | **No** | 0.4 – 0.5 s | Deceleration, foot planting to neutral stance |
| `sit_down` (`sit_start`) | Transition | **No** | 1.2 – 1.8 s | Standing in front of chair to seated contact |
| `sit` (`seated_idle`) | Base State | **Yes** | 3.0 – 6.0 s | Settled sitting posture with hands near thighs |
| `stand_up` (`stand_start`) | Transition | **No** | 1.0 – 1.4 s | Rising from chair to standing neutral |

### 4.2 Graceful Fallback Policy

If transition clips are missing from `index.json`:
- Missing `start_walk` / `stop_walk` $\to$ Runtime applies a smooth 0.32 s crossfade between `idle` and `walk`.
- Missing `sit_down` / `stand_up` $\to$ Runtime uses procedural knee/hip interpolation with the procedural stool / chair seat anchor.
- Existing Mixamo fixtures (`01_Breathing_Idle.fbx`, `02_Unarmed_Walk_In_Place.fbx`, `03_Sitting_Idle_Hands_On_Thighs.fbx`) serve as default temporary placeholders.

---

## 5. Foot-Contact & Prop-Attachment Metadata

### 5.1 Foot-Contact Metadata (Locomotion Phase Synchronization)

To eliminate foot sliding, clips can declare normalized gait contact timings in `avatar/clips/index.json`:

```json
{
  "walk": {
    "file": "02_Unarmed_Walk_In_Place.fbx",
    "stride_length_m": 0.46,
    "cadence_hz": 1.85,
    "contacts": {
      "left_plant": 0.0,
      "left_lift": 0.45,
      "right_plant": 0.50,
      "right_lift": 0.95
    }
  }
}
```

- When metadata is present, the runtime synchronizes the world translation speed $v = \text{stride\_length\_m} \times \text{cadence\_hz}$, preventing foot slipping.
- If omitted, the runtime defaults to the calibrated Manuka stride length ($0.42\text{ m}$) and stride frequency ($1.85\text{ strides/s}$).

### 5.2 Prop Attachment & Hands Clear Ownership

When Kai plays a hand gesture (`wave`, `clap`, `heart`, `shrug`) or interacts with a prop (`drink`, `pickup`, `feed`):
- Upper body / arm bones are owned exclusively by `gestures.js`.
- Base locomotion or idle clip arms are crossfaded out smoothly with `handClipWeight` ($0.0$).
- When the gesture completes, arms blend back into the base clip over 0.45 s without popping.

---

## 6. Room Anchors & Interaction Geometry

The indoor room (`kai-main-room-v2.glb`) specifies exact interaction anchors:

| Anchor Name | Three.js World Position $(X, Y, Z)$ | Orientation / Target | Usage |
|---|---|---|---|
| `Chair_Seat` | `(-0.640, 0.414, -0.985)` | Facing $+Z$ | Top surface of chair cushion |
| `Desk_Surface`| `(-0.640, 0.740, -1.485)` | Horizontal plane | Top of oak work desk |
| `Mug_Contact` | `(-0.480, 0.740, -1.350)` | Base contact | Bottom of tea mug on desk |
| `Kai_Stand`   | `(0.000, 0.000, 0.000)`    | Facing $+Z$ | Default central standing origin |

### 6.1 Chair Interaction Protocol

1. **Approach**: Kai walks from her current position to the chair approach lane point $(Chair_X, 0, Chair_Z + 0.55\text{ m})$.
2. **Turn & Align**: She rotates to face forward ($+Z$).
3. **Sit Down**: She executes `sit_down` transition into the seat target $(Chair_X, 0, Chair_Z - 0.10\text{ m})$ at height $Y = 0.414\text{ m}$.
4. **Seated Idle**: Plays `sit` loop.
5. **Stand Up**: On stand request, executes `stand_up` transition, steps forward to $(Chair_X, 0, Chair_Z + 0.55\text{ m})$, and returns to central wandering bounds.

---

## 7. Implementation Status Matrix

| Feature | Existing Support | Added in Runtime Refinement |
|---|---|---|
| Mixamo FBX import | Yes (`loadMixamo`) | Extended to accept canonical VRM humanoid bone names |
| VRMA import | Yes (`loadVrma`) | Retained with validated tracks |
| GLB/glTF animation import | No | **Added** (supports standard glTF humanoid animations) |
| Hips vertical translation ($Y$) | Discarded | **Preserved** (hips height tracks retained for bounce/sitting) |
| Start/stop locomotion clips | None (instant blend) | **Added** (`start_walk`, `stop_walk` support) |
| Sit-down/stand-up transitions | Procedural drop only | **Added** (`sit_down`, `stand_up` support) |
| Locomotion phase lock | Wall-clock `dt` only | **Added** (displacement-synchronized walk clip playback) |
| Arm conflict resolution | Ad-hoc reset | **Unified layer stack** (clear ownership between clips & gestures) |
| Local Animation Review Mode | None | **Added** (`?review=1` panel with scrubber, speed, debug overlays) |
