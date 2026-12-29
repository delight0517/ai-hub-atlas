# Atlas BBS 배포 대기열

Atlas의 로컬 HTTP 서버에서 /bbs.html을 엽니다. GitHub CLI(gh)를 설치하고
해당 저장소에 접근 가능한 계정으로 로그인해야 합니다. 서버가 실행 중일 때만
예약 작업을 처리합니다. 서버 없이 실행하려면 python bbs_release.py worker를 사용합니다.

## 사용

1. 저장소와 PR 번호를 입력해 현재 HEAD, 대상 브랜치 SHA, 검사 상태를 확인합니다.
2. 승인 전 실제 변경과 검사 결과를 검토합니다. 전체 HEAD SHA를 입력해 승인합니다.
3. 승인된 작업은 지정 시각 이후 실행됩니다. 대기 중에는 일시정지, 재개, 시간 변경, 취소가 가능합니다.
4. 실행 직전에 HEAD, 대상 브랜치 SHA, 검사 상태를 다시 확인합니다. 변경되면 차단됩니다.
5. 병합 결과와 배포 결과를 각각 확인합니다. 배포 기록이 없으면 미확인입니다.

GitHub가 검사 결과를 제공하지 않거나 하나라도 성공하지 않으면 승인할 수 없습니다.
변경된 작업은 취소하고 새로 등록합니다. 실행 중에는 취소할 수 없습니다.
## 자동 복구

승인한 SHA 안에서만 사람 없이 다시 시도합니다. 간격은 1분부터 두 배씩, 최대 1시간이며
12번(약 5시간) 실패하면 멈추고 알립니다.

- 실행 직전 GitHub 를 읽지 못함, 검사가 아직 진행 중: 기다렸다가 다시 확인
- 병합 응답을 잃음, 실행 중 서버 종료(10분 경과): GitHub 의 PR 상태를 읽어 병합됨/재시도/차단을 정함
- 실패 기록에는 GitHub·Cloudflare 공개 상태 페이지의 장애 공지를 덧붙임
- HEAD 나 대상 브랜치가 바뀜, 검사 실패: 자동으로 넘기지 않고 차단

### GitHub Actions 가 시작하지 못할 때 (선택)

`.atlas-work/fallback_checks.json` 에 저장소와 대신 믿을 검사 앱을 직접 적은 경우에만 적용합니다.

```json
{"owner/repo": ["cloudflare-workers-and-pages"]}
```

결제·한도로 시작조차 못 한 Actions 작업만 실패이고 적어 둔 앱의 검사가 성공이면 승인할 수 있습니다.
그 빌드가 실제로 테스트를 돌리는 저장소에만 적으세요.
대상 브랜치 SHA 확인과 GitHub 병합 사이에는 경합 가능성이 있습니다. GitHub의
브랜치 보호, 필수 검사 및 최신 브랜치 요구 설정을 함께 사용하세요.

## CLI

```sh
python bbs_release.py enqueue owner/repo 123 --due 2026-12-29T09:00:00+09:00
python bbs_release.py list
python bbs_release.py action JOB_ID approve --confirmation FULL_HEAD_SHA
python bbs_release.py action JOB_ID pause
python bbs_release.py action JOB_ID delay --due 2026-12-29T10:00:00+09:00
python bbs_release.py action JOB_ID resume
```

승인은 사용자가 해당 SHA의 병합을 명시적으로 승인한 경우에만 실행합니다.
실제 배포는 저장소에 연결된 배포 시스템이 담당합니다. 이 대기열은 임의의
배포 명령을 실행하지 않습니다. GitHub deployment 기록은 실제 서비스 응답까지
보증하지 않으므로 운영 주소의 버전도 확인하세요.

## 모바일과 ChatGPT

