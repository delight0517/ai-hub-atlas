# Blender-friendly asset layout

One standard tree for every moasis game asset, so Blender (import, texture, bake, push) and
Atlas (list, search, status, version) work the same everywhere.

```
<assets_root>/<game>/<asset_id>/
  meta.json                     id, game, kind, status, version, owner, engines, conventions, history
  source/<asset_id>.blend       authoritative Blender file (+ .spp/.psd/.kra sources)
  textures/original/            hand-made / imported maps
  textures/baked/               Blender bake output
  exports/{unreal,unity,roblox,godot,web,generic}/   engine-ready files (push target)
```

## Rules
- Names: `game` and `asset_id` are lowercase snake_case `[a-z][a-z0-9_]{1,62}`; the folder name equals `asset_id`.
- Blend file is `<asset_id>.blend`. Textures: `<asset_id>_<channel>[_<udim>].png`. Exports: `<asset_id>[_lodN].<ext>`.
- Units: meters, scale 1.0. Axes: Blender Z-up, forward -Y (set per engine on export, not in the source).
- Status: draft, wip, review, approved, shipped, deprecated. `version` is an integer bumped on each push.
- Sources in `source/` are never auto-overwritten by exports; engines read only `exports/<engine>/`.

## Commands
```
python asset_layout.py new <root> <game> <asset_id> [--engines unreal,roblox] [--owner X] [--kind prop]
python asset_layout.py check <root> [--game G]            # exit 1 on errors
python asset_layout.py migrate <src_dir> <root> <game> <asset_id>           # prints plan only
python asset_layout.py migrate <src_dir> <root> <game> <asset_id> --apply   # COPIES; originals stay
python asset_layout.py rollback <root>/<game>/<asset_id>  # removes only unchanged files migrate copied

set ATLAS_ASSET_ROOT=<root>
python atlas_assets.py list|summary
python atlas_assets.py search sword --game resource_raid --status review --engine unreal
python atlas_assets.py status <game> <asset_id> approved
python atlas_assets.py bump <game> <asset_id> --note "retextured"
```

## Safety
Migration never moves or deletes originals: it copies, records sha256 in `.migrate_journal.json`,
skips existing destinations, and rollback removes only files whose hash is unchanged.
Run the dry-run plan first and review it before `--apply`.

## Hooks for other Blender sessions
The Blender import/push sessions should read `meta.json` for `engines` and write results to
`textures/baked/` and `exports/<engine>/`, then call `atlas_assets.py bump`.
