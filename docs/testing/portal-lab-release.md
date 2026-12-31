# R10.49.49 수업 포털 시험 기록

[배포 자료 추가 검증](portal-evidence.md)에서 아래 38개 검토 대상과 이후 실습실 ZIP에 포함된 파일을 대조했습니다. 공급자 확인과 제품 계약 검토는 별도로 남아 있습니다.

[교수자·학생 화면 비교](portal-lab-release.html) · [설치와 갱신](../operations/portal-lab-release.md) · [Ubuntu 모의 수업과 작업자 비교](portal-field-49.md) · [이전 .48 시험](portal-lab.md)

**판정은 기관 시험용입니다.** 아래 결과는 모의 계정을 사용한 내부 검증입니다. 학교의 운영 서비스, 실제 학생, 외부 Google 계정에는 접속하지 않았습니다. Ubuntu 시험은 ARM64 가상 머신에서, 40명 부하 시험은 Apple Silicon 호스트에서 수행했습니다.

## 학생이 실제 점수를 확인하는 흐름

회의용 `Autograde-Portal-Review-R10.49.49.html`에는 모의 수업 캡처 33장을 넣었습니다. 이 파일 하나로 교수자·학생 화면을 비교하고 필요한 화면을 PNG로 저장할 수 있습니다. [단일 HTML 시험](assets/portal49/portable.json)에서 외부 요청 없이 화면을 열고 크기를 바꾼 뒤 원본 이미지와 대조했습니다. 채점 흐름 3장은 1366px에서 촬영했습니다.

[화면 9개](assets/portal49/geometry.json)를 320, 375, 640, 768, 1100, 1101, 1366, 1920px에서 확인했습니다. 교수자의 담당 수업·수업 선택·수업 개요·과제 관리·제출 현황·실습 교실에서 같은 권한의 업무 12개를 같은 순서로 확인했습니다. 학생의 과제·자료·점수는 같은 탭 위치를 사용합니다. 72개 조합에서 문서 가로 넘침과 검사 대상의 크기 오류가 없었습니다. [화면 비교 도구](assets/portal49/gallery.json)는 Chrome 오프라인에서 너비 선택과 앞뒤 이동을 포함해 156개 조합을 확인했습니다.