로컬 화면은 모바일 너비를 지원합니다. 원격 사용에는 운영자가 별도로 설치한
인증된 HTTPS 프록시 또는 보안 브리지가 필요합니다. Atlas 서버는 기본적으로
127.0.0.1에만 바인딩됩니다. 인터넷에 포트 3849를 직접 공개하지 마세요.
프록시는 인증을 강제하고 백엔드 Host를 127.0.0.1:3849로 전달해야 합니다.
원격 API는 Authorization: Bearer 토큰을 전달해야 합니다. 토큰은
`python bbs_api.py`로 로컬에서 생성·조회합니다. 토큰 파일은 .atlas-work에
보관됩니다. 토큰을 저장소나 대화에 올리지 마세요. 원격 화면은 토큰을 메모리에만 보관합니다.

ChatGPT Actions는 로컬 주소에 직접 연결할 수 없습니다. 인증된 HTTPS 브리지의
주소로 bbs-openapi.json의 servers URL을 교체하고 GPT 구성에서 Bearer 인증을
설정하세요. 사용 중인 ChatGPT 제품에서 Actions를 지원해야 합니다.
일반 ChatGPT 대화에 파일을 올리는 것만으로 실행 권한이 생기지는 않습니다.
에이전트는 사용자의 명시적 승인 없이 approve를 호출하면 안 됩니다.

### Cloudflare 나 Actions 가 검사를 못 할 때 (선택)

`.atlas-work/local_checks.json` 에 저장소별 검사 명령을 직접 적고, PC 에서 실행합니다.

```json
{"owner/repo": [["npm", "ci"], ["npm", "test"]]}
```

```sh
python bbs_release.py verify owner/repo 123
```

해당 HEAD 를 새로 받아 명령을 돌립니다. **PR 의 코드가 이 PC 에서 실행되므로** 본인 저장소의
변경을 검토한 뒤에만 쓰세요. 통과해도 다음만 대신합니다: 결제·한도로 시작 못 한 Actions,
Cloudflare 장애 공지 중에 멈춘 빌드(실패로 끝난 빌드는 major 이상 장애일 때만).
그 밖의 실패한 검사는 그대로 차단합니다. 승인 절차는 같고, 새 커밋이 오면 다시 돌려야 합니다.
Windows 에서 `npm` 은 `npm.cmd` 로 적으세요.

Cloudflare 에서 운영 중인 웹사이트의 대체 호스팅은 이 기능에 포함되지 않습니다.

## 서버 자동 재시작

`launch_ai_hub_atlas.bat`(또는 `python supervise.py`)로 켜면 서버가 비정상 종료될 때 2초부터
간격을 늘려 다시 켭니다. 10분 안에 6번 꺼지면 멈추고 `.atlas-work/supervise.log` 에 이유를 남깁니다.
창을 닫거나 Ctrl+C 로 끄면 다시 켜지 않습니다. 서버가 켜진 채 응답만 멈춘 경우와
PC 재부팅 뒤 자동 실행은 다루지 않습니다.

## 검사가 실패로 보일 때

작업이 시작도 안 한 실패(결제·무료 시간 한도)는 BBS 가 따로 알려 줍니다. 코드 문제로 단정하지 말고
재실행을 반복하지 마세요. 승인 조건(모든 검사 성공)은 그대로입니다.

반복되는 실패는 `python run_diagnostics.py owner/repo` 로 먼저 나눠 봅니다. 최근 실행의 작업·단계
정보만 읽고(로그·비밀값은 읽지 않음) 결제·한도, 러너 초기화 실패 의심, 실제 작업 실패, 원인 미확인으로
나누며 같은 실패가 2번 이상이면 `repeated` 로 표시합니다. "의심"은 승인 조건을 바꾸지 않습니다.

## 검사

`python -m unittest -v test_bbs_release`로 모의 GitHub 검사와 예약·충돌·실패
처리를 확인합니다. 실제 병합과 배포는 별도의 운영 검증이 필요합니다.

## For AI 할 일은 Task ID 하나로 점유 (2026-12-29)

- 일을 잡기 전 `POST /api/work/check-in` 에 `task_id`(For AI Task ID)를 넣습니다. 같은 ID는 설명이 달라도 같은 일입니다.
  `reuse_completed` 면 다시 하지 않고, `duplicate_active` 면 다른 곳이 하는 중입니다.
