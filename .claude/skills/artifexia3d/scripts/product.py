"""Build a jar, bottle, case or knob in millimeters, with closed walls and UV islands.

The base sits at Y=0. Height includes the removable lid. A knob has a blind
shaft bore from below. Its closed end is wall_mm thick. Use --flutes 0
for a smooth knob. The seams on the upright parts run down the back (-Z).
Colors are hexadecimal sRGB.
"""

import math
import re

import numpy as np

from art_scene import add_mesh, add_options, run

DEFAULTS = dict(
    kind="jar",
    diameter_mm=64.0,
    height_mm=90.0,
    wall_mm=2.0,
    bevel_mm=0.7,
    lid_mm=12.0,
    width_mm=100.0,
    depth_mm=64.0,
    corner_mm=10.0,
    neck_mm=28.0,
    bore_mm=6.0,
    segments=96,
    flutes=16,
    body_color="#136D79",
    lid_color="#DEC499",
    metallic=0.0,
    roughness=0.32,
)
NOTES = dict(
    kind="Shape to build",
    diameter_mm="Outside diameter of a jar, bottle or knob",
    height_mm="Overall height, including the lid",
    wall_mm="Wall and floor thickness. For a knob, its closed end",
    bevel_mm="Radius of the rounded edges",
    lid_mm="Height of the lid",
    width_mm="Outside width of a case",
    depth_mm="Outside depth of a case",
    corner_mm="Corner radius of a case, seen from above",
    neck_mm="Outside diameter of a bottle's neck",
    bore_mm="Diameter of a knob's shaft hole",
    segments="Points around the outline, a multiple of 4 from 16 to 512",
    flutes="Grip grooves on a knob, a multiple of 4 up to 48. Use 0 for a smooth knob",
    body_color="Hexadecimal sRGB",
    lid_color="Hexadecimal sRGB",
    metallic="0 for paint, plastic and glaze, 1 for bare metal",
    roughness="0 is mirror smooth, 1 is fully matte",
)
CHOICES = dict(kind=["jar", "bottle", "case", "knob"])


def uses(s):
    """Name the settings that shape this kind of product."""
    kind = s["kind"]
    names = ["kind", "height_mm", "wall_mm", "bevel_mm", "segments"]
    names += ["width_mm", "depth_mm", "corner_mm"] if kind == "case" else ["diameter_mm"]
    names += ["neck_mm"] * (kind == "bottle")
    names += ["bore_mm", "flutes"] if kind == "knob" else ["lid_mm", "lid_color"]
    return names + ["body_color", "metallic", "roughness"]


def _linear(hex_color):
    if not isinstance(hex_color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", hex_color):
        raise ValueError("Use a color like '#34738A'")
    rgb = np.array(list(bytes.fromhex(hex_color[1:]))) / 255
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4).tolist()


def _section(radius, height, wall, bevel, neck=None, bore=None):
    """Trace the outside from the foot up to the lip, then down the inner wall.

    Each corner is (radius, elevation, fillet radius). Offsetting a bottle's
    sloped shoulder along its normal preserves the wall thickness on the slope.
    """
    inner = radius - wall if bore is None else bore
    mouth = radius if neck is None else neck
    if mouth - (radius - inner) <= bevel or radius - inner <= 0:
        raise ValueError("Increase the opening or reduce the wall, bore or bevel")
    lip = min(bevel, 0.45 * (radius - inner))
    outer_shoulder, inner_shoulder = [], []
    if neck is not None:
        run, rise = radius - neck, height * 0.20
        if run <= 0:
            raise ValueError("The neck diameter must be less than the bottle diameter")
        a, b = height * 0.65, height * 0.85
        down = wall * run / (math.hypot(run, rise) + rise)
        fillet = min(0.28 * run, 0.15 * height)
        outer_shoulder = [(radius, a, fillet + wall), (neck, b, fillet)]
        inner_shoulder = [(neck - wall, b - down, fillet + wall), (inner, a - down, fillet)]
    if height <= wall + bevel + lip:
        raise ValueError("The part height must allow room for the floor, sides and rounded lip")
    return [
        (0, 0, 0),
        (radius, 0, bevel),
        *outer_shoulder,
        (mouth, height, lip),
        (mouth - (radius - inner), height, lip),
        *inner_shoulder,
        (inner, wall, bevel),
        (0, wall, 0),
    ]


