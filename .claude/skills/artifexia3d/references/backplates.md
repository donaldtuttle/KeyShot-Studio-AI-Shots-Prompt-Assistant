# Environments and matched backplates

## Pick the deliverable

| Request | Action |
| --- | --- |
| Scenic panorama or HDRI concept | Use the host image generator to make one immersive environment. Review it, deliver the panorama and offer a matching perspective plate if one was not requested. |
| Perspective backplate alone | If a panorama is available, project it. Otherwise use the host image generator to create a conventional wide photograph with straight lines and a usable foreground. |
| A matching pair | Create or load one environment, then project the exact same file. Keep the original as the environment. Deliver both without a second approval step. |
| Studio lighting with a plate | Use the linear studio rig in the procedural guide, then project its .hdr file. |
| Check an existing panorama | Run --check-only and inspect the review sheet. Give a specific verdict for the requested view. |

Treat a supplied photo as a style reference unless the user asks to project an existing panorama or preserve a scene exactly. A regular photo contains only one view. An invented surround is a new concept. Do not stretch a flat photograph or infer spherical coverage from its dimensions alone.

## Art direction

Start from the user's subject, reference and intended product scale. Resolve unspecified details with the defaults below. Generate the requested image when a suitable tool is available. If the host has no generation tool, provide a scene brief and identify which source file is needed for projection.

- For an environment, request a full 360 by 180 degree equirectangular view from one centered camera. Keep the horizon level halfway up the 2:1 canvas. Use consistent edge features, continuous lighting, a coherent ceiling or sky, and a floor that continues directly beneath the camera. Keep the intended main view near the horizontal center.
- For a backplate, use a rectilinear camera and a wide frame, normally 2:1. Make a broad, unoccupied ground surface with readable scale, a credible contact area and room for a cast shadow. Keep the strongest background features away from the product silhouette. Use level pitch for vertical architectural lines or tilt down slightly for more floor.
- Default to realistic, unbranded settings free of people, animals, vehicles, lettering and incidental clutter. Place an urban viewpoint at street level with open pavement and distant skyline. Keep mountain paths and shorelines clear. For interiors, put columns, windows and furniture around the perimeter.
- Maintain one lighting plan. Track the brightest source relative to a landmark, secondary sky or wall fill, color temperature, shadow softness, texture scale and ground reflectance. Preserve time of day and weather. A change of viewing direction can move a source to the other side of the frame.

If generation produces only a partial panorama or a visible join, correct the source in the available image editor, then inspect it again before extracting plates. If defects remain, describe them. 2:1 alone is not a projection check.

## Extract the camera view

Run from the skill directory with a fresh output folder. Use 8-bit opaque sRGB RGB PNG or JPEG, or standard Radiance RGBE .hdr in -Y +X order. Convert other formats in a color-managed host first. The reader uses the stored RGBE values without applying optional header exposure factors.

```sh
python3 -B scripts/backplate.py /path/to/project/plaza.png /path/to/project/check --check-only
python3 -B scripts/backplate.py /path/to/project/plaza.png /path/to/project/wide --yaw 18 --pitch -6 --hfov 83
python3 -B scripts/backplate.py /path/to/project/studio.hdr /path/to/project/detail --width 1920 --height 1080 --lens-mm 35 --sensor-mm 36 --pitch 0 --samples 2
```

- Default output is 2000 by 1000. Width alone gives a 2:1 view. Pass width and height to match another render gate. Each image is limited to 40 MP and 16384 pixels per side.
- Use yaw to look right (+) or left (-) relative to the center column. Pitch up (+) or down (-) relative to the equator. Default pitch is -7 degrees. To pan another 15 degrees right, add 15 to the last yaw and project the original again. Rotation and lens changes keep the same viewpoint. Translation, camera height changes, parallax and hidden surfaces require new data.
- Use horizontal FOV (default 90 degrees) or focal length with active sensor width (default 36 mm). Avoid extreme angles when edge stretching would compromise product placement. Use --samples 2 or 3 for finer sampling of dense textures. Sampling cannot recover missing source detail.
- A 90 degree view covers a quarter of the source equator. A 2000-pixel plate at that angle benefits from an 8000-pixel panorama. Check the resolution warning before promising print detail.

## Review and deliver

1. Inspect review.png. Follow the mint outline across the panorama, check the dashed horizon against the scene, then look for a vertical discontinuity through the middle of the seam view. Inspect zenith and nadir for pinches, duplicate objects or tripod artifacts. The seam statistic flags large color jumps relative to adjacent columns. It cannot certify geometry or image quality.
2. Use the original panorama for environmental light or reflection reference. Use backplate.png as the clean perspective background. HDR input also produces a linear backplate.hdr. --ev adjusts only HDR previews. The preview uses a simple tone curve and may differ from a renderer's display transform. A generated PNG is a display-range concept. Converting bit depth does not recover scene radiance.
3. Match the target camera to camera.json using aspect, horizontal FOV or the lens and sensor pair, and pitch. Keep the environment aligned with the same landmark. Adjust for host axis conventions. Avoid applying yaw twice. The recorded horizon is a fraction of image height from the top for a level source. A JSON record is a setup aid, not a native camera preset.
4. For KeyShot compositing, check a gray sphere, chrome sphere and contact shadow on the intended ground plane when the renderer is available. Compare highlight direction, shadow length, floor scale and reflection position. State what was actually checked.
5. Present the requested files and a brief artist's note about light direction and quality, surface texture, foreground clearance and composition. Mention limitations relevant to the shot. Keep guides on the review sheet only. Do not redistribute a supplied source without permission.