- 다른 곳(클라우드, 다른 컴퓨터, 사람)에서 끝난 일은 `POST /api/work/done`
  `{"task_id": "...", "owner": "...", "result": {"evidence": "PR·커밋·주소"}}` 로 적습니다. 증거 없이는 거절됩니다.
- For AI 시트의 `처리장부` 탭이 클라우드 쪽 같은 기록입니다. 잡기 전에 ID가 거기 있으면 건너뜁니다.
- 접수(For AI에 새 줄 추가)는 점유가 필요 없습니다. 기존 줄을 고치거나 코드·운영을 바꿀 때만 점유합니다.


## 원격 상시 승인과 배포 대기열

Brainwire의 `.atlas/release.json`에 있는 상시 정책은 기본 브랜치에 병합된 뒤에만 적용됩니다.
저장소 소유자가 작성한 `deploy-queue` PR 중 허용된 게임 폴더의 추가·수정만 대상으로 합니다.
삭제, 이름 변경, 공유 코드, 인증·배포 설정, 워크플로 변경은 수동 검토가 필요합니다.
정책은 새 HEAD에도 적용되지만 매번 해당 HEAD의 검사, 최신 기준 브랜치, 충돌 여부를 재확인합니다.
소유자는 PR에 `/atlas revoke FULL_HEAD_SHA` 댓글을 남겨 해당 버전의 자동 승인을 중지할 수 있습니다.

GitHub Actions는 이벤트와 30분 주기로 대기열을 확인합니다. BBS 장부의 겹치는 점유가
있거나 장부를 읽지 못하면 병합하지 않습니다. 운영 접속자가 없는 상태를 두 번 확인한 뒤
정확한 HEAD로 병합합니다. 운영 버전을 검증할 때까지 다음 병합은 기다립니다.
GitHub 스케줄은 지연될 수 있습니다. 장부 조회와 GitHub 병합 사이의 경합 가능성은 남으므로
브랜치 보호에서 최신 기준 브랜치와 필수 검사를 요구하세요.

### 최초 연결

1. Brainwire의 자동화 PR을 검토하고 병합합니다. 이 변경에는 쓰기 권한 워크플로가 포함됩니다.
2. Brainwire 저장소의 Actions 비밀 `ATLAS_BBS_READ_TOKEN`에
   `ai-hub-atlas` 저장소의 Contents 읽기만 허용된 토큰을 등록합니다.
   비밀을 코드나 대화에 남기지 마세요. 토큰이 없으면 자동 병합은 차단됩니다.
3. Actions를 활성화하고 워크플로를 수동 실행해 장부 접근과 운영 상태를 확인합니다.
   Cloudflare의 Git 연동은 별도 배포 경로입니다. 현재 확인된 공개 주소의 운영 버전 응답이 있어야 완료로 기록됩니다.
   보조 주소 imdisablebutgoddisable.workers.dev는 연결 오류가 있어 검증 대상에서 제외했습니다.
   해당 주소를 다시 운영할 때는 정상 응답을 확인하고 deployUrls에 추가하세요.

기존 로컬 예약 작업의 SHA별 승인 규칙은 그대로 유지됩니다. 상시 정책은 위 원격 대기열에만 적용됩니다.

## 올리기가 막힐 때: safe_push.py (2026-12-29)

커밋한 저장소 폴더에서 `python <atlas>/safe_push.py` 를 실행합니다. 내 gh 계정(delight0517,
delight0517-art)을 차례로 시도해 **새 브랜치와 초안 PR** 로 올립니다. 강제 push·병합·배포는 하지 않고,
같은 커밋을 두 번 실행해도 새로 생기는 것이 없습니다. BBS 점유를 읽지 못해도(404 등) 이 방식으로
올리고, 병합 전에만 점유와 최신 버전을 확인합니다.

- 계정은 PC에서 `gh auth login` 으로 한 번씩 로그인해 둡니다. 토큰은 저장하거나 출력하지 않습니다.
- GitHub 는 권한 없는 비공개 저장소에 404 를 줍니다. 그 계정을 협업자로 추가해야 읽힙니다.
- Actions 결제·한도는 저장소 소유자 기준이라 계정을 바꿔도 풀리지 않습니다.
