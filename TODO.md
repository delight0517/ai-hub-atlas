# Atlas · 채팅 간 중복 작업 감지와 이어받기

ATLAS-STROKE-1217 | Codex 01a2809b-3e81-7833-8145-ac56f57ebe81 | unregistered workspace
1. Done offline only. stroke_psd.py + astra low.json, 323 events, 15 PSD layers replay matched. Empty journal and changed width rejected. 17 existing tests passed. Simplified redraw, raster type. No BBS reservation or running Hub changes.
2. Future Hub UI integration and editable type support.

## Project card

- Project ID/type: `ai-hub-atlas` / Windows Python tool
- Canonical root/source: `C:\Users\delig\Desktop\app dev\ai-hub-atlas`, current source is `server.py` + `index.html` (no Git metadata present)
- Task owner: Codex, task `atlas-dup-work-20261217-slice1`
- Objective: different chats/agents must check shared work state before starting equivalent work; identical active work is rejected atomically, completed results are reusable, and distinct output scopes remain parallelizable.
- QA target: isolated localhost API/unit tests only; do not touch Photoshop, game UI, or other app projects.
- Dependencies: existing Python standard library server only. No provider, account, network, or UI automation operation.
- Owned paths for this slice: `server.py`, `coordination.py`, `test_coordination.py`, `TODO.md`.
- Excluded paths: `index.html`, external rule files, all sibling projects and active Photoshop sessions.
- Acceptance checks: deterministic work key, atomic cross-process claim, duplicate-active response, completed-result reuse, stale active recovery, distinct-scope allowance, concurrent regression test.
- BBS note: `bbs_context` reported no workspace and `bbs_task begin` could not reserve because this folder is not inside a registered Git workspace. Continue with this explicit allowlist; do not claim BBS reservation.

## Plan / checkpoints

- [x] Slice 1 plan and ownership card
- [x] Implement shared coordination store and check-in/finish API
- [x] Add focused concurrency and recovery tests
- [x] Run tests and record evidence
- [ ] Handoff next slice: Atlas UI/startup integration and cross-process discovery UX

## Slice 1 evidence (2026-12-17)

- Added `coordination.py`: JSON ledger, deterministic project/objective/output key, atomic cross-process lock, active duplicate rejection, completed-result reuse, heartbeat, and stale-owner recovery.
- Added server endpoints: `GET /api/work`, `POST /api/work/check-in`, `POST /api/work/heartbeat`, `POST /api/work/finish`.
- `python -m unittest -v test_coordination.py`: 4 tests passed, including two-process race.
- `python -m py_compile coordination.py server.py`: passed.
- Runtime/UI integration is not claimed yet; the next slice must call check-in before Atlas dispatch/start and surface duplicate/reuse guidance.

## PSD shared-color contract — 2026-12-17
- [x] Identify Hub source. Hub manages agent rules and exposes HTTP APIs; no built-in PSD generator.
- [x] Slice 1: added shared-color, shading and user layer-budget manifest validation and regression tests.
- [ ] Later slice: connect external PSD producers to the validation endpoint and verify actual PSD layer extraction. Preserve editable text and surface conflicts.
- Scope: psd_contract.py, test_psd_contract.py, server.py, TODO.md. No user PSD or Photoshop changes.
- Acceptance: reject duplicate shared colors, split shading, budget overflow and rasterized required text. Fifteen is only a case-specific supplied budget.

### Slice 1 evidence
- Added GET /api/psd/contract and POST /api/psd/validate in server.py.
- Validation checks declared RGB duplicates, multiple shading layers, optional budget and required editable text IDs. Budget counts all layers including groups.
- Nine unit and localhost HTTP tests passed with python -B -m unittest -v test_psd_contract test_coordination.
- No PSD producer currently calls these endpoints. Actual PSD pixel/layer extraction and automatic producer integration remain open. No live server restart or PSD edits performed.
- BBS begin returned WORKSPACE_NOT_REGISTERED for this non-Git root. Scope was limited to the four paths above as directed for unregistered roots.

