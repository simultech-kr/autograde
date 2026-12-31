# Mac IDE 0.5.41과 수업별 창 공유 설정 검증

2026년 12월 29일 한국 시간 · Apple Silicon Mac 한 대 · 합성 수업 · [전산 담당자와 학생 안내](../operations/classroom-polling.md)

**창 공유를 끈 수업에서 새 서버는 영상 요청 조회를 한 번도 받지 않았습니다.** 같은 시간에 교수자 요청은 정상적으로 조회했습니다. 영상 요청 조회에는 학생의 화면이나 영상이 담기지 않습니다. 영상 송출은 별도의 학생 확인이 필요합니다.

## 서버별 동작

동일한 Mac 앱 ZIP을 두 표준 서버에 연결했습니다. 각 시험에서 앱을 네 번 실행하고 작업본을 두 번 다른 폴더로 복원했습니다. 합계 여섯 번의 연결 범위에 대해 교수자 요청 조회와 창 공유 요청 조회를 구분해 셌습니다.

| 측정 항목 | [새 서버](assets/seat102/disabled.json) | [이전 서버](assets/seat102/legacy.json) |
| --- | ---: | ---: |
| 교수자 요청 조회 성공(HTTP 200) | 12회 | 12회 |
| 창 공유 요청 조회 | 0회 | 6회 |
| 첫 작업에서 교수자 요청 조회 | 25.133초 동안 6회 | 24.660초 동안 6회 |
| 첫 작업에서 창 공유 요청 조회 | 0회 | 1회 |

- 새 서버가 교수자 요청 응답에 `screen_share_enabled=false`를 보내면 IDE는 창 공유 조회를 시작하지 않습니다. 값이 유효하지 않으면 조회를 중단하고 안내합니다. 허용 환경에서는 3초 간격의 조회와 최대 8.5초의 전송 갱신 기한을 유지합니다.
- 이전 서버는 이 필드를 생략합니다. IDE는 서버가 명시적으로 `404 screen_share_disabled`를 반환하면 같은 연결에서 재시도하지 않습니다. 서버 주소, 인증 세대, 클라이언트 세션, 과제 또는 작업 폴더가 바뀌면 다시 판단합니다. 일반 404, 403, 일시적인 연결 오류는 기능 해제와 구분합니다.
- 시험용 HTTPS Nginx에서 두 조회 경로만 로컬 Unix 소켓으로 전달해 집계했습니다. 증빙에는 요청 본문이나 학생 식별자가 없습니다. 두 서버 모두 합성 수업, SQLite, Linux ARM64 Docker 채점 작업자 두 개를 사용했습니다. 이 수치로 전체 실습실의 부하 절감률을 예측할 수는 없습니다.

## 두 학생의 결과와 복원

각 설치 시험에서 편집기의 저장 전 변경을 포함해 서로 다른 제출 다섯 건을 확인했습니다. 아래는 새 서버 시험 화면입니다. 두 서버의 점수와 이전 최고점이 일치했습니다.

| 순서 | 모의 학생 | 이번 점수 | 이전 최고점 |
| --- | --- | ---: | ---: |
| [첫 제출](assets/seat102/score-1.png) | A | 60 | 없음 |
| [개선 후 제출](assets/seat102/score-2.png) | A | 100 | 60 |
| [점수가 내려간 제출](assets/seat102/score-3.png) | A | 60 | 100 |
| [좌석 교대 후 제출](assets/seat102/score-4.png) | B | 100 | 없음 |
| [복원 후 제출](assets/seat102/score-5.png) | A | 100 | 100 |

각 시험에서 정상 종료 세 번과 강제 종료 한 번 뒤 공용 작업공간이 비어 있었습니다. 서버를 같은 Mac의 새 경로에 다시 설치한 뒤 즉시 복원과 나중에 복원을 모두 확인했습니다. 복원 과정에서 중복 저장은 없었습니다. [별도 앱 실행 시험](assets/seat102/mac_graphical.json)은 동시 실행 차단과 작업 폴더 신뢰를 다룹니다. [내장 Node로 실행한 교대 시험](assets/seat102/seat-rotation.json)은 계정 전환 차단, 내보내기 보존과 중단 후 복구를 별도로 확인했습니다.

