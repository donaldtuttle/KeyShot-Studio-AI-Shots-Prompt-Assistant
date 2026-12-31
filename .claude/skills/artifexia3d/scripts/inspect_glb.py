"""Draw four views of a GLB and report its size, parts and modeling faults."""

import argparse
import io
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from files import new_file
from turntable import read_glb

TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTHS = dict(SCALAR=1, VEC2=2, VEC3=3, VEC4=4)
PACKED = {
    "KHR_draco_mesh_compression": "Draco",
    "EXT_meshopt_compression": "meshopt",
    "KHR_meshopt_compression": "meshopt",
}
# Label with the names of both sides, the direction toward the viewer, the up direction.
VIEWS = [
    ("FRONT from +Z   {} wide, {} high", (0, 0, 1), (0, 1, 0)),
    ("SIDE from +X   {} deep, {} high", (1, 0, 0), (0, 1, 0)),
    ("TOP from +Y   {} wide, {} deep", (0, 1, 0), (0, 0, -1)),
    ("3/4 VIEW", (0.52, 0.42, 0.75), (0, 1, 0)),
]
GROUND = np.array([0.13, 0.14, 0.16])
BACK_FACE = np.array([1.0, 0.0, 0.35])


def link(a, b, count):
    """Label numbers that are connected by the pairs a, b."""
    pairs = coo_matrix((np.ones(len(a), bool), (a, b)), (count, count))
    return connected_components(pairs, directed=False)[1]


def length(size):
    return f"{size * 1000:.4g} mm" if size < 1 else f"{size:.4g} m"


