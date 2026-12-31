---
name: artifexia3d
license: MIT
compatibility: Python 3.10+ with Pillow, NumPy and SciPy for the local scripts.
metadata:
  version: "1.0.9"
description: Use ArtIfexia3D for procedural 3D modeling, procedural textures, PBR materials and GLB exports. Generate weave, marble and noise patterns or turn material photos into PBR texture maps and OpenPBR layers. Export displaced swatches as textured GLB or UV-mapped OBJ files. Model fractal terrain, cymatic plates, QOFT-inspired geometry and audio-reactive tori. Use for seamless swatches, glTF ORM packing, KeyShot shader setup, U3M inspection, HDRI studio lighting, scenic 360 panoramas, matched perspective backplates, camera framing and environment seam checks.
---

# ArtIfexia3D

## Set up the local tools

Run scripts from this skill directory with Python 3.10 or newer. If dependencies are missing, install them in the same virtual environment used to run the scripts.

```sh
python3 -m pip install pillow numpy scipy
```

On Windows, use `python` in the activated environment if `python3` is unavailable. Use absolute paths for user assets and fresh destinations. In the examples, replace `/path/to/project` with the user's project folder. Never write outputs into this skill directory. The -B flag keeps Python caches out of it.

## Choose a workflow

Use only the requested branches.

- For HDRI & Backplate requests, scenic environments from text or reference photos, panorama quality checks, camera changes and matching product backgrounds, read [Environments and backplates](references/backplates.md) first. Use the same panorama for every matched view. Keep the texture approval workflow below specific to material swatches.
- For PBR materials, swatch preparation, U3M and engine-specific handoff, read [Materials](references/materials.md). For a supplied texture, continue below.
- For procedural textures, shapes, WAV-driven meshes, and procedural studio lights, read [Procedural studio](references/studio.md). A mesh or light can stand alone. Skip the photo workflow for these requests. Generate fractal terrain, cymatic plates, tori, weave, marble, noise and studio lights with scripts/studio.py, and adjust its options to fit the request. Write a separate generator only when the user asks for something the script cannot produce, and say so.
- For a 3D material sample, generate maps and select --glb pbr, --glb vertex or --obj per the materials guide. Use the requested physical dimensions and disclose defaults. Treat a swatch as a surface sample, never a reconstruction of hidden geometry.

## Start with the surface

- For a new texture from text, create only a square (unless specified otherwise), straight-on base color swatch with even diffuse lighting, no baked highlights, shadows or perspective. Show it and wait for approval before deriving maps.
- For an uploaded texture and a request for maps, work directly from the current original. Preserve aspect, borders and resolution. Never reuse an earlier preview. Honor no-crop and pixel-preservation requests. Avoid altering the source.
- Identify the target and material. Use core metallic/roughness for glTF or basic PBR. Use OpenPBR for layered surfaces. If the choice materially affects the result and is unclear, ask which workflow they want. Answer setup questions directly without generating files.

## Generate maps

Use the bundled Python helper from the installed skill directory with NumPy, SciPy and Pillow available. Use a fresh output folder. Run only when image processing is permitted.

```sh
python3 -B scripts/maps.py /path/to/project/swatch.png /path/to/project/output --workflow core --detail auto --material dielectric
```

- Use 8-bit sRGB PNG or JPEG inputs. Treat the original color as a base color candidate. Identify residual lighting. Height from L* assumes bright areas are raised. Use --invert for recessed bright marks. Treat relief, AO, roughness and lobe masks as estimates. Never infer measured dimensions, IOR or composition from brightness.
- Prefer --detail fine for weave and pores (Scharr), balanced for wood (Sobel 3), chunky for broad forms (Sobel 7). Auto uses Laplacian response. User choice wins. Reduce --strength for noisy relief. Inspect normal direction under grazing light when possible.
- Use --material metal for bare metal only. Treat fabric, leather and painted surfaces as dielectric. For mixed surfaces use --metal-mask with a verified grayscale mask to repack ORM. Use --roughness 0.18 as a starting point for patent leather or 0.75 for cloth. Use --workflow openpbr for additional candidate masks. Keep unused lobes off.
- For a single requested pass, deliver only that pass. For revisions reload the original and change only requested parameters. For seamless requests inspect a 2 by 2 repeat and resolve edge discontinuities before claiming seamless output.

## Connect and verify

| Map | KeyShot / OpenPBR | glTF |
| --- | --- | --- |
| Base color | Color / base_color, sRGB | baseColorTexture |
| Normal | Bump in normal map mode / geometry_normal via tangent decode | normalTexture, +Y |
| Roughness | Roughness / specular_roughness | ORM green |
| Metalness | Compatible metal control or material blend / base_metalness | ORM blue |
| AO | Optional occlusion, avoid double darkening | ORM red via occlusionTexture |
| Height | Bump or scaled displacement, verify actual units | No core displacement slot |

Read scalar and normal data as linear. Keep +Y for glTF. Invert green once only when a target shader requires −Y. Use actual alpha for opacity. For GLB, bind ORM to both metallicRoughnessTexture and occlusionTexture, include UVs and embed images. Check image references, material assignment and a viewer before reporting compatibility. A map ZIP is not an exported scene.

Check dimensions, RGB order, flat normals and packed channels. Deliver a ZIP first, then a labeled preview and relevant individual maps. State settings and any unverified assumptions. Keep source photos local unless the user requests sharing.