## 설치판과 회귀시험

[표준판](assets/seat102/standard.json)과 [Google 선택판](assets/seat102/google.json) 각각 세 차례 기동했습니다. 매번 내부 경로 8개와 HTTPS 경로 8개로 총 96건을 확인했습니다. 교수자 MFA, 분반 권한, 학생 명단 매칭, Next.js 포털, 채점과 비공개 평가 3건을 점검했습니다. 이전 백업으로 최신 평가를 덮어쓰는 시도는 차단됐습니다. 유효한 백업을 복원한 뒤 이번 점수 60점과 이전 최고점 100점을 확인했습니다. 수업 종료 후 복원도 차단됐습니다. 선택판은 Google 모듈의 오프라인 로딩까지만 시험했습니다.

| 자동 시험 | 통과 |
| --- | ---: |
| [내장 확장](assets/seat102/node.json) | 909 |
| [Mac 실행기와 점검 도구](assets/seat102/node.json) | 238 |
| [Linux·Ubuntu 접속 경로](assets/seat102/endpoints.json) | 23 |
| [설치본 제작·검증·정리](assets/seat102/cleanup.json) | 147 |
| [HTTP 연동](assets/seat102/http.json) | 37 |
| 합계 | 1,354 |

[기존 설치본 시험 125건](assets/seat102/units.json)에 [사용 중인 Ubuntu 사본의 보존·재검사](../../tests/unit/test_verified_seat_copies.py) 22건을 더해 147건을 함께 재실행했습니다. 같은 시험은 한 번만 집계했습니다.

[HTTP 연동 시험](../../tests/integration/test_classroom_commands_http.py)은 이전 컴파일 결과가 남아도 현재 TypeScript를 별도 임시 폴더에 컴파일해 사용합니다. 만료된 요청에 대한 승인이 거부되는 경우와 새 요청을 거절하는 경우를 분리했습니다. 학생 승인 도중 수업을 바꾸거나 공유를 중지한 경우, 뒤늦게 도착한 이전 응답으로 전송을 시작하지 않는지도 모의 연결로 확인했습니다.

[화면 검사](assets/seat102/ui.json)에서는 설치본의 학습 홈 코드와 모의 상태를 사용했습니다. Chrome 159에서 320~1440px의 일곱 너비, 밝은 테마와 어두운 테마로 42개 배치와 안내 페이지 링크 56건을 확인했습니다.

| 창 공유 | 밝은 테마 | 어두운 테마 |
| --- | --- | --- |
| 끈 수업 | [상태 안내](assets/seat102/disabled-light.png) | [상태 안내](assets/seat102/disabled-dark.png) |
| 켠 수업 | [요청 확인](assets/seat102/enabled-light.png) | [요청 확인](assets/seat102/enabled-dark.png) |

## 전달본 식별

| 내부 평가용 전달 파일 | SHA-256 |
| --- | --- |
| `Autograde IDE.app.zip` | `0eeff36c1eff9620bede9a0f1cc1ed32c7963e671a59e44bae1bc4ebe9be7c70` |
| `Autograde-Portal-standard.zip` | `081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f` |
| `Autograde-Portal-google.zip` | `3239a094acb8c8de97266754e3b9ea261fd52addd9ba9b169080fd9ada9fa3ce` |

[서버 두 판](assets/seat102/server.json)과 [소스 번들](assets/seat102/source.json)을 독립 경로에서 두 번 제작해 바이트가 일치함을 확인했습니다. 설치 입력 456개와 빌드 입력 18개를 담은 별도 Git 번들의 합성 커밋은 `3ef20a9bd729334be76e02d2464b2faf3cb9646d`입니다. [이전 서버](installed-rubrics.md)와 다른 입력은 `platform_http.py`와 `platform_service.py`입니다.

