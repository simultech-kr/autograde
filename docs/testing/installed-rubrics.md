# Python 기관 설치판 인수 시험

[수업별 IDE 창 공유 설정](../operations/classroom-polling.md) · [Mac 0.5.41과 두 서버의 검증 결과](classroom-polling.md)

[Ubuntu 0.5.40 편집기와 표준판 서버](ubuntu-seat-0540.md)도 별도로 연결했습니다. 학생 측 실행 환경은 Ubuntu x86-64 컨테이너이며, 설치와 교체 복원을 진행한 서버는 Apple Silicon Mac입니다.

표준판의 [후속 Mac IDE 시험](mac-seat-0540.md)에서 실제 편집기 창으로 두 학생의 좌석 교대, 서버 재설치 후 작업본 복원과 재제출을 확인했습니다. 아래는 두 서버 설치판 자체의 검증 기록입니다.

2026년 12월 28일 · Mac ARM64 한 대 · 합성 수업 · [설치 담당자용 절차](../operations/rubric-installation.md)

**표준판과 Google 선택판 모두 설치, 수업 진행, 교체 설치 후 복원과 재제출을 통과했습니다.** 두 ZIP 모두 신규 시험용입니다. 교수자 평가 3건을 보존하고 학생의 공식 점수와 분리하는 것이 이번 인수 기준입니다.

| 설치판 | 설치 ZIP의 SHA-256 | 실행 기록 |
| --- | --- | --- |
| 표준 | `c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af` | [표준판](assets/installed98/standard.json) |
| Google 선택 | `0d7f567c3fcce677a03514111a96d2e9af115261badb22f7809bf124f8b87c23` | [선택판](assets/installed98/google.json) |

[제작 기록](assets/installed98/release.json) · [소스 기록](assets/installed98/source.json) · [반복 제작 대조](assets/installed98/repeat.json) · [증빙 파일 지문](assets/installed98/SHA256SUMS)

## 전달물 확인

설치 입력 456개와 제작 전용 파일 18개를 별도 Git 번들로 고정했습니다. `d4ee4e6a1a4d`는 이 번들 안에서만 사용하는 합성 커밋입니다. 기존 개발 브랜치에 같은 커밋이 있을 필요가 없습니다. 독립된 두 작업 경로에서 각각 제작한 ZIP 두 개, `START.html`, `release.json`, `SHA256SUMS` 다섯 파일의 바이트가 모두 일치했습니다. 설치 서버의 Python wheel도 두 판에서 같습니다.

[오프라인 첫 화면 검증](assets/installed98/offline.json)에서 가로 320, 375, 640, 641, 768, 1024, 1440픽셀마다 설치판을 전환했습니다. 다운로드 대상, 지문과 명령이 함께 바뀌었고 가로 넘침과 외부 요청은 없었습니다. 두 판의 안내 문서에서 내부 링크 31개와 셸 예제 35개의 구문을 확인했습니다.

[데스크톱 화면](assets/installed98/desktop.png) · [모바일 화면](assets/installed98/mobile.png)

## 설치판마다 확인한 동작

1. 담당자용 ZIP을 대조하고 새 경로에 준비한 뒤 같은 경로의 재사용이 거부되는지 확인했습니다. 실제 설치 도구로 `plan`, `preflight`, `install`, 재설치 점검, 서버 기동·상태·연결 확인과 중지를 실행했습니다.
2. 첫 관리자 MFA 등록, 분반 개설, 개인 교수자 권한 부여, 분반별 결과 화면 전환을 확인했습니다. 권한 부여 전에는 분반 존재 여부를 노출하지 않도록 HTTP 404를 반환했습니다.
3. 학생이 가입하고 허용 명단과 매칭한 뒤 IDE API로 과제를 수령하고 시작 파일을 받았습니다. 문법 오류, 부분 정답, 정답의 공식 점수는 0, 60, 100점입니다. 교수자가 Chrome에서 각 제출을 검토한 뒤에도 학생에게 표시된 점수가 같았습니다.
4. 평가 전 백업의 이력 차이, 설치 프로필과 다른 루브릭 설정, 다른 데이터 경로, 평가 저장소 누락을 각각 감지했습니다. 설정 오류를 먼저 해결해야 백업을 다시 만들 수 있습니다.
5. 서버를 중지하고 기존 설치를 따로 옮겼습니다. 같은 절대 경로에 새로 설치한 뒤 이전 백업 복원을 거부하고 최신 백업으로 복원을 연습한 후 적용했습니다. 교수자 웹과 학생 IDE API의 기존 세션은 거부됐습니다. 재인증 후 분반 설정과 원래 평가 3건을 대조했습니다. 다시 제출한 부분 정답은 현재 60점, 이전 최고 100점으로 표시됐습니다.
6. 합성 수업을 보관한 뒤 이전 자료를 되살리는 복원은 거부됐습니다. 보관 후 새 백업으로 복원을 연습했을 때 개인 제출과 비공개 평가가 각각 0건이었습니다.

