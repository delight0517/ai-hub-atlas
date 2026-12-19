# roblox_release

One command per game: `python roblox_release.py release <game> [--yes] [--version-type Saved|Published]`.
Subcommands: `status init sync validate build publish rollback release`. Games live in `roblox_games.json`.

Flow: `asset_source` (same GLB/PNG that Blender push writes for the web game) -> `sync` copies into
`<roblox_dir>/assets` with a sha256 manifest (only changed files) -> `build` via Rojo -> `publish` via Open Cloud.
Publish is a dry run unless `--yes`; needs `universe_id`, `place_id` and env `ROBLOX_API_KEY`. Default
version type is `Saved` (not public). Each publish backs up the built file (last 3); `rollback --yes` restores
the previous one into build/, then `publish --yes` again.

## Status (2026-12-19)
- pangpang: asset_source = web game models dir (manifest currently empty); Roblox gameplay port not written.
- desert-racing: BLOCKER, no source found on this PC. Set `asset_source` once located.

## User steps (cannot be automated)
1. Create two experiences/places on creator.roblox.com (account, terms, age/ToS settings).
2. Create an Open Cloud API key with Place Publishing for both universes; set `ROBLOX_API_KEY` (never commit).
3. Put `universe_id`/`place_id` into `roblox_games.json`.
4. Run `release <game> --yes` (Saved), check in Studio, then rerun with `--version-type Published`.
5. Making the experience Public is done by you in Creator Hub.
