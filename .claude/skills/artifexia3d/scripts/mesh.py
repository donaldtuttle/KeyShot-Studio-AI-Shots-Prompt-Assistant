"""Indexed meshes, self-contained glTF binary and geometry-only OBJ."""

import io, json, struct
import numpy as np
from PIL import Image
import recipe
from files import new_file


def grid(x, y, z):
    rows, cols = z.shape
    i = np.arange(rows * cols).reshape(rows, cols)[:-1, :-1].ravel()
    faces = np.vstack(
        [
            np.stack([i, i + cols, i + 1], 1),
            np.stack([i + 1, i + cols, i + cols + 1], 1),
        ]
    )
    uv = np.stack(np.meshgrid(np.linspace(0, 1, cols), np.linspace(0, 1, rows)), 2)
    return np.stack([x, y, z], 2).reshape(-1, 3), faces, uv.reshape(-1, 2)


def swatch(maps, relief, width, steps):
    w, h = maps["height"].size
    size = tuple(max(2, round(n * steps / max(w, h)) + 1) for n in (w, h))
    z = np.asarray(maps["height"].resize(size, Image.Resampling.BILINEAR)) / 255
    x, y = np.meshgrid(np.linspace(-0.5, 0.5, size[0]), np.linspace(0.5, -0.5, size[1]))
    return grid(x * width, y * width * h / w, (z - 0.5) * relief)


def export(path, mesh, maps=None, vertex=False, extensions=(), up=2, step=None):
    """Write a mesh. Default vertex colors follow the height on axis `up`.

    `step` describes the run that made it. A GLB keeps it for remake.py.
    """
    pos, faces, uv = mesh
    if not np.isfinite(pos).all():
        raise ValueError("Invalid geometry")
    if path.suffix.lower() == ".obj":
        with new_file(path, "x") as f:
            for p in pos:
                print("v", *p, file=f)
            for u, v in uv:
                print("vt", u, 1 - v, file=f)
            for face in faces + 1:
                print("f", *(f"{i}/{i}" for i in face), file=f)
        return
    if path.suffix.lower() != ".glb":
        raise ValueError("Choose .glb or .obj")
    m = {
        "doubleSided": True,
        "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.55},
    }
    attrs = {}
    prim = {"attributes": attrs, "material": 0}
    doc = dict(
        asset={"version": "2.0", "generator": "ArtIfexia3D"},
        scene=0,
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        meshes=[{"primitives": [prim]}],
        materials=[m],
        accessors=[],
        bufferViews=[],
    )
    data = bytearray()

    def view(b):
        data.extend(bytes(-len(data) % 4))
        doc["bufferViews"].append(
            dict(buffer=0, byteOffset=len(data), byteLength=len(b))
        )
        data.extend(b)
        return len(doc["bufferViews"]) - 1

    def acc(a, kind):
        scalar = kind == "SCALAR"
        a = np.asarray(a, dtype="<u4" if scalar else "<f4")
        info = dict(
            bufferView=view(a.tobytes()),
            componentType=5125 if scalar else 5126,
            count=len(a),
            type=kind,
            min=a.min(0).reshape(-1).tolist(),
            max=a.max(0).reshape(-1).tolist(),
        )
        doc["bufferViews"][-1]["target"] = 34963 if scalar else 34962
        doc["accessors"].append(info)
        return len(doc["accessors"]) - 1

    def tex(im):
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        n = len(doc.setdefault("images", []))
        doc["images"].append(
            dict(bufferView=view(buf.getvalue()), mimeType="image/png")
        )
        doc.setdefault("textures", []).append(dict(source=n))
        return {"index": n}

    def ext(key, values):
        name = "KHR_materials_" + key
        doc.setdefault("extensionsUsed", []).append(name)
        m.setdefault("extensions", {})[name] = values

    a, b, c = pos[faces.T]
    n = np.zeros_like(pos, dtype=float)
    cross = np.cross(b - a, c - a)
    for idx in faces.T:
        np.add.at(n, idx, cross)
    length = np.linalg.norm(n, axis=1, keepdims=True)
    if np.any(length <= 1e-12 * length.max()):
        raise ValueError("Degenerate surface")
    n /= length
    attrs["POSITION"] = acc(pos, "VEC3")
    attrs["NORMAL"] = acc(n, "VEC3")
    prim["indices"] = acc(faces.ravel(), "SCALAR")
    if vertex or maps is None:
        if maps:
            im = maps["base_color"]
            x, y = np.rint(uv * (np.array(im.size) - 1)).astype(int).T
            rgb = np.asarray(im)[y, x] / 255
            color = np.where(
                rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4
            )
            if "opacity" in maps:
                color = np.column_stack(
                    (color, np.asarray(maps["opacity"])[y, x] / 255)
                )
                m["alphaMode"] = "BLEND"
        else:
            level = pos[:, up]
            t = (level - level.min()) / max(np.ptp(level), 1e-9)
            color = np.column_stack((0.06 + 0.78 * t, 0.22 + 0.4 * t, 0.55 - 0.39 * t))
        attrs["COLOR_0"] = acc(color, "VEC" + str(color.shape[1]))
    else:
        attrs["TEXCOORD_0"] = acc(uv, "VEC2")
        tangent = np.array([1.0, 0, 0]) - n * n[:, 0:1]
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        # Swatch green points image-up (+Y), so B = cross(N, T) needs w = +1.
        attrs["TANGENT"] = acc(np.column_stack((tangent, np.ones(len(n)))), "VEC4")
        base = maps["base_color"].copy()
        if "opacity" in maps:
            base.putalpha(maps["opacity"])
            m["alphaMode"] = "BLEND"
        orm = tex(maps["orm"])
        m.update(
            pbrMetallicRoughness=dict(
                baseColorTexture=tex(base), metallicRoughnessTexture=orm
            ),
            normalTexture=tex(maps["normal"]),
            occlusionTexture=orm,
        )
        if "coat" in extensions:
            ext(
                "clearcoat",
                dict(
                    clearcoatFactor=1.0,
                    clearcoatTexture=tex(maps["clearcoat"]),
                    clearcoatRoughnessFactor=1.0,
                    clearcoatRoughnessTexture=tex(maps["coat_roughness"]),
                ),
            )
        if "sheen" in extensions:
            ext(
                "sheen",
                dict(
                    sheenColorFactor=[1, 1, 1],
                    sheenColorTexture=tex(maps["sheen"]),
                    sheenRoughnessFactor=0.6,
                ),
            )
        if "aniso" in extensions:
            mask = maps["anisotropic"]
            ext(
                "anisotropy",
                dict(
                    anisotropyStrength=1.0,
                    anisotropyTexture=tex(
                        Image.merge(
                            "RGB",
                            (
                                Image.new("L", mask.size, 255),
                                Image.new("L", mask.size, 128),
                                mask,
                            ),
                        )
                    ),
                ),
            )
        if "emission" in extensions:
            m.update(
                emissiveFactor=[1, 1, 1], emissiveTexture=tex(maps["emission_color"])
            )
    data.extend(bytes(-len(data) % 4))
    doc["buffers"] = [{"byteLength": len(data)}]
    if step:
        recipe.stamp(doc, data, [step])
    raw = json.dumps(doc, allow_nan=False).encode()
    raw += b" " * (-len(raw) % 4)
    with new_file(path) as f:
        f.write(
            struct.pack(
                "<4s4I", b"glTF", 2, 28 + len(raw) + len(data), len(raw), 0x4E4F534A
            )
        )
        f.write(raw + struct.pack("<I4s", len(data), b"BIN\0") + data)
