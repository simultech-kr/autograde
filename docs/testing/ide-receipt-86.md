# 제출 응답이 끊겼을 때 원래 접수번호 확인 · VS Code 0.5.39

**학생은 학습 홈에서 ‘접수 여부 확인’을 한 번 누릅니다.** 새 서버는 이 요청으로 접수된 답안의 번호를 돌려줍니다. 같은 키로 파일을 다시 올리지 않아도 그 접수의 결과를 볼 수 있습니다. [학생·교수자 안내](../operations/ide-receipt-85.md) · [요청과 오류 처리](../architecture/student-platform.md#submission-protocol) · [검사 기록](assets/ide-receipt86/SHA256SUMS)

## Mac 호환 시험

실제 Mac용 VS Code 1.143.1의 격리 프로필에서 합성 수업에 접속해 파일을 받았습니다. 첫 답안은 100점, 바꾼 두 번째 답안은 60점을 합성 수업에 기록·공개했습니다. 두 번째 답안이 접수된 직후 원래 응답과 자동 재시도 두 번의 응답을 503으로 바꿨습니다. 서버가 파일을 저장하기 전에 거절하는 경우와 구분합니다.

| 서버와 확장 | 학생이 조회한 후 동작 | 전체 업로드 요청 | 실제 접수와 채점 알림 |
| --- | --- | ---: | --- |
| [변경한 서버와 0.5.39](assets/ide-receipt86/host.json) | 요청별 조회 1회로 원래 접수를 확인하고 결과 열기. 이력 검색 0회 | 4 | 각각 2건 |
| [원본 R10.49.62와 0.5.39](assets/ide-receipt86/older_server.json) | 서버에 조회 경로가 없어 이력 검색 후 후보를 열고 같은 요청을 명시적으로 재전송 | 5 | 각각 2건 |
| [변경한 서버와 이전 0.5.38 시험판](assets/ide-receipt86/older_extension.json) | 이전 방식대로 이력 검색과 후보 확인 후 명시적 재전송 | 5 | 각각 2건 |

세 경우 모두 응답 유실 시 이전 점수가 사라졌습니다. 복구 후 학습 홈과 결과 화면은 최신 60점과 이전 최고점 100점을 구분했고 학생 파일이 그대로 남았습니다. 0.5.39는 두 화면에 표시된 접수번호를 SQLite와 대조했습니다. 결과 API 호출은 위 표의 업로드와 별개입니다.

실제 네트워크 장비, 공용 좌석 종료 정책, 기관 계정, 채점 컨테이너와 실행 속도는 이 시험 범위 밖입니다. [채점 실행 중단 시험](queue-62.md)은 별도로 확인하세요.

## 40명이 동시에 조회하면

각 학생이 같은 과제에서 같은 바이트의 파일을 두 번 제출했습니다. 모든 학생에게 공통으로 첫 요청 키와 둘째 요청 키를 부여해 학생을 혼동하면 검사가 실패하도록 했습니다. 제출 80건을 준비한 후 SQLite의 쓰기 슬롯을 점유한 상태로 Uvicorn 루프백 서버에 40명씩 세 번 동시에 접속했습니다. 활성 요청 32개와 대기 32개를 허용했습니다.

| 각 40명 | 95번째 백분위 | 가장 느린 응답 |
| --- | ---: | ---: |
| 첫 접수 확인과 최신 번호 대조 | 153.4 ms | 159.2 ms |
| 두 번째 접수 확인 | 148.6 ms | 154.2 ms |
| 아직 등록되지 않은 키 확인 | 148.6 ms | 152.4 ms |

[조회 120건 모두 통과](assets/ide-receipt86/burst.json). 다른 학생의 접수를 반환한 경우는 없었습니다. 접수·한도·성적·등록과 수강 관련 10개 테이블, 알림 목록을 전후로 대조했습니다. 응답 시간은 한 대의 Mac에서 각 조건을 한 번씩 관찰한 값입니다. 동시 채점 정원이나 교내망의 지연 보장 값으로 사용할 수 없습니다.

## 검사 범위와 산출물

- [확장 887건](assets/ide-receipt86/preview.json). 잘못된 요청 지문, 세션 교체, 다른 창에서 더 최근에 제출한 경우, 서버가 응답하지 않는 경우를 포함합니다. 테스트한 JS와 패키지 내부 파일을 대조했습니다.
- [HTTP 통합 31건](assets/ide-receipt86/api.json). 학생·과제 경계, 마감 후 확인, 같은 시각·같은 코드, 요청 키 중복 헤더, 손상된 기록, Uvicorn을 포함합니다. [기존 서버 회귀 186건](assets/ide-receipt86/server.json) 및 [패키지·정리 도구 69건](assets/ide-receipt86/tools.json)도 통과했습니다.
- [서버 소스 변경 대조](assets/ide-receipt86/delta.json). R10.49.62 보관본의 Git 커밋에서 복원한 457개 입력 중 453개가 동일합니다. 나머지는 `platform_http.py`, `platform_portal.py`, `platform_service.py`, `platform_state.py`입니다. SQLite 스키마 변경이 없습니다. 새 서버 시험에서는 검증한 원본과 변경 묶음을 사용해 임시 작업 경로에서 457개 전체를 다시 만들고 바이트·실행 권한을 확인했습니다. 기존 서버 시험에서는 원본만 사용했습니다.
- [기존 배포물 복원](assets/ide-receipt86/issued.json). R10.49.62 갱신 ZIP과 교체 ZIP의 재조립 결과가 원본과 일치했습니다. 표준판과 Google 연동판을 각각 독립 Git 소스에서 재빌드했을 때 달라진 항목은 빌드 이력이 있는 `RELEASE.json`과 `SHA256SUMS`입니다. 현재 개발 폴더를 원본과 비교하는 `--compare-source`는 위 네 파일의 차이를 보고합니다.
- [검사 소스 지문](assets/ide-receipt86/checks.json) · [정리 기록](assets/ide-receipt86/storage.json). 첫 도구 시험은 격리 Python에서 저장소 루트가 검색 경로에 없어 수집 단계에서 중단됐습니다. 루트를 명시하고 69건 모두 실행한 뒤 임시 로그를 정리했습니다. 개인별 자료, 수령 코드, 요청 키와 접수번호는 증빙에 포함하지 않습니다.

### 내부 개발 장비의 재검사

Apple Silicon Mac, Python 3.12 개발 가상환경, 기존 Node.js 26.13.0과 오프라인 의존성, Mac VS Code, 개발팀 전용 R10.49.62 소스 ZIP이 필요합니다. 저장소 루트에서 실행합니다. 같은 폴더에 덮어쓰지 않습니다.

```sh
set -eu
umask 077
py="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PATH"
media="$(cd ../output && pwd -P)"
mkdir -p build/ide-receipt86
area="$(mktemp -d "$PWD/build/ide-receipt86/qa.XXXXXXXX")"
"$py" -IB scripts/maintenance/receipt_source_delta.py --media "$media" --output "$area/server"
"$py" -IB scripts/maintenance/ide_receipt_preview.py --output "$area/build"
"$py" -IB tests/isolated/ide_receipt86/burst.py --output "$area/burst"
(cd docs/testing/assets/ide-receipt86 && shasum -a 256 -c SHA256SUMS)
```

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$py" -IB -c 'import sys,os;sys.path.insert(0,os.getcwd());import pytest;sys.exit(pytest.main())' \
  -q -rs -p no:cacheprovider \
  tests/unit/test_{qa_run,ide_receipt_preview,receipt_source_delta}.py \
  tests/unit/test_{platform_asgi,platform_http,platform_http_bundle,platform_service_bundle,platform_service,platform_state,bundle_platform_state}.py \
  tests/integration/test_{course_portal,codeoss_api_failure_scenarios,codeoss_receipt_recovery,codeoss_receipt_lookup,codeoss_receipt_asgi}.py
```

**GUI 재현에는 검증한 원본 VSIX와 같은 폴더의 검증 기록이 필요합니다.** 시험용 빌더는 기본적으로 패키지를 정리합니다. 다른 빌드는 내부 검토 후 지문을 다시 고정해야 합니다.

```sh
vsix="$PWD/build/ide-receipt86/preview01/autograde-vscode-0.5.39-local-preview.vsix"
expected="9524b700cdb764fae4ee6734b280695499db8a7ecbb41fc774e67fac30cd53e4"
test "$(shasum -a 256 "$vsix" | cut -d ' ' -f 1)" = "$expected"
host=tests/isolated/ide_receipt86/host.py
"$py" -IB "$host" --vsix "$vsix" --media "$media" \
  --delta "$area/server/Autograde-Development-86-Source-Delta.zip" \
  --output "/private/tmp/ag86-$(uuidgen | cut -c1-12)"
"$py" -IB "$host" --vsix "$vsix" --media "$media" --legacy \
  --output "/private/tmp/ag86-$(uuidgen | cut -c1-12)"
```

**배포 판정은 내부 시험용입니다.** 개발용 ZIP은 네 소스와 대조표만 담고 있어 서버에 직접 설치할 수 없습니다. 별도의 [R10.49.63 서버 갱신 ZIP과 복귀 시험](lookup-update-63.md)을 확인하세요. 운영용 자동 갱신 목록과 원본 설치판은 유지합니다. 0.5.39는 미서명 VSIX이며 새 IDE 전체를 패키징하지 않았습니다. Windows와 Ubuntu의 좌석용 실행기, 승인된 확장 구성, 실제 HTTPS 경로와 기관별 복구 시험은 별도로 필요합니다.
