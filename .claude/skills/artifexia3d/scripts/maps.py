"""ArtIfexia3D texture estimates from an 8-bit sRGB swatch."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import numpy as np
from scipy import ndimage as nd
from PIL import Image, ImageDraw, ImageOps
import recipe
from files import require_8_bit
from mesh import export, swatch


def unit(x):
    return (x - x.min()) / max(float(np.ptp(x)), 1e-6)


def lightness(rgb):
    x = np.asarray(rgb, dtype=np.float32) / 255
    linear = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    y = linear @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    return np.where(y > 0.008856, 116 * np.cbrt(y) - 16, 903.3 * y)


def normal(h, detail, strength, mode):
    smooth, diff = {
        "fine": ([3, 10, 3], [-1, 0, 1]),
        "balanced": ([1, 2, 1], [-1, 0, 1]),
        "chunky": ([1, 6, 15, 20, 15, 6, 1], [-1, -4, -5, 0, 5, 4, 1]),
    }[detail]
    kernel = np.outer(smooth, diff)
    kernel = kernel / (kernel * np.arange(len(diff))).sum()
    dx, dy = (nd.correlate(h, k, mode=mode) * strength for k in (kernel, kernel.T))
    v = np.stack([-dx, dy, np.ones_like(h)], axis=-1)
    return 0.5 + 0.5 * v / np.linalg.norm(v, axis=-1, keepdims=True)


def png(x):
    return Image.fromarray(np.rint(255 * np.clip(x, 0, 1)).astype("uint8"))


def preview(im, width, height):
    # Some Pillow versions can round the short edge of a thin strip to zero.
    if im.width * height > im.height * width:
        height = max(1, round(im.height / im.width * width))
    else:
        width = max(1, round(im.width / im.height * height))
    return im.resize((width, height), Image.Resampling.BICUBIC)


def options(p):
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--workflow", choices=["core", "openpbr"], default="core")
    p.add_argument("--material", choices=["dielectric", "metal"])
    p.add_argument("--detail", choices=["auto", "fine", "balanced", "chunky"])
    p.add_argument("--strength", type=float, default=3.0)
    p.add_argument("--roughness", type=float)
    p.add_argument("--invert", action="store_true")
    p.add_argument("--preset", choices=["fabric", "leather", "patent", "brushed"])
    p.add_argument(
        "--height", type=Path, help="Aligned 8-bit relief map, white is high"
    )
    p.add_argument("--metal-mask", type=Path)
    p.add_argument(
        "--wrap", action="store_true", help="Periodic filtering and repeat preview"
    )
    p.add_argument("--glb", choices=["pbr", "vertex"])
    p.add_argument("--obj", action="store_true")
    p.add_argument("--width-mm", type=float, default=100)
    p.add_argument("--relief-mm", type=float, default=0)
    p.add_argument("--steps", type=int, default=128)
    p.add_argument(
        "--layers", nargs="+", choices=["coat", "sheen", "aniso", "emission"]
    )
    p.add_argument("--emit-above", type=int, choices=range(256), metavar="0..255")


def run(p, argv=None):
    options(p)
    a = p.parse_args(argv)
    if a.out.exists() or a.out.is_symlink():
        p.error("Use a new output directory")
    presets = {
        "fabric": ("fine", 0.75, "dielectric"),
        "leather": ("balanced", 0.45, "dielectric"),
        "patent": ("balanced", 0.18, "dielectric"),
        "brushed": ("fine", 0.28, "metal"),
    }
    detail, rough, metal = presets.get(a.preset, ("auto", 0.5, "dielectric"))
    a.detail = a.detail or detail
    a.roughness = rough if a.roughness is None else a.roughness
    a.material = a.material or metal
    if not (
        1 <= a.steps <= 512
        and 0.01 <= a.width_mm <= 100000
        and 0 <= a.relief_mm <= 10000
    ):
        p.error("Check steps (1..512), width and relief in mm")
    if a.layers and a.glb != "pbr":
        p.error("Layers require --glb pbr")
    if "emission" in (a.layers or []) and a.emit_above is None:
        p.error("Specify --emit-above for emission")
    mode = "wrap" if a.wrap else "mirror"
    if not (0 <= a.roughness <= 1 and 0 <= a.strength <= 100):
        p.error("Use roughness 0..1 and strength 0..100")
    with Image.open(a.source) as src:
        if src.format not in ("PNG", "JPEG") or src.mode not in (
            "RGB",
            "RGBA",
            "L",
            "LA",
            "P",
        ):
            p.error("Supply an 8-bit sRGB PNG or JPEG")
        require_8_bit(src, a.source)
        rgba = ImageOps.exif_transpose(src).convert("RGBA")
    rgb = rgba.convert("RGB")
    alpha = rgba.getchannel("A")

    def mask(path):
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            if im.size != rgb.size or im.mode != "L":
                p.error("Supply aligned 8-bit grayscale masks")
            return np.asarray(im, dtype=np.float32) / 255

    h = mask(a.height) if a.height else unit(lightness(rgb))
    if a.invert:
        h = 1 - h
    detail = a.detail
    if detail == "auto":
        score = np.mean(np.abs(nd.laplace(h)))
        detail = (
            "fine" if score > 0.22 else "chunky" if 0 < score < 0.025 else "balanced"
        )
    blur = nd.gaussian_filter(h, 2, mode=mode)
    rough = np.clip(a.roughness + 0.3 * (blur.mean() - blur), 0, 1)
    ao = 1 - np.maximum(blur - h, 0)
    metal = (
        mask(a.metal_mask)
        if a.metal_mask
        else np.full_like(h, float(a.material == "metal"))
    )
    maps = {
        "base_color": rgb,
        "normal": png(normal(h, detail, a.strength, mode)),
        "height": png(h),
        "roughness": png(rough),
        "metalness": png(metal),
        "ao": png(ao),
        "orm": png(np.stack([ao, rough, metal], axis=-1)),
    }
    if alpha.getextrema()[0] < 255:
        maps["opacity"] = alpha
    aniso = png(
        unit(
            nd.gaussian_filter(
                abs(nd.sobel(nd.sobel(h, 0, mode=mode), 1, mode=mode)), 1, mode=mode
            )
        )
    )
    maps.update(
        specular=ImageOps.equalize(png(h)),
        clearcoat=png(nd.gaussian_filter(h, 3, mode=mode)),
        coat_roughness=png(nd.gaussian_filter(rough, 1.2, mode=mode)),
        glossiness=ImageOps.invert(maps["roughness"]),
        sheen=png(1 - blur).convert("RGB"),
        anisotropic=aniso,
        carved_mask=png(h < 0.25),
    )
    if a.emit_above is not None:
        lum = rgb.convert("L").point(lambda x: x if x > a.emit_above else 0)
        maps.update(
            emission_luminance=lum,
            emission_color=Image.composite(rgb, Image.new("RGB", rgb.size), lum),
        )
    if a.workflow == "openpbr":
        maps.update(
            coat_weight=maps["clearcoat"],
            fuzz_weight=maps["sheen"].convert("L"),
            specular_roughness=maps["roughness"],
            base_metalness=maps["metalness"],
            geometry_normal=maps["normal"],
            geometry_coat_normal=maps["normal"],
            geometry_opacity=alpha,
            anisotropy_mask=aniso,
            specular_roughness_anisotropy=aniso,
        )
    # Move the folder into place only when every file is written.
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=a.out.parent) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        stem = a.source.stem
        grid = Image.new("RGB", (720, 220 * ((len(maps) + 2) // 3)), "#17191e")
        draw = ImageDraw.Draw(grid)
        with ZipFile(out / (stem + "_maps.zip"), "w") as z:
            for i, (key, im) in enumerate(maps.items()):
                path = out / (stem + "_" + key + ".png")
                im.save(path)
                z.write(path, path.name)
                thumb = preview(im, 228, 184)
                x, y = i % 3 * 240, i // 3 * 220
                grid.paste(
                    thumb, (x + 120 - thumb.width // 2, y + 96 - thumb.height // 2)
                )
                draw.text((x + 8, y + 194), key, fill="white")
            if a.wrap:
                tile = preview(rgb, 512, 512)
                repeat = Image.new("RGB", (2 * tile.width, 2 * tile.height))
                for x in (0, tile.width):
                    for y in (0, tile.height):
                        repeat.paste(tile, (x, y))
                repeat.save(out / "repeat.png")
                z.write(out / "repeat.png", "repeat.png")
            if a.glb or a.obj:
                mesh = swatch(maps, a.relief_mm / 1000, a.width_mm / 1000, a.steps)
                names = ["glb", "width_mm", "relief_mm", "steps", "invert"]
                if a.glb == "pbr":
                    names += ["wrap", "detail", "strength", "roughness", "layers"]
                    names += ["material"] * (not a.metal_mask)
                    names += ["emit_above"] * ("emission" in (a.layers or ()))
                step = recipe.step(
                    "maps", p, a, names,
                    source=recipe.note(a.source, recipe.pixels(rgba)),
                    height=a.height and recipe.note(a.height),
                    metal_mask=a.glb == "pbr" and a.metal_mask and recipe.note(a.metal_mask),
                )
                for suffix, enabled in [(".glb", a.glb), (".obj", a.obj)]:
                    if enabled:
                        model = out / (stem + suffix)
                        export(
                            model, mesh, maps, a.glb == "vertex", a.layers or (), 2, step
                        )
                        z.write(model, model.name)
            grid.save(out / "preview.png")
            z.write(out / "preview.png", "preview.png")
        out.rename(a.out)
    print(vars(a), "selected kernel:", detail, "size:", rgb.size)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    try:
        run(p, argv)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        p.error(str(exc))
    except NotImplementedError as exc:
        p.error(f"Unsupported image format ({exc}). Convert it to 8-bit PNG or JPEG first.")
    except MemoryError:
        p.error("Not enough memory for this input")


if __name__ == "__main__":
    main()
