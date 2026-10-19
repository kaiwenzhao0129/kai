# Her body: touch, movement, scenes (Phase 6, track 3)

Everything here is the avatar on the home page. The code is
`backend/avatar/body.js` (touch, movement, clips), `backend/avatar/gestures.js`
(hands), `backend/avatar/canvas/scenes.js`
(backgrounds), and a few lines in `backend/device.py`, `backend/mood.py` and
`routes/device.py`.

## A pat on the head

Click or tap her head. The page casts a ray from the pointer against a sphere
around her head bone; a hit is a pat.

- She smiles at once and a few hearts rise beside her head.
- `POST /device/touch` tells Kai: her mood becomes happy, and her next reply
  knows it happened ("Kaiwen patted your head just now, without saying anything").
- It is remembered as one line that each pat refreshes, not one memory per pat.
- Touches less than 2 seconds apart count as one.
- While the wardrobe panel is open a click does not pat: dragging turns her.

## Movement

Five motions: `walk` (a stroll to another spot), `sit`, `stand`, `closer`, `back`.

- **From Kai.** With `KAI_BACKEND_MOTION=true`, she may put a movement marker
  after the mood marker in a reply (`<sit>`, `<walk>`). It is stripped from the
  text like the mood marker and sent to the page as the device state's `motion`.
- **From you.** The **Move** row in the wardrobe panel, or
  `PUT /device/motion {"motion": "sit"}`.

Without any animation files the motion is procedural: legs and arms swing from
a stride phase, and sitting lowers her hips onto a stool. In the head-and-shoulders
view the camera goes down with her when she sits, and she never walks out of frame.

## Hands (2026-10-01)

Nine gestures: `wave`, `point`, `clap`, `heart` (both hands), `shrug`,
`stretch`, `pickup`, `putdown`, `drink`. Asked for exactly like a motion - a
`<wave>` marker in a reply, the **Hands** row under Move in the wardrobe panel,
or `PUT /device/motion {"motion": "wave"}` - and drawn by `gestures.js`, blended
in and out over her idle pose. The legs stay `body.js`'s, so she can wave while
she walks.

- **Picking up** brings a small side table, at her right hand and a little in
  front, with something on it - a cup, a book, a flower or an apple, in turn.
  She leans, reaches, closes her hand on it and lifts it to her chest, and holds
  it (walking included) until `putdown`, which sets it back on the table before
  the table fades. The thing sits at the centre of her grip, kept upright.
- **Drink** needs a cup: with nothing in hand she picks one up first, holding
  something else she puts it down first, then she sips.
- **Reloading** the page while she holds something: she is holding a cup again.
- **She knows**: while she is seated or holding something, her context says so,
  so "put it down" means something to her.
- One move and one gesture per reply: `<sit>` and "*picks up the cup*" in the
  same reply do both.
- An action between asterisks counts, for both models: "*waves*", "*picks up
  the mug*", "*takes a sip*", "*puts it down*" (`mood._ACTIONS`). A bare word
  never does for a gesture - "Point taken." opens a sentence.

The angles were measured on Manuka (VRM 0.x) in the browser: on her right arm
+Z raises the upper arm and +Y swings it forward, the left arm mirrors, and a
right finger curls toward the palm with -Z. A thumbs-up was tried and left out:
the thumb needs finer angles than could be checked.

## Animation clips (optional)

To replace the procedural motion with a real animation:

1. Put the file in `~/kai/avatar/clips/` on Venus. Supported: Mixamo `.fbx`
   (download "Without Skin", "In Place" ticked for a walk) and `.vrma`.
2. List it in `~/kai/avatar/clips/index.json`, by motion:

   ```json
   { "walk": "Walking.fbx", "sit": "Sitting.fbx" }
   ```

3. Restart `kai-backend` once if the `clips` folder is new, then reload the page.

Only `walk` and `sit` use clips. The clip supplies the pose; where she goes is
still decided by the page, so a clip's own travel is dropped. If a clip fails to
load the procedural motion is used and the browser console says why.

**The clip loader has not been run against a real file** - there was no Mixamo
or VRMA file on this machine to test with. The retargeting follows three-vrm's
own Mixamo example.

## Scenes

`plain`, `room`, `night`, and since Phase 6 `sunset`, `sakura`, `seaside`,
`library` - all drawn from shapes in code, so none costs a download.

`auto` follows the clock where the page is open: her room in the morning (5-11),
the seaside in the afternoon (11-17), the sunset in the evening (17-20), the
night sky after. It is checked once a minute.

`cozy` is an optional Blender-made room prototype. It loads
`/avatar/environments/cozy-room-v1.glb` from
`KAI_AVATAR_DIR/environments/cozy-room-v1.glb` when that local asset exists;
otherwise it shows the existing procedural `room`. The original scene remains
available. The editable source, GLB, local previews, and setup findings are in
`outputs/room-prototype/`. Install the GLB in the asset directory for the richer
scene; otherwise `cozy` shows procedural `room`. Physical touchscreen frame
time and material appearance still need checking.

Pick one from the **Scene** row in the wardrobe panel; Kai can also change it
with her `set_scene` tool.

## Phase 20 local presence update

See [Phase 20 handoff](phase-20-local-handoff.md) for the responsive full-body
room, local clock settings, gesture transition/cancellation behavior, and
remaining physical acceptance. Existing clip/procedural ownership is preserved;
no new motion subsystem or character assets are required.
