"""Inspect local U3M JSON or prepare a repeatable swatch without changing the source."""

import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps
from files import new_file, require_8_bit


def inspect(path):
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    material = doc.get("material", doc) if isinstance(doc, dict) else None
    if not isinstance(material, dict):
        raise ValueError("Expected a U3M material object")
    report = {
        "schema": doc.get("schema"),
        "name": material.get("name"),
        "sides": {},
        "textures": {},
    }
    root = path.resolve().parent

    def scan(value, key=None):
        if isinstance(value, dict):
            for name, child in value.items():
                scan(child, name)
        elif isinstance(value, list):
            for child in value:
                scan(child)
        elif isinstance(value, str) and (
            (key == "path" and value)
            or value.lower().endswith(
                (".jpg", ".jpeg", ".png", ".exr", ".tif", ".tiff", ".bmp")
                + (".tga", ".webp")
            )
        ):
            local = value.replace(chr(92), "/")
            status = "external or unsafe"
            if (
                ":" not in local
                and "\x00" not in local
                and not local.startswith("/")
                and ".." not in local.split("/")
            ):
                try:
                    file = (root / local).resolve()
                    if root in file.parents:
                        status = "present" if file.is_file() else "missing"
                except (OSError, RuntimeError, ValueError):
                    # A malformed path or symlink loop must not hide other textures.
                    status = "external or unsafe"
            report["textures"][value] = status

    for side in ("front", "back"):
        body = material.get(side) or {}
        if not isinstance(body, dict):
            raise ValueError(f"Expected an object for the {side} side")
        report["sides"][side] = {k: v for k, v in body.items() if v is not None}
    scan(doc)
    print(json.dumps(report, indent=2))


def tile(im):
    # Blend opposite strips, preserving the central area and original dimensions.
    pixels = np.asarray(im, dtype=np.float32)
    for axis in (0, 1):
        a = pixels.swapaxes(0, axis)
        k = min(len(a) // 2, max(2, len(a) // 10))
        if k < 2:
            raise ValueError("Use at least 4 pixels per side")
        weight = (0.25 + 0.25 * np.cos(np.linspace(0, np.pi, k)))[:, None, None]
        delta = (a[-k:][::-1] - a[:k]) * weight
        a[:k] += delta
        a[-k:][::-1] -= delta
    return Image.fromarray(np.rint(pixels).astype("uint8"))


def run(p):
    p.add_argument("source", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--tile", action="store_true")
    p.add_argument("--width", type=int)
    a = p.parse_args()
    if a.source.suffix.lower() == ".u3m":
        inspect(a.source)
        return
    if not a.output or a.output.suffix.lower() != ".png" or not (a.tile or a.width):
        p.error("Supply --output new.png and --tile or --width N")
    with Image.open(a.source) as src:
        require_8_bit(src, a.source)
        im = ImageOps.exif_transpose(src).convert("RGBA")
    if a.width:
        h = max(1, round(a.width * im.height / im.width))
        if a.width < 1 or a.width * h > 24000000:
            p.error("Choose a positive width and at most 24 MP")
        im = im.resize((a.width, h), Image.Resampling.LANCZOS)
    if a.tile:
        im = tile(im)
    with new_file(a.output) as f:
        im.save(f, format="PNG")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    try:
        run(p)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        p.error(str(exc))
    except NotImplementedError as exc:
        p.error(f"Unsupported image format ({exc}). Convert it to 8-bit PNG or JPEG first.")
    except MemoryError:
        p.error("Not enough memory for this input")
    except RecursionError:
        p.error("The U3M file is nested too deeply")


if __name__ == "__main__":
    main()
