# Roblox 게임 출시 점검표 (모든 Roblox 게임 공용)

기준 구현: `C:/Users/delig/Documents/AtlasRoblox/pangpang`. 정책 확인일 2026-12-19. 게시 전에 링크를 다시 확인한다.

## 1. 구조
- [ ] `src/shared`(Config, Logic, Rules) / `src/server` / `src/client`, Rojo 빌드 성공
- [ ] 게임 수치는 `Rules`, 상품 목록은 `Config`. 꾸미기 코드는 Rules를 건드리지 않는다
- [ ] 순수 로직은 `python tests/run.py` 통과, `selene src` 오류 0

## 2. 상점 (pay to win 금지: 우리 원칙)
- [ ] 파는 것은 모양만(풍선, 색, 스킨). 능력치, 속도, 판정 크기, 진행 속도, 아이템 드롭률 영향 0
- [ ] 꾸미기 파트는 `CanCollide/CanTouch/CanQuery=false`, `Massless=true`
- [ ] 유료 랜덤 뽑기 없음. 넣게 되면 확률 공개, `PolicyService` 제한 처리 필요 ([정책](https://create.roblox.com/docs/production/monetization/randomized-virtual-items-policy))
- [ ] 상품 ID는 설정 파일에 0으로 두고 사용자가 채움. 0이면 판매하지 않음

## 3. 결제와 저장
- [ ] 구매, 착용 판단은 서버. 클라이언트 값은 믿지 않음
- [ ] `ProcessReceipt`는 저장 성공 뒤에만 `PurchaseGranted`, 영수증 ID로 중복 지급 방지, 서버 스크립트 하나에서만 설정 ([문서](https://create.roblox.com/docs/production/monetization/developer-products))
- [ ] Game Pass는 `UserOwnsGamePassAsync`로 확인
- [ ] 저장은 `UpdateAsync` 안에서 변경 적용(덮어쓰기 금지), UserId 태그
- [ ] 사용자 데이터 삭제 요청이 오면 해당 키를 지울 수 있음

## 4. 휴식 설계 (게임 안에서만)
- [ ] 쉬고 돌아오면 꾸미기 보상(상한 있음), 오래 하면 부드러운 안내. 벌칙, 접속 강요 없음

## 5. 외부 유도 금지
근거: [Community Standards](https://about.roblox.com/community-standards), [Social media links](https://create.roblox.com/docs/en-us/production/promotion/social-media-links)
- [ ] 게임 안에 외부 URL, 앱 이름, 로고, 코드, 힌트 없음. 돌려 말하거나 유추하게 만드는 것도 "다른 방식의 유도"에 해당하므로 하지 않음
- [ ] 외부 계정 로그인, 동기화(Blue Cloud 등) 없음
- [ ] 다른 플랫폼 판(웹 등)에서 가져올 때 외부 앱 연동 문구(예: 디톡스 연결)를 제거
- [ ] Roblox 밖에서 Roblox 아이템을 팔지 않음
- 허용되는 것: 나이 확인을 마친 16세 이상 제작자는 게임 상세 페이지의 Social Links 기능에 최대 3개 링크
  (Facebook, X, YouTube, Twitch, Discord, Guilded, Roblox 커뮤니티). 자체 웹사이트나 앱 링크는 대상이 아님.
  16세 미만과 미확인 사용자에게는 보이지 않음. 게임 안에서 링크 공유 불가

## 6. 게시 전
- [ ] Studio에서 플레이 테스트(구매는 Studio 테스트 결제), 모바일 화면 확인
- [ ] Creator Hub의 성숙도/준수 설문 작성
- [ ] `python roblox_release.py release <game> --yes` (Saved) 확인 뒤 Published ([ROBLOX_RELEASE](ROBLOX_RELEASE.md))