[Mac 제작 기록](assets/seat102/build.json)에는 제작 중 바뀐 앱 외부 점검 도구 다섯 개를 기록했습니다. 앱에 포함된 JavaScript 80개의 지문을 컴파일 결과, 전개한 앱, ZIP에서 대조했습니다. [학생용 전달 폴더](assets/seat102/delivery.json)는 앱 ZIP, 시작 안내, 점검 도구와 파일 지문으로 구성했습니다. 앱은 임시 서명 상태입니다.

[증빙 전체의 파일 지문](assets/seat102/SHA256SUMS) · [누적 정리 용량](assets/seat102/storage.json)

## 재현과 자동 정리

[설치판 시험 준비](installed-rubrics.md#재현과-자동-정리)를 마친 뒤 로그인한 Apple Silicon Mac의 저장소 루트에서 일반 계정으로 실행합니다. 아래 네 경로를 실제 경로로 바꿉니다. 새 서버 시험에는 `disabled`를, 이전 서버에는 `legacy`를 지정합니다. 이전 앱 0.5.40의 시험은 [별도 명령](mac-seat-0540.md#개발팀에서-다시-실행할-때)을 사용합니다.

```sh
set -eu
umask 077
old=/path/to/Autograde-Portal-Python-d4ee4e6a1a4d
current=/path/to/Autograde-Portal-Python-3ef20a9bd729
seat=/path/to/Autograde-IDE-Mac-0.5.41-0eeff36c
cache=/path/to/airgap/standard
parent=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
printf '%s\n' "$parent"
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
for mode in disabled legacy; do
  case "$mode" in
    disabled) media=$current
      server_pin=081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f ;;
    legacy) media=$old
      server_pin=c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af ;;
  esac
  python3.12 -IB tests/isolated/check_rubric_installation.py \
    --operator standard --archive "$media/Autograde-Portal-standard.zip" \
    --sha256 "$server_pin" --image "$image" --offline "$cache" \
    --mac-ide "$seat/Autograde IDE.app.zip" \
    --mac-sha256 0eeff36c1eff9620bede9a0f1cc1ed32c7963e671a59e44bae1bc4ebe9be7c70 \
    --mac-extension 0.5.41 --mac-polling "$mode" --output "$parent/$mode"
done
python3.12 -IB scripts/ide/package_macos_seat.py \
  --archive "$seat/Autograde IDE.app.zip" --summary "$parent/disabled/summary.json" \
  --legacy-summary "$parent/legacy/summary.json" --output "$parent/verified-seat"
(cd "$parent/verified-seat" && shasum -a 256 -c SHA256SUMS)
```

[시험 프로그램](../../tests/isolated/check_rubric_installation.py)은 성공한 기록을 다시 읽고 원본을 대조한 뒤 그 실행의 임시 설치본을 정리합니다. 실패한 실행은 담당자만 접근할 수 있게 보존합니다. [전달 폴더 생성기](../../scripts/ide/package_macos_seat.py)는 두 시험의 앱 지문과 조회 기록을 대조합니다. `verified-seat`는 전달용으로 남아 있으므로 이미 전달본이 있으면 지문 대조만 진행하세요.

## 현장에서 추가로 확인할 항목

- [교내 LAN 설정](../operations/classroom-screen-sharing.md)에 따라 다른 장비 두 대로 승인·거절·중지·망 단절을 시험합니다. 이번 시험은 실제 화면을 전송하지 않았습니다.
- 기관별 Google OAuth·Classroom, 실물 장비 간 교체 복원, Apple 개발자 서명·공증은 별도 검증 대상입니다. 운영 서버는 변경하지 않았습니다.
- 이후 [Ubuntu 0.5.41](ubuntu-seat-0541.md)에서 같은 방식의 요청을 검증했습니다. [WSL2 0.5.41 편집기](windows-seat-0541.md)를 Ubuntu X11에서 시험할 때는 실제 WSL2 커널이 없어 창 공유가 비활성화됩니다. WSLg의 정책별 요청은 Windows 실습실에서 다시 확인합니다.
