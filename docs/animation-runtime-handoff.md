# Animation Runtime Handoff & Codex Integration Guide

**Branch:** `feat/kai-animation-runtime`  
**Base Commit Preserved:** `abcb85e` (Preserved Blender room candidate `feat/kai-blender-room-20261116`)  
**Date:** 2026-11-17  
**Status:** Runtime Refinements Complete, Validated in Headless Preview, Ready for Codex Blender Clips

> [!NOTE]
> All quantitative benchmarks and screen recordings in this document were captured on the development PC in headless Chrome with ANGLE D3D11 hardware acceleration and are labeled as **PC Previews**. Acceptance on the physical Venus hardware target (Orange Pi 5 Plus / RK3588 with Mali-G610 GPU) must be validated after staging.

---

## 1. Summary of Deliverables

| Deliverable | Status | Location / Artifact |
|---|---|---|
| **1. Pipeline Audit & Baseline Capture** | Completed | [`docs/animation-audit/AUDIT-REPORT.md`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/AUDIT-REPORT.md)<br>Baseline Video: [`docs/animation-audit/baseline-motion-audit.mp4`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/baseline-motion-audit.mp4)<br>Baseline Telemetry: [`docs/animation-audit/audit-telemetry.json`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/audit-telemetry.json) |
| **2. Export Contract for Codex** | Completed | [`docs/animation-runtime-contract.md`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-runtime-contract.md) |
| **3. Runtime Refinement** | Completed | [`src/kai/backend/avatar/clip-motion.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/clip-motion.js)<br>[`src/kai/backend/avatar/body.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/body.js) |
| **4. Local Animation Review Mode** | Completed | [`src/kai/backend/avatar/anim-review.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/anim-review.js)<br>[`src/kai/backend/avatar/kai-avatar.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/kai-avatar.js) |
| **5. Validation & Verification** | Completed | Refined Video: [`docs/animation-audit/refined-motion-preview.mp4`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/refined-motion-preview.mp4)<br>Refined Telemetry: [`docs/animation-audit/refined-telemetry.json`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/refined-telemetry.json)<br>Test Suite: `pytest tests/test_motion_clip_integration.py tests/test_backend_avatar.py tests/test_room_environment.py tests/test_backend_home.py` (All Passing) |

---

## 2. Key Audit Issues & Runtime Solutions

