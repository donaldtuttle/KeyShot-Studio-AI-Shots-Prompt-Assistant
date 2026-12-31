"""Seeded textures, parametric meshes, waveform tori and linear studio lighting."""

import argparse
import struct
import warnings
from pathlib import Path
import numpy as np
from scipy import ndimage as nd
from scipy.io import wavfile
from PIL import Image
import recipe
from files import new_file
from mesh import grid, export
from radiance import write_hdr as rgbe
from terrain import terrain

tau = 2 * np.pi


def texture(kind, n, seed):
    y, x = np.mgrid[:n, :n] / n
    rng = np.random.default_rng(seed)
    noise = sum(
        nd.zoom(rng.normal(size=(k, k)), n / k, mode="grid-wrap", grid_mode=True)
        / k**0.65
        for k in (4, 8, 16, 32, 64)
    )
    if kind == "weave":
        a, b = x * 32, y * 32
        z = np.where(
            (np.floor(a) + np.floor(b)) % 2,
            np.sin(np.pi * (a % 1)),
            np.sin(np.pi * (b % 1)),
        )
        z += 0.12 * noise
    elif kind == "marble":
        z = np.abs(np.sin(tau * (3 * x + y + 0.85 * noise))) ** 0.35
    else:
        z = noise
    z = (z - z.min()) / max(np.ptp(z), 1e-9)
    return Image.fromarray(np.uint8(255 * z)).convert("RGB")


def check_wav(path):
    """Reject headers that disagree with the audio. SciPy reads such files silently."""
    with open(path, "rb") as f:
        end = f.seek(0, 2)
        f.seek(0)
        riff = f.read(12)
        order = ">" if riff[:4] == b"RIFX" else "<"
        # Read as far as SciPy does: up to the RIFF size, or the ds64 size in RF64.
        # Only RF64 uses ds64, as its first chunk. Elsewhere it is unknown metadata.
        rf64 = riff[:4] == b"RF64"
        if rf64:
            skip, riff_size, long_size = struct.unpack("<4xIQQ", f.read(24))
            f.seek(20 + skip)
        else:
            riff_size = struct.unpack(order + "4xI4x", riff)[0]
        limit = riff_size + 8
        align = None
        found = False
        while f.tell() < limit and len(head := f.read(8)) == 8:
            name, size = head[:4], struct.unpack(order + "I", head[4:])[0]
            start = f.tell()
            if name == b"fmt ":
                kind, channels, align, bits = struct.unpack(
                    order + "HH8xHH", f.read(16)
                )
                if kind == 0xFFFE and size < 40:
                    # SciPy reads 40 bytes anyway and then loses its place.
                    raise ValueError("WAV format header is too short")
                need = (bits + 7) // 8
                width = align / channels
                # Check PCM, float and extensible. SciPy names other formats itself.
                # 24-bit samples may be stored in 32-bit containers.
                if kind in (1, 3, 0xFFFE) and (
                    not need or (width != need and (need, width) != (3, 4))
                ):
                    raise ValueError("WAV block size does not match its sample format")
            elif name == b"data":
                if found:
                    raise ValueError("WAV file has more than one audio chunk")
                found = True
                if rf64:
                    size = long_size
                if size > end - start:
                    raise ValueError("Truncated WAV file")
                if align and size % align:
                    raise ValueError("WAV audio ends partway through a sample")
            f.seek(start + size + size % 2)


def waveform(path, n):
    try:
        check_wav(path)
        with warnings.catch_warnings():
            # SciPy can return partial samples on EOF. Allow unrelated metadata warnings.
            warnings.filterwarnings(
                "error", r"Reached EOF prematurely", wavfile.WavFileWarning
            )
            _, v = wavfile.read(path)
    except (EOFError, struct.error, wavfile.WavFileWarning) as exc:
        raise ValueError("Truncated WAV file") from exc
    except (ZeroDivisionError, UnboundLocalError, TypeError) as exc:
        # SciPy can fail on a zero channel count, missing chunks or invalid dtype.
        raise ValueError("Invalid WAV header") from exc
    unsigned = v.dtype == np.uint8
    v = v.astype(float) - (128 if unsigned else 0)
    if not len(v) or not np.isfinite(v).all():
        raise ValueError("Invalid WAV samples")
    # Take each segment's peak over every sample and channel.
    v = abs(v)
    if v.ndim == 2:
        v = v.max(1)
    # Keep exact boundaries without overflowing 32-bit platform integers.
    starts = np.arange(n, dtype=np.int64) * len(v) // n
    envelope = np.maximum.reduceat(v, starts)
    return nd.gaussian_filter1d(envelope, 1, mode="wrap") / max(envelope.max(), 1e-12)


