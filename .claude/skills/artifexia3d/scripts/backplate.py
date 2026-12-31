"""Project a full equirectangular environment into a matched perspective backplate."""

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from radiance import read_hdr, write_hdr


def linearize():
    s = np.arange(256, dtype=np.float32) / 255
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


LINEAR = linearize()


def read_panorama(path):
    hdr = path.suffix.lower() == ".hdr"
    if hdr:
        pixels = read_hdr(path)
    else:
        with Image.open(path) as im:
            if im.format not in ("PNG", "JPEG") or im.mode not in ("RGB", "RGBA"):
                raise ValueError("Use RGB sRGB PNG/JPEG or a Radiance .hdr")
            if im.format == "PNG":
                with path.open("rb") as f:
                    if f.read(25)[24] != 8:
                        raise ValueError("Use 8-bit sRGB PNG or linear Radiance .hdr")
            if max(im.size) > 16384 or im.width * im.height > 40_000_000:
                raise ValueError("Input exceeds 40 MP or 16384 pixels on one axis")
            im = ImageOps.exif_transpose(im)
            if im.mode == "RGBA" or "transparency" in im.info:
                if im.convert("RGBA").getchannel("A").getextrema()[0] != 255:
                    raise ValueError("Flatten transparent pixels before projection")
            pixels = np.asarray(im.convert("RGB"))
    h, w = pixels.shape[:2]
    if w != 2 * h or w < 8:
        raise ValueError(
            "Use a complete 2:1 equirectangular panorama. Do not stretch a flat photo."
        )
    return pixels, hdr


def display(linear, hdr, ev):
    # Exposure and per-channel Reinhard compression affect HDR previews only.
    if hdr:
        x = np.minimum(linear, 1e12) * 2.0**ev
        x = x / (1 + x)
    else:
        x = np.clip(linear, 0, 1)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)
    return np.uint8(np.rint(np.clip(s, 0, 1) * 255))


def angles(x, y, yaw, pitch):
    """Longitude and elevation of a ray on the unit-focal-length image plane."""
    s, c = math.sin(pitch), math.cos(pitch)
    forward = c - y * s
    return yaw + np.arctan2(x, forward), np.arctan2(s + y * c, np.hypot(x, forward))


def sample(src, lon, lat):
    """Bilinear, linear-light sampling with a cyclic longitude and clamped latitude."""
    h, w = src.shape[:2]
    u = (lon / (2 * np.pi) + 0.5) * w - 0.5
    v = np.clip((0.5 - lat / np.pi) * h - 0.5, 0, h - 1)
    i, j = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
    a, b = (u - i).astype(np.float32)[..., None], (v - j).astype(np.float32)[..., None]

    def row(r):
        left, right = src[r, i % w], src[r, (i + 1) % w]
        if src.dtype == np.uint8:
            left, right = LINEAR[left], LINEAR[right]
        return left * (1 - a) + right * a

    return row(j) * (1 - b) + row(np.minimum(j + 1, h - 1)) * b