def _fillet(section):
    """Sample circular arcs tangent to both adjacent segments, with analytic normals."""
    rows = []
    points = np.array(section, float)[:, :2]
    vectors = np.diff(points, axis=0)
    lengths = np.linalg.norm(vectors, axis=1)
    if np.any(lengths <= 0):
        raise ValueError("The profile has a collapsed edge")
    directions = vectors / lengths[:, None]
    last = 0.0
    for i in range(1, len(section) - 1):
        before, after = directions[i - 1], directions[i]
        r = section[i][2]
        bend = math.atan2(before[0] * after[1] - before[1] * after[0], before @ after)
        inset = r * math.tan(abs(bend) / 2)
        if inset + last >= lengths[i - 1] or (i == len(section) - 2 and inset >= lengths[i]):
            raise ValueError("Fillets overlap. Reduce the bevel or increase the part dimensions")
        last = inset
        arc = math.copysign(r, bend)
        start = math.atan2(before[1], before[0])
        angle = np.linspace(start, start + bend, 7)
        normals = np.column_stack((np.sin(angle), -np.cos(angle)))
        center = points[i] - before * inset - arc * normals[0]
        rows.append(np.column_stack((center + arc * normals, normals)))
    return np.vstack(rows)


def _perimeter(count, offsets):
    """Return the corner centers and horizontal normals, duplicating just the UV seam."""
    x, z = offsets
    if x == 0 and z == 0:
        angles = np.linspace(-np.pi, np.pi, count + 1)
        centers = np.zeros((count + 1, 2))
    else:
        # Duplicate *angles* at the two different ends of each straight side.
        quarter = count // 4 + 1
        angles = np.r_[
            -np.pi,
            np.concatenate([np.linspace(i, i + 1, quarter) * np.pi / 2 for i in range(-2, 2)]),
            np.pi,
        ]
        ends = np.repeat([[-x, -z], [-x, z], [x, z], [x, -z]], quarter, axis=0)
        centers = np.vstack(([0, -z], ends, [0, -z]))
    directions = np.column_stack((np.sin(angles), np.cos(angles)))
    directions[abs(directions) < 1e-12] = 0
    return centers, directions


def _grip(profile, dirs, pos, normal, flutes):
    """Cut sinusoidal flutes into the grip, preserving the lip, bore and diameter."""
    # Stop at the first horizontal tangent on the lip. The transition from
    # this ring to its unmodified inner neighbor stays in a horizontal plane.
    end = np.flatnonzero(np.isclose(profile[:, 3], 1.0))[0] + 1
    clearance = profile[end - 1, 0] - profile[end, 0]
    radius = profile[:, 0].max()
    depth = min(0.04 * radius, 0.75 * radius / flutes, 0.5 * clearance)
    phase = flutes * np.arctan2(dirs[:, 0], dirs[:, 1])
    recess = depth * (1 - np.cos(phase)) / 2
    pos[:end, :, (0, 2)] -= recess[:, None] * dirs
    # The angular tangent now also changes radius. Tilt the normal so
    # specular highlights follow each flute smoothly, even on the bevel.
    derivative = -flutes * depth * np.sin(phase) / 2
    tilt = profile[:end, 2:3] * derivative / (profile[:end, 0:1] - recess)
    normal[:end, :, (0, 2)] -= tilt[:, :, None] * dirs[:, ::-1] * [1, -1]
    normal[:end] /= np.linalg.norm(normal[:end], axis=2, keepdims=True)


