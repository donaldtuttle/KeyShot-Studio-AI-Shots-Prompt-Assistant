"""Shared glTF 2.0 geometry, animation and command helpers for the product tools."""

import argparse
import json
import math
import struct
from pathlib import Path

import numpy as np

import recipe
from inspect_glb import Scene, PACKED
from turntable import read_glb, write_glb


def empty_scene():
    return {
        "asset": {"version": "2.0", "generator": "ArtIfexia3D"},
        "scene": 0,
        "scenes": [{"nodes": []}],
        "nodes": [],
    }, bytearray()


def load(path):
    doc, data = read_glb(Path(path))
    if len(doc["buffers"]) != 1 or any("uri" in i for i in doc.get("images", [])):
        raise ValueError("Use a self-contained GLB")
    if any(x in PACKED for x in doc.get("extensionsUsed", []) + doc.get("extensionsRequired", [])):
        raise ValueError("Export without Draco or meshopt first")
    length = doc["buffers"][0]["byteLength"]
    if length < 0 or length > len(data):
        raise ValueError("Invalid GLB buffer length")
    return doc, data


def save(doc, data, path, steps=None):
    data.extend(bytes(-len(data) % 4))
    doc.setdefault("buffers", [{}])[0]["byteLength"] = len(data)
    warnings = recipe.stamp(doc, data, steps) if steps else []
    write_glb(path, doc, data)
    return warnings


class Reader:
    """Reuse the inspector's interleaved, sparse and normalized accessor handling."""

    view, read = Scene.view, Scene.read

    def __init__(self, doc, data):
        self.doc, self.data = doc, data


def accessor(doc, data, index):
    a = Reader(doc, data).read(index)
    return a.ravel() if doc["accessors"][index]["type"] == "SCALAR" else a


def store(doc, data, values, kind, *, indices=False, target=None, limits=False):
    arr = np.asarray(values, dtype="<u4" if indices else "<f4")
    if not len(arr) or not np.isfinite(arr).all():
        raise ValueError("GLB arrays must contain finite values")
    data.extend(bytes(-len(data) % 4))
    view = dict(buffer=0, byteOffset=len(data), byteLength=arr.nbytes)
    if target:
        view["target"] = target
    data.extend(arr.tobytes())
    views = doc.setdefault("bufferViews", [])
    views.append(view)
    a = dict(
        bufferView=len(views) - 1,
        componentType=5125 if indices else 5126,
        count=len(arr),
        type=kind,
    )
    if limits:
        a.update(min=np.atleast_1d(arr.min(0)).tolist(), max=np.atleast_1d(arr.max(0)).tolist())
    acc = doc.setdefault("accessors", [])
    acc.append(a)
    return len(acc) - 1


def root(doc, node):
    nodes = doc.setdefault("nodes", [])
    nodes.append(node)
    doc["scenes"][doc.get("scene", 0)].setdefault("nodes", []).append(len(nodes) - 1)
    return len(nodes) - 1


def add_mesh(doc, data, name, positions, normals, uv, faces, color, metallic=0.0, roughness=0.35):
    rgb = list(map(float, color))
    if len(rgb) == 3:
        rgb.append(1.0)
    if len(rgb) != 4 or not all(0 <= n <= 1 for n in [*rgb, metallic, roughness]):
        raise ValueError("Use linear colors, metallic and roughness between 0 and 1")
    p, n, tex = map(np.asarray, (positions, normals, uv))
    idx = np.asarray(faces).ravel()
    if (
        p.shape != (len(p), 3)
        or n.shape != p.shape
        or tex.shape != (len(p), 2)
        or not len(idx)
        or len(idx) % 3
        or idx.min() < 0
        or idx.max() >= len(p)
    ):
        raise ValueError("Invalid geometry for " + name)
    mats = doc.setdefault("materials", [])
    mats.append(
        dict(
            name=name,
            pbrMetallicRoughness=dict(
                baseColorFactor=rgb, metallicFactor=metallic, roughnessFactor=roughness
            ),
        )
    )
    attrs = dict(
        POSITION=store(doc, data, p, "VEC3", target=34962, limits=True),
        NORMAL=store(doc, data, n, "VEC3", target=34962),
        TEXCOORD_0=store(doc, data, tex, "VEC2", target=34962),
    )
    primitive = dict(
        attributes=attrs,
        material=len(mats) - 1,
        indices=store(doc, data, idx, "SCALAR", indices=True, target=34963),
    )
    meshes = doc.setdefault("meshes", [])
    meshes.append(dict(name=name, primitives=[primitive]))
    return root(doc, dict(name=name, mesh=len(meshes) - 1))


def add_track(doc, data, clip, node, path, times, values):
    t, v = np.asarray(times, dtype="<f4"), np.asarray(values, dtype="<f4")
    if t.ndim != 1 or len(t) < 2 or t[0] < 0 or (np.diff(t) <= 0).any():
        raise ValueError("Expected increasing nonnegative key times")
    k = 4 if path == "rotation" else 3
    if v.shape != (len(t), k) or path not in ("translation", "rotation", "scale"):
        raise ValueError("Invalid animation channel")
    if k == 4:
        lengths = np.linalg.norm(v, axis=1)
        if np.any(lengths < 1e-8):
            raise ValueError("Zero quaternion")
        v = v / lengths[:, None]
        v[1:] *= np.cumprod(np.where((v[1:] * v[:-1]).sum(1) < 0, -1.0, 1.0))[:, None]
    samplers = clip.setdefault("samplers", [])
    samplers.append(
        dict(
            input=store(doc, data, t, "SCALAR", limits=True),
            output=store(doc, data, v, "VEC" + str(k)),
            interpolation="LINEAR",
        )
    )
    clip.setdefault("channels", []).append(
        dict(sampler=len(samplers) - 1, target=dict(node=int(node), path=path))
    )


