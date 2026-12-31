"""Radiance RGBE, top to bottom and left to right. Return stored linear RGB."""

import re
from pathlib import Path

import numpy as np

from files import new_file


def _size(h, w):
    if not (0 < h <= 16384 and 0 < w <= 16384 and h * w <= 40_000_000):
        raise ValueError("HDR size exceeds 16384 per side or 40 megapixels")


def _header(f):
    if f.readline(64).strip() not in (b"#?RADIANCE", b"#?RGBE"):
        raise ValueError("Missing Radiance header")
    fmt = None
    while True:
        line = f.readline(4097)
        if not line.endswith(b"\n") or f.tell() > 65536:
            raise ValueError("Invalid or oversized Radiance header")
        line = line.strip()
        if not line:
            break
        if line.startswith(b"FORMAT="):
            fmt = line[7:]
    match = re.fullmatch(rb"-Y\s+(\d+)\s+\+X\s+(\d+)", f.readline(128).strip())
    if fmt != b"32-bit_rle_rgbe" or not match:
        raise ValueError("Expected Radiance RGBE with -Y +X orientation")
    h, w = map(int, match.groups())
    _size(h, w)
    return h, w


def _take(f, n):
    block = f.read(n)
    if len(block) != n:
        raise ValueError("Truncated HDR scanline")
    return block


def _scanline(f, w):
    head = _take(f, 4)
    if w < 8 or head[:2] != b"\x02\x02" or head[2] >= 128:
        raw = np.frombuffer(head + _take(f, 4 * (w - 1)), np.uint8).reshape(w, 4)
        if ((raw[:, :3] == 1).all(axis=1)).any():
            raise ValueError("Legacy Radiance run-length encoding is unsupported")
        return raw
    if int.from_bytes(head[2:], "big") != w:
        raise ValueError("HDR scanline width mismatch")
    channels = bytearray()
    for _ in range(4):
        remaining = w
        while remaining:
            code = _take(f, 1)[0]
            count = code - 128 if code > 128 else code
            if not 0 < count <= remaining:
                raise ValueError("Invalid HDR packet size")
            channels.extend(_take(f, 1) * count if code > 128 else _take(f, count))
            remaining -= count
    return np.frombuffer(channels, np.uint8).reshape(4, w).T


def read_hdr(path: Path) -> np.ndarray:
    """Decode raw or modern scanline RGBE. No tone mapping or exposure correction."""
    with Path(path).open("rb") as f:
        h, w = _header(f)
        rgb = np.empty((h, w, 3), dtype=np.float32)
        for row in rgb:
            pixels = _scanline(f, w)
            exponent = pixels[:, 3].astype(np.int32)
            np.ldexp(pixels[:, :3].astype(np.float32), exponent[:, None] - 136, out=row)
            row[exponent == 0] = 0
        return rgb


def write_hdr(path: Path, rgb) -> None:
    """Write a new RGBE file. Use raw pixels for rows shorter than eight."""
    rgb = np.asarray(rgb)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype.kind not in "fiu":
        raise ValueError("Expected an H x W x 3 numeric RGB array")
    h, w, _ = rgb.shape
    _size(h, w)
    if not (float(rgb.min()) >= 0 and float(rgb.max()) < 2.0**127):
        raise ValueError("HDR samples must be finite, nonnegative and below 2**127")
    with new_file(path) as f:
        f.write(f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {h} +X {w}\n".encode())
        for row in rgb:
            row = row.astype(np.float64)
            peak = row.max(axis=1)
            _, exp = np.frexp(peak)
            pixels = np.column_stack([np.ldexp(row, 8 - exp[:, None]), exp + 128])
            pixels[(peak == 0) | (exp <= -128)] = 0
            pixels = pixels.astype(np.uint8)
            if w < 8:
                f.write(pixels.tobytes())
                continue
            f.write(bytes([2, 2, w >> 8, w & 255]))
            for channel in pixels.T:
                for j in range(0, w, 128):
                    block = channel[j : j + 128]
                    f.write(bytes([len(block)]) + block.tobytes())