### PSD metadata slice 2 execution card
- Task atlas-psd-metadata-20261217, owner Codex, Windows Python source, no Git metadata. Baseline file hashes inspected; existing source preserved.
- Canonical root as above. Owned psd_reader.py, psd_contract.py, server.py, test_psd_contract.py, TODO.md. QA synthetic PSD bytes and localhost only. No Photoshop, user PSD writes or external producer changes.
- BBS begin returned WORKSPACE_NOT_REGISTERED. No reservation claimed.
- Waypoint 1 read PSD v1 layer metadata with bounded parsing. Waypoint 2 connect declarations and validation endpoint. Waypoint 3 synthetic regression tests and checkpoint.

### PSD metadata slice 2 evidence
- Added psd_reader.py and POST /api/psd/inspect. GET /api/psd/contract advertises inspection.
- Submit JSON with psd_base64 and declarations. Declarations use layers with id equal to the zero-based PSD record index as a string, role, and color for base layers. Optional layer_budget and required_editable_text follow the manifest contract. Group end markers are excluded from the count.
- PSD v1 metadata is read in memory, limited to 16 MiB. Text and group types are checked against tags. Colors and shading roles remain producer declarations. Pixel colors and visual shading are not verified. PSB is unsupported.
- python -B -m unittest -v test_psd_contract test_coordination passed 12 tests, including synthetic PSD metadata and localhost inspect endpoint.
- No user PSD or Photoshop session was accessed. No external producer exists in this Hub source or has been connected. Running server was not restarted.
- Next acceptance check: external producer submits exported PSD and role declarations before delivery. Real producer exports still require integration testing.

## Atlas direct painting | 01a2809a-d3ff-7c92-b2a1-70e59f227c34 | Codex

- [x] 1. Atlas palette and freehand canvas, stroke replay, transparent PNG and layered PSD copy. Headless Chromium + psd-tools 1.28.0, 18 tests passed with ATLAS_BRASS_TEST=1. Verified RGBA, preview, hidden marker 759 and visible original. Unknown TlpD warning. No Photoshop check. Unregistered non-Git folder, no reservation. Files index.html, paint.html, paint.js, paint_export.py, test_paint.py, TODO.md.
  Use test_paint.workspace(browser) with Playwright headless, download(page, "save", json_path) and download(page, "png", png_path). Run python paint_export.py Atlas.png NEW.psd. After.png is the preview base. Only a temporary test stroke was made.
- [x] 2. Codex 01a2809e-5ca4-7553-87cb-f5a1c16fd4a9 completed the Brass overpaint on 2026-12-17. Individually authored 772 brush paths, replayed through isolated Atlas pointer events. Four barrels, cliffs, towers, volcano, rocks, wall, pipes, gears and lower lava. Verified 18 crop differences, identical replay RGBA, PSD brush and merged pixels, hidden marker 759 and original SHA-256. psd-tools warned about TlpD. No Photoshop runtime check. Outputs and comparison at C:/Users/delig/Documents/Codex/2026-12-17/c-users-delig-desktop-app-dev-ai-hub-atlas/outputs.

## Art tool authorization — 2026-12-17

- [x] Trace thread 01a28092-f01c-7891-aa2c-ee521e206c91. Its interrupted turn contains a completed imageGeneration call after the direct-paint instruction. The subsequent message reports it was not applied to the PSD. Original artwork provenance remains unverified.
- [x] Implement scoped authorization in art_permission.py and POST /api/art/authorize. Generate, enhance and composite require a matching, expiring, single-use operator grant. Palette and brush remain available without a generation grant.
- [x] Run python -B -m unittest -q test_art_permission test_psd_contract test_coordination. 16 tests passed, including scope mismatch, expiry, replay, concurrent consumption and HTTP denial.
- [ ] Integrate the gate into each external image-tool adapter before execution. Hub has no image-generation dispatcher or palette/brush implementation. Direct Codex imageGeneration calls bypass Hub. The API alone cannot prevent those calls.

