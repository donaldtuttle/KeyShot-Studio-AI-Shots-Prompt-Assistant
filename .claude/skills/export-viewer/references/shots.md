# Shot controls

Use `--shot` with a JSON object or a file containing that object. Each run writes one clean PNG and one replay JSON under a fresh basename. A prior output JSON belongs in `--replay`. It supplies the baseline settings. Pass only changes via `--shot`. Preserve the prior file on every revision.

## Camera and placement

| Field | Default | Meaning |
| --- | --- | --- |
| size | [1000,1000] | Width and height in pixels, each 96–4096 |
| azimuth | 32 | Camera orbit in degrees from viewer +Z towards +X |
| elevation | 20 | Degrees above horizontal, −89.95 to 89.95 |
| fov | 32 | Vertical field of view in degrees, 15–100 |
| fill | 0.78 | Maximum extent from target as a fraction of the limiting half-frame, 0.05–1 |
| rotation | [0,0,0] | Model [pitch X, yaw Y, roll Z] in degrees, YXZ order, after the viewer's +90° import yaw |
| offset | [0,0,0] | Camera target shift from the bounding center in viewer XYZ units |
| distance | null | Automatic fit. Specify a positive camera distance in viewer units for an intentional crop |

Use one embedded GLB 2.0. Viewer imports normalize the longest dimension to 1. The controller pauses animation at time zero, holds placement, grounds the rotated surface and fits the camera to projected mesh vertices. File +Z faces viewer +X on default import. To face source +Z straight on, use azimuth 90 and elevation 0. For an XY swatch also use ground off. Verify the front visually. For top view use elevation 89.95. For a focal length in mm and a known sensor height in mm, use vertical FOV = 2 atan(sensor height / (2 × focal length)) converted to degrees.

## Light and render

| Field | Default | Meaning |
| --- | --- | --- |
| background | "#e5e6e8" | Solid sRGB hex |
| hdriRotation | 0 | Absolute environment yaw in degrees |
| showHDR, reflectHDR | false, false | Show the panorama, include the environment in ground reflections |
| environment, key | 1, 0.55 | HDR lighting multiplier and original directional light multiplier |
| exposure, tone | 1.1, "aces" | Exposure multiplier and tone mapper, aces, agx or neutral |
| lights | [] | Additional viewer lights. See example below |
| ground | "catcher" | catcher, off, only (hide product for a ground effects pass), lit (path tracing only) |
| reflection, roughness | 0.24, 0.2 | Ground reflection strength and blur, each 0–1 |
| shadow, ao | 0.35, 0.6 | Ground cast-shadow and contact occlusion controls, each 0–1 |
| glass | "openpbr" | Use strict for a comparison with eligible KeyShot exports containing volume glass |
| samples | 0 | 0 for raster, 4 or more for path tracing. Use low samples only as proofs |

Set `--hdr /path/to/environment.hdr` for a custom Radiance HDR. Omit for the 2K FlashLight studio. To use the viewer's alternate studio, prepare with `--three-point` then pass the runtime's Studio-Three-Point-4K.hdr explicitly. Re-pass custom paths at replay. The record includes file names and hashes, without file contents. A deliberate HDR replacement is allowed. Replay enforces model identity. To compare two models, copy the settings into independent runs, and check each fit.

Add lights in normalized world coordinates relative to the product center. Lights aim at the center. Area requires size [width,height] in viewer units. Point and spot use candela, directional uses lux, area uses nits. For a studio shot with a cool rim, use the following as a starting point.

```json
{
  "rotation": [0, 0, 0],
  "background": "#20242b",
  "hdriRotation": 35,
  "key": 0.25,
  "shadow": 0.14,
  "reflection": 0.36,
  "lights": [
    {"type":"area", "position":[-1,1,-0.8], "size":[0.45,1.2], "intensity":18, "color":"#c6e4ff"}
  ]
}
```

## Repeat and verify

Use `--demo` instead of `--model` for the viewer's Locator if included during preparation. A camera-only change preserves product orientation and lighting. To make a strict A/B, start from the same replay record for each variant. The path tracer works in tiles and reports fractional samples. Report the number of complete samples rounded down. A zoom or aspect change can alter the automatic distance. Preserve distance explicitly for a tighter crop from the same camera. Relative requests add to previous settings. One stop brighter doubles exposure.

Compare the records' camera position, target, fov and observed root quaternion and position. Check observed.clipped and the rendered pixels. The JSON controls this skill. The web app does not directly import it, and this local job does not update the user's open scene. Sampled renders can differ between runs and hardware. On software WebGL, path tracing can be slow. Try a small proof with `--timeout 300` and inspect the reported sample count. Avoid simultaneous heavy renders.
