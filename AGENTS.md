# 모바일 Atlas BBS 제어 브랜치

작업 전에 AGENT.md, ledger.json, MOBILE_AUTOMATION.md를 읽는다. 사용자가 GG 또는 ㄱㄱ라고 하면 현재 대화에서 합의된 작업에 모바일 GG 절차를 적용한다. 작업이 없으면 상태만 확인한다.

GitHub 인증 계정과 저장소별 권한을 실제 도구로 확인한다. 제어 브랜치를 제품 소스에 병합하지 않는다. 등록된 정본, 열린 PR, CI와 배포 게이트를 확인하고 guard.py 임대를 확보한 후 공유 파일을 편집한다. 임대 변경은 expected_sha를 사용한 비강제 갱신과 재조회가 필요하다.

mobile_gg.py는 수집한 증거의 판정 보조 도구다. 연결 도구 없이 쓰기나 배포가 실행됐다고 보고하지 않는다. 종료 시 본인 임대만 해제하고 releasedAt을 기록한다.

## 점유나 올리기가 막힐 때 (2026-12-29, 근후 님 요청)

- ledger.json 읽기나 임대 갱신이 404 면 그 GitHub 계정이 이 비공개 저장소의 협업자가 아닐 가능성이 큽니다(GitHub 는 권한이 없으면 404). 12-29 확인: delight0517-art 는 brainwire-app 에 쓰기 권한이 있고 이 저장소에는 권한이 없습니다.
- 점유를 읽거나 잡지 못해도 끝난 작업을 버리지 않습니다. 대상 저장소의 **새 브랜치와 초안 PR** 로 올립니다: 커밋한 폴더에서 `python <atlas master>/safe_push.py`. 강제 push·병합·배포는 하지 않습니다.
- 병합·배포 전에는 지금처럼 점유와 최신 버전을 확인합니다. 확인이 안 되면 PR 로 남겨 둡니다.
- 점유 명령(실제 ledger 에 적용): `python bbs_lock.py status|claim|check|release` (이 브랜치에서 실행, gh 로그인 필요). 예: `python bbs_lock.py claim --topic brainwire --paths public/games/expo --task expo-draft`.

