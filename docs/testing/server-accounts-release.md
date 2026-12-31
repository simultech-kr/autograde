# R10.49.55 교수자 계정·포털 설치 시험

[채점기까지 포함한 신규 설치 ZIP 시험](classroom-55.md)에서 통합판의 설치·복원과 화면 검증 결과를 별도로 확인할 수 있습니다. 이 문서는 서버 전용 설치와 갱신을 다룹니다.

[화면 예시](portal-accounts.html) · [첫 수업 안내](../guide/first-class-55.html) · [기관 설치와 갱신](../operations/server-55.md) · [공급자 자료 검토](../operations/server-sources-55.md) · [시험 자료 지문](assets/portal55/SHA256SUMS)

**2026년 12월 27일 · 기관 내부 평가용.** 실제 설치 파일로 합성 수업을 진행했다. 운영 사이트와 학교 네트워크 설정은 변경하지 않았다. 실제 기관에 제공하기 전에는 발행자 서명, 미확정 구성요소 43건에 대한 검토와 기관 현장 인수가 필요하다.

[설치·갱신 시험 8건의 판정](assets/portal55/acceptance.json)에서 배포 ZIP과 실행 기록을 대조했다. Mac과 Ubuntu ARM64에서 두 판 모두 신규 설치와 복원, 기존 수업 갱신과 프로그램 복귀를 통과했다.

## 화면을 비교하는 방법

[오프라인 안내 묶음](assets/portal55/walkthrough-bundle.json)을 풀고 **START.html**을 열면 개인 계정 로그인부터 볼 수 있다. 상단에서 **수업 메뉴**를 누르면 짧은 화면과 긴 수업명 예시를 전후로 비교할 수 있다. **역할 비교**에는 공유 계정을 쓰던 이전 판의 예시가 포함된다. 화면은 모의 계정으로 촬영했다. 이 자료에서 실제 분반이나 계정을 변경할 수 없다.

[데스크톱 예시](assets/portal55/bundle-ui/overview-desktop.png) · [휴대폰 예시](assets/portal55/bundle-ui/overview-mobile.png) · [Chrome 검사](assets/portal55/bundle-ui/report.json)

처음에는 320px에서 계정 안내의 여백이 공통 메뉴에도 적용돼 왼쪽 끝이 약 15px 어긋났다. 여백을 본문에만 적용한 뒤 6개 화면, 너비 14종, 테마 2종으로 168개 조합을 대조했다. 상단 메뉴 이동, 가로 넘침, 외부 요청은 없었다. 원본 이미지 76개, 키보드로 페이지를 오간 12회와 예시 전환 55개를 확인했다. [계정 안내 단독 검사](assets/portal55/walkthrough.json)는 192개 조합을 따로 시험했다.