[채점 대기](portal-lab-release.html#queued) → [채점 중](portal-lab-release.html#running) → [점수 공개](portal-lab-release.html#published)에서 최신 0점과 이전 최고 80점을 확인했습니다. [브라우저 측정](assets/portal49/timing.json)은 동일한 접수번호에 모의 상태 응답을 주었을 때 3.039초, 1.016초, 15.019초 간격으로 다시 조회했습니다. 실제 채점 지연은 아래 별도 시험에서 측정했습니다.

## 같은 IP에서 40명씩 두 번 제출

macOS ARM64, 로컬 HTTPS와 Docker, 작업자 4개, 새 설치의 Nginx 예시를 사용했습니다. 각 시험에서 첫 제출 40건과 재제출 40건을 처리했습니다. 웹은 표준판, IDE API는 Google 연동판에서 시험했습니다. 같은 좌석의 판별 성능을 비교한 실험은 아닙니다.

| 항목 | [표준판 웹](assets/portal49/default-standard-web.json) | [Google 연동판 IDE API](assets/portal49/default-google-ide.json) |
| --- | ---: | ---: |
| 접수까지 가장 긴 시간, 최초 / 재제출 | 0.543 / 0.445초 | 0.543 / 0.759초 |
| 채점 결과까지 가장 긴 시간, 최초 / 재제출 | 18.398 / 18.547초 | 19.066 / 19.115초 |
| 웹 점수 조회 성공까지 가장 긴 시간, 최초 / 재제출 | 19.023 / 19.058초 | 측정 범위 밖 |
| 결과 대조 / 이전 점수 대조 / 로그아웃 | 80 / 40 / 40건 | 80 / 40 / 40건 |
| 점수 상승 / 하락 / 중복 요청 대조 | 20 / 20 / 16건 | 20 / 20 / 16건 |
| HTTP 429로 재시도 | 0건 | 0건 |

웹에서는 학생 40명이 같은 IP로 가입하고 수강 인증을 각각 한 차례씩 동시 실행했습니다. 두 단계에 2.914초가 걸렸습니다. 교수자 인증 코드 준비는 별도로 진행했습니다. 개인 코드 복원 40건, 공지 확인 40건, 오래된 요청과 타인 접근 거절도 확인했습니다. 배포본의 기본 설정을 사용했고 .48용 보조 도구는 적용하지 않았습니다.

웹의 점수 조회는 [상태별 조회 시험](../../tests/isolated/portal_active_results.py)이 접수 후 첫 조회부터 시간을 재고 실제 HTTPS 결과를 읽은 값입니다. 조회 398회 중 95백분위는 0.474초입니다. 40대의 브라우저가 그림을 그리는 시간이나 실물 IDE 40대의 작동을 측정한 값은 아닙니다. 학교 장비의 채점 시간 보장에 사용할 수 없습니다.

## 채점 작업자의 중복 검사

[같은 과제를 번갈아 실행한 결과](assets/portal49/perf.json)입니다. 각 회차에는 학생 25명, 학생당 독립 컨테이너 5개, 작업자 4개를 사용했습니다.

| 실행 순서 | 버전 | 논리 검사 / 실제 이미지 조회 | 컨테이너 실행 / 잔여 | 전체 공개까지 |
| --- | --- | ---: | ---: | ---: |
| 1 | .48 | 25 / 25 | 125 / 0 | 18.510초 |
| 2 | .49 | 25 / 12 | 125 / 0 | 17.888초 |
| 3 | .49 | 25 / 14 | 125 / 0 | 15.635초 |
| 4 | .48 | 25 / 25 | 125 / 0 | 14.861초 |

동일한 채점기에서 런타임·실행기·이미지 다이제스트가 같은 검사가 겹칠 때만 결과를 공유합니다. 진행 중인 검사가 끝나면 다음 요청에서 다시 검사합니다. 이미지 조회는 두 회 합계 50회에서 26회로 줄었습니다. 다른 가상 머신 작업과 호스트를 공유했고 소요 시간 범위가 겹칩니다. 전체 채점의 속도 향상은 입증되지 않았습니다.

## 새 설치, 갱신 및 복원

| 환경 | 표준판 | Google 연동판 | 확인 범위 |
| --- | --- | --- | --- |
| [Ubuntu 24.04.5 ARM64 새 설치](assets/portal49/ubuntu-run.txt) | [복원 기록](assets/portal49/ubuntu-run-standard.json) | [복원 기록](assets/portal49/ubuntu-run-google.json) | MFA, 분반, 60 → 100점, 새 환경에 복원 후 60점, 이전 최고 100점 |
| [Ubuntu ARM64 .48 → .49](assets/portal49/ubuntu-up.txt) | [전환 기록](assets/portal49/ubuntu-up-standard.json) | [전환 기록](assets/portal49/ubuntu-up-google.json) | 수업이 있는 설치, 이전 제출 2건, 갱신 뒤 제출과 백업 복원 |
| macOS ARM64 .48 → .49 | [전환 기록](assets/portal49/mac-up-standard.json) | [전환 기록](assets/portal49/mac-up-google.json) | 디렉터리 전환 중 강제 종료, CSS 누락 후 복구, 재실행, 제출본 3개 대조 |

Ubuntu는 외부 네트워크를 끈 일회용 가상 머신입니다. .46 현장 묶음의 의존성 캐시와 채점 이미지를 재사용했습니다. 설치 서버와 전환 도구는 이번 판의 실제 ZIP에서 검증한 바이트를 사용했습니다. 실제 기관의 인증서·방화벽·DNS와 Google 연동은 현장 확인이 필요합니다.

[시작 메뉴](assets/portal49/operator.json), [설치 ZIP 선택과 계획](assets/portal49/install-qa.json), [갱신 가이드](assets/portal49/update-start.json), [두 판의 인계 화면](assets/portal49/update-handoff.json)도 확인했습니다. Windows WSL2는 설치 계획만 확인했습니다. 인계 화면의 입력은 Mac 시험 자료이며 화면 점검 자체는 서버를 바꾸지 않습니다.

## 개발사 재현

소스 보관본의 `README.md` 절차로 두 차례 독립 빌드한 결과 설치 ZIP과 서버 아카이브가 각각 일치했습니다. 입력 목록의 SHA-256은 `5aaa4a81f1ab15b059abbed01418434e5b6979c2e7f7aa9a139a2d131a9160d4`입니다. 기존 작업 트리와 별도로 만든 재현 전용 Git 스냅샷입니다.

개발 저장소 루트에서 아래 변수를 절대 경로로 지정합니다. `INSTALL`은 빌드한 설치판 폴더, `WORK`는 비어 있는 별도 작업 폴더, `CHECK`는 검토한 `Autograde-Portal-Check.zip`, `PROXY`는 .48 전용 `Autograde-Portal-Lab-Proxy-R10.49.48.zip`입니다. 출력 파일은 새로 만듭니다.

```bash
(
set -eu
umask 077
update="$WORK/Autograde-Portal-Update-R10.49.49.zip"
python3.12 -ISB scripts/build_portal_update.py --target R10.49.49 --portal "$INSTALL" --output "$update"
python3.12 -ISB scripts/assemble_lab_delivery.py --install "$INSTALL" --update "$update" \
  --check "$CHECK" --proxy "$PROXY" --output "$WORK/Autograde-Portal-R10.49.49" \
  --operator-zip "$WORK/Autograde-Portal-R10.49.49-Operator.zip"
cd "$WORK"
printf '%s  %s\n' 8a0b977d621b7892dbb901e658583bc4d20576985e8bf2e40a5e865efd085449 \
  Autograde-Portal-R10.49.49-Operator.zip | shasum -a 256 -c -
)
```

[버전별 핀과 데이터 전환](../../scripts/portal_update/lab_release.py)과 [조립·변조 검사](../../tests/unit/test_portal_lab_release.py)를 확인합니다. 운영자 ZIP은 파일 9개로 구성되며 소스 보관본·서명 키·시험 기록을 포함하지 않습니다. 개발용 브라우저 시험에는 Playwright와 Chrome이 필요합니다.

화면 자료를 재현할 때는 시험용 Python 환경에서 아래 명령을 실행합니다. 산출물은 아직 없는 파일 경로에 저장하세요. 마지막 검사는 설치용 해시, Ubuntu의 전환 기록, 채점 건수와 메뉴 위치를 대조합니다.

```bash
page="$WORK/Autograde-Portal-Review-R10.49.49.html"
python3.12 -ISB scripts/pack_portal_lab_gallery.py "$page"
python3.12 -IB tests/isolated/check_portal_lab_gallery.py --standalone "$page"
python3.12 -B -m pytest -q tests/unit/test_portal_lab_evidence.py
```

## 출하 전 남은 항목

[무결성 및 구성요소 화면 시험](assets/portal49/auxiliary.json)은 폐기용 키로 수행했습니다. 실제 발행 서명은 없습니다. 구성요소 254건 중 38건에 검토 사유가 있고, 그 안에 고지문 누락 6건과 버전 미확인 8건이 포함됩니다. 실제 납품 환경의 의존성, 네이티브 구성요소와 채점 이미지까지 대조해야 합니다. 학교 x86-64 장비, Windows 좌석 교대, 학내망 동시 접속, Google 로그인과 Classroom 권한, 발행 서명과 담당자 승인을 [출시 판단](../operations/commercial-readiness.md)에 반영하세요.
