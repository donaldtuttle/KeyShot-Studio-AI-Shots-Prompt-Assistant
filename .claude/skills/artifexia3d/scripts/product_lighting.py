"""Fit a camera or read one in the model, then aim a physical glTF lighting rig."""

import numpy as np
from scipy.spatial.transform import Rotation
from art_scene import add_options, bounds, resolve, root, run, world_matrix

DEFAULTS = dict(
    preset="three-point",
    camera="",
    target_mm="auto",
    azimuth=35.0,
    elevation=20.0,
    fov=36.0,
    lux=5.0,
    distance=3.0,
)
NOTES = dict(
    preset="Light arrangement",
    camera="Name of a camera in the model. Leave empty to fit a new one",
    target_mm="Point to aim at as X,Y,Z in world millimeters, or auto for the center",
    azimuth="Camera angle around the product in degrees, from +Z toward +X",
    elevation="Camera angle above the horizon in degrees",
    fov="Vertical field of view in degrees",
    lux="Brightness of the key light at the target",
    distance="Distance of the lights, in radii of the product",
)
EXT = "KHR_lights_punctual"
# Name, type, horizontal angle relative to camera, elevation, lux ratio, linear color
RIGS = {
    "three-point": [
        ("Key", "spot", -43, 38, 1.0, [1.0, 0.89, 0.76]),
        ("Fill", "spot", 48, 12, 0.36, [0.72, 0.84, 1.0]),
        ("Rim", "spot", 144, 32, 0.86, [0.90, 0.95, 1.0]),
    ],
    "outdoor": [
        ("Sun", "directional", -65, 44, 1.0, [1.0, 0.86, 0.68]),
        ("Sky", "directional", 55, 70, 0.24, [0.53, 0.72, 1.0]),
        ("Bounce", "directional", 20, -36, 0.08, [1.0, 0.88, 0.74]),
    ],
    "rim": [
        ("Left rim", "spot", -131, 22, 1.0, [0.64, 0.84, 1.0]),
        ("Right rim", "spot", 132, 32, 0.9, [1.0, 0.78, 0.58]),
        ("Front fill", "spot", 0, 10, 0.18, [1.0, 1.0, 1.0]),
    ],
}


def unit(v):
    length = np.linalg.norm(v)
    if length < 1e-10:
        raise ValueError("Camera or light coincides with the target")
    return v / length


def frame(back, up):
    """Local -Z points at the target. Columns are right, up and back."""
    z = unit(back)
    if abs(unit(up) @ z) > 0.99999:
        up = np.eye(3)[np.argmin(abs(z))]
    x = unit(np.cross(up, z))
    return np.column_stack((x, np.cross(z, x), z))


def direction(azimuth, elevation):
    a, e = np.radians([azimuth, elevation])
    return np.array([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)])


def pose(back, up):
    return Rotation.from_matrix(frame(back, up)).as_quat().tolist()


def apply(doc, data, settings):
    """Presets: three-point, outdoor or rim. Target uses X,Y,Z in mm. Angles in degrees."""
    s = {**DEFAULTS, **settings}
    if s["preset"] not in RIGS:
        raise ValueError("Use three-point, outdoor or rim")
    if not (
        0 < s["lux"] <= 1e7
        and 1.5 <= s["distance"] <= 100
        and 5 <= s["fov"] <= 140
        and abs(s["elevation"]) < 90
        and np.isfinite(s["azimuth"])
    ):
        raise ValueError(
            "Use positive lux, distance 1.5..100 radii, FOV 5..140 and elevation within ±90 degrees"
        )
    lo, hi = bounds(doc, data)
    center = (lo + hi) / 2
    up = np.array([0.0, 1.0, 0.0])
    auto = s["target_mm"].strip().lower() == "auto"
    target = center.copy() if auto else np.asarray(s["target_mm"].split(","), float) / 1000
    if target.shape != (3,) or not np.isfinite(target).all():
        raise ValueError("Use --target-mm auto or X,Y,Z")
    if s["camera"]:
        index = resolve(doc, s["camera"])
        if "camera" not in doc["nodes"][index]:
            raise ValueError("Choose a named camera node")
        m = world_matrix(doc, index)
        position, up = m[:3, 3], m[:3, 1]
        if auto:
            forward = unit(-m[:3, 2])
            depth = (center - position) @ forward
            if depth <= 0:
                raise ValueError("Subject behind camera, provide an explicit target")
            target = position + forward * depth
        back = unit(position - target)
    else:
        back = direction(s["azimuth"], s["elevation"])
    radius = max(np.linalg.norm(np.maximum(abs(lo - target), abs(hi - target))), 1e-6)
    if not s["camera"]:
        fov = np.radians(s["fov"])
        position = target + back * radius * 1.10 / np.sin(fov / 2)
        cameras = doc.setdefault("cameras", [])
        name = "Product camera " + str(len(cameras) + 1)
        cameras.append(
            dict(
                name=name,
                type="perspective",
                perspective=dict(yfov=float(fov), aspectRatio=1.0, znear=radius * 0.01),
            )
        )
        root(
            doc,
            dict(
                name=name,
                camera=len(cameras) - 1,
                translation=position.tolist(),
                rotation=pose(back, up),
            ),
        )
    # Studio rigs move with the camera, including roll. The sun stays above the horizon.
    if s["preset"] == "outdoor":
        level = back * np.array([1.0, 0.0, 1.0])
        basis = frame(
            level if np.linalg.norm(level) > 1e-6 else np.array([0.0, 0.0, 1.0]),
            np.array([0.0, 1.0, 0.0]),
        )
    else:
        basis = frame(back, up)
    ext = doc.setdefault("extensionsUsed", [])
    if EXT not in ext:
        ext.append(EXT)
    lights = doc.setdefault("extensions", {}).setdefault(EXT, {"lights": []})["lights"]
    distance = radius * s["distance"]
    for name, kind, az, el, ratio, color in RIGS[s["preset"]]:
        offset = basis @ direction(az, el)
        light = dict(name=name, type=kind, color=color, intensity=s["lux"] * ratio)
        if kind == "spot":
            # Normal illuminance E at the target is I / r² (point approximation).
            light["intensity"] *= float(distance**2)
            angle = float(np.arcsin(radius / distance))
            light["spot"] = dict(innerConeAngle=angle, outerConeAngle=angle * 1.34)
        lights.append(light)
        root(
            doc,
            dict(
                name=name,
                translation=(target + distance * offset).tolist(),
                rotation=pose(offset, basis[:, 1]),
                extensions={EXT: {"light": len(lights) - 1}},
            ),
        )


def uses(s):
    fitted = [] if s["camera"] else ["azimuth", "elevation", "fov"]
    return ["preset", "camera", "target_mm", *fitted, "lux", "distance"]


def options(p):
    add_options(p, DEFAULTS, NOTES, dict(preset=list(RIGS)))


def main(argv=None):
    run("product_lighting", options, apply, uses, argv)


if __name__ == "__main__":
    main()
