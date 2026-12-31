"""Animate a named part or spread an assembly. World +Y is up. Distances use mm."""

import numpy as np

from art_scene import add_options, add_track, bounds, parents, resolve, run, world_matrix

DEFAULTS = dict(
    kind="hinge",
    part="",
    axis="auto",
    pivot_mm="auto",
    angle=90.0,
    travel_mm=5.0,
    duration=2.0,
    fps=30,
    name="",
)
NOTES = dict(
    kind="Movement to add",
    part="Part to move, by name. For an exploded view, several names or empty for all",
    axis="World axis. Auto suits the kind of movement",
    pivot_mm="Hinge or knob center as X,Y,Z in world millimeters, or auto",
    angle="Largest rotation in degrees",
    travel_mm="Largest distance moved",
    duration="Seconds for the whole move, out and back",
    fps="Keyframes per second, 1 to 120",
    name="Clip name. Empty uses the kind",
)
CHOICES = dict(
    kind=["hinge", "knob", "press", "exploded"], axis=["auto", "x", "y", "z", "-x", "-y", "-z"]
)


def axis_vector(axis):
    letter = axis.lstrip("-")
    if letter not in ("x", "y", "z") or axis not in (letter, "-" + letter):
        raise ValueError("Use auto, x, y, z or a negative axis such as --axis=-x")
    return np.eye(3)["xyz".index(letter)] * (-1 if axis.startswith("-") else 1)


def choose_parts(doc, names):
    """Each selected branch needs its own unambiguous motion."""
    if not names or any(not name.strip() for name in names):
        raise ValueError("Give a part name")
    parts = [resolve(doc, name.strip()) for name in names]
    if len(set(parts)) != len(parts):
        raise ValueError("Use a different part for each move")
    parent = parents(doc)
    for i in parts:
        while i in parent:
            i = parent[i]
            if i in parts:
                raise ValueError("Choose independent parts, not a part and its parent")
    return parts


def mesh_parts(doc):
    """Reach through groups, stopping at the first mesh on each branch."""
    stack = list(reversed(doc["scenes"][doc.get("scene", 0)]["nodes"]))
    seen, parts = set(), []
    while stack:
        index = stack.pop()
        if index in seen or not 0 <= index < len(doc["nodes"]):
            raise ValueError("Invalid scene hierarchy")
        seen.add(index)
        node = doc["nodes"][index]
        if "mesh" in node:
            parts.append(index)
        else:
            stack.extend(reversed(node.get("children", [])))
    return parts


def wrap(doc, i, title):
    """Animate a fresh parent. Preserve matrices, TRS and existing clip targets."""
    parent = parents(doc).get(i)
    if parent is None:
        world = np.eye(4)
        siblings = doc["scenes"][doc.get("scene", 0)]["nodes"]
        if sum(i in s.get("nodes", []) for s in doc["scenes"]) > 1:
            raise ValueError("Export the scene with the shared root separately")
    else:
        world = world_matrix(doc, parent)
        siblings = doc["nodes"][parent]["children"]
    try:
        inverse = np.linalg.inv(world)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Motion requires a nonzero parent scale") from exc
    if i not in siblings:
        raise ValueError("Choose a part in the active scene")
    group = len(doc["nodes"])
    siblings[siblings.index(i)] = group
    doc["nodes"].append(dict(name=f"{title}_{group}", children=[i]))
    return group, inverse


def translate(doc, data, clip, i, times, displacements):
    group, inverse = wrap(doc, i, clip["name"])
    local = displacements @ inverse[:3, :3].T
    add_track(doc, data, clip, group, "translation", times, local)


def rotate(doc, data, clip, i, times, radians, axis, pivot):
    group, inverse = wrap(doc, i, clip["name"])
    linear = inverse[:3, :3]
    gram = linear.T @ linear
    if not np.allclose(gram / gram[0, 0], np.eye(3), atol=1e-6):
        raise ValueError("Bake nonuniform ancestor scale or shear before rotating a part")
    # A reflection reverses the handedness of the rotation axis.
    local = np.sign(np.linalg.det(linear)) * (linear @ axis)
    local /= np.linalg.norm(local)
    center = linear @ pivot + inverse[:3, 3]
    doc["nodes"][group].update(translation=center.tolist(), children=[group + 1])
    doc["nodes"].append(dict(name=f"Pivot_{group}", translation=(-center).tolist(), children=[i]))
    half = radians / 2
    keys = np.column_stack((np.sin(half)[:, None] * local, np.cos(half)))
    add_track(doc, data, clip, group, "rotation", times, keys)


