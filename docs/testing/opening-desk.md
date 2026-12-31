# 기관 설치와 첫 수업 검증

[전산 담당자·교수자 안내](../operations/opening-desk.md) · [구성 파일과 지문](assets/grade202/desk.json) · [코드 대조 목록](assets/grade202/source.sha256)

**2026년 12월 30일, 격리 시험 통과.** 기관의 실제 반입 및 수업 승인은 남아 있습니다. `Autograde-School-3405e7cc80d5.zip`은 488,162바이트, 12파일입니다. 이전 [설치 점검 도구](inspection-desk.md)의 검사기를 유지하고 오프라인 수령과 운영 진단을 연결했습니다. 이전 ZIP에는 새 기능이 없습니다.

## 무엇을 검증했나요?

| 시험 | 확인한 결과 |
| --- | --- |
| [표준판](assets/grade202/standard-summary.json) · [Google 연동판](assets/grade202/google-summary.json) | 임시 키로 서명한 두 목록 대조, 거부 시 준비 폴더 미생성, 재확인 후 503·504파일 준비, 검증·사전 점검·설치와 중복 설치 방지 |
| 설치 전후 | Apple Silicon에서 실제 설치본 79·87개 패키지와 명세 대조. 두 판 각각 기동 전 파일 점검, 기동·수업 후 내부와 HTTPS 각 8개 경로 통과. 종료 후 동일 경로 모두 실패 감지 |
| 시험 분반 | 개인 관리자 MFA 등록, 담당 교수자 권한 부여 전후 확인, 운영 진단 권한 분리. 시험 학생 2명 중 1명의 Python 최초 제출 100점, 재제출 60점. 최신 60점·이전 최고 100점, 보고서 3버전, 다른 학생 자료 격리와 백업 접수 2건 확인 |
| 의도한 경고 | 2시간짜리 시험용 TLS 인증서와 첫 백업 전 상태에서 두 판 모두 외부 접속·백업 경고. 서버가 만든 진단을 새 판독기로 읽어 경고 유지 확인 |
| [검증한 백업과 재기동](assets/grade202/ready-summary.json) | 최종 배포용 도우미와 같은 ZIP을 새 시험 경로에 풀고 표준판을 설치. 30일 시험용 인증서, 초기화 후 백업 생성·검증·재시작. 실제 예제 100·0점과 7개 상태 정상, 교수자 ‘점검 통과’ 표시. 현장 Chrome에서 서버 점검 결과와 관리자 진단을 읽고 내려받은 기록이 `checksPassed=true`, `complete=false`인지 확인 |
| [시작 화면](assets/grade202/start.json) · [현장 진단](assets/grade202/field.json) | Chrome 오프라인 시험. 320·390·768·1280px, 밝은·어두운 테마에서 시작·준비 304회와 현장 진단 32회 레이아웃 검사. 복원 대기 차단, 잘못된 경로에서 복귀, 부적합한 진단 24회 차단, 5분·15분 만료와 이전 기록 분리. 외부 요청 및 브라우저 저장소 기록 없음 |
| [자동 시험](assets/grade202/tests.json) | 관련 9개 모듈 290건 통과, 건너뜀 0건 |

실제 서버 시험에는 임시 서명, 개인 시험 인증기관, 루프백 HTTPS, Nginx, Next.js, Uvicorn, SQLite, 격리한 로컬 채점 작업자 2개를 사용했습니다. 두 판의 제출 시험은 도우미의 수령·검사 실행 파일과 진단 판독기를 사용했습니다. 최종 ZIP 전체를 풀어 진행한 표준판 시험에서는 관리자 HTTP 응답을 브라우저에 파일로 넘겼습니다. 첫 실행에서 터미널의 정상 경로 안내 두 줄을 오류로 간주한 시험 코드를 수정하고 처음부터 다시 통과했습니다. [정리 기록](assets/grade202/cleanup.json)에 사유가 있습니다.

**남은 검증** — 학생 제출은 IDE의 HTTP 절차를 사용했습니다. 실물 좌석 교대, 외부 기관망, 실제 기관 인증서·공급사 서명과 Google 계정·Classroom 연결은 별도 검증 대상입니다. [Ubuntu ARM64](portal-offline.md)에는 이전 설치 시험 기록이 있습니다. 이번 묶음은 Ubuntu 화면 경로만 확인했습니다. [AMD64 서버 설치](history-x86.md)는 실물 검증이 필요합니다. 두 자동 점검 모두 같은 판의 여러 서버를 구별해 주지는 않습니다. 설치판 지문과 함께 실제 접속 주소를 대조하세요.

## 기록 대조

저장소 최상위에서 실행합니다. `../output`에는 앞선 전달 자료와 두 서버 ZIP, 이번 도우미 ZIP과 압축을 푼 폴더가 있어야 합니다. 첫 명령부터 실행하면 설치·주문·서버 기동 없이 확인할 수 있습니다.

```bash
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade202"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_opening_records.py --media "$media"
```

화면이 바뀌었다면 Playwright와 Chrome이 설치된 시험 환경에서 다음 검사를 추가합니다. 제출·채점 시험이나 가상 서버를 다시 실행할 필요가 없습니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_opening_records.py --media "$media" --browser
```

## 설치 절차가 바뀐 경우

새로 만든 도우미는 별도 위치에 생성하세요. `--check`는 기존 출력과 비교합니다. `scripts/build_opening_desk.py`는 이전 도우미와 오프라인 수령 도구를 원본에서 검증하고 조립합니다. 기존 도우미의 파일을 직접 편집하면 대조가 실패합니다.

아래 시험은 루프백 전용 Apple Silicon 시험 호스트, Python 3.12, 로컬 격리 채점 이미지, Nginx, Node, Docker Desktop, 이전에 준비한 설치 의존성이 있는 경우에만 사용합니다. 새 시험이 필요한 한 조합씩 실행합니다. 시험 사이에 종료와 정리 결과를 대조하고 실패한 시험은 원인을 확인할 때까지 보존하세요.

```bash
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
edition=standard
offline="$PWD/build/python-professor-check/roll19/airgap/$edition"
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_opening_mac.py \
  --media "$media" --operator "$edition" --offline "$offline" --output "$run/test"
```

Google 연동판 시험은 `edition=google`로 변경하고 `offline`과 `run`을 새로 설정합니다. 표준판의 백업·정상 진단 시험은 다음과 같습니다.

```bash
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_opening_ready.py \
  --media "$media" --operator standard --desk "$media/Autograde-School-3405e7cc80d5" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/standard" --output "$run/test"
```

`verified.json`과 `summary.json`을 대조합니다. 성공 후 시험 설치본과 모의 백업은 같은 시험에서 정리합니다. 최초 두 시험은 Mac 파일 공유가 열어 둔 빈 디렉터리 4개씩을 남겼습니다. [사용량과 보존 범위](../operations/build-storage.md#설치와-첫-수업을-연결한-시험)를 참고하세요.