class Scene:
    """The triangles of the active scene in world space, joined into a few arrays."""

    def __init__(self, path):
        self.doc, self.data = read_glb(path)
        for name in self.doc.get("extensionsUsed", []) + self.doc.get("extensionsRequired", []):
            if name in PACKED:
                raise ValueError(f"Export the GLB without {PACKED[name]} compression first")
        self.notes, self.parts, self.prims = [], [], []
        self.images, self.skipped, self.backs, vertices = {}, 0, False, 0
        columns = [[] for _ in range(4)]
        for name, node, matrix in self.walk():
            if "EXT_mesh_gpu_instancing" in node.get("extensions", {}):
                self.notes.append(f"{name}: only one of its instanced copies is drawn.")
            if "skin" in node:
                self.notes.append(f"{name}: drawn without its skeleton, so its size and pose can be wrong.")
            mesh = self.doc["meshes"][node["mesh"]]
            weights = node.get("weights", mesh.get("weights", []))
            for prim in mesh["primitives"]:
                if prim.get("mode", 4) != 4:
                    self.skipped += 1
                    continue
                pos, normal, faces = self.geometry(prim, weights, matrix)
                for column, values in zip(columns, (
                    pos, normal, faces + vertices, np.full(len(faces), len(self.prims))
                )):
                    column.append(values)
                prim = dict(prim, part=len(self.parts), first=vertices, count=len(pos))
                self.prims.append(prim)
                vertices += len(pos)
            self.parts.append(name)
        if self.skipped:
            self.notes.append(f"{self.skipped} meshes made of points, lines or strips are not drawn or checked.")
        if not sum(map(len, columns[2])):
            raise ValueError("The active scene has no triangles")
        self.pos, self.normal, self.faces, self.prim = map(np.concatenate, columns)
        if not np.isfinite(self.pos).all():
            raise ValueError("Some positions are not finite numbers")
        self.part = np.array([p["part"] for p in self.prims])[self.prim]

    def walk(self):
        """Yield the name, node and world matrix of each mesh in the active scene."""
        doc = self.doc
        scenes = doc.get("scenes") or [dict(nodes=range(len(doc.get("nodes", []))))]
        stack = [(i, np.eye(4)) for i in reversed(scenes[doc.get("scene", 0)].get("nodes", []))]
        while stack:
            index, matrix = stack.pop()
            node = doc["nodes"][index]
            matrix = matrix @ self.local(node)
            if "mesh" in node:
                mesh = doc["meshes"][node["mesh"]]
                yield node.get("name") or mesh.get("name") or f"Node {index}", node, matrix
            stack += [(i, matrix) for i in reversed(node.get("children", []))]

    @staticmethod
    def local(node):
        if "matrix" in node:
            return np.reshape(node["matrix"], (4, 4)).T
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        m = np.eye(4)
        m[:3, :3] = [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
        m[:3, :3] *= node.get("scale", (1, 1, 1))
        m[:3, 3] = node.get("translation", (0, 0, 0))
        return m

    def view(self, source, count, kind, width):
        """Copy values out of a buffer view, honoring its stride."""
        view = self.doc["bufferViews"][source["bufferView"]]
        dtype = np.dtype(TYPES[kind])
        step = view.get("byteStride") or dtype.itemsize * width
        start = view.get("byteOffset", 0) + source.get("byteOffset", 0)
        if start + (count - 1) * step + dtype.itemsize * width > len(self.data):
            raise ValueError("The GLB is incomplete")
        return np.ndarray((count, width), dtype, self.data, start, (step, dtype.itemsize)).copy()

    def read(self, index):
        a = self.doc["accessors"][index]
        count, kind, width = a["count"], a["componentType"], WIDTHS[a["type"]]
        values = (
            self.view(a, count, kind, width) if "bufferView" in a
            else np.zeros((count, width), TYPES[kind])
        )
        if "sparse" in a:
            s = a["sparse"]
            rows = self.view(s["indices"], s["count"], s["indices"]["componentType"], 1)
            values[rows.ravel()] = self.view(s["values"], s["count"], kind, width)
        if a.get("normalized"):
            values = np.maximum(values / np.iinfo(values.dtype).max, -1)
        return values

    def geometry(self, prim, weights, matrix):
        """Return world positions, normals and triangles. Missing normals are zero."""
        shaped = {}
        for key in ("POSITION", "NORMAL"):
            if key in prim["attributes"]:
                shaped[key] = self.read(prim["attributes"][key]).astype(float)
                for weight, target in zip(weights, prim.get("targets", [])):
                    if weight and key in target:
                        shaped[key] += weight * self.read(target[key])
        pos, linear = shaped["POSITION"], matrix[:3, :3]
        faces = self.read(prim["indices"]).ravel() if "indices" in prim else np.arange(len(pos))
        faces = faces[: len(faces) // 3 * 3].reshape(-1, 3).astype(np.int64)
        if len(faces) and faces.max() >= len(pos):
            raise ValueError("A triangle uses a vertex that does not exist")
        flip = np.linalg.det(linear) < 0
        if flip:  # glTF reverses the winding of mirrored nodes.
            faces = faces[:, ::-1]
        normal = np.zeros_like(pos)
        if "NORMAL" in shaped and np.linalg.det(linear):
            normal = shaped["NORMAL"] @ np.linalg.inv(linear)
            normal /= np.linalg.norm(normal, axis=1, keepdims=True).clip(1e-30)
        return pos @ linear.T + matrix[:3, 3], normal, faces

    # Materials

    def material(self, prim):
        materials = self.doc.get("materials", [])
        return materials[prim["material"]] if "material" in prim else {}

    def textures(self, prim):
        """List each texture slot in a material, including those in extensions."""
        found, stack = [], [self.material(prim)]
        while stack:
            for key, value in stack.pop().items():
                if isinstance(value, dict):
                    (found if key.endswith("Texture") else stack).append(value)
        return found

    def image(self, info):
        """Return the texture as sRGB with alpha, or None if it cannot be read."""
        texture = self.doc["textures"][info["index"]]
        more = [e["source"] for e in texture.get("extensions", {}).values() if "source" in e]
        source = texture.get("source", next(iter(more), None))
        if source not in self.images:
            try:
                view = self.doc["bufferViews"][self.doc["images"][source]["bufferView"]]
                start = view.get("byteOffset", 0)
                im = Image.open(io.BytesIO(self.data[start : start + view["byteLength"]]))
                size = list(im.size)
                im.thumbnail((1024, 1024))
                self.images[source] = size, np.asarray(im.convert("RGBA")) / 255
            except (LookupError, TypeError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                self.images[source] = None, None
        return self.images[source][1]

    def coordinates(self, prim, info):
        """Return the UVs that a texture slot uses, or None if they are missing."""
        moved = info.get("extensions", {}).get("KHR_texture_transform", {})
        channel = moved.get("texCoord", info.get("texCoord", 0))
        index = prim["attributes"].get(f"TEXCOORD_{channel}")
        if index is None:
            return None
        uv = self.read(index) * moved.get("scale", (1, 1))
        s, c = np.sin(moved.get("rotation", 0)), np.cos(moved.get("rotation", 0))
        return uv @ [[c, -s], [s, c]] + moved.get("offset", (0, 0))

    def sample(self, prim, info, corners, weights):
        image, uv = self.image(info), self.coordinates(prim, info)
        if image is None or uv is None:
            return np.ones((len(corners), 4))
        uv = (uv[corners - prim["first"]] * weights[..., None]).sum(1)
        sampler = self.doc["textures"][info["index"]].get("sampler")
        sampler = self.doc["samplers"][sampler] if sampler is not None else {}
        for axis, key in enumerate(("wrapS", "wrapT")):
            t = uv[:, axis]
            uv[:, axis] = {33071: t.clip(0, 1), 33648: 1 - abs(t % 2 - 1)}.get(sampler.get(key), t % 1)
        h, w = image.shape[:2]
        x, y = (uv * (w, h)).astype(int).clip(0, (w - 1, h - 1)).T
        return image[y, x]

    def color(self, prim, corners, weights):
        """Return linear base color with alpha at points inside triangles."""
        pbr = self.material(prim).get("pbrMetallicRoughness", {})
        rgba = np.tile(np.array(pbr.get("baseColorFactor", (1, 1, 1, 1)), float), (len(corners), 1))
        if "baseColorTexture" in pbr:
            texel = self.sample(prim, pbr["baseColorTexture"], corners, weights)
            rgba *= np.column_stack((linear(texel[:, :3]), texel[:, 3]))
        if "COLOR_0" in prim["attributes"]:
            tint = self.read(prim["attributes"]["COLOR_0"])[corners - prim["first"]]
            rgba[:, : tint.shape[2]] *= (tint * weights[..., None]).sum(1)
        return rgba


def linear(srgb):
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def encode(rgb):
    rgb = rgb.clip(0, 1)
    return np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)


# Checks


def wraps(points, corners):
    """Count how often a surface wraps around each point: 1 inside a solid, 0 outside.

    Add up the solid angle of each triangle as seen from the point (Van Oosterom and Strackee).
    """
    a, b, c = corners.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    offset = (a * normal).sum(1)
    ab, bc, ca = (((p - q) ** 2).sum(1) for p, q in ((a, b), (b, c), (c, a)))
    turns = np.empty(len(points))
    for some in np.array_split(np.arange(len(points)), len(points) * len(a) // 1_000_000 + 1):
        p = points[some]
        aa, bb, cc = (
            ((q * q).sum(1) - 2 * p @ q.T + (p * p).sum(1)[:, None]).clip(0) for q in (a, b, c)
        )
        x, y, z = np.sqrt(aa), np.sqrt(bb), np.sqrt(cc)
        below = x * y * z + ((aa + bb - ab) * z + (bb + cc - bc) * x + (cc + aa - ca) * y) / 2
        turns[some] = np.arctan2(offset - p @ normal.T, below).sum(1) / (2 * np.pi)
    return turns


def check_part(pos, faces, normal):
    """Count the faults in one part. Vertices at the same place count as one."""
    used, faces = np.unique(faces, return_inverse=True)
    pos, normal, raw = pos[used], normal[used], faces.reshape(-1, 3)
    size = np.linalg.norm(np.ptp(pos, axis=0))
    unique, ids = np.unique(pos, axis=0, return_inverse=True)
    near = cKDTree(unique).query_pairs(size * 1e-6, output_type="ndarray")
    if len(near):
        ids = link(*near.T, len(unique))[ids.ravel()]
    a, b, c = pos[raw.T]
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1) / 2
    faces = ids.ravel()[raw]
    solid = (area > size**2 * 1e-14) & (faces != np.roll(faces, 1, 1)).all(1)
    found = dict(empty_triangles=int((~solid).sum()))
    raw, faces, cross, area = raw[solid], faces[solid], cross[solid], area[solid]
    shell = np.full(len(solid), -1)
    if not len(faces):
        return dict(found, shells=0, closed=False), shell

    # Two triangles that agree cross their shared edge in opposite directions.
    start, end = faces.ravel(), np.roll(faces, -1, 1).ravel()
    count = len(unique)
    low, high = np.minimum(start, end), np.maximum(start, end)
    edges, which, uses = np.unique(low * count + high, return_inverse=True, return_counts=True)
    turns = np.bincount(which.ravel(), np.where(start < end, 1, -1), len(edges))
    open_ = edges[uses == 1]
    flipped = (uses == 2) & (turns != 0)
    found.update(
        open_edges=len(open_),
        open_loops=len(np.unique(link(open_ // count, open_ % count, count)[open_ // count])),
        flipped_edges=int(flipped.sum()),
        crowded_edges=int((uses > 2).sum()),
    )
    labels = link(low, high, count)
    names, shell[solid] = np.unique(labels[faces[:, 0]], return_inverse=True)

    # A closed shell with negative volume is inside out, unless it is a cavity in a solid.
    here, total = shell[solid], len(names)
    volume = np.bincount(here, ((a[solid] - pos[0]) * cross).sum(1) / 6, total)
    bad = np.isin(edges, edges[(uses != 2) | flipped])[which.ravel()]
    bad = np.bincount(np.repeat(here, 3), bad, total) > 0
    lo, hi = np.full((total, 3), np.inf), np.full((total, 3), -np.inf)
    corners = pos[raw]
    np.minimum.at(lo, here, corners.min(1))
    np.maximum.at(hi, here, corners.max(1))
    found["inside_out_shells"] = 0
    suspects = np.flatnonzero((volume < 0) & ~bad)
    corners -= pos[0]
    for i in suspects:
        mine = corners[here == i]
        around = np.flatnonzero(((lo <= lo[i]) & (hi >= hi[i])).all(1) & (np.arange(total) != i))
        # Probe an even pattern on its triangles, just inside the space it encloses.
        budget = np.clip(5e7 / (np.isin(here, around).sum() + 1) / len(suspects), 8, 2000)
        steps = int(np.clip((2 * budget / len(mine)) ** 0.5 - 1.5, 1, 20))
        u, v = np.mgrid[: steps + 1, : steps + 1].reshape(2, -1)
        weights = np.stack([u, v, steps - u - v], 1)[u + v <= steps] / steps
        inward = cross[here == i] / area[here == i, None] / 2
        probes = (0.999 * weights + 0.001 / 3) @ mine + 1e-6 * size * inward[:, None]
        probes = probes.reshape(-1, 3)
        count = int(min(budget, len(probes)))
        probes = probes[np.linspace(0, len(probes) - 1, count).astype(int)]
        turns = np.array([wraps(probes, corners[here == j]) for j in around]).reshape(-1, count)
        if turns.sum(0).min() > 0.5:
            # The cavity belongs to the smallest shell that encloses it.
            home = np.lexsort((abs(volume[around]), -turns.min(1).round()))[0]
            shell[shell == i] = around[home]
        else:
            found["inside_out_shells"] += 1
    against = (cross * normal[raw].sum(1)).sum(1) < 0
    found["reversed_normals"] = round(float(area[against].sum() / area.sum()), 4)
    closed = not (found["open_edges"] or found["crowded_edges"])
    return dict(found, shells=total, closed=closed), shell


def separate(scene, shell):
    """Find groups of shells that touch nothing else, by filling small cells with samples."""
    solid = shell >= 0
    faces, shell, part = scene.faces[solid], shell[solid], scene.part[solid]
    used, first = np.unique(faces, return_index=True)
    a, b, c = scene.pos[faces.T]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    total, size = area.sum(), np.linalg.norm(np.ptp(scene.pos[used], axis=0))
    cell = max(size / 200, (total / 5e5) ** 0.5)
    random = np.random.default_rng(0)
    amount = int(np.ceil(4 * total / cell**2))
    pick = np.searchsorted(area.cumsum(), random.random(amount) * total).clip(0, len(area) - 1)
    u, v = random.random((2, amount, 1))
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    points = np.vstack((a[pick] + u * (b - a)[pick] + v * (c - a)[pick], scene.pos[used]))
    owner = np.concatenate((shell[pick], shell[first // 3]))

    grid = ((points - points.min(0)) / cell).astype(np.int64) + 1
    shape = grid.max(0) + 2
    step = np.array([shape[1] * shape[2], shape[2], 1])
    cells, where = np.unique(grid @ step, return_inverse=True)
    shells = shell.max() + 1
    pairs = [(owner, where.ravel() + shells)]
    around = np.stack(np.meshgrid(*[(-1, 0, 1)] * 3, indexing="ij"), 3).reshape(-1, 3) @ step
    for offset in around[around > 0]:
        at = np.searchsorted(cells, cells + offset).clip(0, len(cells) - 1)
        hit = np.flatnonzero(cells[at] == cells + offset)
        pairs.append((hit + shells, at[hit] + shells))
    group = link(*np.concatenate(pairs, 1), shells + len(cells))[:shells]

    order = np.argsort(-np.bincount(group[shell], area), kind="stable")
    order = order[np.isin(order, group[shell])]
    found = []
    for g in order[1:]:
        entry = dict(parts=[scene.parts[i] for i in np.unique(part[group[shell] == g])][:8])
        if len(found) < 8:
            mine = group[owner] == g
            near, rest = points[mine], points[~mine]
            near_tree, rest_tree = cKDTree(near), cKDTree(rest)
            # Step from spread-out points to the closest partner and back until they settle.
            at = near[:: len(near) // 200 + 1]
            for _ in range(5):
                other = rest[rest_tree.query(at)[1]]
                gap, back = near_tree.query(other)
                at = near[back]
            entry["gap_m"] = float(f"{gap.min():.3g}")
            lo, hi = near.min(0), near.max(0)
            entry["center"] = np.round((lo + hi) / 2, 5).tolist()
        found.append(entry)
    return found


def report(scene):
    shell, shells, parts = np.full(len(scene.faces), -1), 0, []
    for i, name in enumerate(scene.parts):
        mine = scene.part == i
        if not mine.any():
            continue
        found, labels = check_part(scene.pos, scene.faces[mine], scene.normal)
        shell[mine] = np.where(labels < 0, -1, labels + shells)
        shells += found["shells"]
        corners = scene.pos[scene.faces[mine]].reshape(-1, 3)
        keep = {k: v for k, v in found.items() if v or k in ("shells", "closed")}
        parts.append(dict(
            name=name, triangles=int(mine.sum()),
            size_m=np.round(np.ptp(corners, axis=0), 6).tolist(),
            center=np.round((corners.min(0) + corners.max(0)) / 2, 6).tolist(), **keep,
        ))
    pieces = separate(scene, shell) if shells > 1 else []

    warnings, notes = [], scene.notes

    def say(where, names, text):
        names = list(dict.fromkeys(names))
        if names:
            more = f" and {len(names) - 8} more" if len(names) > 8 else ""
            where.append(f"{', '.join(names[:8])}{more}: {text}")

    def having(key, over=0):
        return [p["name"] for p in parts if p.get(key, 0) > over]

    say(warnings, having("inside_out_shells"), "inside out. Reverse the triangle winding.")
    say(warnings, having("flipped_edges"), "neighboring triangles face opposite ways.")
    say(warnings, having("reversed_normals", 0.01), "normals point against the faces, so lighting looks wrong.")
    bare, unread = [], set()
    for prim in scene.prims:
        for info in scene.textures(prim):
            if scene.coordinates(prim, info) is None:
                bare.append(scene.parts[prim["part"]])
            if scene.image(info) is None:
                unread.add(info["index"])
    say(warnings, bare, "textured, but without the UVs that the texture needs.")
    if pieces:
        names = [name for piece in pieces for name in piece["parts"]]
        say(warnings, names, "not touching anything else. Check that the gap is intended.")
    if unread:
        warnings.append(f"Textures {sorted(unread)} are missing, too large or in a format this script cannot read.")
    say(notes, having("open_edges"), "not closed. Expected for a sheet or an open shell. In a solid, this is a hole.")
    say(notes, having("crowded_edges"), "more than two triangles share an edge. Repair this before 3D printing.")
    say(notes, having("empty_triangles"), "some triangles have no area.")
    corners = scene.pos[scene.faces].reshape(-1, 3)
    lo, hi = corners.min(0), corners.max(0)
    if not 0.001 <= (hi - lo).max() <= 100:
        notes.append(f"The longest side is {length((hi - lo).max())}. glTF uses meters, so check the scale.")
    clips = []
    for clip in scene.doc.get("animations", []):
        ends = [scene.doc["accessors"][s["input"]].get("max", [0])[0] for s in clip["samplers"]]
        clips.append(dict(name=clip.get("name", ""), seconds=round(max(ends), 4)))
    if clips:
        notes.append("The views show the resting pose. Clips are listed and not played.")
    info = dict(
        warnings=warnings, notes=notes, size_m=np.round(hi - lo, 6).tolist(), min=np.round(lo, 6).tolist(), max=np.round(hi, 6).tolist(),
        triangles=len(scene.faces), materials=len(scene.doc.get("materials", [])),
        images=[size for size, _ in scene.images.values() if size], clips=clips,
        separate_pieces=pieces[:20], parts=parts[:40],
    )
    if len(parts) > 40:
        info["more_parts"] = len(parts) - 40
    return info


# Drawing


def raster(corners, n, visible=None):
    """Find the nearest triangle at each pixel, and its corner weights there."""
    nearest, depth, bary = np.full(n * n, -1), np.full(n * n, -np.inf), np.zeros((n * n, 3))
    x, y, z = corners.transpose(2, 0, 1)
    top = np.ceil(y.min(1) - 0.5).clip(0, n).astype(int)
    rows = (np.floor(y.max(1) - 0.5).clip(-1, n - 1).astype(int) - top + 1).clip(0)
    doubled = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    rows[doubled == 0] = 0
    work = (rows * (np.ptp(x, axis=1) + 1)).cumsum()
    for some in np.split(np.arange(len(x)), np.flatnonzero(np.diff(work // 2e6)) + 1):
        tri = np.repeat(some, rows[some])
        if not len(tri):
            continue
        row = np.arange(len(tri)) - np.repeat(rows[some].cumsum() - rows[some], rows[some]) + top[tri]
        # Clip each pixel row against the three edges.
        lo, hi, sign = np.zeros(len(tri)), np.full(len(tri), float(n)), np.sign(doubled[tri])
        for i, j in ((0, 1), (1, 2), (2, 0)):
            rise = (y[tri, j] - y[tri, i]) * sign
            with np.errstate(divide="ignore", invalid="ignore"):
                cut = x[tri, i] + (x[tri, j] - x[tri, i]) * sign * (row + 0.5 - y[tri, i]) / rise
            hi = np.where(rise > 0, np.minimum(hi, cut), hi)
            lo = np.where(rise < 0, np.maximum(lo, cut), lo)
        left = np.ceil(lo.clip(0, n) - 0.5).astype(int)
        spans = (np.floor(hi.clip(0, n) - 0.5).astype(int) - left + 1).clip(0)
        column = np.arange(spans.sum()) - np.repeat(spans.cumsum() - spans, spans) + np.repeat(left, spans)
        tri, row = np.repeat(tri, spans), np.repeat(row, spans)
        px, py = column + 0.5, row + 0.5
        w = np.empty((len(tri), 3))
        for k, i, j in ((1, 2, 0), (2, 0, 1)):
            w[:, k] = (x[tri, j] - x[tri, i]) * (py - y[tri, i]) - (y[tri, j] - y[tri, i]) * (px - x[tri, i])
        w[:, 1:] /= doubled[tri, None]
        w[:, 0] = 1 - w[:, 1] - w[:, 2]
        if visible is not None:
            keep = visible(tri, w)
            tri, row, column, w = tri[keep], row[keep], column[keep], w[keep]
        at, near = row * n + column, (w * z[tri]).sum(1)
        order = np.argsort(near, kind="stable")  # The nearest is written last.
        order = order[near[order] > depth[at[order]]]
        at = at[order]
        nearest[at], depth[at], bary[at] = tri[order], near[order], w[order]
    return nearest, depth, bary


def see_through(scene, prim):
    """Tell glass and faded materials from those only marked as blended."""
    material = scene.material(prim)
    if material.get("extensions", {}).get("KHR_materials_transmission", {}).get("transmissionFactor", 0) > 0:
        return True
    if material.get("alphaMode") != "BLEND":
        return False
    pbr = material.get("pbrMetallicRoughness", {})
    image = scene.image(pbr["baseColorTexture"]) if "baseColorTexture" in pbr else None
    tint = scene.read(prim["attributes"]["COLOR_0"]) if "COLOR_0" in prim["attributes"] else None
    return (
        pbr.get("baseColorFactor", (1, 1, 1, 1))[3] < 0.99
        or image is not None and image[..., 3].min() < 0.99
        or tint is not None and tint.shape[1] == 4 and tint[:, 3].min() < 0.99
    )


def axes(toward, up):
    """Return the right, up and toward directions of a view."""
    right = np.cross(up, toward)
    basis = np.array([right, np.cross(toward, right), toward])
    return basis / np.linalg.norm(basis, axis=1, keepdims=True)


def draw(scene, basis, center, scale, n):
    """Draw one parallel view and return linear RGB."""
    toward = basis[2]
    flat = (scene.pos - center) @ basis.T
    flat = flat * (scale, -scale, 1) + (n / 2, n / 2, 0)
    a, b, c = scene.pos[scene.faces.T]
    facing = np.cross(b - a, c - a)
    facing /= np.linalg.norm(facing, axis=1, keepdims=True).clip(1e-30)
    glass = np.array([see_through(scene, p) for p in scene.prims])[scene.prim]
    light = np.array([-0.35, 0.5, 0.8]) / np.linalg.norm([-0.35, 0.5, 0.8]) @ basis

    def each(tri):
        """Yield the material group and pixel rows for each primitive in view."""
        owner = scene.prim[tri]
        for i in np.unique(owner):
            yield scene.prims[i], np.flatnonzero(owner == i)

    def cutout(tri, w):
        keep = np.ones(len(tri), bool)
        for prim, at in each(tri):
            material = scene.material(prim)
            if material.get("alphaMode") == "MASK":
                alpha = scene.color(prim, scene.faces[tri[at]], w[at])[:, 3]
                keep[at] = alpha >= material.get("alphaCutoff", 0.5)
        return keep

    def shade(tri, w):
        out = np.empty((len(tri), 4))
        for prim, at in each(tri):
            material, corners, weights = scene.material(prim), scene.faces[tri[at]], w[at]
            rgba = scene.color(prim, corners, weights)
            face = facing[tri[at]]
            normal = (scene.normal[corners] * weights[..., None]).sum(1)
            size = np.linalg.norm(normal, axis=1, keepdims=True)
            normal = np.where(size > 1e-6, normal / size.clip(1e-6), face)
            back = face @ toward < 0
            normal[back] *= -1
            glow = np.array(material.get("emissiveFactor", (0, 0, 0)), float)
            if glow.any() and "emissiveTexture" in material:
                texel = scene.sample(prim, material["emissiveTexture"], corners, weights)
                glow = glow * linear(texel[:, :3])
            level = 0.22 + 0.78 * (normal @ light).clip(0)
            # A faint sheen keeps the form of black parts readable.
            rgb = (0.96 * rgba[:, :3] + 0.04) * level[:, None] + glow
            if not material.get("doubleSided"):
                scene.backs |= bool(back.any())
                rgb[back] = BACK_FACE
                rgba[back, 3] = 1
            if material.get("extensions", {}).get("KHR_materials_transmission"):
                rgba[:, 3] = np.where(back, rgba[:, 3], 0.35)
            out[at] = np.column_stack((rgb, rgba[:, 3]))
        return out

    image, depth = np.tile(GROUND, (n * n, 1)), np.full(n * n, -np.inf)
    for clear in (False, True):
        some = np.flatnonzero(glass == clear)
        if not len(some):
            continue
        masked = not clear and any(scene.material(p).get("alphaMode") == "MASK" for p in scene.prims)
        test = (lambda tri, w: cutout(some[tri], w)) if masked else None
        tri, near, w = raster(flat[scene.faces[some]], n, test)
        at = np.flatnonzero((tri >= 0) & (near > depth))
        rgba = shade(some[tri[at]], w[at])
        alpha = rgba[:, 3:] if clear else 1
        image[at] = rgba[:, :3] * alpha + image[at] * (1 - alpha)
        depth[at] = near[at]
    return image.reshape(n, n, 3)


def sheet(scene, size):
    """Lay out the four views at one shared scale."""
    corners = scene.pos[np.unique(scene.faces)]
    center = (corners.min(0) + corners.max(0)) / 2
    bases = [axes(toward, up) for _, toward, up in VIEWS]
    spans = [np.ptp(corners @ basis[:2].T, axis=0) for basis in bases]
    detail = 2
    scale = 0.88 * size * detail / max(np.max(spans), 1e-12)
    bar = max(16, size // 16)
    try:
        font = ImageFont.load_default(bar * 0.62)
    except TypeError:  # Pillow before 10.1 has one size.
        font = ImageFont.load_default()
    page = Image.new("RGB", (2 * size, 2 * (size + bar)), (24, 25, 28))
    pen = ImageDraw.Draw(page)
    for i, ((label, *_), basis, sides) in enumerate(zip(VIEWS, bases, spans)):
        x, y = i % 2 * size, i // 2 * (size + bar)
        image = draw(scene, basis, center, scale, size * detail)
        image = image.reshape(size, detail, size, detail, 3).mean((1, 3))
        page.paste(Image.fromarray(np.rint(encode(image) * 255).astype("uint8")), (x, y + bar))
        label = label.format(*map(length, sides))
        pen.text((x + bar // 3, y + bar // 6), label, (235, 236, 240), font)
    pen.line((size, 0, size, page.height), (24, 25, 28), 2)
    return page


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="Self-contained .glb file")
    p.add_argument("output", type=Path, help="New .png file for the four views")
    p.add_argument("--size", type=int, default=512, help="Pixels per view, 128..2048")
    a = p.parse_args()
    if a.output.suffix.lower() != ".png" or a.output.exists() or a.output.is_symlink():
        p.error("Choose a fresh .png path")
    if not 128 <= a.size <= 2048:
        p.error("Use 128..2048 pixels per view")
    try:
        scene = Scene(a.input)
        info = report(scene)
        page = sheet(scene, a.size)
        if scene.backs:
            info["notes"].append("Pink marks the backs of single-sided faces. Viewers hide them, so they look like holes.")
        with new_file(a.output) as f:
            page.save(f, "PNG")
    except (OSError, ValueError, LookupError, struct.error) as exc:
        p.error(str(exc))
    # One line for each entry keeps long part lists short.
    print("{" + ",\n ".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in info.items()) + "}")


if __name__ == "__main__":
    main()
