# Blender Push (save -> game update)

## Finding (before this work)
`blender_bake_and_export`, `roblox_objectify_from_blender`, `unreal_bake_and_objectify_from_blender` need a LIVE Blender GUI bridge (port 9876) and operate on the open scene; there was no "saved .blend -> push" and no backup/rollback. Only PangPang (web game) had a saved-file roundtrip (`ue-asset-atlas/Tools/pangpang_roundtrip.py`, 3 manual steps).

## Now
```
python blender_push.py push pangpang <file.blend> [--dry-run]
python blender_push.py rollback pangpang
python blender_push.py status pangpang
```
- Headless only (`blender --background`); never touches the desktop UI.
- Changed assets only (unchanged = skipped), versioned GLB (old kept), manifest backup, verified hashes, per-push ledger `.atlas-push/ledger.json`, rollback pops last push (refuses if manifest changed since).
- Blender panel: `blender_push_addon.py` -> sidebar **Atlas > Atlas Push** (Push to Game / Undo Last Push; saves the file first).
- Targets: `push_targets.json`. Adapters: `pangpang` (collections `PP__<slot>`; the game reads `models/manifest.json` no-cache, so a browser refresh shows it) and `folder` (collections `ATLAS__<name>` -> `<name>.glb` copied into `dest`, backups in `dest/.atlas-push/backups/`; for Roblox/Unreal import folders).

## Verified
`python -m unittest test_blender_push` : textured cube blend -> push -> manifest + GLB appear (temp copy of the real game) -> unchanged push skipped -> retextured -> new versioned GLB -> two rollbacks restore manifest. Passed (Blender 5.3).

## Not done / limits
- Textures are packed from the image textures in the material (glTF export); no automatic Cycles bake step in push (use `blender_bake_and_export` first if procedural).
- `folder` adapter is implemented but not exercised by a test; Roblox/Unreal do not auto-import (run the MCP import tools on the pushed folder).
- Visual confirmation in the running game was not done (file/manifest level only).
- Only `pangpang` is configured; add other games to `push_targets.json`.
