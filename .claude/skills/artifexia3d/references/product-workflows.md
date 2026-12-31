# Products, rigs and editable motion

Run from the directory containing `SKILL.md` with Python 3.10 or newer, NumPy, SciPy and Pillow. Substitute an existing project folder for `/work`. Each command writes a new file. Use `python` on Windows. The examples use Bash quoting.

## Choose the job

| Request | Tool | What to check |
| --- | --- | --- |
| A bottle, jar, knob or case | `product.py` | Overall dimensions, bore or wall, lid, UVs and bevels |
| Arrange parts | `assemble.py` | Unique names and measured contact along the requested axis |
| Light the product | `product_lighting.py` | Target, camera, light directions and exposure |
| Open a lid, turn a knob, press a button or explode parts | `motion.py` | Pivot, world axis, travel and clearance at peak displacement |
| Animate parts from a recording | `audio_motion.py` | Band assignments and time alignment against the original WAV |
| Bank over a terrain | `flythrough.py` | Ground coverage, camera path and loop closure |
| Change an existing build | `remake.py` | List settings first. Edit the source GLB recipe, then inspect the new output |

## Make and assemble a case

```sh
python3 -B scripts/product.py /work/case.glb --kind case --width-mm 120 --depth-mm 78 --height-mm 56 --lid-mm 11 --wall-mm 2.4 --bevel-mm 1 --corner-mm 14
python3 -B scripts/assemble.py /work/case.glb /work/fitted.glb --parts '{"Handle":{"kind":"knob","height_mm":14,"diameter_mm":23,"rotate_deg":[0,0,-90]}}' --relations 'Lid sits on Body, Handle centered on the right'
python3 -B scripts/product_lighting.py /work/fitted.glb /work/studio.glb --preset three-point --azimuth 38 --elevation 24 --lux 5
python3 -B scripts/motion.py /work/studio.glb /work/open.glb --kind hinge --part Lid --angle 96 --duration 4 --fps 60
python3 -B scripts/inspect_glb.py /work/open.glb /work/open-views.png
```

### Millimeters and materials

The GLB uses meters and +Y up. Height includes the lid. The base starts at Y = 0. Body and Lid are independent, closed meshes meeting at the rim. The inside surface makes the wall visible in a cutaway. The dimensions describe a visualization model. Lids have no threads, seals, moving hinge hardware or tolerance allowances.

- For `--kind bottle`, set body diameter, height and neck outside diameter. Example options are `--diameter-mm 73 --height-mm 155 --neck-mm 36 --lid-mm 18`.
- For `--kind jar`, try `--diameter-mm 82 --height-mm 66 --lid-mm 14`.
- For `--kind knob`, try `--height-mm 18 --diameter-mm 38 --bore-mm 6 --flutes 36`. The blind bore opens at the bottom. Set flutes to zero for a smooth grip.
- `--kind case` uses width, depth, height and corner radius. Choose a bevel narrower than half the wall. Use `--body-color '#15575C'` and `--lid-color '#D5C6AC'` for sRGB colors. Metallic and roughness are linear factors from zero to one. UVs include a rear seam and planar cap islands.

### Relationships

The small grammar resolves named nodes by case-insensitive, unique names. Separate clauses with commas or semicolons. Use `Lid sits on Body`, `Foot below Body`, `Pull centered on the front of Body`, `Label centered in Panel`, or `Dial right of Body`. Left/right use −X/+X, bottom/top use −Y/+Y and back/front use −Z/+Z. An omitted reference uses `--anchor Body`. `--gap-mm` sets spacing. Dependencies resolve before dependent parts even if clauses are reversed. Cycles and dependent parent/child placements are rejected.

Use existing mesh branches or add named procedural parts in `--parts`. Each new part accepts the product options for its kind, with underscores, and optional XYZ Euler angles in degrees. The example uses a fluted knob as a side pull. Placement aligns world-space bounding faces and centers the other two axes. Inspect curved contacts, collisions and moving parts separately. Assemble before animating.

## Physical light rigs

Choose `three-point`, `outdoor` or `rim`. The GLB includes named KHR_lights_punctual lights. Three-point uses key, fill and rim spots. Outdoor uses a directional sun, sky fill and bounce. Rim uses two edge spots and a weaker front fill. The latter two fill sources in the outdoor preset approximate diffuse light. There is no generated sky image.

By default the tool fits a perspective camera to the rest bounds. Azimuth runs from +Z toward +X. Elevation is above the horizon and FOV is vertical. Use `--target-mm=0,30,-3` to override the target, or `--camera Profile` to use a named camera node at its rest pose. With a named camera and automatic target, the center is projected onto the camera axis. Setups are static. Rebuild the rig after changing the angle.