def project(src, width, height, yaw, pitch, hfov, samples=1):
    focal = width / (2 * math.tan(hfov / 2))
    out = np.zeros((height, width, 3), np.float32)
    rows = max(1, 180_000 // width)
    offsets = (np.arange(samples) + 0.5) / samples
    for start in range(0, height, rows):
        block = out[start : start + rows]
        for dx in offsets:
            x = (np.arange(width) + dx - width / 2) / focal
            for dy in offsets:
                y = (height / 2 - start - np.arange(len(block))[:, None] - dy) / focal
                block += sample(src, *angles(x, y, yaw, pitch)) / (samples * samples)
    return out


def seam_stats(src, hdr, ev):
    """Compare the join to nearby one-pixel steps, without changing the source."""
    band = min(16, src.shape[1] // 2)
    strip = np.concatenate((src[:, -band:], src[:, :band]), axis=1)
    if hdr:
        strip = display(strip, True, ev)
    delta = np.abs(np.diff(strip.astype(np.float32), axis=1)).mean(axis=(0, 2))
    join = float(delta[band - 1])
    local = float(np.median(np.delete(delta, band - 1)))
    return dict(
        join_mean_rgb_step=round(join, 3),
        nearby_median_step=round(local, 3),
        inspect_join=join > max(3.0, local * 3),
    )


def preview(src, size, hdr, ev):
    w, h = size
    if hdr:
        # Bound the working set with a small preview grid.
        u = ((np.arange(w) + 0.5) / w - 0.5) * 2 * np.pi
        v = (0.5 - (np.arange(h)[:, None] + 0.5) / h) * np.pi
        return Image.fromarray(display(sample(src, u, v), True, ev))
    return Image.fromarray(src).resize(size, Image.Resampling.LANCZOS)


def review(src, hdr, ev, plate, yaw, pitch, hfov, metadata):
    """Place camera guides on a separate contact sheet, never on a clean plate."""
    paper = Image.new("RGB", (1440, 1040), "#141a21")
    draw = ImageDraw.Draw(paper)
    accent = "#73e1c3"

    def label(pos, text, size=19, fill="#e1ebf5"):
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", size)
        except OSError:
            font = ImageFont.load_default()
        draw.text(pos, text, font=font, fill=fill)

    def box(im, x, y, w, h):
        scale = min(w / im.width, h / im.height)
        fitted = im.resize(
            (max(1, round(scale * im.width)), max(1, round(scale * im.height))),
            Image.Resampling.LANCZOS,
        )
        left, top = x + (w - fitted.width) // 2, y + (h - fitted.height) // 2
        paper.paste(fitted, (left, top))
        return left, top, fitted.width, fitted.height

    label((36, 24), "ArtIfexia3D   /   Environment review", 28)
    label((36, 76), "01   Full panorama", 20, accent)
    label((732, 76), "02   Perspective view", 20, accent)
    pano = preview(src, (672, 336), hdr, ev)
    paper.paste(pano, (36, 112))
    # Trace the view edges modulo the date line, without a chord across the seam.
    t = np.linspace(-1, 1, 1500)
    half_x = math.tan(hfov / 2)
    half_y = half_x * plate.height / plate.width
    for side in (-1, 1):
        for x, y in [(t * half_x, side * half_y), (side * half_x, t * half_y)]:
            lon, lat = angles(x, y, yaw, pitch)
            u = ((lon / (2 * np.pi) + 0.5) % 1) * 672
            v = np.clip((0.5 - lat / np.pi) * 336, 0, 335)
            draw.point(
                list(
                    zip((36 + u).astype(int).tolist(), (112 + v).astype(int).tolist())
                ),
                fill=accent,
            )
    l, top, w, h = box(plate, 732, 112, 672, 336)
    hfrac = metadata["horizon_fraction_from_top"]
    if hfrac is not None and 0 <= hfrac <= 1:
        y = top + round((h - 1) * hfrac)
        for x in range(l, l + w, 15):
            draw.line((x, y, min(x + 7, l + w - 1), y), fill=accent, width=1)
    label((36, 464), "View outline in mint", 16)
    label(
        (732, 464),
        (
            "Dashed line = level horizon"
            if hfrac is not None and 0 <= hfrac <= 1
            else "Level horizon outside view"
        ),
        16,
    )
    for i, (name, az, el) in enumerate(
        [("03   Wrap seam", 180, 0), ("04   Zenith", 0, 90), ("05   Nadir", 0, -90)]
    ):
        left = 36 + i * 464
        label((left, 519), name, 20, accent)
        check = project(
            src, 440, 300, math.radians(az), math.radians(el), math.radians(92)
        )
        paper.paste(Image.fromarray(display(check, hdr, ev)), (left, 555))
    label(
        (36, 882),
        f"Yaw {metadata['yaw_deg']:+.1f} deg    /    Pitch {metadata['pitch_deg']:+.1f} deg"
        f"    /    Horizontal FOV {metadata['hfov_deg']:.2f} deg"
        f"    /    Lens {metadata['focal_length_mm']:.2f} mm on {metadata['sensor_width_mm']:g} mm",
        20,
    )
    msg = (
        "   /   ".join(metadata["warnings"])
        or "Inspect geometry, ground clearance and lighting before compositing."
    )
    label((36, 927), msg, 16, "#f0c88b")
    label(
        (36, 979),
        (
            "Linear RGBE source   /   Display preview only"
            if hdr
            else "sRGB source   /   Display-range imagery"
        ),
        16,
        accent,
    )
    return paper


def render(args):
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("Use a new output directory")
    w = args.width
    h = args.height if args.height is not None else w // 2
    if args.height is None and w % 2:
        raise ValueError("Use an even width for a 2:1 plate or provide --height")
    if min(w, h) < 8 or max(w, h) > 16384 or w * h > 40_000_000:
        raise ValueError("Use dimensions 8..16384, up to 40 MP")
    if not (
        math.isfinite(args.yaw) and -90 <= args.pitch <= 90 and -16 <= args.ev <= 16
    ):
        raise ValueError("Use finite angles, pitch -90..90 and preview EV -16..16")
    if not 0.01 <= args.sensor_mm <= 1000:
        raise ValueError("Use sensor width from 0.01 to 1000 mm")
    if args.lens_mm is not None:
        if not math.isfinite(args.lens_mm) or args.lens_mm <= 0:
            raise ValueError("Choose a positive focal length")
        hfov = 2 * math.atan(args.sensor_mm / (2 * args.lens_mm))
    else:
        hfov = math.radians(args.hfov)
    if not 1 <= math.degrees(hfov) <= 165:
        raise ValueError("Use horizontal field of view between 1 and 165 degrees")
    yaw_deg = (args.yaw + 180) % 360 - 180
    yaw, pitch = map(math.radians, (yaw_deg, args.pitch))
    src, hdr = read_panorama(args.source)
    if args.ev and not hdr:
        raise ValueError("--ev is for the HDR display preview only")
    focal = w / (2 * math.tan(hfov / 2))
    horizon = None if abs(args.pitch) == 90 else 0.5 + focal * math.tan(pitch) / h
    stats = seam_stats(src, hdr, args.ev)
    warnings = []
    if stats["inspect_join"]:
        warnings.append("Check the seam at the center of view 03.")
    equatorial_samples = src.shape[1] * hfov / (2 * math.pi)
    if w > equatorial_samples * 1.05:
        warnings.append("Output samples exceed equatorial source detail.")
    if horizon is None or not 0 <= horizon <= 1:
        warnings.append("Horizon outside frame.")
    info = dict(
        source=args.source.name,
        source_size_px=[src.shape[1], src.shape[0]],
        source_type="linear RGBE" if hdr else "8-bit sRGB",
        projection="rectilinear",
        size_px=[w, h],
        yaw_deg=yaw_deg,
        pitch_deg=args.pitch,
        roll_deg=0,
        conventions="Source center is 0,0. Positive yaw right, positive pitch up. Square pixels, fixed viewpoint.",
        hfov_deg=math.degrees(hfov),
        vfov_deg=math.degrees(2 * math.atan(h / (2 * focal))),
        sensor_width_mm=args.sensor_mm,
        focal_length_mm=args.sensor_mm * focal / w,
        principal_point_px=[w / 2, h / 2],
        focal_px=focal,
        equatorial_arc_source_px=round(equatorial_samples, 2),
        horizon_fraction_from_top=horizon,
        preview_ev=args.ev,
        samples_per_pixel=args.samples**2,
        seam=stats,
        warnings=warnings,
        output=(
            "review only" if args.check_only else "PNG + linear HDR" if hdr else "PNG"
        ),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        folder = Path(tmp) / "result"
        folder.mkdir()
        scale = min(1, 960 / max(w, h)) if args.check_only else 1
        frame = project(
            src,
            max(1, round(w * scale)),
            max(1, round(h * scale)),
            yaw,
            pitch,
            hfov,
            args.samples,
        )
        if hdr and not args.check_only:
            write_hdr(folder / "backplate.hdr", frame)
        # Transform in strips to keep 4K/8K previews practical.
        plate = Image.new("RGB", (frame.shape[1], frame.shape[0]))
        for i in range(0, len(frame), 128):
            plate.paste(
                Image.fromarray(display(frame[i : i + 128], hdr, args.ev)), (0, i)
            )
        del frame
        if not args.check_only:
            plate.save(folder / "backplate.png")
        review(src, hdr, args.ev, plate, yaw, pitch, hfov, info).save(
            folder / "review.png"
        )
        (folder / "camera.json").write_text(
            json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        folder.rename(args.output)
    print(info["output"], args.output)
    for line in warnings:
        print(line)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="Full 2:1 sRGB PNG/JPEG or Radiance .hdr")
    p.add_argument("output", type=Path, help="Fresh output folder")
    p.add_argument("--width", type=int, default=2000)
    p.add_argument("--height", type=int, help="Default is half the width")
    p.add_argument(
        "--yaw", type=float, default=0, help="Degrees right from panorama center"
    )
    p.add_argument(
        "--pitch",
        type=float,
        default=-7,
        help="Degrees up, default -7 for more foreground",
    )
    lens = p.add_mutually_exclusive_group()
    lens.add_argument(
        "--hfov", type=float, default=90, help="Horizontal FOV in degrees, default 90"
    )
    lens.add_argument("--lens-mm", type=float, help="Use focal length instead of FOV")
    p.add_argument(
        "--sensor-mm",
        type=float,
        default=36,
        help="Active horizontal sensor width in mm",
    )
    p.add_argument(
        "--ev", type=float, default=0, help="Exposure stops for HDR previews only"
    )
    p.add_argument(
        "--samples", type=int, choices=[1, 2, 3], default=1, help="Subsamples per axis"
    )
    p.add_argument(
        "--check-only",
        action="store_true",
        help="Write review and camera metadata only",
    )
    try:
        render(p.parse_args())
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        p.error(str(exc))
    except NotImplementedError as exc:
        p.error(f"Unsupported image format ({exc}). Convert it to 8-bit PNG or JPEG first.")
    except MemoryError:
        p.error("Not enough memory for this input")


if __name__ == "__main__":
    main()
