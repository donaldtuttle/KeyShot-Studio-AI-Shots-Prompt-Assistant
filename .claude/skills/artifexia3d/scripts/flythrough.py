"""Fly an independent glTF camera over a static, Y-up terrain such as studio.py fractal.

Clearance is the minimum vertical distance above the terrain in millimeters.
Bank is peak roll in degrees. FOV is vertical in degrees. Figure8 and oval
close their loops. Straight and weave fly from +Z to -Z once.
"""

import numpy as np
from scipy.ndimage import convolve1d, gaussian_filter1d, maximum_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from art_scene import accessor, active, add_options, add_track, parents, run, world_matrix

DEFAULTS = dict(path="figure8", clearance_mm=12.0, bank=24.0, fov=65.0, duration=8.0, fps=30)
NOTES = dict(
    path="Route. figure8 and oval loop, weave and straight fly over once",
    clearance_mm="Least height above the terrain",
    bank="Largest roll into a turn in degrees, 0 to 70",
    fov="Vertical field of view in degrees, 15 to 120",
    duration="Seconds for the whole flight",
    fps="Keyframes per second, 1 to 120",
)


def _terrain(doc, data):
    """Gather actual triangles in world space, respecting scene and ancestor transforms."""
    animated = {
        c["target"]["node"]
        for clip in doc.get("animations", [])
        for c in clip["channels"]
        if "node" in c["target"]
    }
    parent = parents(doc)
    triangles = []
    for i in active(doc):
        node = doc["nodes"][i]
        if parent.get(i) in animated:
            animated.add(i)
        if "mesh" not in node:
            continue
        if (
            i in animated
            or "skin" in node
            or "EXT_mesh_gpu_instancing" in node.get("extensions", {})
        ):
            raise ValueError("Bake the terrain to a static mesh before adding a flythrough")
        world = world_matrix(doc, i)
        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            if prim.get("mode", 4) != 4 or prim.get("targets"):
                raise ValueError("Use a static terrain made of triangles")
            points = accessor(doc, data, prim["attributes"]["POSITION"])
            points = points @ world[:3, :3].T + world[:3, 3]
            if "indices" in prim:
                points = points[accessor(doc, data, prim["indices"])]
            triangles.append(points.reshape(-1, 3, 3))
    if not any(len(t) for t in triangles):
        raise ValueError("No terrain in the active scene")
    return np.concatenate(triangles)


def _route(kind, frames, lo, hi):
    # Equal horizontal distance per key keeps the craft from stalling in turns.
    t = np.linspace(0, 1, 4097)
    a = t * 2 * np.pi
    if kind == "figure8":
        # A lemniscate. Its bend builds up and fades out gradually, so the camera never whips.
        wide = 0.8 * np.sin(a) / (1 + np.cos(a) ** 2)
        x, z = wide, 1.2 * wide * np.cos(a)
    elif kind == "oval":
        x, z = 0.69 * np.sin(a), 0.69 * np.cos(a)
    elif kind in ("weave", "straight"):
        x = 0.47 * np.sin(a) if kind == "weave" else np.zeros_like(t)
        z = 0.8 - 1.6 * t
    else:
        raise ValueError("Use path figure8, oval, weave or straight")
    plan = (lo + hi + np.column_stack((x, z)) * (hi - lo)) / 2
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(plan, axis=0), axis=1))]
    stops = np.linspace(0, distance[-1], frames + 1)
    path = np.column_stack([np.interp(stops, distance, col) for col in plan.T])
    # Check the XZ coordinates that the GLB actually stores.
    return path.astype(np.float32).astype(float)


