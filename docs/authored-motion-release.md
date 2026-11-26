# Authored motion integration — 2026-11-25

The production controller can load five animation-only VRMA files through
`/avatar/clips/authored-index.json`. The original Mixamo index remains the
fallback. The authored bundle is 586,200 bytes and contains no avatar meshes.
Editable source: `outputs/animation/kai-authored-motion-v1.blend` in the project
workspace. No open Blender scene was changed during runtime integration.

## Ownership

Navigation owns world travel and turns. Authored clips own body rotations and
local hips translation. Gaze keeps head/neck control. Gestures and held props
own arms while active, followed by a 0.45 second return to the authored pose.
The procedural root sitting offset is disabled for authored chair poses.
Walking clip time follows travelled distance at the authored 0.4 m/s speed.
Sit/stand sample their two-second timelines once; interruption reverses progress.
The indoor chair root is aligned 0.16 m ahead of Chair_Seat, matching the
exported seated pelvis offset. Other furniture uses the existing fallback.

The idle timer now defers to walking, gestures, held props and chair transitions;
input and motion commands reset its inactivity timer. Lightweight foot shadows
follow each foot and fade when it is lifted. The action dock leaves feet visible.

## Validation

Local Node checks exercised gesture curves, cup grip endpoints, consumption,
clip envelopes, loop boundaries, invalid time input and frame-rate independence.
Browser review exercised wave, walk, sit, stand, closer, back, point, clap, heart,
shrug, stretch, pickup, drink, putdown, feed and hug, plus reduced motion,
cancelled pickup and unavailable authored assets. PC preview metrics: about
60 FPS, 16.7 ms median / 16.8 ms p95 interval over five seconds, with video
recording active. These are PC results, not physical Venus acceptance.

## Installation and rollback

Use the standard PR and deploy gate. Stage the five files listed in
`tools/motion-clips/authored-manifest.json` in `~/kai/avatar/clips/`, verify their
SHA-256 values, and publish `authored-index.json` last after code deployment.
Reload the browser after activation. To disable the layer, move the authored
index out of the served directory and reload; the original Mixamo index remains.
Code rollback baseline is 82d1476, with code and original clip-folder backups at
`/srv/ai/backups/kai-code-before-authored-motion-20261125.bundle` and
`/srv/ai/backups/kai-clips-before-authored-motion-20261125.tar.gz`.

## Limits

This integrates the existing five authored clips and repairs composition with
existing gestures. It is not a newly authored VPet-sized animation library.
Procedural gestures remain procedural. Arbitrary replacement furniture and
hair/tail collision cannot be certified by these joint/contact checks. Physical
Venus frame rate, touch feel and prolonged use still require review.
