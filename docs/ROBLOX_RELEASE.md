# roblox_release

One command per game: `python roblox_release.py release <game> [--yes] [--version-type Saved|Published]`.
moasis MCP exposes the same as `moasis_roblox_release`. Games live in `roblox_games.json`.
Subcommands: `status init sync validate build publish rollback release set-key set-ids account`.

Flow: `asset_source` (same GLB/PNG that Blender push writes for the web game) -> `sync` copies into
`<roblox_dir>/assets` with a sha256 manifest -> `build` via Rojo -> `publish` via Open Cloud Place Publishing.
Studio is only used to check the result; no UI automation.

## Guards
- Dry run unless `--yes`. Default version type `Saved` (not public).
- Refuses to upload while the only Luau code is the scaffold `print`.
- `Published` is refused unless the identical build was uploaded as `Saved` to the same place first.
- Publishing replaces the whole place with the Rojo build: edits made only in Studio are lost. Never point a game
  at another experience's place id.
- Each upload keeps the last 3 builds; `rollback --yes` restores the previous one into build/, then `publish --yes`.

## Account memory
- Account name/id: `roblox_account.local.json` (gitignored). `account --username X --user-id N`.
- universe/place ids: `set-ids <game> <universe_id> <place_id>`.
- API key: Windows Credential Manager `AtlasRoblox:OpenCloudApiKey` (env `ROBLOX_API_KEY` overrides).
  Passwords and `.ROBLOSECURITY` are never read or stored.

## Ids (`roblox_ids.json`, 0 = unset)
One file per game for universe/place, Game Pass, Developer Product, animation, sound and mesh ids. Not secrets;
the API key never goes here.

```powershell
python roblox_release.py set-id pangpang passes.balloon_gold 123456
```

Names: `universe_id`, `place_id`, or `passes|products|animations|sounds|meshes.<key>`. The command (and `build`)
generates `src/shared/Ids.luau`; PangPang's `Config` takes each shop item's id from it by item key.

## User steps (once per game)
1. Studio: new Baseplate -> File > Publish to Roblox (creates the experience; stays private).
2. creator.roblox.com > Open Cloud > API keys: add "universe-places" write for that experience, copy the key.
3. Run yourself: `python roblox_release.py set-key --clipboard`.
4. `set-ids` (or tell the agent the two ids; they are not secret).
5. Agent runs `release <game> --yes` (Saved); check in Studio; rerun with `--version-type Published`.
6. Questionnaire (age/content) and switching the experience to Public are done by you in Creator Hub.

## Status (2026-12-19)
- pangpang: not published. Core gameplay is ported; story mode, city map and treasure fruits are not.
  universe/place ids and API key are not registered.
- `Published` also needs `"gameplay_ready": true` on the game in `roblox_games.json` (set after a Studio play test).
- The account already has another public experience (Desktop Expedition : Sanctuary); do not publish onto it.
- The scaffold check only detects a bare `print`; it does not prove the game works. Play-test in Studio.
- desert-racing: parked, no source found on this PC.
