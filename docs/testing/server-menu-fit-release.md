# R10.49.54 포털 메뉴·배포 시험 기록

[운영 절차](../operations/server-54.md) · [첫 수업 안내](../guide/first-class.html) · [메뉴 수정 전후](portal-menu-fit.html) · [설치 판정](assets/portal54/acceptance.json) · [기록별 SHA-256](assets/portal54/SHA256SUMS)

**2026년 12월 27일 판정** — 내부 모의 수업 시험 통과. 외부 배포 승인은 보류한다. 별도 장비에서 합성 수업과 임시 계정으로 시험했다. 운영 사이트와 실제 수업, 학교 네트워크 설정은 변경하지 않았다.

## 사용자가 볼 수 있는 변화

| 시험 | 관찰 결과 |
| --- | --- |
| 교수자가 과제·분반을 바꾸거나 권한을 다시 확인함 | 포털 공통 업무는 상단, 수업 업무는 왼쪽에 유지된다. 1100px 이하에서는 **수업 메뉴**로 같은 목록이 열린다. 접근할 수 없는 수업 정보는 보여주지 않는다. [전환 예시](portal-section-menu.html#access) |
| 짧은 노트북에서 수업 설정과 결과 조회 | Mac에 설치한 두 판의 신규·갱신 경로마다 교수자 배치 36개, 권한 전환 24개, 짧은 창 6개를 측정했다. 화면 높이 320·340px에서도 선택한 메뉴가 보였다. 본문 자동 이동은 최대 0px이고 직접 조정한 스크롤 위치는 유지됐다. |
| 학생이 과제·자료·점수 탭을 전환함 | 길이가 다른 합성 수업명 두 개로 너비 320~1366px 10종을 시험했다. Mac 각 경로에서 60가지 배치를 확인했다. 수업 탭의 최대 이동은 0px이었다. 680px에서 44px씩 이동하던 사례는 [좌표와 화면](portal-navigation.md)에서 볼 수 있다. |
| 점수 확인 후 자료 목록으로 뒤로가기 | 지연된 수업 응답을 기다린 뒤 원래 페이지를 한 번 조회한다. 새 필터에서는 1페이지로 돌아간다. [브라우저 상태 회귀 검사](../../web/tests/student-course-login.test.ts) |
| 교수자가 학생용 안내를 저장함 | 학번·비밀번호와 Google 계정용 안내를 분리했다. 역할 3개, 로그인 방식 2개, 너비 8개, 밝은·어두운 테마를 조합한 96개 화면에서 제목·버튼·첫 단계 위치가 유지됐다. 선택한 역할의 안내만 저장했으며 각 1쪽으로 인쇄됐다. [결과](assets/portal54/handbook/report.json) · [교수자 예시](assets/portal54/handbook/teacher-portal.png) · [학생 예시](assets/portal54/handbook/student-google.png) |

## 실제 설치와 수업

아래 표는 최초 검증 시점의 결과다. 이후 [휴대용 점검 도구와 Ubuntu 추가 검증](ubuntu-x86-classroom.md)에서 개발 저장소 없이 실행하는 절차와 추가 시험의 범위를 확인할 수 있다.

| 대상 | 시험 | 표준판 | Google 연동판 |
| --- | --- | --- | --- |
| Apple Silicon Mac | 신규 설치 → 수업 → 새 설치에 복원 | [123.3초](assets/portal54/mac-new/standard.json) | [169.2초](assets/portal54/mac-new/google.json) |
| Apple Silicon Mac | .53 → .54 → .53 | [212.1초](assets/portal54/mac-update/standard.json) | [202.2초](assets/portal54/mac-update/google.json) |
| Ubuntu 24.04.5 ARM64 VM | 신규 설치 → 수업 → 새 설치에 복원 | [279.2초](assets/portal54/ubuntu-new/standard.json) | [264.3초](assets/portal54/ubuntu-new/google.json) |
| Ubuntu 24.04.5 ARM64 VM | .53 → .54 → .53 | [156.6초](assets/portal54/ubuntu-update/standard.json) | [173.9초](assets/portal54/ubuntu-update/google.json) |

위 시간은 설치와 합성 수업 등을 포함한 시험 도구의 실행 시간이다. 수업별 응답 속도나 장애 복구 시간의 보장값으로 사용할 수 없다.

- **데이터 보존** — 시험 학생이 60점, 100점, 60점을 받았다. 마지막 제출의 점수는 60점, 이전 최고점은 100점이었다. 세 제출 원본, 다운로드 기록, 교수자 다중 인증, 개인 자료와 작성 중인 코드, 성적 CSV·ZIP을 확인했다. 복귀는 프로그램만 교체했다.
- **실패 복구** — Mac 갱신에서 디렉터리 교체 중 강제 중단과 CSS 누락을 재현하고 복구했다. 잘못된 지문과 오래된 백업을 거부했다. Ubuntu VM에서는 HTTPS·채점과 복원·복귀를 확인했다. Ubuntu 브라우저 화면이나 강제 중단 복구까지 검증한 범위는 아니다.
- **기종** — [Ubuntu ARM64](assets/portal54/compact-linux/arm64.json)와 [Ubuntu x86-64](assets/portal54/compact-linux/amd64.json) 컨테이너에서 두 판을 각각 오프라인 설치·빌드했다. 준비 단계의 APT 통신은 허용했다. x86-64 실수업, 교내 외부 접속과 인증서 신뢰, 실계정 Google OAuth·Classroom 동작은 현장 확인이 남았다.
- **설치 안내** — [파일 선택](assets/portal54/picker/report.json), [설치 설정](assets/portal54/ui/report.json), [갱신 및 복귀](assets/portal54/update-ui/guide.json), [운영 보고서](assets/portal54/operator/report.json)를 오프라인 브라우저에서 확인했다. 잘못된 상태 보고서 18종을 거부했다.
- **파일 수령** — [Mac CLI](assets/portal54/intake-cli.json)와 [브라우저](assets/portal54/intake-ui/report.json)에서 7개 파일을 확인했다. .53 내부 ZIP과 .54 갱신본으로 복원한 6종이 .54 설치본 내부 ZIP과 같았다. [Ubuntu ARM64](assets/portal54/intake-linux/arm64.json)와 [x86-64](assets/portal54/intake-linux/amd64.json)에서도 표준판 수령과 갱신본을 확인했다. 일회용 시험 키만 사용했다.

## 재현과 확인

기관 내부 개발용 절차다. 평가판 파일은 Git 저장소 밖에 둔다. 전산 담당자의 시험 설치에는 위의 [운영 절차](../operations/server-54.md)를 사용한다.

**이미 생성된 묶음 확인**은 저장소 루트에서 아래처럼 실행한다. 첫 명령은 실제 설치·갱신 ZIP 7개와 안내, 수령 도구, 구성요소 검토 자료를 대조한다. 두 번째는 실제 압축 파일과 보관된 시험 기록을 교차 검사한다. 출력 경로는 새 파일이어야 한다.

```sh
out="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/build_portal_trial.py --check "$out"
tmp="$(cd "$(mktemp -d)" && pwd -P)"
python3.12 -ISB tests/isolated/check_fit_release.py \
  --evidence "$PWD/docs/testing/assets/portal54" \
  --server "$out/Autograde-Server-R10.49.54" \
  --update "$out/Autograde-Portal-Update-R10.49.54" \
  --output "$tmp/acceptance.json"
cmp "$tmp/acceptance.json" docs/testing/assets/portal54/acceptance.json
(cd docs/testing/assets/portal54 && shasum -a 256 -c SHA256SUMS)
```

**묶음 재생성**에는 내부 보관 원본이 필요하다. `--media` 아래에 .50 Ubuntu Field, .50 Portal Evidence와 교정본, .50 Portal Inspect, .18 Mac 패키지 원본을 둔다. 입력 원본 밖의 새 출력 경로를 지정한다. .54 갱신 ZIP은 원본 지문을 먼저 대조하고 두 서버 멤버만 읽는다. 갱신 ZIP의 프로그램은 실행하지 않는다.

```sh
python3.12 -ISB scripts/build_portal_trial.py \
  --media "$out" --output "$tmp/trial" \
  --update "$out/Autograde-Portal-Update-R10.49.54/Autograde-Portal-Update-R10.49.54.zip"
python3.12 -ISB scripts/build_portal_trial.py --check "$tmp/trial"
```

두 서버 원본이 있다면 `--update` 대신 `--preview`에 `Autograde-Operations-standard-trial.tar.gz`와 `Autograde-Operations-google-trial.tar.gz`가 있는 폴더를 지정한다. 양쪽에서 재생성한 5개 폴더의 모든 파일이 일치했다. [묶음 결과](assets/portal54/media-checked.json) · [설치본 6개](assets/portal54/delivery-checked.json) · [수령 도구](assets/portal54/intake-recheck.json)

**소스 검증**은 [재현 기록](assets/portal54/reproduced.json)에서 확인한다. 기존 실습 파일과 배포 메타데이터를 보존하고 체크아웃 430개 입력을 대조했다. .53 대비 입력 7개와 자체 Python wheel이 바뀌었다. 두 서버 원본은 재생성 결과가 각각 동일했다. [회귀 시험](assets/portal54/regression.json)에는 Python [38개 테스트 파일](assets/portal54/tests.txt)과 웹 검사·타입 검사 결과가 있다.

## 외부 배포 보류 사유

[외부 의존성 비교](assets/portal54/dependencies.json)에서 96개 외부 패키지의 묶음 6개가 .53과 일치했다. [구성 명세 7개](assets/portal54/review-schema.json)의 CycloneDX 1.6 형식과 [검토 화면](assets/portal54/review-browser/summary.json)을 확인했다. 범위는 배포 파일에 한정된다. [검토 내역](assets/portal54/review-check.json)의 출처 24건, 버전 8건, 누락 6건, 추가 5건은 미결이다. 각 항목의 근거, 발행자 실서명, 대상 기관 환경의 인수 기록이 필요하다. [.54 출처와 검토 요청서 대조](server-sources-54.md) · [상용 운영 전 점검](../operations/commercial-readiness.md)
