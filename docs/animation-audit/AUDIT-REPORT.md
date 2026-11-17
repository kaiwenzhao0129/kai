# Kai 3D Animation Pipeline Audit Report

**Date**: 2026-11-17  
**Scope**: `kai-avatar.js`, `body.js`, `clip-motion.js`, `ambient-motion.js`, `gestures.js`, VRM loading, and motion clip integration.  
**Baseline Video Captured**: [`baseline-motion-audit.mp4`](baseline-motion-audit.mp4) (H.264 1280×800 10 fps preview)  
**Telemetry**: [`audit-telemetry.json`](audit-telemetry.json)

---

## 1. Executive Summary

An exhaustive frame-by-frame and architectural audit was performed on the existing Kai 3D animation runtime using a live browser harness (`tools/animation-audit.cjs`), headless Chrome (ANGLE D3D11), and Manuka (VRM 0.x).

While the procedural fallback and basic clip playback function, the audit identified **five structural failure points**:
1. **Competing bone writers** between breathing, ambient sway, procedural locomotion, clip slerp, and gesture layers.
2. **Discarded position tracks** in both FBX and VRMA loaders, dropping authored pelvis height, gait bounce, and vertical seated trajectory.
3. **Rigid retargeting assumptions** hardcoded to Mixamo bone names (`mixamorig*`) with ad-hoc quaternion axis negation.
4. **Severe foot sliding** caused by uncoupled locomotion displacement and clip playback timing (measured foot slip > 500% during acceleration/deceleration).
5. **Abrupt transitions** lacking transitional action clips (`start_walk`, `stop_walk`, `sit_down`, `stand_up`), relying on a binary snap at `sit > 0.98`.

---

## 2. Competing Bone Writers

Every frame in `kai-avatar.js` `animate()`, multiple subsystems attempt to set the orientation of identical bones in sequence without a centralized layer arbitrator:

```
Frame Execution Order:
1. _updateBreathing() ──> Modifies spine.rotation.x, chest.rotation.x (Euler)
2. _updateIdleBody()  ──> Modifies hips.rotation.z, hips.rotation.y (Euler balance sway)
3. _updatePose()      ──> Modifies neck.rotation.z, neck.rotation.x, head.rotation (Euler)
4. body.update()      ──> Overwrites leg/arm Euler rotations, resets spine/feet
                       ──> Calls applyClip() which slerps bone.quaternion (clobbering Euler)
                       ──> Calls gestures.update() which writes Euler rotations (clobbering quaternion)
                       ──> s.pat adds to head.rotation.x/z directly
5. _applyOrbit()      ──> Modifies root.rotation.y
6. vrm.update()       ──> Evaluates three-vrm spring bones
```

### Detailed Contention Points:
- **Spine Chain (`spine`, `chest`, `upperChest`)**:
  - `_updateBreathing()` adds sine-wave Euler angles to `spine.rotation.x` and `chest.rotation.x`.
  - `body.js` resets `spine`, `chest`, `upperChest` `.rotation.y` and `.rotation.z` to rest.
  - `applyClip()` calls `bone.quaternion.slerp(...)` on spine bones.
  - `gestures.js` then executes `b.rotation.x += f * body.lean * share` using Euler angles.
  - **Effect**: Setting Euler rotations after Quaternion SLERP forces Three.js to recompute quaternions from Euler, discarding the clip's authored roll and twist.
- **Hips / Pelvis**:
  - `_updateIdleBody()` writes `hips.rotation.z` and `hips.rotation.y` from ambient sway.
  - `body.js` completely excludes `hips` from `CLIP_BONES`, so authored hip rotation and sway in walk/sit clips are ignored.
  - `root.position.y` is procedurally manipulated with `Math.abs(Math.sin(s.phase)) * 0.012` while the hip bone itself has zero height variation.
- **Arms & Shoulders**:
  - `body.js` procedural arm swing writes `setX("leftUpperArm", swing * 0.55)`.
  - `applyClip()` blends idle/sit arm clips via `handClipWeight(armWeight, handsBusy)`.
  - `gestures.js` overrides arm bones directly with `b.rotation.set(...angles)`.
  - When gestures finish, `gestures.js` restores rest Euler rotations, conflicting with active clip quaternions.
- **Neck & Head**:
  - Gaze tracking, head tilt, ambient nodding, gesture head tilt, and the head pat all write directly to `head.rotation` in different functions.

---

## 3. Discarded Tracks & Rigid Retargeting

### Discarded Position Tracks
- In `body.js` `loadMixamo()`:
  ```javascript
  if (!node || !rigNode || !(track instanceof THREE.QuaternionKeyframeTrack)) continue;
  ```
  All translation tracks are dropped.
