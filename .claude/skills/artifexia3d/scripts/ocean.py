"""Export a looping Gerstner ocean as an animated GLB.

Every wave completes a whole number of cycles per loop, so the end meets the start.
Each frame is a weighted sum of a few morph targets. A floating ring rides the
surface with ordinary position and rotation keys.
"""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

import recipe
from files import new_file

TAU = 2 * np.pi
GRAVITY = 9.81
# Target period in seconds, wave count, height in meters at that period, direction spread.
BANDS = [
    (3.0, 1, 0.42, 0.0),
    (1.5, 5, 0.052, 0.55),
    (1.0, 7, 0.018, 0.8),
    (0.75, 9, 0.0065, 1.0),
]
RING = 0.85, 0.27  # Center line and tube radius in meters.


def wave_bands(duration, seed, direction, height, shortest=0.0):
    """Return [(cycles per loop, wavenumber, [(amplitude, heading, offset)])].

    Deep water ties length to period: k = omega**2 / g. Bands shorter than
    `shortest` meters are left out because the mesh cannot show them.
    """
    rng = np.random.default_rng(seed)
    bands = []
    for period, count, size, spread in BANDS:
        cycles = max(1, round(duration / period))
        k = (TAU * cycles / duration) ** 2 / GRAVITY
        # Keep each band's steepness when rounding changes its wavelength.
        size = size * (TAU / period) ** 2 / GRAVITY / k * height
        waves = []
        for _ in range(count):
            angle = np.radians(direction) + (rng.normal(0, spread) if spread else 0)
            scale, offset = rng.uniform(0.75, 1.25), rng.uniform(0, TAU)
            waves.append((size * scale, np.array([np.cos(angle), np.sin(angle)]), offset))
        if TAU / k >= shortest:
            bands.append((cycles, k, waves))
    return bands


def targets(bands, x, z, chop):
    """Return position and normal offsets for the cosine and sine part of each band.

    cos(a - wt) = cos(a) cos(wt) + sin(a) sin(wt), so two shapes per band are
    enough for any time.
    """
    move = np.zeros((2 * len(bands), len(x), 3))
    normal = np.zeros_like(move)
    for i, (_, k, waves) in enumerate(bands):
        for size, (dx, dz), offset in waves:
            angle = k * (dx * x + dz * z) + offset
            c, s = np.cos(angle), np.sin(angle)
            for j, (up, side) in enumerate([(c, s), (s, -c)]):
                move[2 * i + j] += np.stack(
                    [-chop * size * dx * side, size * up, -chop * size * dz * side], 1
                )
                normal[2 * i + j] += np.stack(
                    [size * k * dx * side, -chop * size * k * up, size * k * dz * side], 1
                )
    return move, normal


def signals(bands, times, duration):
    """Return the multiplier of each target at each time, from -1 to 1."""
    turns = [TAU * cycles * times / duration for cycles, _, _ in bands]
    return np.stack([f(t) for t in turns for f in (np.cos, np.sin)], 1)


def ring_mesh(around=64, tube=28):
    """Return vertices, normals, and the faces of the main color and the stripes."""
    big, small = RING
    u, v = np.meshgrid(np.arange(around) * TAU / around, np.arange(tube) * TAU / tube)
    u, v = u.ravel(), v.ravel()
    normal = np.stack([np.cos(v) * np.cos(u), np.sin(v), np.cos(v) * np.sin(u)], 1)
    center = np.stack([np.cos(u), 0 * u, np.sin(u)], 1) * big
    i = np.arange(around * tube).reshape(tube, around)
    right, down = np.roll(i, -1, 1), np.roll(i, -1, 0)
    diag = np.roll(right, -1, 0)
    faces = np.concatenate(
        [np.stack(s, 2).reshape(-1, 3) for s in [(i, down, right), (right, down, diag)]]
    )
    sector = np.floor((u[faces[:, 0]] + np.pi / 16) / (np.pi / 8)).astype(int)
    stripe = sector % 4 == 0
    return center + small * normal, normal, faces[~stripe], faces[stripe]


