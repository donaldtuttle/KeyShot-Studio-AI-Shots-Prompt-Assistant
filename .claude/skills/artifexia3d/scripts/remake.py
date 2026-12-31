"""Rebuild a GLB from the recipe stored inside it, changing only the settings you name.

Leave out the output to list the settings. A recipe comes from a file, so treat it as data. It
can pick a script below and fill in that script's options. It can never supply a file path.
"""

import argparse
import io
import json
import re
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

import assemble
import audio_motion
import flythrough
import maps
import motion
import ocean
import product
import product_lighting
import recipe
import studio
import turntable
from files import new_file

MODULES = dict(
    studio=studio,
    ocean=ocean,
    maps=maps,
    product=product,
    turntable=turntable,
    assemble=assemble,
    product_lighting=product_lighting,
    motion=motion,
    audio_motion=audio_motion,
    flythrough=flythrough,
)
# Files that each script reads. Only the person running this can supply them, apart from copies
# inside the GLB. A script with an "input" can also continue the step before it.
INPUTS = dict(
    studio=["wav"],
    ocean=[],
    maps=["source", "height", "metal_mask"],
    product=[],
    turntable=["input"],
    assemble=["input"],
    product_lighting=["input"],
    motion=["input"],
    audio_motion=["input", "wav"],
    flythrough=["input"],
)
OUTPUTS = ["output", "out"]


def options(script):
    """Return a script's options by name, without those that hold a path."""
    p = argparse.ArgumentParser(add_help=False)
    MODULES[script].options(p)
    skip = INPUTS[script] + OUTPUTS
    return {x.dest: x for x in p._actions if x.dest not in skip}


def reads(position, script):
    """Name the files that a step needs from outside."""
    return [name for name in INPUTS[script] if name != "input" or position == 0]


def read_recipe(doc):
    """Return the version and steps, or explain what is wrong with them."""
    stored = recipe.read(doc)
    if not stored:
        raise ValueError(
            "This GLB has no ArtIfexia3D recipe. Only files made with version 1.3.0 or later have one"
        )
    steps, clean = stored.get("steps"), []
    if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        raise ValueError("The recipe is damaged")
    for s in steps:
        script = s.get("script") if isinstance(s, dict) else None
        if script not in [x for x in MODULES if not clean or "input" in INPUTS[x]]:
            raise ValueError("The recipe names an unknown script")
        settings, inputs = s.get("settings"), s.get("inputs", {})
        if not isinstance(settings, dict) or not isinstance(inputs, dict):
            raise ValueError("The recipe is damaged")
        if not options(script).keys() >= settings.keys():
            raise ValueError(f"The recipe has an unknown setting for {script}")
        if not set(reads(len(clean), script)) >= inputs.keys():
            raise ValueError(f"The recipe has an unknown input for {script}")
        files = {}
        for name, info in inputs.items():
            info = info if isinstance(info, dict) else {}
            # File names are printed, so accept only what looks like one.
            title = info.get("name")
            ok = isinstance(title, str) and re.fullmatch(r"\w[\w .()+,&@-]{0,99}", title)
            files[name] = {**info, "name": title if ok else None, "sha256": info.get("sha256")}
        command(script, settings, dict.fromkeys(INPUTS[script] + OUTPUTS, "x"), check=True)
        clean.append(dict(script=script, settings=settings, inputs=files))
    made = re.fullmatch(r"[\d.]{1,20}", str(stored.get("version")))
    return made[0] if made else "unknown", clean