def spread(centers, axis):
    """Keep relative spacing. Evenly separate concentric parts along a chosen axis."""
    offsets = centers - centers.mean(axis=0)
    extent = np.linalg.norm(offsets, axis=1).max()
    if axis == "auto" and extent > 1e-10 and len(np.unique(centers, axis=0)) == len(centers):
        return offsets / extent
    direction = axis_vector("y" if axis == "auto" else axis)
    order = np.argsort(centers @ direction, kind="stable")
    offsets[order] = np.linspace(-1, 1, len(order))[:, None] * direction
    return offsets


def apply(doc, data, settings):
    """Add a hinge, knob, press or exploded clip moving out and back. Choose --part
    by node name. Exploded accepts comma-separated names or all mesh branches.
    Use --axis x, y, z or e.g. --axis=-x. Pivots use --pivot-mm=X,Y,Z in world
    millimeters, angles use degrees. The automatic hinge raises the lid
    around its rear lower edge. A press defaults to world -Y and a knob turns about +Y.
    """
    s = {**DEFAULTS, **settings}
    kind, axis = s["kind"], s["axis"]
    if kind not in ("hinge", "knob", "press", "exploded"):
        raise ValueError("Use hinge, knob, press or exploded")
    fps, duration = s["fps"], s["duration"]
    if not (1 <= fps <= 120 and 0 < duration <= 600 and duration * fps >= 2):
        raise ValueError("Use 1..120 fps and a duration of at least two frames up to 600 s")
    if not np.isfinite([s["angle"], s["travel_mm"]]).all():
        raise ValueError("Use finite motion parameters")
    # Sample the fully actuated pose even when the frame count is odd.
    times = np.linspace(0, duration, 2 * int(np.ceil(duration * fps / 2)) + 1)
    amount = np.sin(np.pi * times / duration) ** 2
    amount[-1] = 0.0
    clip = dict(name=s["name"] or kind.title(), channels=[], samplers=[])
    if kind == "exploded":
        ids = choose_parts(doc, s["part"].split(",")) if s["part"] else mesh_parts(doc)
        if len(ids) < 2:
            raise ValueError("An exploded view needs two or more separate parts")
        centers = np.array([np.mean(bounds(doc, data, i), axis=0) for i in ids])
        for i, direction in zip(ids, spread(centers, axis)):
            translate(
                doc, data, clip, i, times, amount[:, None] * direction * s["travel_mm"] / 1000
            )
    else:
        (i,) = choose_parts(doc, [s["part"]])
        lo, hi = bounds(doc, data, i)
        if axis == "auto":
            axis = {"press": "-y", "hinge": "-x", "knob": "y"}[kind]
        direction = axis_vector(axis)
        if kind == "press":
            translate(
                doc, data, clip, i, times, amount[:, None] * direction * s["travel_mm"] / 1000
            )
        else:
            center = (lo + hi) / 2
            if s["pivot_mm"] == "auto":
                pivot = np.where(direction != 0, center, lo) if kind == "hinge" else center
            else:
                pivot = np.asarray([float(v) for v in s["pivot_mm"].split(",")]) / 1000
                if pivot.shape != (3,) or not np.isfinite(pivot).all():
                    raise ValueError(
                        "Use a finite world pivot in mm, for example --pivot-mm=0,10,-20"
                    )
            angles = amount * np.deg2rad(s["angle"])
            if np.max(abs(np.diff(angles))) >= np.pi:
                raise ValueError(
                    "Use more frames for this rotation so each step stays below 180 degrees"
                )
            rotate(doc, data, clip, i, times, angles, direction, pivot)
    doc.setdefault("animations", []).append(clip)


def uses(s):
    turns = s["kind"] in ("hinge", "knob")
    amount = ["pivot_mm", "angle"] if turns else ["travel_mm"]
    return ["kind", "part", "axis", *amount, "duration", "fps", "name"]


def options(p):
    add_options(p, DEFAULTS, NOTES, CHOICES)


def main(argv=None):
    run("motion", options, apply, uses, argv)


if __name__ == "__main__":
    main()
