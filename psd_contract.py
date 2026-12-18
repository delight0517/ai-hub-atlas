"""Validate a producer's declared PSD layer manifest before delivery.

Layer counts include groups and text. Color IDs identify shared base colors
across the entire document. Pixel contents require separate PSD inspection.
"""
import re

INSTRUCTIONS = (
    "Assign one shared base layer per color across all elements. "
    "Place shading and highlights on one shared shading layer. "
    "Honor the user's layer budget when supplied. Preserve required editable "
    "text and report conflicts before rasterizing or exceeding the budget. "
    "Validate the final exported layer manifest before delivery."
)


def validate_manifest(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("Manifest must be an object")
    layers = manifest.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("A nonempty layers list is required")
    budget = manifest.get("layer_budget")
    if budget is not None and (type(budget) is not int or budget < 1):
        raise ValueError("layer_budget must be a positive integer")
    errors, colors, shades, ids, editable = [], {}, [], set(), set()
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("Each layer must be an object")
        ident, role = layer.get("id"), layer.get("role")
        if not isinstance(ident, str) or not ident or ident in ids:
            raise ValueError("Layer IDs must be unique nonempty strings")
        ids.add(ident)
        if role not in {"base", "shading", "text", "group", "other"}:
            raise ValueError("Unknown layer role")
        if role == "base":
            color = layer.get("color")
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValueError("Base color must be an RGB hex value")
            color = color.lower()
            if color in colors:
                errors.append("Duplicate base color: " + color)
            colors[color] = ident
        if role == "shading":
            shades.append(ident)
        if role == "text" and layer.get("editable") is True:
            editable.add(ident)
    if len(shades) > 1:
        errors.append("Shading and highlights must share one layer")
    if budget is not None and len(layers) > budget:
        errors.append(f"Layer budget exceeded: {len(layers)}/{budget}")
    required = manifest.get("required_editable_text", [])
    if not isinstance(required, list) or not all(isinstance(x, str) for x in required):
        raise ValueError("required_editable_text must be a list of layer IDs")
    for ident in required:
        if ident not in editable:
            errors.append("Required editable text missing or rasterized: " + ident)
    return {"ok": not errors, "errors": errors, "layer_count": len(layers),
            "layer_budget": budget}
