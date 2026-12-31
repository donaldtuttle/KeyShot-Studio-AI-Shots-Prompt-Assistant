"""Place named mesh branches by their measured world bounds, without hand-calculated positions."""

import re
import numpy as np
from scipy.spatial.transform import Rotation
from art_scene import active, add_options, bounds, check_settings, parents, resolve, run
from motion import wrap
import product

DEFAULTS = dict(relations="Lid sits on Body", anchor="Body", gap_mm=0.0, parts={})
NOTES = dict(
    relations="Placements such as 'Lid sits on Body, Handle centered on the right'",
    anchor="Part meant when a placement names no reference",
    gap_mm="Space between placed parts",
    parts="New parts by name, each with product.py settings and an optional rotate_deg",
)
# Settings of one entry in `parts`.
PART = {**product.DEFAULTS, "rotate_deg": [0.0, 0.0, 0.0]}
DIRECTIONS = {
    "top": (1, 1),
    "bottom": (1, -1),
    "left": (0, -1),
    "right": (0, 1),
    "front": (2, 1),
    "back": (2, -1),
    "center": (0, 0),
}


def parse(text, anchor):
    """Allow named directions and a short, deterministic English grammar."""
    patterns = [
        (r"(.+?)\s+(?:sits on|above|on top of)\s+(.+)", "top"),
        (r"(.+?)\s+(?:below|under)\s+(.+)", "bottom"),
        (r"(.+?)\s+centered (?:in|on) (.+)", "center"),
    ]
    result = []
    for clause in re.split("[;,\n]", text):
        line = clause.strip().rstrip(".")
        if not line:
            continue
        short = re.fullmatch(
            r"(.+?)\s+(?:centered\s+)?(?:on\s+)?(?:the\s+)?(left|right|front|back|top|bottom)(?:\s+of\s+(.+))?",
            line,
            re.I,
        )
        if short:
            name, side, ref = short.groups()
            result.append((name.strip(), side.lower(), (ref or anchor).strip()))
            continue
        for pattern, side in patterns:
            m = re.fullmatch(pattern, line, re.I)
            if m:
                result.append((m[1].strip(), side, m[2].strip()))
                break
        else:
            raise ValueError("Unknown relation: " + line)
    if not result or len(result) > 256:
        raise ValueError("Use 1..256 placement relations")
    return result


def append_parts(doc, data, parts):
    if not isinstance(parts, dict) or len(parts) > 64:
        raise ValueError("Use a JSON object of up to 64 additional parts")
    for name, s in parts.items():
        if (
            not isinstance(s, dict)
            or not name.strip()
            or any(
                doc["nodes"][i].get("name", "").casefold() == name.casefold() for i in active(doc)
            )
        ):
            raise ValueError("Give each new part a distinct name")
        s = dict(s)
        angles = np.asarray(s.pop("rotate_deg", PART["rotate_deg"]), float)
        if angles.shape != (3,) or not np.isfinite(angles).all():
            raise ValueError("rotate_deg requires finite XYZ angles")
        settings = {**product.DEFAULTS, **s}
        check_settings(product.DEFAULTS, settings)
        for unused in s.keys() - set(product.uses(settings)):
            raise ValueError(f"{unused} has no effect on a {settings['kind']}")
        roots = doc["scenes"][doc.get("scene", 0)]["nodes"]
        count = len(roots)
        product.apply(doc, data, settings)
        children = roots[count:]
        del roots[count:]
        for child in children:
            node = doc["nodes"][child]
            node["name"] = name + "." + node["name"]
        roots.append(len(doc["nodes"]))
        doc["nodes"].append(
            dict(
                name=name,
                children=children,
                rotation=Rotation.from_euler("xyz", angles, degrees=True).as_quat().tolist(),
            )
        )


def apply(doc, data, settings):
    """Example --relations 'Lid sits on Body, Handle centered on the right'."""
    s = {**DEFAULTS, **settings}
    append_parts(doc, data, s["parts"])
    rules = {}
    for name, side, ref in parse(s["relations"], s["anchor"]):
        i, j = resolve(doc, name), resolve(doc, ref)
        if i in rules:
            raise ValueError("Use a single relation for " + name)
        rules[i] = (side, j)
    # A descendant cannot be a stable anchor for its own parent. Also reject
    # moves of both a parent and its child, which could disturb earlier steps.
    par = parents(doc)
    for i, (_, j) in rules.items():
        for node in (i, j):
            p = par.get(node)
            while p is not None:
                if p in rules:
                    raise ValueError("Use independent assembly branches")
                p = par.get(p)
    gap = s["gap_mm"] / 1000
    if not np.isfinite(gap) or abs(gap) > 100:
        raise ValueError("Use a finite gap in mm within ±100000")
    while rules:
        ready = [i for i, (_, j) in rules.items() if j not in rules]
        if not ready:
            raise ValueError("Circular placement rules")
        for i in ready:
            side, j = rules.pop(i)
            axis, sign = DIRECTIONS[side]
            lo, hi = bounds(doc, data, i)
            a, b = bounds(doc, data, j)
            shift = (a + b - lo - hi) / 2
            if sign:
                shift[axis] = b[axis] - lo[axis] + gap if sign > 0 else a[axis] - hi[axis] - gap
            group, inverse = wrap(doc, i, "Placement")
            doc["nodes"][group]["translation"] = (inverse[:3, :3] @ shift).tolist()


def options(p):
    add_options(p, DEFAULTS, NOTES)


def main(argv=None):
    run("assemble", options, apply, lambda s: list(DEFAULTS), argv)


if __name__ == "__main__":
    main()
