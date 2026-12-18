"""Export an Atlas transparent brush PNG to a new Brass-05 PSD copy."""
import argparse
from pathlib import Path
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import Compression

BRASS = (Path.home() / "Desktop/AI PSD/game_ui_lineart/floor-88be9b/overlay04"
         / "Brass-05-Form-Pass/Brass-05-Form-Pass.psd")
from hashlib import sha256
from io import BytesIO
from psd_tools.constants import Tag

TARGETS = ("base", "shade", "line")


def fingerprint(layer):
    digest = sha256(layer._record.tobytes())
    for channel in layer._channels:
        digest.update(channel.tobytes())
    return getattr(layer.parent, "layer_id", None), digest.digest()


def export(overlays, output, source=BRASS, *, protected_id, case=None, stage='pilot'):
    if output.suffix.lower() != ".psd" or output.exists():
        raise ValueError("Choose an unused .psd destination")
    if not isinstance(overlays, dict) or not overlays or set(overlays).difference(TARGETS):
        raise ValueError("Only base and shade below ink are allowed")
    doc = PSDImage.open(source)
    layers = list(doc.descendants())
    matches = [x for x in layers if x.layer_id == protected_id]
    markers = [x for x in layers if x.layer_id == 759]
    brass = (source.resolve() == BRASS.resolve() and protected_id == 203
             and len(matches) == 1 and matches[0].name == "black line"
             and getattr(matches[0].parent,"layer_id",None) == 270
             and matches[0].parent.parent.layer_id == 98
             and matches[0].has_mask() and matches[0].is_visible())
    if (type(protected_id) is not int or protected_id <= 0 or protected_id == 759
            or len(matches) != 1 or len(markers) != 1 or markers[0] is not doc[-1]
            or markers[0].name != "Layer 53" or len(doc) < 2
            or (not brass and matches[0] is not doc[-2]) or matches[0].kind != "pixel"
            or not matches[0].visible or matches[0].clipping
            or doc.channels != 3 or doc.depth != 8):
        raise ValueError("Expected independent top ink below marker 759")
    from method_review import gate
    inputs = dict(overlays)
    if brass:
        inputs["preview"] = source.with_name("After.png")
    finish = gate(case, stage, "overlay", source, inputs, protected_id, set(overlays), output)
    markers[0].visible = False
    before = list(map(fingerprint, layers))
    index = len(doc)-(1 if brass else 2)
    next_id = max(x.layer_id for x in layers)+1
    added = []
    for target in TARGETS:
        if target not in overlays:
            continue
        with Image.open(overlays[target]) as ink:
            if (ink.format != "PNG" or ink.mode != "RGBA" or ink.size != doc.size
                    or not ink.getchannel("A").getbbox()):
                raise ValueError("Expected nonempty full-size RGBA PNG")
            record, channels = PixelLayer._build_layer_record_and_channels(
                ink, "Atlas "+target, 0, 0, Compression.RLE)
            record.tagged_blocks.set_data(Tag.LAYER_ID, next_id)
            next_id += 1
            layer = PixelLayer(doc, record, channels)
            doc.insert(index+len(added), layer)
            added.append(fingerprint(layer))
    ink_id = protected_id
    if brass:
        from copy import deepcopy
        original = matches[0]
        clone = PixelLayer(doc, deepcopy(original._record), deepcopy(original._channels))
        ink_id = next_id
        clone.tagged_blocks.set_data(Tag.LAYER_ID, ink_id)
        doc.insert(index+len(added),clone)
        added.append(fingerprint(clone))
    stream = BytesIO()
    if brass:
        # Only the PSD merged preview uses the supplied clean rendering.
        preview = Image.open(source.with_name("After.png")).convert("RGB")
        for layer in list(doc)[index:-1]:
            rgba = layer.composite() if layer is clone else layer.topil()
            preview.paste(rgba, mask=rgba.getchannel("A"))
        doc._record.image_data.set_data([c.tobytes() for c in preview.split()], doc._record.header)
        doc._record.write(stream)
    else:
        doc.save(stream)
    stream.seek(0)
    check = PSDImage.open(stream)
    new = list(check)[index:index+len(added)]
    if (check[-2].layer_id != ink_id or check[-1].visible
            or [fingerprint(x) for x in new] != added
            or [fingerprint(x) for x in check.descendants() if x not in new] != before):
        raise ValueError("Layer order, mask or data changed")
    with output.open("xb") as dest:
        dest.write(stream.getbuffer())
    finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--protected-id", type=int, required=True)
    for key in TARGETS:
        parser.add_argument("--"+key, type=Path)
    parser.add_argument("--case", required=True)
    parser.add_argument("--stage", default="pilot", choices=["pilot","expand"])
    args = parser.parse_args()
    export({k:vars(args)[k] for k in TARGETS if vars(args)[k]},
           args.output, protected_id=args.protected_id, case=args.case, stage=args.stage)
