"""Add a looping turntable to a GLB without changing its geometry, materials or clips."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

import recipe
from files import new_file


def read_glb(path):
    """Return the document and the embedded binary data."""
    raw = Path(path).read_bytes()
    if raw[:4] != b"glTF" or len(raw) < 20 or struct.unpack_from("<I", raw, 4)[0] != 2:
        raise ValueError("Supply a glTF 2.0 .glb file")
    if struct.unpack_from("<I", raw, 8)[0] != len(raw):
        raise ValueError("The GLB is incomplete")
    size = struct.unpack_from("<I", raw, 12)[0]
    doc, at = json.loads(raw[20 : 20 + size]), 20 + size
    buffers = doc.get("buffers", [])
    if raw[at + 4 : at + 8] != b"BIN\0" or not buffers or "uri" in buffers[0]:
        raise ValueError("Supply a GLB with its data embedded")
    return doc, bytearray(raw[at + 8 : at + 8 + struct.unpack_from("<I", raw, at)[0]])


def pack(doc, data):
    """Return the bytes of a GLB."""
    text = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data))
    head += struct.pack("<I4s", len(text), b"JSON") + text
    return head + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)


def write_glb(path, doc, data):
    with new_file(path) as f:
        f.write(pack(doc, data))


def turntable(source, path, duration=4, fps=30, pivot=(0, 0), step=None):
    doc, data = read_glb(source)
    steps = recipe.follow(source, doc, data, step) if step else None
    if not doc.get("scenes") or not doc.get("nodes"):
        raise ValueError("The GLB has no scene")
    active = doc.setdefault("scene", 0)
    scene = doc["scenes"][active]
    roots = set(scene.get("nodes", []))
    if not roots:
        raise ValueError("The active scene has no root nodes")
    # Each scene must start at a root. Reparenting a shared root would break other scenes.
    if any(
        i != active and not roots.isdisjoint(other.get("nodes", []))
        for i, other in enumerate(doc["scenes"])
    ):
        raise ValueError("Scenes share root nodes. Export a single scene first")
    frames = round(duration * fps)

    def add(values, kind, **bounds):
        values = np.asarray(values, "<f4")
        data.extend(bytes(-len(data) % 4))
        view = dict(buffer=0, byteOffset=len(data), byteLength=values.nbytes)
        data.extend(values.tobytes())
        doc.setdefault("bufferViews", []).append(view)
        doc.setdefault("accessors", []).append(
            dict(
                bufferView=len(doc["bufferViews"]) - 1,
                componentType=5126,
                count=len(values),
                type=kind,
                **bounds,
            )
        )
        return len(doc["accessors"]) - 1

    times = np.arange(frames + 1, dtype=np.float32) / np.float32(fps)
    half = np.pi * np.arange(frames + 1) / frames  # Quaternions use half angles.
    turn = np.stack([0 * half, np.sin(half), 0 * half, np.cos(half)], 1)
    clock = add(times, "SCALAR", min=[0], max=[float(times[-1])])
    turn = add(turn, "VEC4")

    # Parent everything to new nodes, so existing parts and clips stay untouched.
    x, z = pivot
    spin = len(doc["nodes"])
    doc["nodes"] += [
        dict(name="Turntable", translation=[x, 0, z], children=[spin + 1]),
        dict(name="Turntable_Pivot", translation=[-x, 0, -z], children=scene["nodes"]),
    ]
    scene["nodes"] = [spin]
    doc.setdefault("animations", []).append(
        dict(
            name="Turntable",
            samplers=[dict(input=clock, output=turn, interpolation="LINEAR")],
            channels=[dict(sampler=0, target=dict(node=spin, path="rotation"))],
        )
    )
    data.extend(bytes(-len(data) % 4))
    doc["buffers"][0]["byteLength"] = len(data)
    warnings = recipe.stamp(doc, data, steps) if steps else []
    write_glb(path, doc, data)
    info = dict(output=str(path), frames=frames, fps=fps, duration=duration)
    return {**info, "warnings": warnings} if warnings else info


def options(p):
    p.add_argument("input", type=Path, help="Self-contained .glb file")
    p.add_argument("output", type=Path, help="New .glb file")
    p.add_argument("--duration", type=float, default=4, help="Seconds per turn, 1..60")
    p.add_argument("--fps", type=int, default=30, help="Keyframes per second, 10..60")
    p.add_argument("--pivot", type=float, nargs=2, default=(0.0, 0.0), metavar=("X", "Z"),
                   help="Center of the turn in meters. Default is the origin.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    options(p)
    a = p.parse_args(argv)
    if a.output.suffix.lower() != ".glb" or a.output.exists() or a.output.is_symlink():
        p.error("Choose a fresh .glb path")
    if not (1 <= a.duration <= 60 and 10 <= a.fps <= 60):
        p.error("Use 1..60 seconds and 10..60 fps")
    if abs(a.duration * a.fps - round(a.duration * a.fps)) > 1e-6:
        p.error("Choose a duration that holds a whole number of frames")
    if not np.isfinite(a.pivot).all():
        p.error("Use a finite pivot")
    try:
        step = recipe.step("turntable", p, a, ["duration", "fps", "pivot"])
        info = turntable(a.input, a.output, a.duration, a.fps, a.pivot, step)
    except (OSError, ValueError, LookupError, struct.error) as exc:
        p.error(str(exc))
    print(json.dumps(info))


if __name__ == "__main__":
    main()
