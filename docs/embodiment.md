# Her body: touch, movement, scenes (Phase 6, track 3)

Everything here is the avatar on the home page. The code is
`backend/avatar/body.js` (touch, movement, clips), `backend/avatar/canvas/scenes.js`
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

Pick one from the **Scene** row in the wardrobe panel; Kai can also change it
with her `set_scene` tool.