### Operator and adapter contract

An operator can issue one grant interactively with python art_permission.py --task <id> --document <id> --action generate (or enhance/composite). The operator must explicitly approve the precise action. Never issue grants on behalf of the user. The adapter sends task, document, action and token as JSON to the local authorization endpoint immediately before the matching operation. Stop on any error or denial. Do not reuse a grant for another call. Tokens are stored as hashes in a local SQLite database outside the served directory. The local OS account is the trust boundary.

For a direct palette or brush request, route only to the corresponding painting adapter. Do not substitute image generation, enhancement or compositing. If the adapter is unavailable, report that limitation. No Photoshop or user PSD was accessed or modified for this work. Source and localhost tests are verified. The running Hub was not restarted.
Follow-up verification: added guarded_call for adapters and a regression test proving denied calls never invoke the tool. Final run passed 17 tests.
Brass guard | Codex 01a280aa | 1 inspect 203/296 and marker 759, 2 restrict brush/export and verify roundtrip, 3 repaint only after independent ink is identified.
Atlas quality pilot | Codex 01a280ac | 1 END TURN editable pilot + gate tests -> 2 visual review and explicit user approval -> 3 approved version only expansion.
Method review | Codex 01a280ae from 01a28098 | 1 pin request, source and scoped inputs before PSD export -> 2 bind verified pilot and defect review -> 3 require interactive approval before expansion, test synthetic fixtures only. Stopped painting remains paused.

Method review | 01a280ae-5d53-7980-aab1-b0e6934ab0e6 | source verified, 19 passed, 1 opt-in Brass browser test skipped. No live rollout or art task resumed.
- Local trusted operator prepares ~/.atlas-method-review/<case>/plan.json before export. See test_lineart.py for fixture schemas. Use absolute paths and SHA256 hex. Preserve exact request_text and request_ref, requirements, forbidden methods, allowed_tools, protection, unit, output, original and input hashes. Use paint_export.py --case ID --stage pilot or stroke_psd.export(..., original=..., case=ID). Journal creates a separate document and cannot prove visual preservation of ink.
- pilot.json records the verified PSD pending visual review. Supply review.json with pilot receipt hash, reviewer, common crop [x,y,w,h], zoom >=2, two PNG paths and hashes, region, edge/spill/detail and requirement findings, decision and open defects. Keep failed reviews. Use a fresh case for revisions.
- Prepare expand.json with distinct unit, output and input hashes. Only the user runs python method_review.py ID interactively after inspecting the pilot and scope. Never approve on their behalf. Use stage expand for that exact export. expanded.json remains pending visual review. No receipt means unverified even if a file exists.
- Trust boundary is the local account. No authentication against same-account ledger edits, independent verification of source chat, PNG provenance, actual work extent, or artistic judgment. Browser JSON/PNG, direct replay, external scripts and server authorization are outside this gate. Next acceptance check is independently trusted scope and approval provenance before claiming system-wide enforcement.

### External PSD validation CLI | atlas-general-1217
- Codex, canonical non-Git root; BBS begin returned WORKSPACE_NOT_REGISTERED. Owned new atlas_validate_psd.py and test_atlas_validate_psd.py.
- Read-only invocation: python -B atlas_validate_psd.py OUTPUT.psd DECLARATIONS.json
- JSON result on stdout, exit 0 valid, 1 invalid. PSD v1 up to 16 MiB; colors and shading remain declared. No Photoshop or user PSD touched.
- Synthetic CLI tests: 3 passed. Existing lineart, PSD, coordination and permission tests: 19 passed. External producers must invoke the CLI and honor failure before delivery. Live producer integration remains unverified.
- Browser/FocusFense diagnosis belongs to thread 01a280b7-3a9a-7d90-ab60-5a4c96a862d1. No security bypass or painting resumed.
Portable Hub distribution: download endpoints for hub and agent instructions added. Source ZIP allowlists files and includes Luna/Astra preferences. Host memory and model selection require host support. Runtime restart not performed.