def _segment_peak(tris, start, end):
    """Clip a segment against projected triangles in barycentric coordinates.

    Height is linear on each clipped interval, so its maximum is at an end.
    This catches even a ridge narrower than the space between two camera keys.
    """

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    xz = tris[:, :, [0, 2]]
    a, b, c = xz[:, 0], xz[:, 1], xz[:, 2]
    u, v = b - a, c - a
    det = cross(u, v)
    # Vertical faces have no ground footprint. Conservatively include their
    # highest vertex if the projected bounding boxes intersect.
    valid = det != 0
    peak = tris[~valid, :, 1].max(initial=-np.inf)
    a, u, v, det = (p[valid] for p in (a, u, v, det))

    def weights(p):
        s, t = cross(p - a, v) / det, cross(u, p - a) / det
        return np.column_stack((1 - s - t, s, t))

    w = weights(start)
    delta = weights(end) - w
    t = np.divide(-w, delta, out=np.zeros_like(w), where=delta != 0)
    left = np.maximum(0, np.where(delta > 0, t, -np.inf).max(axis=1))
    right = np.minimum(1, np.where(delta < 0, t, np.inf).min(axis=1))
    hit = (left <= right) & ~np.any((delta == 0) & (w < -1e-10), axis=1)
    left, right = left[hit], right[hit]
    # Refuse to invent an elevation in holes or outside the terrain.
    order = left.argsort()
    covered = np.maximum.accumulate(np.r_[0, right[order]])
    if np.any(np.r_[left[order], 1] > covered + 1e-8):
        raise ValueError("The flight path leaves the terrain or crosses a gap")
    height = tris[valid, :, 1][hit]
    h = (height * w[hit]).sum(axis=1)
    slope = (height * delta[hit]).sum(axis=1)
    return max(peak, (h + np.maximum(slope * left, slope * right)).max())


def _altitude(triangles, path, loop):
    lo = triangles.min(axis=1)[:, [0, 2]]
    hi = triangles.max(axis=1)[:, [0, 2]]
    tree = cKDTree((lo + hi) / 2)
    radius = (hi - lo).max() / 2
    levels = []
    for start, end in zip(path, path[1:]):
        reach = radius + np.abs(end - start).max() / 2
        ids = tree.query_ball_point((start + end) / 2, reach * (1 + 1e-10), p=np.inf)
        overlap = (lo[ids] <= np.maximum(start, end)) & (hi[ids] >= np.minimum(start, end))
        levels.append(
            _segment_peak(triangles[np.asarray(ids, int)[overlap.all(axis=1)]], start, end)
        )
    # Keep BOTH ends of every linear span above its peak. Dilate by precisely
    # the smoothing radius, so every tap is at least the central requirement.
    mode = "wrap" if loop else "nearest"
    floor = (
        np.maximum(levels, np.roll(levels, 1))
        if loop
        else np.maximum(np.r_[levels[0], levels], np.r_[levels, levels[-1]])
    )
    radius = max(1, round(len(levels) * 0.012))
    raised = maximum_filter1d(floor, size=2 * radius + 1, mode=mode)
    weights = np.hanning(2 * radius + 3)[1:-1]
    return convolve1d(raised, weights / weights.sum(), mode=mode)


def _orientation(p, bank, loop):
    """Look down the flight line, glTF local -Z forward and +Y up. Roll into turns."""

    def tangent(v):
        if loop:
            return np.roll(v, -1, axis=0) - np.roll(v, 1, axis=0)
        return np.gradient(v, axis=0)

    def unit(v):
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    forward = tangent(p)
    horizontal = np.linalg.norm(forward[:, [0, 2]], axis=1)
    if np.any(horizontal == 0):
        raise ValueError("Increase the frame count or move the terrain closer to the origin")
    # Let the pilot anticipate hills without snapping skyward on steep ridges.
    slope = gaussian_filter1d(
        forward[:, 1] / horizontal, max(1, len(p) * 0.018), mode="wrap" if loop else "nearest"
    )
    forward[:, 1] = horizontal * np.clip(0.6 * slope - 0.32, -0.85, 0.05)
    forward = unit(forward)
    right = unit(np.cross(forward, [0, 1, 0]))
    up = np.cross(right, forward)
    turn = np.sum(tangent(forward) * right, axis=1)
    roll = np.deg2rad(bank) * turn[:, None] / max(np.abs(turn).max(), 1e-10)
    c, s = np.cos(roll), np.sin(roll)
    basis = np.stack((c * right - s * up, s * right + c * up, -forward), axis=2)
    # add_track keeps consecutive quaternion keys in the same hemisphere.
    return Rotation.from_matrix(basis).as_quat()