def shape(kind, n, seed, distance, phase, wav):
    focus = np.exp(-0.2 * distance)
    if kind == "torus":
        u, v = np.meshgrid(np.arange(n) * tau / n, np.arange(n) * tau / n)
        wave = waveform(wav, n) if wav else 0.5 + 0.5 * np.cos(7 * u + phase)
        r = 0.023 + 0.012 * focus * wave
        radius = 0.08 + r * np.cos(v)
        mesh = grid(radius * np.cos(u), radius * np.sin(u), r * np.sin(v))
        idx = np.arange(n * n).reshape(n, n)
        right, down = np.roll(idx, -1, 1), np.roll(idx, -1, 0)
        diag = np.roll(right, -1, 0)
        faces = np.concatenate(
            [
                np.stack(s, 2).reshape(-1, 3)
                for s in [(idx, right, down), (right, diag, down)]
            ]
        )
        return mesh[0], faces, mesh[2] * (n - 1) / n
    x, y = np.meshgrid(np.linspace(-1, 1, n), np.linspace(1, -1, n))
    if kind == "cymatics":
        z = np.cos(3 * np.pi * x + phase) * np.cos(5 * np.pi * y) - np.cos(
            5 * np.pi * x
        ) * np.cos(3 * np.pi * y + phase)
    else:
        z = 4.2 * terrain(x, y, seed, phase)
    # Lay the sheet flat with height on +Y, the up axis in glTF.
    pos, faces, uv = grid(0.1 * x, 0.1 * y, 0.012 * z * focus)
    return np.stack([pos[:, 0], pos[:, 2], -pos[:, 1]], 1), faces, uv


def lighting(width, angle, exposure):
    h = width // 2
    lon = ((np.arange(width) + 0.5) / width - 0.5) * tau - np.radians(angle)
    lat = (0.5 - (np.arange(h) + 0.5) / h) * np.pi
    frame = np.zeros((h, width, 3), np.float32) + 0.035
    for az, el, sx, sy, power, color in [
        (-45, 35, 0.32, 0.21, 12, (1, 0.91, 0.8)),
        (65, 18, 0.45, 0.3, 3, (0.73, 0.84, 1)),
        (150, 15, 0.09, 0.32, 16, (1, 1, 1)),
    ]:
        d = lon - np.radians(az)
        x = np.arctan2(np.sin(d), np.cos(d)) / sx
        y = (lat[:, None] - np.radians(el)) / sy
        panel = np.exp(-(x**8 + y**8)) * np.cos(lat[:, None]) ** 2
        frame += panel[:, :, None] * power * np.array(color)
    return frame * 2.0**exposure


def options(p):
    p.add_argument(
        "kind",
        choices=["weave", "marble", "noise", "torus", "cymatics", "fractal", "studio"],
    )
    p.add_argument(
        "output", type=Path, help="New .png texture, .glb or .obj mesh, or .hdr light"
    )
    p.add_argument(
        "--size",
        type=int,
        help="Texture pixels (default 512), mesh vertices per side (128) "
        "or HDR width (2000). A sheet has size - 1 segments per side",
    )
    p.add_argument("--seed", type=int, default=0, help="For textures and fractal")
    p.add_argument(
        "--distance", type=float, default=0, help="Mesh observer distance, lowers relief"
    )
    p.add_argument(
        "--phase", type=float, default=0, help="Mesh phase in radians, ignored with --wav"
    )
    p.add_argument("--wav", type=Path, help="Recording that shapes the torus")
    p.add_argument("--rotate", type=float, default=0, help="Studio light turn in degrees")
    p.add_argument("--ev", type=float, default=0, help="Studio light exposure in stops")


def run(p, argv=None):
    options(p)
    a = p.parse_args(argv)
    out = a.output
    if out.exists() or out.is_symlink() or (a.wav and a.kind != "torus"):
        p.error("Choose a fresh path and use WAV only with torus")
    if a.kind == "studio":
        n = a.size or 2000
        preview = out.with_suffix(".png")
        if (
            out.suffix.lower() != ".hdr"
            or n % 2
            or not 64 <= n <= 4096
            or not -16 <= a.ev <= 16
            or preview.exists()
            or preview.is_symlink()
        ):
            p.error("Use .hdr, even width 64..4096, EV +/-16 and a free PNG sibling")
        frame = lighting(n, a.rotate, a.ev)
        tone = np.uint8(255 * (frame / (1 + frame)) ** (1 / 2.2))
        rgbe(out, frame)
        # Keep both files or neither, even if the preview fails as it closes.
        try:
            with new_file(preview) as f:
                Image.fromarray(tone).save(f, format="PNG")
        except BaseException:
            out.unlink(missing_ok=True)
            raise
    elif a.kind in ("weave", "noise", "marble"):
        n = a.size or 512
        if out.suffix.lower() != ".png" or not 64 <= n <= 4096:
            p.error("Choose a PNG at 64..4096 px")
        image = texture(a.kind, n, a.seed)
        with new_file(out) as f:
            image.save(f, format="PNG")
    else:
        n = a.size = a.size or 128
        if not 16 <= n <= 512 or not a.distance >= 0:
            p.error("Choose 16..512 samples and nonnegative distance")
        mesh = shape(a.kind, n, a.seed, a.distance, a.phase, a.wav)
        names = ["kind", "size", "distance"]
        names += ["seed"] * (a.kind == "fractal") + ["phase"] * (not a.wav)
        step = recipe.step("studio", p, a, names, wav=a.wav and recipe.note(a.wav))
        export(out, mesh, up=2 if a.kind == "torus" else 1, step=step)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    try:
        run(p, argv)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    except MemoryError:
        p.error("Not enough memory for this input")


if __name__ == "__main__":
    main()
