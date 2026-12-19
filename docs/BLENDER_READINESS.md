# Blender 에셋 import 준비 상태 (2026-12-19)

질문: "Blender가 모든 moasis 게임의 에셋을 받아 작업할 수 있는가?" → **3D 모델이 있는 게임 6곳은 헤드리스 import 검증 통과. 3곳은 import할 3D 원본 자체가 없음.**

## 환경
- Blender 5.3 설치됨 (`C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`), 5.0도 병존. `BLENDER_EXE` 환경변수로 교체 가능.
- 라이브 브리지(포트 9876)는 닫혀 있음 → 이 경로는 **UI 없이 `blender --background`만 사용** (사용자 데스크톱 조작 금지 규칙 준수).
- 사용: `python blender_game_import.py census|report|import [--game ID] [--limit N] [--save-blend PATH]`
  - `census`: 게임별 모델/텍스처 수만 집계. `report`: 포맷별 샘플 import 검증. `import`: 전체 import(+ `.blend` 저장).
- 구성: `games_registry.json`(게임 목록·루트) / `blender_game_import.py`(드라이버) / `blender_import_worker.py`(Blender 내부 실행).
- 지원 포맷: fbx, glb/gltf, obj, usd/usdc/usda, dae, stl, blend(객체 append). `.obj` 중 MSVC 빌드 산출물(바이너리)은 자동 제외, `Intermediate/Binaries/node_modules` 등은 스캔 제외.
- 검증 항목: 메시/아마추어/머티리얼 수, 머티리얼 없는 메시, UV 없는 메시, 누락 텍스처, 최대 치수(tiny/huge 스케일 경고).

## 게임별 준비 상태
| 게임 | 상태 | 모델 | 샘플 import | 비고 |
|---|---|---|---|---|
| lava-fortress | **됨** | obj 26 | 6/6 | 샘플 6개 모두 머티리얼 없음, 2개 UV 없음 → 텍스처링 시 UV 언랩 필요 |
| roblox-mixamo | **됨** | obj 26, fbx 8 | 6/6 | 일부 머티리얼/UV 없음(3/2) |
| pangpang-portfolio | **됨** | blend 1, glb 1 | 2/2 | glb 메시 2개 머티리얼 없음 |
| pangpang-atlas-integration | **됨** | blend 1 | 1/1 | 경고 없음 |
| desktop-expedition | **됨** | fbx 3, blend 1 | 4/4 | 경고 없음, 텍스처 21개 |
| ai-fbx-library | **됨(주의)** | fbx 25, blend 5 | 6/6 | 텍스처 2개 누락(경로 깨짐), 1개 머티리얼 없음 |
| secom-recity | **안됨** | 0 | - | 기획 단계(Godot), 3D 원본 없음 |
| hongik-3d | **안됨** | 0 | - | UE 과제 프로젝트, 3D 원본 없음(텍스처 74개뿐). 에셋은 .uasset |
| ue-asset-atlas | **안됨(대상 아님)** | 0 | - | UE 도구/플러그인 프로젝트. 3D 파일은 `work/`의 테스트 픽스처뿐, 게임 에셋은 `.uasset`(1,018개, Blender 직접 import 불가 → UE에서 FBX/glTF로 export 후 사용). 파일 8.6만 개라 스캔은 느림 |

## 한계 / 후속
- 각 게임은 포맷별 **샘플(최대 6개)**만 import 검증함. 전체 검증은 `import --game ID`.
- `.uasset`/`.upk`는 Blender 불가 → UE 쪽 export 필요. `isle`(PNG 14,930개)는 텍스처만 있어 등록 안 함.
- FBX/OBJ 축·스케일: FBX는 Blender 기본(automatic_bone_orientation), OBJ는 -Z forward/Y up으로 import. 엔진별 export 축 규칙은 push 쪽(`blender_push.py`)에서 처리.
- 레지스트리에 새 게임을 추가하려면 `games_registry.json`에 `{id, root, engine}` 한 줄 추가.