### PSD external delivery gate — 2026-12-17
- Codex, non-Git canonical root; BBS begin returned WORKSPACE_NOT_REGISTERED.
- Added psd_delivery.py: python -B psd_delivery.py SOURCE.psd DECLARATIONS.json NEW.psd
- Stages a bounded snapshot, runs atlas_validate_psd.py, publishes exclusively on exit 0 via hard link. Unsupported filesystem or timeout fails closed.
- Synthetic delivery and CLI tests: 4 passed. No user PSD or Photoshop accessed.
- Existing paint_export.py and stroke_psd.py write local outputs directly. External producers have not been connected to the new gateway. Require explicit declarations and route external delivery through it before claiming enforcement. PSD v1 limit 16 MiB; colors and shading remain declarations.

## Drawing-only model profile
- Default drawing profile is gpt-6.3-astra with low reasoning. The brush page exposes the drawing profile and saves it via /api/drawing/profile.
- Run only a drawing assignment with python drawing_runner.py --workspace <directory> --prompt-file <file>. The runner starts a separate Codex exec session with explicit model and reasoning overrides. General host conversations and global Codex configuration remain unchanged.
- Use --dry-run to inspect arguments. The CLI must support the requested model. No automatic host model switching or silent fallback is implemented. Existing brush pointer events do not invoke a model themselves.
- Source tests: 22 passed, including profile persistence and command construction. No paid drawing invocation or running Hub restart was performed. Browser runtime and model availability remain unverified.

## Atlas discovery and Moasis preflight — 2026-12-17
Task atlas-discovery-20261217, owner Codex. Root ai-hub-atlas (non-Git); baseline server.py, agent_pack.py and TODO.md SHA-256 inspected. BBS returned WORKSPACE_NOT_REGISTERED. Preserve all existing work.
1. Add a versioned discovery manifest, offline CLI and read-only HTTP discovery, include them in portable Hub distribution. Verify with isolated tests.
2. Add agent entry pointers and Moasis bundle rules for locating Atlas and verifying production dependencies. Preserve existing user instructions and unrelated Moasis changes.
3. Verify public Brainwire health SHA and record the remaining authenticated FF acceptance check. No credentials or account bypass.
Acceptance: discovery works without a running server, paths resolve from source, portable package contains required modules, tests pass, installed pointers and Moasis rule hashes verified.
## 게임 기획 포트폴리오 지침

- agent_pack.py와 skills/game-design-portfolio/SKILL.md에 편집 문서 우선, 원본 PDF 내보내기, 실무 규칙과 계산 예제 검증을 추가했다.
- 패키지 회귀 테스트로 지침 포함 여부를 확인한다. 실행 중인 Hub 서버는 재시작하지 않았다.

Slice 1 verified: discovery.py --json, atlas-manifest.json, GET /api/discovery and portable Hub pack implemented. Five focused tests passed. Running Hub not restarted. Next: global pointers and Moasis source bundle, then verify installed rules and public production health.
Public Brainwire /api/health returned main f6f2cbe0e7b113c808ab26cd41ea9be95b6e7e31, matching the reported deployment. Health does not expose FF configuration or authenticated gameplay results. FF resolution remains unverified.

### Atlas agent entry and Moasis rules
Global Codex, Claude and Gemini entry pointers added. Moasis bundle includes Atlas discovery and production preflight; isolated install verified. Only required new rules installed. Public health SHA matches f6f2cbe. Authenticated FF eligibility and gameplay remain unverified. No live Hub restart or credential access.

## Secom ReCity registration — 2026-12-17

- Added project registry to atlas-manifest.json, discovery.py and GET /api/projects in server.py. Four test_discovery tests passed including isolated HTTP.
- Live 3849 refused connection; no restart performed. Planning root is C:\Users\delig\Documents\Codex\2026-12-17\secom-game-atlas. Claude Duet read remains unconfirmed.
- Next phase is a Godot vertical slice. Moasis Play compatibility and shared FF service require verification.