### A. Locomotion Stride-to-Clip Synchronization (Eliminating Foot Sliding)
- **Previous Baseline:** Walk clip playback time advanced with raw elapsed time $dt$, completely disconnected from ground displacement. Accelerating or slowing down caused feet to cycle at $1.0\times$ speed while displacement was nearly stationary, producing $>500\%$ foot slipping velocity.
- **Runtime Refinement:** In [`body.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/body.js), walk clip time advance is coupled to linear ground travel step $\Delta d$:
  $$\Delta t_{\text{walk}} = \frac{\text{step}}{L_{\text{stride}}} \times \frac{D}{2}$$
  When stationary ($\text{step} = 0$), clip progress freezes instantly. Procedural leg swing phase $s.\text{phase}$ is phase-locked to $\text{times.walk}$, preventing jarring snap when crossfading.

### B. Preservation of Authored Pelvis Vertical Dynamics ($Y$)
- **Previous Baseline:** `loadMixamo` and `loadVrma` stripped all position tracks unconditionally. Vertical bounce during walk and pelvis drop during sit-down were discarded, forcing reliance on rigid procedural heights.
- **Runtime Refinement:** The loader extracts the relative pelvis vertical displacement $\Delta Y(t) = Y(t) - Y_0$ into `pelvisTrack`. The vertical delta is blended into `root.position.y` scaled by the clip's blend weight. Horizontal translation ($X, Z$) is discarded to prevent double-travel with navigation.

### C. Universal Clip Loader & Bone Retargeting
- **Previous Baseline:** Only Mixamo `.fbx` with `mixamorig*` prefixes and `.vrma` were supported. Direct canonical VRM names or Blender bone naming failed.
- **Runtime Refinement:** Implemented `resolveVrmBone()` supporting Mixamo, VRM canonical humanoid names, and Blender naming conventions (`_L` / `.L`, `_R` / `.R`). Implemented `loadGltfClip()` supporting standard skeletal `.glb` / `.gltf` and embedded VRMA clips.

### D. Arm Layer Ownership & Gesture Isolation
- **Previous Baseline:** Procedural arm swing constantly wrote `UpperArm.rotation.x`, conflicting with clips.
- **Runtime Refinement:** When a walk clip is active, procedural arm swing is scaled by $(1 - w_{\text{walk}})$. When a gesture plays or a prop is held, `armWeights` immediately zeros all body clip arm tracks; upon release, arms ease back smoothly over $0.45\text{ s}$.

### E. Transition State Machine
- **Previous Baseline:** Sit-down was pure procedural ease until $s.\text{sit} > 0.98$, snapping into seated idle over $0.45\text{ s}$.
- **Runtime Refinement:** Extended [`clip-motion.js`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/src/kai/backend/avatar/clip-motion.js) to manage dedicated transitions: `start_walk`, `stop_walk`, `sit_down`, and `stand_up`. When authored transition clips are provided, they play with non-blocking interruption handling (e.g., walk resuming during stop cancels cleanly to start-walk). When clips are missing, it falls back to smooth procedural interpolation without errors.

---

## 3. Instructions for Codex: Dropping Authored Clips

To author and integrate new Blender animation clips into Kai:

### Step 1: Export Settings in Blender
- **Armature:** VRM Humanoid skeleton (rest pose: standard T-pose, facing $+Z$ in Blender / forward $-Z$ in Three.js).
- **Movement:** Author in-place animations (Root / Pelvis bone stationary in $X$ and $Z$). Author natural vertical bobbing / crouch on Pelvis $Y$.
- **File Format:** Export as `.glb`, `.fbx`, or `.vrma`.
- **Target Actions:**
  - `idle`: Breathing / ambient standing (looping).
  - `start_walk`: Transition from standing idle to walking stride ($0.3\text{ s} - 0.5\text{ s}$, non-looping).
  - `walk`: Locomotion walk cycle (looping, in-place).
  - `stop_walk`: Transition from walk cycle to standing stop ($0.3\text{ s} - 0.45\text{ s}$, non-looping).
  - `sit_down`: Transition from standing approach to seated contact on chair seat ($1.0\text{ s} - 1.4\text{ s}$, non-looping, pelvis drops to approx $0.414\text{ m}$).
  - `sit`: Seated idle (looping, hands on thighs or relaxed).
  - `stand_up`: Transition from seated to standing idle ($1.0\text{ s} - 1.2\text{ s}$, non-looping).

### Step 2: Deployment to Manifest
Place exported files in `~/kai/avatar/clips/` and update `~/kai/avatar/clips/index.json`:
```json
{
  "idle": "01_Breathing_Idle.fbx",
  "start_walk": "walk_start.glb",
  "walk": "02_Unarmed_Walk_In_Place.fbx",
  "stop_walk": "walk_stop.glb",
  "sit_down": "chair_sit_down.glb",
  "sit": "03_Sitting_Idle_Hands_On_Thighs.fbx",
  "stand_up": "chair_stand_up.glb"
}
```
*Note: Any unprovided clip gracefully falls back to the procedural base.*

---

## 4. Local Animation Review Mode

Review Mode allows inspecting active animations, testing transitions, scrubbing timelines, and verifying foot contacts and room anchors without polluting the companion UI.

### Activation
Add `?review=1` or `?anim-review=1` to any avatar URL (e.g. `http://localhost:8000/?review=1&framing=full`).

### Controls Provided
1. **Action Trigger Buttons:** `Idle`, `Start Walk`, `Walk`, `Stop Walk`, `Sit Down`, `Seated`, `Stand Up`, and `↺ Replay`.
2. **Playback Controls:** `⏸ Pause` / `▶ Play`, Speed slider ($0.1\times$ to $2.0\times$), and timeline scrubber slider.
3. **Telemetry HUD:** Live FPS, Root $X/Y/Z$, Pelvis $\Delta Y$, active transition indicator, Left & Right foot contact status (Green = Grounded, Red = In Flight) with elevation measurements.
4. **Blend Weight Inspector:** Dual-colored progress bars showing Torso weight (blue) and Arm weight (pink) for all clips.
5. **Debug Overlays:**
   - **Foot Contact Spheres:** 3D wireframe spheres tracking left and right foot bones in world space.
   - **Room Anchor Frames:** 3D coordinate axes and labels for `Chair_Seat` ($0.414\text{ m}$), `Desk_Surface` ($0.740\text{ m}$), and `Mug_Contact` ($0.740\text{ m}$).

---

## 5. Verification & Test Summary

All automated tests passed:
- `pytest tests/test_motion_clip_integration.py` (3 passed: manifest check, clip fades, and transitions/interruptions/scrubbing)
- `pytest tests/test_room_environment.py` (2 passed: room asset integration, chair/desk anchors)
- `pytest tests/test_backend_avatar.py` (9 passed: avatar endpoints, wardrobe, motion preferences)
- `pytest tests/test_backend_home.py` (15 passed: companion layout, chat, status)

All validation videos and audit telemetry were recorded and saved under [`docs/animation-audit/`](file:///c:/Users/kaiwe/Documents/New%20folder/kai/docs/animation-audit/).
No `.blend` files or exported room `.glb` assets in `C:\Users\kaiwe\Documents\Codex\` were modified.
No deployments to Venus have been executed.