def _sweep(section, count, offsets=(0, 0), flip_at=None, flutes=0):
    """Sweep a profile, reserving separate planar islands for its two end disks."""
    profile = _fillet(section)
    centers, dirs = _perimeter(count, offsets)
    rings, cols = len(profile), len(centers)
    pos = np.empty((rings, cols, 3))
    normal = np.empty_like(pos)
    pos[:, :, (0, 2)] = centers + profile[:, None, 0:1] * dirs
    pos[:, :, 1] = profile[:, None, 1]
    normal[:, :, (0, 2)] = profile[:, None, 2:3] * dirs
    normal[:, :, 1] = profile[:, None, 3]
    if flutes:
        _grip(profile, dirs, pos, normal, flutes)

    # Each row uses true circumferential distance. Follow the meridian over
    # the rim and down the inner wall to avoid stretching bevels into lines.
    run = np.linalg.norm(np.diff(pos, axis=1), axis=2).cumsum(axis=1)
    u = np.column_stack((np.zeros(rings), run / run[:, -1:]))
    v = np.r_[0, np.linalg.norm(np.diff(profile[:, :2], axis=0), axis=1).cumsum()]
    width, depth = np.ptp(pos[:, :, (0, 2)], axis=(0, 1))
    pad = 0.015 * max(width, depth, v[-1])
    span = max(2 * width + pad, run.max())
    uv = np.empty((rings, cols, 2))
    uv[:, :, 0] = pad + span * u
    uv[:, :, 1] = pad + (v if flip_at is not None else v[-1] - v)[:, None]

    ids = np.arange(rings * cols).reshape((rings, cols))
    a = ids[:-1, :-1].ravel()
    faces = [
        np.column_stack((a, a + 1, a + cols)),
        np.column_stack((a + cols, a + 1, a + cols + 1)),
    ]
    vertices = [pos.reshape(-1, 3)]
    normals = [normal.reshape(-1, 3)]
    coords = [uv.reshape(-1, 2)]
    for i, row in enumerate((0, -1)):
        # Split the cap perimeter at the UV boundary; positions still coincide.
        disk = np.vstack(([0, pos[row, 0, 1], 0], pos[row, :-1]))
        side = 2 * i - 1
        vertices.append(disk)
        normals.append(np.tile([0, side, 0], (cols, 1)))
        planar = disk[:, (0, 2)] * [1, -side if flip_at is not None else side]
        coords.append(planar + [pad + (i + 0.5) * span / 2, 2 * pad + v[-1] + depth / 2])
        edge = np.arange(1, cols)
        fan = np.column_stack((np.zeros_like(edge), edge, np.roll(edge, -1)))
        faces.append(fan[:, ::side] + (rings + i) * cols)

    vertices, normals, uv, faces = map(np.vstack, (vertices, normals, coords, faces))
    uv /= (span + 2 * pad, 3 * pad + v[-1] + depth)
    if flip_at is not None:
        vertices[:, 1] = flip_at - vertices[:, 1]
        normals[:, 1] *= -1
        faces = faces[:, ::-1].copy()
    return vertices / 1000, normals, uv, faces


def apply(doc, data, settings):
    """Generate a new product at the origin, using meters for the GLB."""
    s = {**DEFAULTS, **settings}
    kind = s["kind"]
    if kind not in ("jar", "bottle", "knob", "case"):
        raise ValueError("Choose jar, bottle, knob or case")
    for key, value in s.items():
        if key.endswith("_mm") and not (isinstance(value, (int, float)) and 0 < value <= 100000):
            raise ValueError(f"{key} must be positive and at most 100000 mm")
    for key in ("metallic", "roughness"):
        if not 0 <= s[key] <= 1:
            raise ValueError(f"{key} must be between 0 and 1")
    count = s["segments"]
    if type(count) is not int or not 16 <= count <= 512 or count % 4:
        raise ValueError("Use a multiple of four from 16 to 512 for segments")
    flutes = s["flutes"] if kind == "knob" else 0
    if type(flutes) is not int or not 0 <= flutes <= 48 or flutes % 4:
        raise ValueError("Use zero or a multiple of four up to 48 for flutes")
    if flutes:
        count = max(12, math.ceil(count / flutes)) * flutes
    h, wall, bevel = s["height_mm"], s["wall_mm"], s["bevel_mm"]
    radius = s["diameter_mm"] / 2
    offsets = (0, 0)
    if kind == "case":
        radius = s["corner_mm"]
        offsets = s["width_mm"] / 2 - radius, s["depth_mm"] / 2 - radius
        if min(offsets) <= 0:
            raise ValueError("The corner radius must be less than half the case width and depth")

    def part(name, section, flip_at=None):
        color = _linear(s["lid_color" if name == "Lid" else "body_color"])
        mesh = _sweep(section, count, offsets, flip_at, flutes)
        add_mesh(doc, data, name, *mesh, color, metallic=s["metallic"], roughness=s["roughness"])

    if kind == "knob":
        part("Knob", _section(radius, h, wall, bevel, bore=s["bore_mm"] / 2), h)
    else:
        neck = s["neck_mm"] / 2 if kind == "bottle" else None
        lid = s["lid_mm"]
        body = _section(radius, h - lid, wall, bevel, neck=neck)
        cap = _section(neck or radius, lid, wall, bevel)
        part("Body", body)
        part("Lid", cap, h)


def options(p):
    add_options(p, DEFAULTS, NOTES, CHOICES, reads=False)


def main(argv=None):
    run("product", options, apply, uses, argv)


if __name__ == "__main__":
    main()