def apply(doc, data, settings):
    """Animate an FPV camera over a continuous static Y-up terrain. Figure8 and
    oval loop. Straight and weave run from +Z to -Z. Set minimum vertical clearance
    in mm, peak bank and vertical FOV in degrees, and duration in seconds.
    """
    s = {**DEFAULTS, **settings}
    duration, fps = s["duration"], s["fps"]
    clearance, bank, fov = s["clearance_mm"] * 0.001, s["bank"], s["fov"]
    if not (np.isfinite(clearance) and clearance > 0 and 0 <= bank <= 70 and 15 <= fov <= 120):
        raise ValueError("Use positive clearance in mm, bank 0..70 and vertical FOV 15..120")
    if not (0 < duration <= 120 and 1 <= fps <= 120 and int(fps) == fps and duration * fps >= 12):
        raise ValueError("Use up to 120 seconds, 1..120 fps and at least 12 frames")
    frames = round(duration * fps)
    tris = _terrain(doc, data)
    lo, hi = tris.min(axis=(0, 1)), tris.max(axis=(0, 1))
    if not np.isfinite(tris).all() or np.any(hi[[0, 2]] <= lo[[0, 2]]):
        raise ValueError("Use a Y-up terrain spanning X and Z")
    loop = s["path"] in ("figure8", "oval")
    path = _route(s["path"], frames, lo[[0, 2]], hi[[0, 2]])
    if loop:
        path[-1] = path[0]
    if not np.isfinite(path).all() or not np.isfinite(np.float32(clearance)):
        raise ValueError("Move or resize the terrain to fit glTF float coordinates")
    y = _altitude(tris, path, loop) + clearance
    y = np.nextafter(y.astype(np.float32), np.float32(np.inf))
    p = np.column_stack((path[: len(y), 0], y, path[: len(y), 1]))
    q = _orientation(p, bank, loop)
    if loop:
        p = np.vstack((p, p[0]))
        q = np.vstack((q, q[0]))
    name = "FPV Flythrough"
    used = {
        obj.get("name") for key in ("nodes", "cameras", "animations") for obj in doc.get(key, [])
    }
    suffix = 1
    while name in used:
        suffix += 1
        name = f"FPV Flythrough {suffix}"
    perspective = dict(
        yfov=float(np.deg2rad(fov)),
        znear=clearance * 0.04,
        zfar=float(4 * np.linalg.norm(hi - lo) + 2 * clearance),
    )
    cameras = doc.setdefault("cameras", [])
    cameras.append(dict(name=name, type="perspective", perspective=perspective))
    node = len(doc["nodes"])
    doc["nodes"].append(
        dict(name=name, camera=len(cameras) - 1, translation=p[0].tolist(), rotation=q[0].tolist())
    )
    doc["scenes"][doc.get("scene", 0)]["nodes"].insert(0, node)
    clip = dict(name=name, channels=[], samplers=[])
    times = np.linspace(0, duration, frames + 1)
    add_track(doc, data, clip, node, "translation", times, p)
    add_track(doc, data, clip, node, "rotation", times, q)
    doc.setdefault("animations", []).append(clip)


def options(p):
    add_options(p, DEFAULTS, NOTES, dict(path=["figure8", "oval", "weave", "straight"]))


def main(argv=None):
    run("flythrough", options, apply, lambda s: list(DEFAULTS), argv)


if __name__ == "__main__":
    main()
