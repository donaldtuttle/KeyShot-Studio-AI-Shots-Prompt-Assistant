# Procedural studio

## Build repeatable textures

```sh
python3 -B scripts/studio.py weave /path/to/project/cloth.png --size 1024 --seed 41
```

Choose weave, marble or noise. Use the grayscale PNG as a base candidate or a relief input. Record the seed, pattern and size. Show a new base before deriving PBR passes. After approval, use maps.py with --wrap and inspect the repeat. To design a node graph, expose UV scale, phase and seed, separate color ramps from height, take normals from height, then route distinct responses to roughness, coat or fuzz. Keep shared coordinates consistent.

## Generate and evolve forms

```sh
python3 -B scripts/studio.py fractal /path/to/project/terrain.glb --seed 7 --distance 2 --phase 0.4 --size 192
python3 -B scripts/studio.py cymatics /path/to/project/plate.obj --phase 1.2
python3 -B scripts/studio.py torus /path/to/project/loop.glb --wav /path/to/project/recording.wav --size 256
```

Choose seeded mountain relief (fractal), a standing-wave interference surface or a closed torus. GLB stores vertex colors. OBJ stores position, UV and faces. The torus wraps indices with no duplicate seam. Split seam UVs before applying an image to that OBJ. Plate and terrain are open sheets that lie flat, with height on +Y as in glTF. In a Z-up application, check the import axis for OBJ files. Verify manifoldness and thickness separately before printing.

For QOFT-inspired art, use observer distance to attenuate amplitude by exp(-0.2 × distance). Phase is in radians and loops every 2π. On terrain it shifts the ridges in place. Hold seed and tessellation fixed to compare states. A larger --size adds finer terrain detail and keeps the same landform. Treat this as a creative mapping. For a recursive form outside the presets, define a base primitive, child transform, stopping depth and face budget before building. Check for degenerate faces and disconnected shells.

## Animate an ocean loop

```sh
python3 -B scripts/ocean.py /path/to/project/ocean.glb --duration 3 --fps 15
```

Export a water surface and a floating ring that loop without a jump. The GLB holds one clip. The water uses morph target weights and the ring uses position and rotation keys. Each wave period divides evenly into --duration and sets its own length by deep-water dispersion. Adjust --height and --chop for the sea state, --direction for the swell and --seed for the detail. If the waves fold, lower --height or --chop. Use --no-ring for water alone. Read the printed summary. Waves too short for the mesh are skipped, so raise --size with --patch. The loop repeats in time. Patches do not tile side by side. The water is an open sheet without foam or transparency.

Confirm that the target application plays morph targets before promising motion there. If only the ring moves, it does not. Render frames with the Export Viewer skill's scripts/animate.py when available.

## Shape a torus from audio

For a supplied WAV, the torus follows a smoothed peak envelope. Each segment uses the loudest sample from any channel. Geometry reflects amplitude. No audio is embedded. For animation, keep topology and camera fixed, vary phase or observer distance per frame, and render with a compatible renderer. WAV mode uses the recording instead of phase modulation. Verify frame continuity and loop endpoints before delivering a movie.

## Light the scene

```sh
python3 -B scripts/studio.py studio /path/to/project/softbox.hdr --size 2000 --rotate 25 --ev -1
```

Generate an equirectangular RGBE environment with warm key, cool fill and narrow rim. Use the HDR for illumination and the tone-mapped sibling PNG for review. Width must be even. Rotation is degrees and EV adjusts radiance in stops. Check the horizontal seam, horizon and poles. In a renderer inspect a chrome sphere for panel placement and a gray sphere for illumination. Rotate to define the silhouette before adjusting exposure.

For scenic concepts or a matching perspective plate use the environments and backplates workflow in SKILL.md. Pass the linear .hdr file to scripts/backplate.py to preserve the studio rig’s highlights.