class Glb:
    """Collect accessors and write one self-contained file."""

    def __init__(self):
        self.data, self.views, self.accessors = bytearray(), [], []

    def add(self, values, kind, target=None, bounds=False):
        index = target == 34963
        values = np.ascontiguousarray(values, dtype="<u4" if index else "<f4")
        view = dict(buffer=0, byteOffset=len(self.data), byteLength=values.nbytes)
        if target:
            view["target"] = target
        self.views.append(view)
        self.data.extend(values.tobytes())
        info = dict(
            bufferView=len(self.views) - 1,
            componentType=5125 if index else 5126,
            count=values.size if kind == "SCALAR" else len(values),
            type=kind,
        )
        if bounds:
            info["min"] = np.atleast_1d(values.min(0)).tolist()
            info["max"] = np.atleast_1d(values.max(0)).tolist()
        self.accessors.append(info)
        return len(self.accessors) - 1

    def vertices(self, values, bounds=False):
        return self.add(values, "VEC3", 34962, bounds)

    def write(self, path, doc, step=None):
        doc.update(
            accessors=self.accessors,
            bufferViews=self.views,
            buffers=[{"byteLength": len(self.data)}],
        )
        if step:
            recipe.stamp(doc, self.data, [step])
        raw = json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()
        raw += b" " * (-len(raw) % 4)
        size = 28 + len(raw) + len(self.data)
        with new_file(path) as f:
            f.write(struct.pack("<4s4I", b"glTF", 2, size, len(raw), 0x4E4F534A) + raw)
            f.write(struct.pack("<I4s", len(self.data), b"BIN\0") + self.data)


def build(
    path, duration=3.0, fps=15, size=192, patch=20.0, height=1.0, chop=0.85,
    direction=25.0, seed=12, ring=True, step=None,
):
    """Write the loop and return a short summary. A GLB keeps `step` for remake.py."""
    frames = round(duration * fps)
    # Four vertices per wavelength is the least that still reads as a wave.
    bands = wave_bands(duration, seed, direction, height, 4 * patch / (size - 1))
    if not bands:
        raise ValueError("The mesh is too coarse. Raise --size or lower --patch")
    times = np.arange(frames + 1) / fps
    signal = signals(bands, times, duration)
    signal[-1] = signal[0]  # Remove rounding error so the loop closes exactly.

    # The surface lies flat with height on +Y, the up axis in glTF.
    side = np.linspace(-patch / 2, patch / 2, size)
    x, z = (a.ravel() for a in np.meshgrid(side, side))
    move, tilt = targets(bands, x, z, chop)
    if min((1 + s @ tilt[:, :, 1]).min() for s in signal) <= 0:
        raise ValueError("The waves fold over themselves. Lower --height or --chop")
    i = np.arange(size * size).reshape(size, size)
    a, b, c, d = i[:-1, :-1], i[:-1, 1:], i[1:, :-1], i[1:, 1:]
    faces = np.concatenate(
        [np.stack(s, 2).reshape(-1, 3) for s in [(a, c, b), (b, c, d)]]
    )

    # Shift the weights from -1..1 to 0..1, because some importers clamp them.
    base = np.stack([x, 0 * x, z], 1) - move.sum(0)
    normal = np.array([0, 1, 0]) - tilt.sum(0)
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    weights = (signal + 1) / 2

    glb = Glb()
    surface = dict(
        attributes=dict(
            POSITION=glb.vertices(base, True),
            NORMAL=glb.vertices(normal / length),
            TEXCOORD_0=glb.add(np.stack([x, z], 1) / patch + 0.5, "VEC2", 34962),
        ),
        indices=glb.add(faces.ravel(), "SCALAR", 34963),
        material=0,
        # Scaling every normal by the same length leaves the blended direction intact.
        targets=[
            dict(
                POSITION=glb.vertices(2 * m, True), NORMAL=glb.vertices(2 * t / length)
            )
            for m, t in zip(move, tilt)
        ],
    )
    names = [f"Wave{n + 1}_{part}" for n in range(len(bands)) for part in ("cos", "sin")]

    def material(name, color, roughness, double=False):
        pbr = dict(
            baseColorFactor=[*color, 1], metallicFactor=0, roughnessFactor=roughness
        )
        return dict(name=name, doubleSided=double, pbrMetallicRoughness=pbr)

    nodes = [dict(name="Ocean_Loop", children=[1]), dict(name="Ocean_Surface", mesh=0)]
    meshes = [
        dict(
            name="Ocean_Surface",
            primitives=[surface],
            weights=weights[0].tolist(),
            extras=dict(targetNames=names),
        )
    ]
    materials = [material("Ocean_Water", (0.008, 0.10, 0.16), 0.1, True)]
    clock = glb.add(times, "SCALAR", bounds=True)
    tracks = [(1, "weights", glb.add(weights.ravel(), "SCALAR"))]
    if ring:
        # Follow one point of the surface and lean with its normal.
        px, pz = np.array([0.1 * patch]), np.array([0.125 * patch])
        move, tilt = targets(bands, px, pz, chop)
        place = signal @ move[:, 0] + [px[0], 0.1, pz[0]]
        up = signal @ tilt[:, 0] + [0, 1, 0]
        up /= np.linalg.norm(up, axis=1, keepdims=True)
        turn = np.stack([up[:, 2], 0 * up[:, 0], -up[:, 0], 1 + up[:, 1]], 1)
        turn /= np.linalg.norm(turn, axis=1, keepdims=True)
        pos, normal, body, stripes = ring_mesh()
        attrs = dict(POSITION=glb.vertices(pos, True), NORMAL=glb.vertices(normal))
        parts = [
            dict(attributes=attrs, indices=glb.add(f.ravel(), "SCALAR", 34963), material=n)
            for n, f in enumerate([body, stripes], 1)
        ]
        meshes.append(dict(name="Float_Ring", primitives=parts))
        materials += [
            material("Float_Orange", (0.9, 0.13, 0.015), 0.35),
            material("Float_White", (0.85, 0.85, 0.82), 0.35),
        ]
        nodes[0]["children"].append(2)
        nodes.append(
            dict(
                name="Float_Ring",
                mesh=1,
                translation=place[0].astype(np.float32).tolist(),
                rotation=turn[0].astype(np.float32).tolist(),
            )
        )
        tracks.append((2, "translation", glb.add(place, "VEC3")))
        tracks.append((2, "rotation", glb.add(turn, "VEC4")))
    clip = dict(
        name=f"Ocean_Loop_{duration:g}s_{fps}fps",
        samplers=[dict(input=clock, output=t, interpolation="LINEAR") for *_, t in tracks],
        channels=[
            dict(sampler=n, target=dict(node=node, path=kind))
            for n, (node, kind, _) in enumerate(tracks)
        ],
    )
    glb.write(
        path,
        dict(
            asset={"version": "2.0", "generator": "ArtIfexia3D"},
            scene=0,
            scenes=[{"nodes": [0]}],
            nodes=nodes,
            meshes=meshes,
            materials=materials,
            animations=[clip],
        ),
        step,
    )
    return dict(
        output=str(path),
        frames=frames,
        fps=fps,
        duration=duration,
        morph_targets=len(names),
        wavelengths_m=[round(TAU / k, 2) for _, k, _ in bands],
        skipped_bands=len(BANDS) - len(bands),
    )


