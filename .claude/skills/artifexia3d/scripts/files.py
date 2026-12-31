"""Check image depth and create output files that never overwrite or stay half-written."""

import struct
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def new_file(path, mode="xb"):
    """Open a new file exclusively. Remove it if anything inside the block fails."""
    path = Path(path)
    f = path.open(mode)
    try:
        with f:
            yield f
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def boxes(data):
    """Yield the type and content of each box in JPEG 2000 or AVIF data."""
    at = 0
    while at + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        head = 8
        if size == 1:
            size, head = struct.unpack_from(">Q", data, at + 8)[0], 16
        elif size == 0:
            size = len(data) - at
        if size < head:
            return
        yield kind, data[at + head : at + size]
        at += size


def jpeg2000_depth(data):
    """Return the deepest channel in the codestream size marker."""
    if data[:4] != b"\xff\x4f\xff\x51":
        data = dict(boxes(data))[b"jp2c"]
    count = struct.unpack_from(">H", data, 40)[0]
    return max((bits & 127) + 1 for bits in data[42 : 42 + 3 * count : 3])


def _avif_tiles(iref, primary):
    """Find direct inputs of the primary grid, not those of a separate gain map."""
    if not iref or iref[0] not in (0, 1):
        return set()
    # The iref version selects the item ID width. The count is always 16 bits.
    code = "I" if iref[0] else "H"
    header = struct.Struct(">" + code + "H")
    tiles = set()
    for kind, body in boxes(iref[4:]):
        if kind == b"dimg":
            source, count = header.unpack_from(body)
            if source == primary:
                tiles.update(struct.unpack_from(f">{count}{code}", body, header.size))
    return tiles


def avif_depth(data):
    """Return the depth of the primary image and any animation.

    Other items, such as gain maps, may be deeper without affecting the picture.
    """
    top = dict(boxes(data))
    found = []
    if b"meta" in top:
        meta = dict(boxes(top[b"meta"][4:]))
        iprp = list(boxes(meta.get(b"iprp", b"")))
        primary = int.from_bytes(meta.get(b"pitm", b"")[4:], "big")
        tiles = _avif_tiles(meta.get(b"iref", b""), primary)
        configs = {}
        props = [p for kind, body in iprp if kind == b"ipco" for p in boxes(body)]
        for ipma in (body for kind, body in iprp if kind == b"ipma"):
            id_size, ref_size = 4 if ipma[0] else 2, 2 if ipma[3] & 1 else 1
            at = 8
            for _ in range(int.from_bytes(ipma[4:8], "big")):
                item = int.from_bytes(ipma[at : at + id_size], "big")
                at += id_size + 1
                for _ in range(ipma[at - 1]):
                    ref = int.from_bytes(ipma[at : at + ref_size], "big")
                    at += ref_size
                    # The top bit marks essential properties. Numbering starts at 1.
                    ref &= (1 << (8 * ref_size - 1)) - 1
                    if ref and (item == primary or item in tiles):
                        kind, config = props[ref - 1]
                        if kind == b"av1C":
                            configs.setdefault(item, []).append(config)
        if primary in configs:
            found = configs[primary]
        elif tiles and tiles.issubset(configs):
            found = [config for tile in tiles for config in configs[tile]]
        else:
            # Incomplete tile associations cannot rule out a deeper primary.
            found = [body for kind, body in props if kind == b"av1C"]
    # Animations keep a configuration for each track inside the moov box.
    found += top.get(b"moov", b"").split(b"av1C")[1:]
    # Bit 6 of the third byte means 10-bit. Bit 5 raises that to 12-bit.
    return max([8, *(8 + 2 * (c[2] >> 6 & 1) + 2 * (c[2] >> 5 & 1) for c in found)])


def require_8_bit(im, path):
    """Reject deeper images in formats that Pillow opens as 8-bit without a warning."""
    depth = 8
    if im.format == "PNG":
        with Path(path).open("rb") as f:
            depth = f.read(25)[24]
    elif im.format == "TIFF":
        depth = max(im.tag_v2.get(258, (1,)))
    elif im.format == "PPM":
        # Pillow passes the header's maximum value to its scaling decoder.
        args = im.tile[0][3]
        if isinstance(args, tuple):
            depth = args[-1].bit_length()
    elif im.format == "SGI":
        with Path(path).open("rb") as f:
            depth = 8 * f.read(4)[3]
    elif im.format == "DDS":
        codec, args = im.tile[0][0], im.tile[0][3]
        if codec == "bcn" and args[0] == 6:
            depth = 16  # BC6H stores half floats.
        elif codec == "dds_rgb":
            # Each mask marks one channel's bits. Dividing drops its trailing zeros.
            depth = max([(m // (m & -m)).bit_length() for m in args[1] if m], default=8)
    elif im.format in ("JPEG2000", "AVIF"):
        find = avif_depth if im.format == "AVIF" else jpeg2000_depth
        try:
            depth = find(Path(path).read_bytes())
        except (IndexError, KeyError, ValueError, struct.error) as exc:
            raise ValueError("Could not read the image depth") from exc
    if depth > 8 or im.mode[0] in "IF":
        raise ValueError("Supply an 8-bit image. Convert deeper files first.")
