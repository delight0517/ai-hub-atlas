# atlas_sync: Blender <-> game source (PangPang, Desert Racing)

One `.blend` per asset; the game's GLB is the only thing that ships. No watcher, no git branches, nothing added to git.

    python atlas_sync.py status [game[/asset]]
    python atlas_sync.py sync   [game[/asset]]                  # run after editing either side
    python atlas_sync.py resolve game/asset --take blend|source  # only after a CONFLICT
    python atlas_sync.py new pangpang/crate                      # starter .blend for a slot with no model yet
    python atlas_sync.py set-source desert-racing <folder>       # folder of *.glb

Files: `C:/Users/delig/Documents/AtlasBlender/<game>/sync/<asset>.blend`, `state.json` (hashes at last sync),
`.backups/<asset>/` (3 kept). Exit code 2 = conflict / blocked.

| changed since last sync | result |
|---|---|
| blend only | exported to the game (`blender_push`, versioned + rollback, last 3 kept) |
| source only (AI/code edit) | blend rebuilt from the GLB (old blend backed up) |
| both | nothing overwritten; choose with `resolve` |
| source deleted | reported; restore it, or `resolve --take blend` |

When it runs: by hand / by the agent after editing a source GLB, from the Blender panel's **Push to Game**
(if the file was rebuilt, use File > Revert), and at the start of `roblox_release.py release`.

## Adding a game
Add an entry to `roblox_games.json` (same keys as the others), then `set-source <game> <GLB folder>`.
No code change. A game without a source is skipped by a plain `sync` (parked).

## Agent rule
After changing a game's GLB (or `models/manifest.json`), run `python atlas_sync.py sync <game>`.
Do not register these assets in `atlas_blend.py` too (that would make a second editable copy).

## Limits
- PangPang slots: crate, barrel, rock, edgeRock, palm, flag, lantern. The manifest is empty today: shapes are
  drawn by code in `world3d.js`, which cannot be turned into Blender meshes. Editing that code changes no blend.
  A slot starts as `new` (placeholder cube, not pushed until you save an edit).
- A rebuilt blend holds what the GLB holds: modifiers are applied, lights/cameras/helpers are gone (see `.backups`).
- Folder games (Desert Racing): only `*.glb` directly inside the source folder. Parked by user (2026-12-19); source is in the moasis game lobby.
