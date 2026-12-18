"""Read PSD v1 layer metadata without decoding pixels or modifying files."""
import struct


def read_layers(data):
    if not isinstance(data, bytes) or len(data) > 16 * 1024 * 1024:
        raise ValueError("PSD must be bytes, at most 16 MiB")
    pos = 0
    limit = len(data)

    def take(n):
        nonlocal pos
        if n < 0 or pos + n > limit:
            raise ValueError("Truncated PSD metadata")
        value = data[pos:pos + n]
        pos += n
        return value

    def u16():
        return struct.unpack(">H", take(2))[0]

    def u32():
        return struct.unpack(">I", take(4))[0]

    if take(4) != b"8BPS" or u16() != 1:
        raise ValueError("Only PSD version 1 is supported")
    take(20)
    take(u32())  # color mode data
    take(u32())  # image resources
    section_size = u32()
    if not section_size:
        return []
    section_end = pos + section_size
    if section_end > limit:
        raise ValueError("Invalid layer section")
    limit = section_end
    info_size = u32()
    if not info_size:
        return []
    info_end = pos + info_size
    if info_end > limit:
        raise ValueError("Invalid layer info size")
    limit = info_end
    count = abs(struct.unpack(">h", take(2))[0])
    if count > 4096:
        raise ValueError("Too many layer records")
    layers = []
    for index in range(count):
        take(16)  # bounds
        channels = u16()
        if channels > 64:
            raise ValueError("Too many layer channels")
        take(channels * 6)
        if take(4) != b"8BIM":
            raise ValueError("Invalid blend signature")
        take(8)
        extra_size = u32()
        extra_end = pos + extra_size
        if extra_end > limit:
            raise ValueError("Invalid layer extra size")
        outer_limit = limit
        limit = extra_end
        take(u32())  # mask
        take(u32())  # blending ranges
        name_size = take(1)[0]
        name = take(name_size).decode("mac_roman")
        take((-(name_size + 1)) % 4)
        text = False
        section = 0
        while pos < extra_end:
            if extra_end - pos < 12:
                raise ValueError("Incomplete layer tag")
            signature = take(4)
            key = take(4)
            size = u32()
            if signature != b"8BIM":
                raise ValueError("Unsupported layer tag signature")
            value = take(size)
            take(size % 2)
            if key in (b"TySh", b"tySh"):
                text = True
            elif key in (b"lsct", b"lsdk") and len(value) >= 4:
                section = struct.unpack(">I", value[:4])[0]
            elif key == b"luni":
                if len(value) < 4:
                    raise ValueError("Invalid Unicode layer name")
                chars = struct.unpack(">I", value[:4])[0]
                if len(value) < 4 + chars * 2:
                    raise ValueError("Truncated Unicode layer name")
                name = value[4:4 + chars * 2].decode("utf-16-be")
        limit = outer_limit
        if section == 3:  # group end marker has no user-visible layer
            continue
        layers.append({"id": str(index), "name": name,
                       "kind": "group" if section in (1, 2) else "text" if text else "pixel"})
    return layers


def validate_psd(data, declarations):
    """Bind producer roles to observed record indices. Colors remain declarations."""
    from psd_contract import validate_manifest

    if not isinstance(declarations, dict):
        raise ValueError("Declarations must be an object")
    observed = read_layers(data)
    roles = declarations.get("layers")
    if not isinstance(roles, list) or not all(isinstance(x, dict) for x in roles):
        raise ValueError("Declared layers must be a list of objects")
    by_id = {}
    for role in roles:
        ident = role.get("id")
        if not isinstance(ident, str) or ident in by_id:
            raise ValueError("Invalid or duplicate declared layer ID")
        by_id[ident] = role
    if set(by_id) != {layer["id"] for layer in observed}:
        raise ValueError("Declarations must cover exactly the observed layers")
    layers = []
    for layer in observed:
        declared = by_id[layer["id"]]
        role = declared.get("role")
        if layer["kind"] == "group" and role != "group":
            raise ValueError("Group role mismatch")
        if role == "group" and layer["kind"] != "group":
            raise ValueError("Group role mismatch")
        if role == "text" and layer["kind"] != "text":
            raise ValueError("Declared text is not an editable PSD text layer")
        if layer["kind"] == "text" and role != "text":
            raise ValueError("PSD text must retain its text role")
        layers.append(dict(declared, editable=layer["kind"] == "text"))
    result = validate_manifest(dict(declarations, layers=layers))
    return dict(result, observed_layers=observed, pixel_colors_verified=False)