def command(script, settings, files, check=False):
    """Return the arguments for a run. No value can turn into another option."""

    def text(x, joined=False):
        if isinstance(x, bool) or not isinstance(x, (int, float, str)):
            raise ValueError(f"The recipe has a damaged setting for {script}")
        # Only --flag=value is safe for text that starts like an option.
        if isinstance(x, str) and x.startswith("-") and not joined:
            raise ValueError(f"The recipe has a damaged setting for {script}")
        # argparse mistakes -1e-05 for an option, so write every digit.
        return f"{Decimal(repr(x)):f}" if isinstance(x, float) else str(x)

    p = argparse.ArgumentParser(add_help=False)
    MODULES[script].options(p)
    first, rest = [], []
    for x in p._actions:
        value = files.get(x.dest) if x.dest in INPUTS[script] + OUTPUTS else settings.get(x.dest)
        if not x.option_strings:
            first.append(str(value) if x.dest in files else text(value))
        elif x.nargs == 0:
            if value not in (None, True, False):
                raise ValueError(f"The recipe has a damaged setting for {script}")
            rest += [x.option_strings[-1]] * bool(value)
        elif x.dest in files and value is not None and not check:
            rest.append(f"{x.option_strings[-1]}={value}")
        elif x.dest not in files and value is not None:
            flag = x.option_strings[-1]
            if isinstance(value, list):
                rest += [flag, *map(text, value)]
            elif isinstance(value, dict) and isinstance(x.default, dict):
                rest.append(f"{flag}={json.dumps(value)}")
            else:
                rest.append(f"{flag}={text(value, joined=True)}")
    args = first + rest
    if check:
        quietly(script, p.parse_args, args)
    return args


def quietly(script, call, args):
    """Run a command inside this process and turn its usage error into an exception."""
    errors = io.StringIO()
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(errors):
            call(args)
    except SystemExit:
        message = errors.getvalue().split("error: ", 1)[-1].strip()
        raise ValueError(f"{script}: {message}") from None


def labels(steps):
    """Name each step after its script, or by number if a script appears twice."""
    names = [s["script"] for s in steps]
    return [n if names.count(n) == 1 else str(i) for i, n in enumerate(names, 1)]


def parse(name, text, kind, many=False):
    try:
        parts = re.split(r"[,\s]+", text) if many else [text]
        parts = [kind(x) if kind else x for x in parts]
    except ValueError:
        raise ValueError(f"{name} cannot be {text!r}") from None
    return parts if many else parts[0]


def change_part(parts, path, text):
    """Change one setting of one part, named by the end of parts.Handle.height_mm."""
    part, key = ".".join(path[:-1]), path[-1].replace("-", "_")
    if part not in parts:
        raise ValueError(f"There is no part named {part or key}. Choose from {', '.join(parts)}")
    if key not in assemble.PART:
        raise ValueError(f"There is no setting named {key}. Choose from {', '.join(assemble.PART)}")
    known = assemble.PART[key]
    many = isinstance(known, list)
    value = parse(key, text, float if many else type(known), many)
    return {**parts, part: {**parts[part], key: value}}


def change(steps, text):
    """Apply one name=value to the matching step. Return its position and name."""
    name, equals, value = text.partition("=")
    if not equals:
        raise ValueError("Use --set name=value")
    first, *rest = [x.strip() for x in name.split(".")]
    where = first.replace("-", "_")
    if rest and (where in MODULES or where.isdecimal()):
        first, *rest = rest
    else:
        where = ""
    name, inner = first.replace("-", "_"), rest
    found = [
        i for i, s in enumerate(steps)
        if where in ("", s["script"], str(i + 1))
        and name in options(s["script"])
        and (not inner or isinstance(options(s["script"])[name].default, dict))
    ]
    if not found:
        name = ".".join([name, *inner])
        known = [f"{n}.{k}" for n, s in zip(labels(steps), steps) for k in s["settings"]]
        hint = "Use --input for files" if any(name in x for x in INPUTS.values()) else ""
        raise ValueError(
            f"There is no setting named {name}. {hint or 'Choose from ' + ', '.join(known)}"
        )
    if len(found) > 1:
        choices = " or ".join(f"{labels(steps)[i]}.{name}" for i in found)
        raise ValueError(f"More than one step has {name}. Use {choices}")
    x = options(steps[found[0]]["script"])[name]
    value = value.strip()
    if inner:
        value = change_part(steps[found[0]]["settings"][name], inner, value)
    elif x.nargs == 0:
        if value.lower() not in ("true", "false"):
            raise ValueError(f"{name} is true or false")
        value = value.lower() == "true"
    elif value.lower() == "none" and x.option_strings and x.default is None:
        value = None
    else:
        value = parse(name, value, x.type, bool(x.nargs))
    steps[found[0]]["settings"][name] = value
    return found[0], name


