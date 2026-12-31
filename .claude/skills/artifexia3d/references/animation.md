# GLB animation

glTF stores animation as keyframes on nodes. A GLB can hold several clips, each with its own tracks. No 3D application is needed to write one.

## Choose the motion

| Motion | Use | Track |
| --- | --- | --- |
| Turntable, exploded view, hinge, drone path | Move whole parts | `translation`, `rotation`, `scale` |
| Water, cloth, breathing or audio-driven surfaces | Blend stored shapes | `weights` with morph targets |
| Characters, cables, bending parts | Bend a mesh with joints | Joint node tracks with a skin |

Use the first row that can do the job. Part motion is the smallest and plays almost everywhere. Core glTF cannot animate materials, lights, visibility or vertex count.

## Rules that prevent broken files

- Times are in seconds, start at 0 or later and always increase. The format has no frame rate, so a 15 fps clip is a key every 1/15 second. The time accessor needs `min` and `max`.
- `LINEAR` suits baked motion. `STEP` holds each key. `CUBICSPLINE` stores three values per key.
- Rotations are unit quaternions in x, y, z, w order. Players take the shortest way between keys, so keep neighbors well under 180 degrees apart. A full turn needs at least four steps.
- An animated node uses `translation`, `rotation` and `scale`. It cannot also have a `matrix`.
- Morph targets store offsets from the base mesh with the same vertex count and order. Include normal offsets so shading follows. `weights` holds one value per target at every key. Prefer eight targets or fewer and weights from 0 to 1, because some players limit both.
- A skin needs `JOINTS_0`, `WEIGHTS_0` and inverse bind matrices. Rig in an animation package such as Maya rather than by hand, then check the exported GLB.
- Units are meters with +Y up.

## Close a loop

Make the last key equal the first and give every motion a whole number of cycles per clip. When rendering frames, stop one frame before the end so the repeated pose does not stutter. glTF has no loop setting. The player decides.

Waves need two targets each, whatever the frame count, because cos(a - wt) = cos(a) cos(wt) + sin(a) sin(wt). See `scripts/ocean.py` for a complete example with morph targets and a moving part.

## Add a turntable to a self-contained GLB

This turns the whole scene once around a vertical axis and closes the loop. Geometry, materials and existing clips stay as they are.

```sh
python3 -B scripts/turntable.py /path/to/project/product.glb /path/to/project/turntable.glb --duration 4 --fps 30
```

If the active scene shares a root node with another scene, export the desired scene separately first. Use 15, 30 or 60 fps to match the video. The axis passes through the origin. For a product that sits elsewhere, give its center with `--pivot X Z`.

Cameras inside the scene turn with it, which can hide the motion. For one moving part and a still camera, use [named parts](product-workflows.md#animate-named-parts).

For a camera orbit, animate the viewer's camera instead. Export Viewer has both a turntable and an orbit. In a turntable the highlights travel across the product. In an orbit the lighting stays fixed to it.

## Record a physics drop

[Export Viewer](https://donaldtuttle.github.io/Export-Viewer-Web/) can record models as they fall, tumble or land, then save the motion as frames, video or an animated GLB. On a phone, open **Motion**. An animated GLB is held in place at first. Release **Hold position** to let it fall. Use that instead of writing keys by hand.

## Check the result

1. Run the Khronos glTF validator and resolve every error.
2. Play the file in a viewer. Confirm that each part moves, the direction is right and the loop has no jump.
3. Test it in the application that will use it. Support for morph targets and skins varies, and a still surface with moving parts means morph targets are not playing. Never promise support that you have not seen working.