`--lux` sets the key's normal illuminance at the target. Spot intensity in candela is lux times the squared distance in meters. A directional source uses lux directly. `--distance 3` means three subject radii. The modest default of 5 lux is tuned for interactive viewing. Metered scenes may need 500 lux or more with matching camera exposure. In Export Viewer disable built-in lights and ground light pools when judging the embedded rig separately. KeyShot import of glTF lights and cameras needs version-specific verification.

## Animate named parts

```sh
python3 -B scripts/motion.py /work/fitted.glb /work/dial.glb --kind knob --part Handle --axis x --angle 135
python3 -B scripts/motion.py /work/fitted.glb /work/press.glb --kind press --part Handle --axis=-x --travel-mm 4
python3 -B scripts/motion.py /work/fitted.glb /work/explode.glb --kind exploded --travel-mm 42 --duration 4
python3 -B scripts/audio_motion.py /work/fitted.glb /work/pulses.glb --wav /work/track.wav --kick Body --bass Lid --hats Handle --fps 60
```

Hinges default to the back lower edge and −X rotation. For a specific hinge use a world pivot such as `--pivot-mm=0,45,-39` and a signed axis. Knobs spin about their bounds center. Press travels down by default. Exploded moves spread branches radially or along a chosen axis. Specify a subset with `--part Body,Lid`. The moves go out and back. Rotation under a nonuniformly scaled or sheared parent requires baking the transform first. Existing clips are preserved. Start variants from the same still assembly to keep them independent.

WAV analysis uses transient energy at 28–95 Hz, low-frequency energy at 95–280 Hz, and highs at 3–14 kHz within the input's bandwidth. These are estimates. Kick and bass can overlap. Use a distinct branch for each active band. The three travel controls are `--kick-mm`, `--bass-mm` and `--hats-mm`. The GLB contains animation and editable envelopes. Play the original WAV separately from time zero for sound. Check that the motion does not push a part through another.

## Fly over the terrain

```sh
python3 -B scripts/studio.py fractal /work/ridge.glb --size 128 --seed 7
python3 -B scripts/flythrough.py /work/ridge.glb /work/flight.glb --path figure8 --clearance-mm 12 --bank 24 --duration 8 --fps 30
```

Use a continuous static +Y terrain. The figure-eight spreads each turn over a wide curve. For a slower turn, raise the duration. Clearance is vertical, including the path between keys. It does not guarantee sideways clearance or keep every object outside the lens frustum. Figure-eight (`figure8`) and oval paths loop. Straight and weave paths are one-way. Bank is a peak roll angle in degrees. The FPV camera is a separate animated node. Open the file in Export Viewer and let its camera play. Dragging the view takes control.

## Read and change a recipe

```sh
python3 -B scripts/remake.py /work/open.glb
python3 -B scripts/remake.py /work/open.glb /work/wider.glb --set product.width_mm=168 --set motion.angle=73
python3 -B scripts/remake.py /work/open.glb /work/dial-size.glb --set assemble.parts.Handle.diameter_mm=26
python3 -B scripts/remake.py /work/flight.glb /work/higher.glb --set flythrough.clearance_mm=20
```

The recipe is stored at `asset.extras.artifexia3d`, with one entry in `steps` for each command. [Change a finished model](../SKILL.md#change-a-finished-model) explains the result and its checks. These points matter for longer chains.

- Name the script when several steps share a setting, as in `motion.duration`. If a script appears twice, use the step number, starting at 1, as in `4.angle`.
- Every script here continues the recipe of its input. A flight over a studio.py terrain can therefore change its seed with `--set studio.seed=8`.
- A model from another app has no recipe. The first script that opens it keeps a copy of its scene description, so a rebuild does not need the original file. Its shape cannot be changed. Swap it with `--input input=/work/new.glb`.
- An audio clip keeps the measured movement. A rebuild does not need the WAV. A new `fps` resamples that movement. For another recording, use `--input wav=/work/other.wav`.
- Third-party re-exports may drop the recipe, rename parts or repack the data. Keep the original GLB. Anyone with the file can read its recipe.

## Review in Export Viewer

Choose real-world scale before import when comparing separate parts. On phones, open **Motion** to preview, record physics or export. Animated imports start held. Release **Hold position** for a new physics drop. **Scene GLB** saves visible GLBs with converted USDZ scans, cameras and motion. Viewer ground settings and HDRIs are separate. Save a rendered frame or video for the final lighting appearance.