def embedded_photo(doc, data, expected):
    """Return the swatch photo stored in the GLB, if it is still the original."""
    try:
        material = doc["materials"][0]["pbrMetallicRoughness"]
        image = doc["images"][doc["textures"][material["baseColorTexture"]["index"]]["source"]]
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        raw = bytes(data[start : start + view["byteLength"]])
        with Image.open(io.BytesIO(raw)) as im:
            same = recipe.note("photo", recipe.pixels(im.convert("RGBA")))["sha256"] == expected
        return raw if same else None
    except (LookupError, TypeError, ValueError, OSError, Image.DecompressionBombError):
        return None


def embedded_model(data, info):
    """Return the imported GLB that the first step started from, if it is intact."""
    scene, length = info.get("scene"), info.get("length")
    if not isinstance(scene, dict) or type(length) is not int or not 0 <= length <= len(data):
        return None
    same = recipe.digest(scene, data[:length]) == info["sha256"]
    return turntable.pack(scene, data[:length]) if same else None


def embedded_sound(info):
    """Return the movement measured from a recording, if it is intact."""
    raw = audio_motion.pack(info.get("envelopes"))
    return raw if recipe.note("sound", raw)["sha256"] == info["sha256"] else None


def embedded_files(doc, data, steps):
    """Return the inputs that the GLB still holds, by step and name."""
    found = {}
    for i, s in enumerate(steps):
        for name, info in s["inputs"].items():
            if name == "source":
                raw = embedded_photo(doc, data, info["sha256"])
            elif name == "input":
                raw = embedded_model(data, info)
            else:
                raw = embedded_sound(info)
            if raw:
                found[i, name] = raw
    return found


def supplied(items, steps):
    """Match --input values to the files that the steps read, by step and name."""
    known = [(i, name) for i, s in enumerate(steps) for name in reads(i, s["script"])]
    files = {}
    for item in items:
        name, equals, path = item.partition("=")
        where, _, name = name.replace("-", "_").rpartition(".")
        found = [
            (i, x) for i, x in known if x == name and where in ("", steps[i]["script"], str(i + 1))
        ]
        if not equals or not found:
            # Without a name, it can only be the one file that the recipe mentions.
            found, path = [(i, x) for i, s in enumerate(steps) for x in s["inputs"]], item
        if len(found) != 1:
            names = " or ".join(f"{labels(steps)[i]}.{x}" for i, x in known)
            names = names or "none, because this recipe reads no files"
            raise ValueError(f"Use --input name=path. The names here are {names}")
        files[found[0]] = Path(path).resolve()
    return files


def build(steps, files, folder):
    """Run every step in a private folder. Return the final GLB."""
    made = None
    for i, s in enumerate(steps):
        out = folder / (f"{i}" if s["script"] == "maps" else f"{i}.glb")
        paths = {name: files.get((i, name)) for name in INPUTS[s["script"]]}
        paths |= dict.fromkeys(OUTPUTS, out) | (dict(input=made) if made else {})
        module = MODULES[s["script"]]
        quietly(s["script"], module.main, command(s["script"], s["settings"], paths))
        made = out
        if s["script"] == "maps":
            made = next(iter(out.glob("*.glb")), None)
            if not made:
                raise ValueError("Set glb to pbr or vertex. Without it there is no GLB")
    return made


def flat(settings):
    """Spell out the settings of each part, as in parts.Handle.height_mm."""
    result = {}
    for name, value in settings.items():
        if isinstance(value, dict):
            for part, inner in value.items():
                result |= {f"{name}.{part}.{key}": x for key, x in inner.items()}
        else:
            result[name] = value
    return result


def differences(old, new, files):
    """Return {step.setting: [before, after]} for everything that changed."""
    found = {}
    # A new input can bring its own recipe, which adds steps in front.
    for i, (label, a, b) in enumerate(zip(labels(old), old, new[-len(old) :])):
        before, after = flat(a["settings"]), flat(b["settings"])
        for name in dict.fromkeys([*before, *after]):
            pair = [before.get(name), after.get(name)]
            if pair[0] != pair[1]:
                found[f"{label}.{name}"] = pair
        for (step, name), path in files.items():
            if step == i:
                was = a["inputs"].get(name, dict(name=None, sha256=None))
                now = b.get("inputs", {}).get(name, dict(sha256=""))
                # Version 1.3.0 identified an imported model by its whole file.
                if was["sha256"] not in (now["sha256"], recipe.note(path)["sha256"]):
                    found[f"{label}.{name}"] = [was["name"], path.name]
    return found