def parents(doc):
    mapping = {}
    for i, n in enumerate(doc["nodes"]):
        for j in n.get("children", []):
            if j in mapping:
                raise ValueError("Node with multiple parents")
            mapping[j] = i
    return mapping


def active(doc, index=None):
    stack = [index] if index is not None else list(doc["scenes"][doc.get("scene", 0)]["nodes"])
    visited = set()
    while stack:
        i = stack.pop()
        if i in visited or i < 0 or i >= len(doc["nodes"]):
            raise ValueError("Invalid scene hierarchy")
        visited.add(i)
        yield i
        stack.extend(doc["nodes"][i].get("children", []))


def resolve(doc, name):
    found = [
        i for i in active(doc) if doc["nodes"][i].get("name", "").casefold() == name.casefold()
    ]
    if not name or len(found) != 1:
        raise ValueError(f"Expected one active node named {name!r}, found {len(found)}")
    return found[0]


def world_matrix(doc, index):
    par, result, seen = parents(doc), np.eye(4), set()
    while index is not None:
        if index in seen:
            raise ValueError("Cycle in nodes")
        seen.add(index)
        result = Scene.local(doc["nodes"][index]) @ result
        index = par.get(index)
    return result


def bounds(doc, data, index=None):
    low, high = np.full(3, np.inf), np.full(3, -np.inf)
    for i in active(doc, index):
        node = doc["nodes"][i]
        if "mesh" not in node:
            continue
        if "skin" in node or "EXT_mesh_gpu_instancing" in node.get("extensions", {}):
            raise ValueError("Bake skinning and instances before measuring the assembly")
        mat = world_matrix(doc, i)
        mesh = doc["meshes"][node["mesh"]]
        for prim in mesh["primitives"]:
            p = accessor(doc, data, prim["attributes"]["POSITION"]).astype(float)
            for w, target in zip(
                node.get("weights", mesh.get("weights", [])), prim.get("targets", [])
            ):
                if w and "POSITION" in target:
                    p += w * accessor(doc, data, target["POSITION"])
            if "indices" in prim:
                p = p[np.unique(accessor(doc, data, prim["indices"]))]
            p = p @ mat[:3, :3].T + mat[:3, 3]
            low, high = np.minimum(low, p.min(0)), np.maximum(high, p.max(0))
    if not np.isfinite([low, high]).all():
        raise ValueError("No measurable mesh")
    return low, high


def check_settings(defaults, settings):
    if not isinstance(settings, dict) or set(settings) - set(defaults):
        raise ValueError("Unknown setting")
    for k, default in defaults.items():
        v = settings[k]
        if isinstance(default, float):
            if type(v) not in (float, int) or not math.isfinite(v):
                raise ValueError("Use a finite number for " + k)
        elif type(v) is not type(default):
            raise ValueError("Incorrect type for " + k)


def json_object(text):
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Use a JSON object")
    return value


def add_options(p, defaults, notes, choices=None, reads=True):
    """Add a tool's options. Each note also explains the setting to users of remake.py."""
    if reads:
        p.add_argument("input", type=Path, help="Self-contained GLB")
    p.add_argument("output", type=Path, help="New .glb path")
    for name, value in defaults.items():
        p.add_argument(
            "--" + name.replace("_", "-"),
            default=value,
            type=json_object if isinstance(value, dict) else type(value),
            choices=(choices or {}).get(name),
            help=notes[name],
        )


def run(script, options, apply, uses, argv=None, listen=None):
    """Run a tool as a command and store its settings in the result.

    `uses` returns the names of the settings that matter. `listen` replaces the path of
    another input with its content, and describes that input for the recipe.
    """
    p = argparse.ArgumentParser(description=apply.__doc__)
    options(p)
    a = p.parse_args(argv)
    if a.output.suffix.lower() != ".glb" or a.output.exists() or a.output.is_symlink():
        p.error("Choose a fresh .glb path")
    settings = {k: v for k, v in vars(a).items() if k not in ("input", "output")}
    try:
        inputs = listen(settings) if listen else {}
        step = recipe.step(script, p, a, uses(settings), **inputs)
        if hasattr(a, "input"):
            doc, data = load(a.input)
            steps = recipe.follow(a.input, doc, data, step)
        else:
            (doc, data), steps = empty_scene(), [step]
        apply(doc, data, settings)
        warnings = save(doc, data, a.output, steps)
    except (
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        OverflowError,
        OSError,
        struct.error,
        np.linalg.LinAlgError,
    ) as exc:
        p.error(str(exc))
    except MemoryError:
        p.error("Not enough memory for this input")
    info = dict(output=str(a.output), steps=[s["script"] for s in steps])
    print(json.dumps({**info, "warnings": warnings} if warnings else info))
