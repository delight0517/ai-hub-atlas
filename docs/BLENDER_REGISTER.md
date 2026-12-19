# Asset register -> small per-zone .blend (agent rules)

Right after you create/export a model (FBX/GLB/OBJ), register it with ONE command (1-line output):

    python "C:/Users/delig/Desktop/app dev/ai-hub-atlas/atlas_blend.py" register <game> <map> <zone> <asset> <file>
    python atlas_blend.py build [game[/map[/zone]]]   # only changed zones rebuild (source hash)
    python atlas_blend.py index | check | list [prefix]

- Id = `game/map/zone/asset`, each `[a-z][a-z0-9_]{1,62}`. map = map/lobby/hub/session; zone = area (lanes, units, props...).
- Output: `C:/Users/delig/Documents/AtlasBlender/<game>/<map>/<zone>.blend` + `INDEX.md`/`index.json` there.
- Collection per asset: `ATLAS__<asset>` (`PP__<slot>` for pangpang) = what `blender_push.py` recognizes.
- Limits: zone <=25MB and <=40 assets (register refuses a full zone: pick/add a zone); source <=12MB.
- Textures stay external (not packed); GLB export packs them at push time. Sources are only read.
- Registry: `blend_registry.json` (hashes, built state). Never hand-edit; never one giant .blend.
- Push: `ATLAS_PUSH_TARGETS=<AtlasBlender>/push_targets.json python blender_push.py push <game> <zone.blend> [--dry-run]`
  (dest = staging `_push_out/<game>`, not the game's originals). Headless Blender only, never the user's desktop UI.
- Not covered: secom-recity (Godot), ue-asset-atlas (uasset) have no 3D sources; roblox-mixamo duplicates lava_fortress; pangpang
  models don't exist yet (register PP__ slots once exported); Library_Clean.blend (32MB) deliberately not imported.

## 3-line snippet proposed for global CLAUDE.md (apply only after user OK)
- 게임용 3D 모델을 만들면 즉시 `atlas_blend.py register <game> <map> <zone> <asset> <file>` 로 등록(규칙: ai-hub-atlas/docs/BLENDER_REGISTER.md).
- 에셋 .blend는 구역별로 작게(25MB/40개 이하), 단일 거대 .blend 금지; 변경 후 `atlas_blend.py build`.
- Blender는 항상 `--background` 헤드리스, 사용자 데스크톱 UI 조작 금지.