- In `body.js` `loadVrma()`:
  ```javascript
  clip.tracks = clip.tracks.filter((track) => !track.name.endsWith(".position"));
  ```
- **Consequence**: The character is pinned at a fixed hip height. Authored crouching, sitting down, hip bounce during stride, and natural weight drops are stripped out. The runtime must fake sitting height using `s.drop = s.thigh * 0.95 * s.sit`.

### Discarded Arm Tracks in Locomotion
- In `body.js`:
  ```javascript
  walk: new Set(["spine", "chest", "upperChest", "leftUpperLeg", "leftLowerLeg",
    "leftFoot", "leftToes", "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes"]),
  ```
  `CLIP_BONES.walk` excludes all arm and shoulder bones. Even when an authored walk cycle has expressive, natural arm swing, the loader **throws away all arm tracks** and falls back to a rigid mathematical sine wave (`setX("leftUpperArm", swing * 0.55)`).

### Mixamo-Locked Retargeting
- `body.js` hardcodes the `MIXAMO` dictionary (`mixamorigHips`, etc.). Any animation authored with standard VRM humanoid names (`hips`, `leftUpperLeg`) fails to load.
- Quaternion negation `old ? values.map((v, i) => (i % 2 === 0 ? -v : v)) : values` assumes a pure T-pose and does not handle rest pose offsets between Mixamo and VRM A-poses.

---

## 4. Foot Sliding Analysis (Numerical Telemetry)

During the walk audit phase, telemetry captured world root speed vs world foot speed:

| Time | Root Travel Speed | Left Foot World Speed | Status | Observed Artifact |
|---|---|---|---|---|
| $5.58\text{ s}$ | $0.221\text{ m/s}$ | $1.164\text{ m/s}$ | Accelerating | Foot sliding forward during plant (+526% slip) |
| $5.84\text{ s}$ | $0.379\text{ m/s}$ | $0.419\text{ m/s}$ | Mid-walk | Slight slip (+10%) |
| $6.19\text{ s}$ | $0.294\text{ m/s}$ | $0.369\text{ m/s}$ | Decelerating | Foot slipping backward relative to floor |
| $6.44\text{ s}$ | $0.054\text{ m/s}$ | $0.087\text{ m/s}$ | Stopping | Foot moving while root nearly stopped |
| $6.69\text{ s}$ | $0.000\text{ m/s}$ | $0.059\text{ m/s}$ | Stopped | Character stationary, feet cycling until clip weight fades |

### Root Cause:
`clip-motion.js` increments clip time with wall-clock time (`times.walk += dt`), completely independent of the distance Kai travels (`s.walk * SPEED * dt`). When Kai starts, stops, or turns, the walk clip plays at 30 fps while the body moves at varying velocities, creating a severe ice-skating effect.

---

## 5. Abrupt Transitions & Chair Seating

### Chair Seating Behavior:
- In the baseline recording ([`baseline-03-seated.png`](baseline-03-seated.png)), Kai approaches `Chair_Seat` ($Y = 0.414\text{ m}$).
- When `sit` is triggered, `s.sit` lerps from 0 to 1 at rate 4.5.
- During `0.00 <= s.sit <= 0.98`, the character is **100% procedural** (bending knees and hips mechanically).
- Exactly at `s.sit > 0.98`, `clip-motion.js` suddenly switches target weight to $1.0$, easing in the `03_Sitting_Idle` clip over $0.45\text{ s}$.
- This creates an abrupt "pop" from procedural squatting into the seated pose.
- Standing up does the reverse: drops clip weight immediately to 0 and straightens legs procedurally.

---

## 6. Recommendations for Refinement

1. **Implement Layered Bone Ownership**:
   - Establish a clean, non-conflicting evaluation pipeline where clips evaluate onto an intermediate humanoid transform buffer, and gestures/gaze/breathing blend on top without Euler/Quaternion thrashing.
2. **Preserve Pelvis Height ($Y$)**:
   - Retain Hips position $Y$ in clips while keeping root displacement ($X, Z$) under navigation ownership.
3. **Phase-Locked Locomotion**:
   - Tie walk clip playback phase directly to displacement step $\Delta d$: $\Delta \text{time} = \Delta d / \text{stride\_length}$.
4. **Transition Action Support**:
   - Add state machine support for `start_walk`, `stop_walk`, `sit_down`, `stand_up` with automatic procedural fallback when missing.
5. **Universal Bone Loader**:
   - Accept `.vrma`, `.glb`, and `.fbx` with support for both Mixamo and VRM humanoid bone naming.
6. **Local Animation Review Mode**:
   - Expose action selection, playback scrub/speed, blend weights, and anchor debug overlays via query param (`?review=1`).