| 확인할 작업 | 기대 결과 |
| --- | --- |
| 분반·과제를 선택하고 다른 작업으로 이동 | [상단 공통 업무와 왼쪽 수업 메뉴](portal-menu-fit.html)의 위치를 유지한다. 선택한 항목에 표시가 생긴다. 너비 1100px 이하에서는 **수업 메뉴**를 열면 같은 작업이 같은 순서로 나온다. |
| 권한 확인이 늦어지거나 회수됨 | [실습 교실·제출 현황](portal-section-menu.html#access)에서 제목과 본문이 밀리지 않는다. 권한을 잃으면 해당 수업 내용과 이동 링크를 숨긴다. |
| 관리자가 담당 교수를 선택하고 이력을 조회 | **계정·포털 → 교수자 계정 관리 → 계정별 담당 분반**에서 **이력 보기**를 누른다. 작업 종류를 **담당 분반**으로 바꾸면 [작업자·대상·해당 분반과 한국 시간](assets/faculty-accounts/grants-1366.png)이 보인다. 좁은 화면은 [기록별 카드](assets/faculty-accounts/grants-390.png)로 표시한다. |
| 관리자 재인증에 실패 | 같은 화면과 선택값을 유지한다. 비밀값은 지운다. 잘못된 재인증 요청의 HTTP 상태는 401이고, 담당 교수가 직접 관리자 이력을 요청하면 403이다. |
| 학생이 브라우저에서 재제출 | 앞선 두 점수가 60점, 100점일 때 세 번째 60점 제출은 **최신 60점 · 이전 최고 100점**으로 보인다. 개별 소스 3개와 내보낸 점수표도 대조한다. |

[개발 중 계정 화면 시험](faculty-accounts.md)과 설치본을 구분했다. Mac에서 설치·갱신 4회 각각 Chrome으로 교수자 화면 36개 배치, 권한 전환 24회, 계정 관리 30개 배치와 학생 화면 60개 배치를 확인했다. 계정의 5개 탭을 화면 너비 320, 390, 768, 1100, 1101, 1366px에서 확인했다. 과목명이 긴 학생 탭과 짧은 노트북의 메뉴도 포함했다. Ubuntu의 서비스 시험은 HTTPS 요청과 설치 파일 대조로 진행했다.

## 실제로 실행한 시험

| 대상 | 경로 | 표준판 | Google 연동판 |
| --- | --- | --- | --- |
| Apple Silicon Mac | .55 신규 설치 → 첫 수업 → 같은 경로 재설치·복원 | [통과](assets/portal55/mac-install/standard.json) | [통과](assets/portal55/mac-install/google.json) |
| Apple Silicon Mac | .54 → .55 → .54 프로그램 복귀 | [통과](assets/portal55/mac-update/standard.json) | [통과](assets/portal55/mac-update/google.json) |
| Ubuntu 24.04 ARM64 가상 서버 | .55 신규 설치 → 첫 수업 → 같은 경로 재설치·복원 | [통과](assets/portal55/ubuntu-install/standard.json) | [통과](assets/portal55/ubuntu-install/google.json) |
| Ubuntu 24.04 ARM64 가상 서버 | .54 → .55 → .54 프로그램 복귀 | [통과](assets/portal55/ubuntu-update/standard.json) | [통과](assets/portal55/ubuntu-update/google.json) |
| Ubuntu 24.04 컨테이너 | 오프라인 설치, 패키지 검사와 Next.js 빌드 | [x86-64](assets/portal55/compact-linux/amd64.json) · [ARM64](assets/portal55/compact-linux/arm64.json) | 왼쪽 기록의 `google` 항목 |

- [단일 파일 Ubuntu 모의 수업](ubuntu-practice-55.md)에서도 ARM64 두 판의 설치·권한·복원과 재제출을 확인했다. 시험 절차와 증빙은 서버 ZIP 시험과 분리했다. [실습실 좌석 진단기 검증](seat-check-55.md)에서는 Mac 설치본을 처음 기동할 때와 복원 후에 각각 공개 경로와 화면을 점검했다.
- 신규 설치에서는 관리자의 인증 앱과 담당 교수의 분반 권한을 설정하고, 백업과 제출 이력을 확인한 뒤 같은 경로에 새로 설치했다. 복원 후 이전 IDE 세션이 거부되고 관리자 이력과 코드가 남는지 확인했다.
- 갱신에서는 교체 도중 강제 종료와 CSS 누락을 각각 재현했다. 백업이 오래됐거나 지문이 틀리면 중단해야 한다. 복귀할 때는 프로그램만 이전 판으로 되돌리며 새로 접수한 세 번째 제출본과 임시 답안, 개별 자료와 다중 인증 설정을 유지해야 한다.
- 서버 시작마다 실제 설치된 Python 코드와 배포 파일을 대조했다. .55에서 로그인 양식용 쿠키는 `/instructor/login`으로 제한된다. .54로 복귀하면 기존 경로로 돌아간다. .55 운영 도구에 .54 내부 ZIP을 주면 무결성 오류로 거부했다.
- 서비스 시험은 임시 인증서와 루프백 주소를 사용했다. 관리 화면의 외부 접속은 경고였다. Google판은 설정과 로컬 동작만 확인했다. Google 실계정 로그인과 Classroom 권한, 실제 학교 프록시에서의 쿠키 전달은 미검증이다.
- Ubuntu 컨테이너의 기본 이미지 준비에는 네트워크가 필요했다. 그 이후 인터넷을 끄고 두 CPU와 두 판의 설치·빌드를 확인했다. 이 시험은 서버를 기동하지 않는다. **.55 x86-64 실물 장비의 수업·복원·갱신은 미검증**이다. 이전 .54 단일 파일 [x86-64 시험이 중단된 구간](ubuntu-practice.md)은 별도 기록이다.
- [별도 .55 모의 수업 도구](ubuntu-practice-55.md)로는 ARM64 가상 장비와 x86-64 에뮬레이션에서 각각 두 판의 서버를 기동하고 제출·복원·재제출까지 확인했다. 실제 학교 계정과 기존 서버 갱신은 이 도구의 검증 범위에서 제외했다.

## 배포 자료와 회귀 시험

| 기록 | 확인한 범위 |
| --- | --- |
| [설치본](assets/portal55/delivery-checked.json) · [재조립](assets/portal55/delivery-reproduced.json) | 설치 ZIP 6개와 갱신 ZIP 1개를 대조했다. 안내·설치·갱신·수령·검토 폴더 5개를 다시 만들었을 때 파일 637개의 내용이 같았다. |
| [소스와 서버 원본](assets/portal55/reproduced.json) · [의존성](assets/portal55/dependencies.json) | 소스 431개와 생성 파일 3개로 두 서버 원본을 재현했다. 이전 판에서 자체 wheel의 Python 파일 5개가 바뀌고 1개가 추가됐다. 외부 패키지 96개는 같다. |
| [수령 화면](assets/portal55/intake-ui/report.json) · [수령 도구](assets/portal55/intake-cli.json) | 모의 발행자 서명으로 7개 파일을 대조하고 설치용 내부 ZIP 6개를 복원했다. 잘못된 서명·이전 판·교체된 파일과 크기 오류를 포함한 11가지 경우를 거부했다. 실제 발행자 확인은 남았다. |
| [첫 수업 안내](assets/portal55/handbook/report.json) · [갱신 절차](assets/portal55/update-ui/guide.json) | 역할·로그인 방식·밝고 어두운 테마·너비별 96개 화면과 한 장짜리 안내 6종을 확인했다. 갱신 절차는 복사 성공·거부와 스크립트가 꺼진 경우도 확인했다. |
| [검토용 화면](assets/portal55/review-ui/summary.json) · [출처 대조](assets/portal55/source-audit.json) · [공급자 회신 모의 시험](assets/portal55/source-ui/report.json) | 출처 기록 782개와 설치·갱신 파일을 대조했다. 이 자료만으로 재배포를 승인할 수 없다. |
| [회귀 시험 목록](assets/portal55/tests.txt) · [실행 결과](assets/portal55/regression.json) | 설치·갱신·복귀·수령 등 41개 파일에 있는 2,379건이 통과했다. |

[공급자 자료·계정·화면 안내 등 추가 시험](assets/portal55/supplementary.json)까지 합치면 서로 다른 55개 테스트 파일에서 **2,825건**이 통과했다. 브라우저 조합 수와 실제 설치 횟수는 이 개수에 더하지 않았다. 별도 검증에서는 VM 기록에 잘못된 쿠키 경로, 변경된 점수와 제출 이력, 권한 오류 등을 넣은 [설치 12건](assets/portal55/ubuntu-install/negative.json)과 [갱신 17건](assets/portal55/ubuntu-update/negative.json)을 모두 거부했다.

## 검증 재현

저장소 루트에서 아래를 실행한다. `../output`에는 발행 당시의 원본 파일이 있어야 한다. 첫 명령은 배포 파일을 대조하고 두 번째는 보관한 기록을 다시 판독한다. 수업 서버를 실행하거나 설치 위치를 변경하지 않는다.

```sh
set -eu
out="$(cd ../output && pwd -P)"
tmp="$(cd "$(mktemp -d)" && pwd -P)"
python3.12 -ISB scripts/build_portal_trial.py --release 55 --check "$out"
python3.12 -ISB tests/isolated/check_account_acceptance.py \
  --evidence "$PWD/docs/testing/assets/portal55" \
  --server "$out/Autograde-Server-R10.49.55" \
  --update "$out/Autograde-Portal-Update-R10.49.55" \
  --output "$tmp/acceptance.json"
cmp "$tmp/acceptance.json" docs/testing/assets/portal55/acceptance.json
(cd docs/testing/assets/portal55 && shasum -a 256 -c SHA256SUMS)
```

**화면 안내 묶음**은 운영 데이터와 연결되지 않는다. 지문이 일치하는 예시만 선택해 새 폴더에 만든다. Chrome과 Playwright가 설치된 시험 환경에서 아래처럼 검증한다.

```sh
: "${PY:?시험용 Python 경로를 지정하세요}"
tmp="$(cd "$(mktemp -d)" && pwd -P)"
python3.12 -ISB scripts/build_portal_walkthrough.py --output "$tmp/screens"
python3.12 -ISB scripts/build_portal_walkthrough.py --output "$tmp/screens" --check
"$PY" -IB tests/isolated/check_walkthrough_bundle.py --root "$tmp/screens" --output "$tmp/ui"
```

새로 수업을 실행하려면 시험 전용 Mac에 Python 3.12 시험 환경, Node.js, Chrome과 Playwright, Nginx, 로컬 Docker와 [채점 이미지](../../scripts/faculty_live.py)가 필요하다. 두 판의 Server 원본과 .55 갱신 파일을 준비하고 `PY`에 시험용 Python 실행 파일의 절대 경로를 지정한다. 다른 검사와 동시에 실행하지 않는다. 시간·증빙 지문은 실행마다 달라질 수 있다.

```sh
set -eu
: "${PY:?시험용 Python 경로를 지정하세요}"
out="$(cd ../output && pwd -P)"
run="$(cd "$(mktemp -d)" && pwd -P)"
for action in install update; do
  for edition in standard google; do
    "$PY" -IB tests/isolated/check_account_release.py "$action" \
      --media "$out" --edition "$edition" --output "$run/$action-$edition.json"
  done
done
```

Ubuntu ARM64는 [격리된 VM 재현 절차](../../tests/isolated/classroom_vm/ACCOUNTS.md)를 따른다. 각 판의 결과·입력 목록·종료 기록·결과 디스크를 대조한 뒤 개인 정보가 들어갈 수 있는 원시 로그는 공개 자료에서 제외했다.