def listing(source, made_with, changed_later, steps, kept):
    """Describe the recipe for whoever is about to change it."""
    shown = []
    for i, s in enumerate(steps):
        known, settings = options(s["script"]), {}
        for name, value in s["settings"].items():
            settings[name] = dict(value=value)
            if known[name].choices and len(known[name].choices) < 20:
                settings[name]["choices"] = list(known[name].choices)
            if known[name].help:
                settings[name]["help"] = known[name].help
        entry = dict(script=s["script"], settings=settings)
        if s["inputs"]:
            entry["inputs"] = {
                k: dict(name=v["name"], stored_in_glb=(i, k) in kept)
                for k, v in s["inputs"].items()
            }
        shown.append(entry)
    return dict(input=str(source), made_with=made_with, edited=changed_later, steps=shown)


def remake(source, output=None, changes=(), inputs=(), discard_edits=False):
    doc, data = turntable.read_glb(source)
    made_with, steps = read_recipe(doc)
    changed_later = recipe.edited(doc, data)
    kept = embedded_files(doc, data, steps)
    if output is None:
        return listing(source, made_with, changed_later, steps, kept)
    if changed_later and not discard_edits:
        raise ValueError(
            "This GLB was edited after it was made. A rebuild loses those edits. "
            "Add --discard-edits to rebuild it anyway"
        )
    files = supplied(inputs, steps)
    before = [dict(s, settings=dict(s["settings"])) for s in steps]
    targets = [change(steps, text) for text in changes]
    with TemporaryDirectory() as folder:
        folder, used = Path(folder), dict(files)
        for i, name in [(i, name) for i, s in enumerate(steps) for name in s["inputs"]]:
            title = steps[i]["inputs"][name]["name"]
            if (i, name) not in files:
                if (i, name) not in kept:
                    raise ValueError(
                        f"This model was made from {title or 'a file'}. "
                        f"Add --input {name}=/path/to/{title or 'file'}"
                    )
                place = folder / f"{i}-{name}"
                place.mkdir()
                used[i, name] = place / (title or "file")
                used[i, name].write_bytes(kept[i, name])
        made = build(steps, used, folder)
        new_doc, new_data = turntable.read_glb(made)
        if not recipe.read(new_doc):
            raise ValueError(
                "The recipe cannot be stored, because asset.extras in the new input is not a "
                "JSON object"
            )
        after = recipe.read(new_doc)["steps"]
        for i, name in targets:
            if name not in after[i - len(steps)]["settings"]:
                raise ValueError(f"{name} has no effect on this model")
        for i, name in files:
            # An imported model that brings its own recipe adds steps instead of a name.
            if name != "input" and name not in after[i - len(steps)].get("inputs", {}):
                raise ValueError(f"{name} has no effect on this model")
        changed = differences(before, after, files)
        with new_file(output) as f:
            f.write(made.read_bytes())
    result = dict(
        output=str(output), made_with=made_with, rebuilt_with=recipe.version(), changed=changed
    )
    if not changed:
        result["identical"] = recipe.digest(new_doc, new_data) == recipe.digest(doc, data)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("source", type=Path, help="GLB made by an ArtIfexia3D script")
    p.add_argument("output", type=Path, nargs="?", help="New .glb. Leave out to list settings")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                   help="Change one setting. Repeat for more")
    p.add_argument("--input", action="append", default=[], metavar="[NAME=]PATH",
                   help="Supply a file that the recipe names, or swap it")
    p.add_argument("--discard-edits", action="store_true",
                   help="Rebuild a file that was edited after it was made")
    a = p.parse_args()
    if not a.output and (a.set or a.input or a.discard_edits):
        p.error("Add a fresh .glb path for the result")
    if a.output and (
        a.output.suffix.lower() != ".glb" or a.output.exists() or a.output.is_symlink()
    ):
        p.error("Choose a fresh .glb path")
    try:
        info = remake(a.source, a.output, a.set, a.input, a.discard_edits)
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
        p.error(str(exc))
    except RecursionError:
        p.error("The GLB is nested too deeply")
    except MemoryError:
        p.error("Not enough memory for this input")
    print(json.dumps(info))


if __name__ == "__main__":
    main()
