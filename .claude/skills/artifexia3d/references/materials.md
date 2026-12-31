# Material production

## Prepare the input

For photos, check that the swatch fills the frame and flag strong directional light, perspective and highlights. For an already-approved image, skip new image generation. Keep current pixels unless a transformation is requested. Use a descriptive copy name for camera IDs. For resizing or tiling, work on a derivative. material.py and maps.py take 8-bit images. The depth check covers PNG, TIFF, Netpbm (PPM, PGM), SGI, JPEG 2000, AVIF and DDS. Apple ICNS icons are not checked, so check their depth yourself. Convert deeper files in a color-managed application first.

```sh
python3 -B scripts/material.py /path/to/project/linen.png --tile --width 2048 --output /path/to/project/repeatable.png
python3 -B scripts/maps.py /path/to/project/repeatable.png /path/to/project/linen_out --wrap --preset fabric --workflow openpbr --glb pbr --layers sheen --width-mm 240 --relief-mm 0.35 --strength 0 --steps 512
```

Use --width alone for aspect-preserving Lanczos resizing. Enlargement cannot recover missing threads. The tile option crossfades opposite border strips. Inspect repeat.png at the intersections, especially directional patterns and transparent edges. Reject mirrored grain or ghost threads if visible. Periodic filtering alone does not repair a bad seam.

## Map choices

Use fabric, leather, patent or brushed as --preset. Override detail, material and roughness as necessary. Choose --height for a calibrated or artist-authored 8-bit grayscale source matching the oriented photo. --metal-mask accepts the same dimensions and format. Both take precedence over inferred data. Leave known dielectrics at zero metalness.

- Use --strength 0 for flat normals or lower the strength when relief already carries the broad shape. --invert reverses the relief before derivative passes.
- Review the full pass grid. Glossiness is the inverse of roughness. Specular is an equalized artistic mask. The carved mask selects low relief. Anisotropic strength responds to mixed derivatives. Its physical direction requires authoring. The bundled GLB uses tangent X.
- Use --emit-above 215 for bright-region emission candidates. Select emissive areas by intent before connecting. Set luminance in the host. Alpha controls visibility. Transmission, refraction, absorption depth and scattering require independent material information.
- For OpenPBR use the named geometry, coat, specular and base aliases. The coat normal starts from the base normal. Tune separately for lacquer. Fuzz is a weight candidate. Avoid enabling every lobe at once.
- To produce MaterialX, read the target node definition and version, map only supported inputs, decode tangent normals, and validate the document with that runtime. For USD Preview Surface use diffuseColor, metallic, roughness, normal, opacity and emissiveColor as supported. Document any loss of layered effects.

## Export and inspect

```sh
python3 -B scripts/maps.py /path/to/project/panel.png /path/to/project/out --preset brushed --glb pbr --layers aniso coat --obj --width-mm 120 --relief-mm 0.2 --strength 0 --steps 512
```

Use a fresh directory. The ZIP includes exports, maps and previews. Default width is 100 mm. Height follows image aspect. Relief is the black-to-white range centered at zero. Mesh units are meters. Steps are segments on the longest side (1 to 512). Increase sampling before interpreting displaced fine grain. Displacement and the normal map both come from the same height. With --relief-mm, use --strength 0 so a PBR GLB does not shade the relief twice. For detail finer than the mesh can carry, keep the normal map and leave --relief-mm at 0.

- PBR GLB embeds base color, optional alpha, tangent normal and ORM. Optional layers are coat, sheen, aniso and emission. Check extension support in the intended viewer. Use --emit-above with emission.
- For a +Y normal map, shine a light from above a known raised feature. Its upper slope should brighten. Move the light below it and check that the highlight follows. If an older PBR GLB reverses this response, update to 1.0.0 or later and re-export from the original inputs. Undo any green-channel flip added to compensate for the old exporter.
- Vertex GLB samples colors at mesh vertices and works without images. Use --obj for geometry and UVs only. Supply the maps separately. Check face orientation, physical scale and UV alignment.
- In KeyShot, start with a suitable shader. Set mapping and physical repeat consistently across slots. Use a raking highlight to distinguish reversed relief from excessive roughness. For Unity, Unreal or other hosts confirm the exact shader's packed channels and green convention first. Never feed ORM directly into an incompatible smoothness slot.

## U3M handoff

```sh
python3 -B scripts/material.py /path/to/project/textile.u3m
```

Inspect JSON front and back independently. The report lists every image path, whatever its file type. Check local paths relative to the material. Keep missing textures and external references unresolved. Preserve scale, rotation, measured values and side differences. Map basecolor to color, normal to tangent normal, displacement to scaled relief, roughness to roughness and alpha to opacity. Verify transmission and sheen in the target. Treat the report as an inventory. For automation, verify the installed KeyShot API before writing or executing integration code. Report which checks occurred inside the host.
