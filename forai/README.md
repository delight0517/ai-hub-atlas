# For AI 처리장부 지킴이

`ledger_guard.gs` 는 For AI 시트 안에서 5분마다 돌며, `처리장부` 탭에 구현 증거(PR·커밋·배포)가 있고 넘길 일이 남지 않은 일의 열린 줄을 `done` 으로 바꿉니다.
시험: `node --test forai/test_ledger_guard.mjs`

## 설치 (PC 브라우저, 한 번)

1. For AI 시트를 열고 확장 프로그램 > Apps Script.
2. 새 파일 `ledger_guard` 를 만들고 `ledger_guard.gs` 내용을 붙여 넣기 (있던 파일은 그대로 두기).
3. 위 함수 목록에서 `setupGuard` 를 골라 실행.
4. 권한 승인 창은 근후 님이 직접 승인.
5. 확인: `처리장부` 에 있는 ID 의 줄이 `done` 인지, 왼쪽 트리거에 `guard` 가 5분마다로 있는지.

끝난 일을 다시 시키려면 그 줄의 Updated at(F열)을 지금 시각으로 고치거나 새 ID 로 접수합니다.
