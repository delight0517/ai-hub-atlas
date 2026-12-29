# 모바일 Atlas BBS

ChatGPT와 Claude는 같은 저장소 delight0517/ai-hub-atlas의 bbs-mobile-control 브랜치를 읽는다. 이 브랜치는 모바일 조정 기록 전용이며 master 또는 게임 저장소의 소스 정본이 아니다. 이 브랜치를 소스에 병합하지 않는다.

## 등록과 작업
1. 인증된 GitHub 연결의 로그인 계정과 대상 저장소 권한을 확인한다. 계정명만으로 저장소 소유자나 Actions 청구 계정이 바뀌었다고 판단하지 않는다.
2. 제어 브랜치의 HEAD와 그 SHA에서 ledger.json을 읽는다. 주제 routes에 등록된 정본만 사용한다. 미등록 주제는 저장소/브랜치 또는 Drive 파일 ID를 사용자가 지정한 경우에만 등록한다. 기존 경로와 충돌하는 등록은 보류한다.
3. 대상의 현재 SHA 또는 Drive revision, 열린 PR의 변경 경로, CI와 배포 상태를 확인한다. CI 실패와 잠금 미확인을 별도로 기록한다.
4. lease 요청은 topic, resource, paths, device, task, actor, baseRevision, expiresAt, 고유 leaseId를 포함한다. trustedTime은 신뢰할 수 있는 UTC 초 시각이다. 시각을 검증할 수 없으면 새 임대를 획득하지 않는다. 동일 resource의 파일·상위 디렉터리 경로가 겹치면 다른 주제여도 충돌이다. Drive는 파일 ID 전체를 잠근다. 경로는 POSIX 상대 경로를 사용하고 대소문자를 보수적으로 비교한다. 저장소 별칭은 owner/repo로 정규화한다.
5. 획득은 제어 HEAD를 부모로 한 새 커밋에 ledger.json 변경만 담아 생성한다. GitHub ref 갱신은 읽은 HEAD를 expected_sha로 지정하고 force=false를 사용한다. 성공 후 ref와 ledger를 다시 읽어 leaseId, actor, 경로와 만료를 확인한다. 충돌하면 최신 기록부터 재평가한다. 최대 두 번 재평가하고 이후 대기 이유를 보여 준다. 실패를 성공으로 취급하지 않는다.
6. 임대는 15분이다. 만료 뒤 1시간 안에는 그대로 막고, 1시간 넘게 갱신이 없으면 다음 acquire 가 자동으로 해제하고 releasedBy=expired 로 남긴다(2026-12-29 근후 님: 이런 문제로 멈추지 않게). 오래 걸리는 작업은 만료 전에 renew 한다. 만료 전 같은 leaseId와 인증 계정만 갱신·해제한다. 수정 직전과 커밋·푸시 직전에 임대와 대상 revision을 재확인한다. 대상 변경 시 재검토한다. GitHub 대상의 예상 head를 확인하고 PR로 제출한다. Drive는 지원되는 revision 조건부 쓰기를 사용한다. 조건부 갱신이 없으면 덮어쓰지 않는다.
7. 병합은 검토된 PR head SHA에 대한 사용자의 명시적 승인이 있을 때만 실행한다. 직전 head/base, 검사, 겹침, 배포 게이트를 재검토한다. 플랫폼 거절을 우회하지 않는다. 병합과 배포 확인을 구분한다.
8. 실제 새 SHA/revision을 읽어 이벤트와 링크를 남기고 자신의 임대만 해제한다. 불명확한 쓰기는 상태를 조회한 뒤 판단하며 자동 재전송하지 않는다.

## 도구 지원
GitHub 연결에 tree/commit 생성과 expected_sha ref 갱신이 모두 필요하다. 없거나 사용자 계정·권한을 확인할 수 없으면 읽기와 개인 초안까지만 진행하고 필요한 도구를 표시한다. 이 문서를 읽는 것만으로 커넥터가 설치되지는 않는다. 제어 ref의 강제 갱신과 삭제는 금지한다. 모든 참가자가 규약을 지켜야 하며 GitHub 외부의 직접 편집까지 강제할 수는 없다.

## 인수인계
주제 / 정본 URL / 작업 키 / 기기 / 경로 / 검토 base / 새 head / PR / leaseId / 상태 / CI / 배포 URL·버전 / 다음 작업을 남긴다. 토큰과 비밀번호는 기록하지 않는다.

## GitHub 연결 실행 방법
- github_search_branches 또는 compare로 bbs-mobile-control의 현재 HEAD를 확인한다.
- 그 SHA에 고정해 ledger.json과 guard.py를 읽는다. guard.py의 plan과 동일한 규칙으로 변경 후보를 만든다. 코드 실행 환경이 있다면 stdin에 ledger/action/request/trustedTime을 전달한다. 출력 state=proposed는 획득 완료가 아니다.
- github_create_tree에 현재 제어 커밋의 tree를 base_tree_sha로 지정하고 ledger.json 한 파일의 새 content를 넣는다. tree SHA가 도구에 없으면 해당 SHA의 전체 파일 목록과 각 파일을 읽고 모든 파일을 보존하는 새 tree를 만든다. 목록이 불완전하면 중단한다. github_create_commit의 parent_sha는 읽었던 제어 HEAD다. github_update_ref에 branch_name=bbs-mobile-control, expected_sha=읽었던 HEAD, sha=새 커밋, force=false를 전달한다. 현재 tree SHA를 확인할 수 없으면 기존 제어 파일 전체를 보존한 새 tree를 만든다. 불확실하면 중단한다.
- ref 갱신 성공 후 ledger.json을 다시 읽고 자신의 leaseId를 확인한다. 갱신 거절이면 최신 상태에서 다시 계산한다. 도구 결과가 불명확하면 먼저 ref를 읽는다.
- route 등록은 사용자 지정 목적지와 권한을 확인하고 같은 조건부 갱신으로 수행한다. resource는 routes에 저장된 객체 전체다. Drive 형식은 {"kind":"drive","fileId":"실제 ID"}다. 동일 자원의 별칭과 복제본은 정본 하나로 통일한다.

## 멈추지 않기 (2026-12-29)
ledger 를 못 읽거나(404 포함) 임대를 못 잡으면 사용자에게 묻거나 작업을 멈추지 않는다. 바로 **새 브랜치와 초안 PR** 로 올린다(`safe_push.py`, 없으면 git push 후 PR). 병합·배포만 점유와 최신 버전이 확인될 때까지 남겨 두고, For AI 에 한 줄 적는다.