def options(p):
    p.add_argument("output", type=Path, help="New .glb file")
    p.add_argument("--duration", type=float, default=3, help="Loop length, 2..30 seconds")
    p.add_argument("--fps", type=int, default=15, help="Keyframes per second, 10..60")
    p.add_argument("--size", type=int, default=192, help="Vertices per side, 16..512")
    p.add_argument("--patch", type=float, default=20, help="Width of the water in meters")
    p.add_argument("--height", type=float, default=1, help="Wave height multiplier")
    p.add_argument("--chop", type=float, default=0.85, help="Crest sharpness, 0..1")
    p.add_argument("--direction", type=float, default=25, help="Swell heading in degrees")
    p.add_argument("--seed", type=int, default=12)
    p.add_argument("--no-ring", action="store_true", help="Leave out the floating ring")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options(p)
    a = p.parse_args(argv)
    if a.output.suffix.lower() != ".glb" or a.output.exists() or a.output.is_symlink():
        p.error("Choose a fresh .glb path")
    if not (2 <= a.duration <= 30 and 10 <= a.fps <= 60 and 16 <= a.size <= 512):
        p.error("Use 2..30 seconds, 10..60 fps and 16..512 vertices per side")
    if abs(a.duration * a.fps - round(a.duration * a.fps)) > 1e-6:
        p.error("Choose a duration that holds a whole number of frames")
    if not (1 <= a.patch <= 1000 and 0 < a.height <= 10 and 0 <= a.chop <= 1):
        p.error("Use a patch of 1..1000 m, height above 0 up to 10 and chop 0..1")
    if not np.isfinite(a.direction) or a.seed < 0:
        p.error("Use a finite direction and a nonnegative seed")
    names = "duration fps size patch height chop direction seed no_ring".split()
    try:
        info = build(
            a.output, a.duration, a.fps, a.size, a.patch, a.height, a.chop,
            a.direction, a.seed, not a.no_ring, recipe.step("ocean", p, a, names),
        )
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    except MemoryError:
        p.error("Not enough memory for this input")
    print(json.dumps(info))


if __name__ == "__main__":
    main()