두 판에서 각각 세 차례 내부 경로 8개와 로컬 HTTPS 경로 8개를 확인했습니다. 반복 응답 96건과 [회귀시험 942건](assets/installed98/tests.json)은 따로 집계했습니다. 예비 시험에서 권한 미부여 응답을 403으로 예상해 실패했고, 기존 권한 정책을 확인해 시험의 기댓값을 404로 바로잡았습니다. 이전 실습 ZIP도 지문 불일치로 제작이 중단돼 검증한 입력으로 다시 제작했습니다.

## 재현과 자동 정리

시험 저장소의 루트에서 일반 사용자로 실행합니다. 이 시험은 실제 계정이나 운영 설정을 받지 않습니다. Python 3.12 시험 환경에 프로젝트 의존성, pytest와 Playwright를 준비하고 Chrome, Node.js, Nginx, Docker, 해당 CPU용 채점 이미지를 미리 설치합니다. 시험한 구성은 Node.js 26.13.0, Nginx 1.31.10, Docker Desktop의 Linux ARM64와 채점 작업자 두 개입니다. 18080~18082 포트를 비워야 합니다.

아래는 macOS에서 두 판을 순서대로 시험하는 예입니다. `media`와 `cache`를 실제 절대 경로로 바꾸세요. 캐시는 별도로 준비한 `standard`, `google` 폴더 각각에 `wheels`와 `npm/_cacache`가 있어야 합니다. 경로가 짧은 별도 디렉터리를 사용해야 제어 소켓 경로 제한을 지킬 수 있습니다.

```sh
set -eu
media=/path/to/Autograde-Portal-Python-d4ee4e6a1a4d
cache=/path/to/airgap
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
parent=$(mktemp -d /private/tmp/agcheck.XXXXXXXX)
printf '%s\n' "$parent"
for edition in standard google; do
  case "$edition" in
    standard) pin=c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af ;;
    google) pin=0d7f567c3fcce677a03514111a96d2e9af115261badb22f7809bf124f8b87c23 ;;
  esac
  python3.12 -IB tests/isolated/check_rubric_installation.py \
    --operator "$edition" --archive "$media/Autograde-Portal-$edition.zip" \
    --sha256 "$pin" --offline "$cache/$edition" --image "$image" \
    --output "$parent/$edition"
done
```

[시험 프로그램](../../tests/isolated/check_rubric_installation.py)은 합성 수업과 임시 인증서를 사용합니다. 설치 파일 지문과 결과를 재확인한 뒤 성공한 시험의 임시 설치본만 자동으로 지우고 `summary.json`을 남깁니다. 실패한 시험 경로에는 인증 자료가 있을 수 있으므로 담당자만 접근하도록 유지합니다. [정리 기록](assets/installed98/storage.json)에는 제작과 회귀시험까지 합친 논리 파일 크기가 들어 있습니다.

## 판매 전 남은 검증

- 별도 장비로의 복구와 배포 중인 이전 버전에서의 갱신은 이번 시험 범위 밖입니다. 기관의 실제 네트워크, 인증서 체인, 다른 학생 좌석과 실물 IDE로 인수 시험을 진행해야 합니다.
- Nginx는 생성한 설정의 시험 사본으로 루프백 주소만 수신했습니다. Chrome은 시험 인증서 오류를 허용했습니다. 외부 도메인 신뢰나 운영 인증서 검증을 대신할 수 없습니다.
- Google 선택판은 설치와 인증 라이브러리 로딩을 확인했습니다. 기관 OAuth 및 Classroom 계정을 사용한 실서비스 연결은 별도 시험입니다.
- 두 판은 서명 전 평가판입니다. 지문은 파일 일치 여부를 확인하는 데 사용합니다. 기관 배포 서명과 승인, 채점 이미지 및 라이선스 검토를 별도로 완료해야 합니다.
