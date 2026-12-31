# 파일 제출 응답 유실 시험 · Mac VS Code

[학생과 교수자 안내](../operations/ide-receipt-85.md) · [화면 예시](assets/receipt85-home/uncertain-dark.png) · [증빙 목록](assets/ide-receipt85/SHA256SUMS) · [검사 도구 지문](assets/ide-receipt85/checks.json)

**내부 시험 통과.** Apple Silicon Mac, VS Code 1.143.1, Node.js 26.13.0, Python 3.12 가상환경, 로컬 HTTP·SQLite로 시험했습니다. 기존 공용 실습실 IDE, 터널, 외부 인증, 실제 학생 계정은 사용하지 않았습니다. R10.49.62 [원본 비교](assets/ide-receipt85/baseline.json)에서 실행 입력 444개와 추가 입력 13개를 대조했습니다. 이 판에 새 확장을 포함하거나 운영 서버를 변경하지 않았습니다.

## 실제 창에서 관찰한 결과

[실행 기록](assets/ide-receipt85/host.json) · [Mac 실행 절차 코드](../../tests/isolated/ide_receipt85/host.py) · [격리 수업과 응답 차단](../../tests/isolated/ide_receipt85/host_fixture.py)

| 동작 | 학생 화면 | 서버 확인 |
| --- | --- | --- |
| 새 창에서 수령 코드 입력 후 과제 다운로드 | 새 수업 폴더에 `answer.txt` 생성 | 공식 제출 0건 |
| 첫 파일 제출 | 이번 제출 100점, 이전 최고점 칸 없음 | 첫 접수 1건 |
| 파일을 변경해 제출하고 서버가 저장한 직후 정상 응답 세 번을 503으로 바꿈 | 이전 결과 창이 닫히고 홈은 ‘접수 확인 필요’로 바뀜. 첫 점수가 사라짐 | 최초 전송과 자동 재시도 2회 후 총 2건 접수 |
| 접수 여부 확인 → 이 기록의 결과 보기 | 선택한 기록 60점. 홈의 접수 확인 상태 유지 | 이력 목록 GET 1회. 추가 업로드 0건 |
| 다시 제출 검토 → 같은 요청으로 다시 보내기 | 홈과 상세 모두 이번 60점, 이전 최고 100점. 학생 파일 유지 | 응답이 끊긴 원래 접수번호 반환. 전체 POST 5회, 접수·알림·한도 사용 각 2건 |

채점 결과는 시험 수업에서 정해진 점수를 서버에 기록·공개했습니다. 서버의 계정 인증, 수령, 다운로드, 파일 전송, 중복 방지, 이력과 점수 조회를 사용했습니다. 컴파일과 컨테이너 채점은 [별도 시험](queue-62.md)입니다. 최초 시험 스크립트가 첫 제출에도 이전 최고점 칸을 기대해 중단됐습니다. 첫 제출은 점수 한 칸만 보이는 것이 맞으므로 검사를 수정한 뒤 최초·최종 패키지 양쪽에서 재실행했습니다.

## 자동 검사와 판정 기준

| 범위 | 통과 결과 |
| --- | --- |
| [확장 전체](assets/ide-receipt85/preview.json) | 68개 시험 모듈 876건. 서버의 `replayed` 표시로 미접수 후 신규 접수와 기존 접수를 구별. 다른 창의 제출, 조회 실패, 세션 전환과 늦게 온 응답 포함 |
| [실제 HTTP 통합](assets/ide-receipt85/http.json) | 20건. 첫 제출, 같은 시각·같은 파일 재제출, 모호한 후보 숨김, 마감, 저장·알림 장애, 계정 격리 포함 |
| [빌드 도구와 정리](assets/ide-receipt85/packaging.json) | 57건. 검증 실패 시 보존, 파일 변경·교체, 패키지 누락 등 |
| [학습 홈 화면](assets/receipt85-home/summary.json) | 모의 웹뷰 8개 상태 × 6개 폭(320~1024px) × 밝은·어두운 테마. 96개 배치 통과. 조회 36회 모두 조회 메시지만 발생 |

[전송 중](assets/receipt85-home/sending-light.png) · [확인 필요](assets/receipt85-home/uncertain-light.png) · [좁은 화면](assets/receipt85-home/uncertain-dark.png). 이미지는 합성 웹뷰로 만들었습니다. 실제 IDE의 수령 코드나 접수번호는 기록하지 않았습니다.

**한계.** 이력 한 페이지 안에서 전송 전의 접수와 구분되는 후보가 정확히 한 건이고, 상세의 과제·식별자·시각·크기·지문이 맞아야 조회 후보로 엽니다. 같은 파일을 다른 창에서도 보낼 수 있습니다. 읽기 전용 조회에서는 해당 요청 키의 접수 여부를 확정하지 않습니다. 키는 이 창의 현재 로그인 동안만 사용합니다. 재전송으로 원래 번호를 확인해도 서버의 최신 접수를 대조할 수 없다면 경고 후 제출 이력 확인이 필요합니다.

## 개발 환경에서 다시 확인하기

이 문서는 0.5.38 시험 당시 기록입니다. 현재 개발 빌더는 [0.5.39](ide-receipt-86.md)를 생성합니다. 아래 0.5.38 GUI 재실행에는 당시 보관한 VSIX와 검증 기록을 사용합니다.

저장소 루트에서 실행합니다. 기존 로컬 Node와 `extensions/vscode/node_modules`, Python과 Playwright, Chrome 및 Mac VS Code가 필요합니다. 이 미리보기 도구는 검토한 빌드 스크립트·자원과 Mac 의존성의 지문을 검사합니다. 일치하지 않으면 중단합니다. 빌드·화면 시험마다 새 하위 경로가 필요합니다. 출력 경로에 개인정보나 실습 파일을 넣지 마세요.

```sh
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PATH"
py="$PWD/.cache/asgi-acceptance/bin/python"
mkdir -p build/ide-receipt85
check="$(mktemp -d "$PWD/build/ide-receipt85/qa.XXXXXXXX")"
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$py" -IB -c 'import sys,os;sys.path.insert(0,os.getcwd());import pytest;sys.exit(pytest.main())' -q -rs -p no:cacheprovider \
  tests/unit/test_ide_receipt_preview.py tests/unit/test_qa_run.py \
  tests/integration/test_codeoss_api_failure_scenarios.py \
  tests/integration/test_codeoss_receipt_recovery.py
"$py" -IB tests/isolated/check_receipt85_home.py --output "$check/home"
"$py" -IB scripts/maintenance/ide_receipt_preview.py --output "$check/build"
(cd docs/testing/assets/ide-receipt85 && shasum -a 256 -c SHA256SUMS)
(cd docs/testing/assets/receipt85-home && shasum -a 256 -c SHA256SUMS)
```

확장 검사는 전용 사본에서 실행합니다. 테스트가 통과하고 재컴파일한 JS가 시험한 JS와 일치하고 VSIX의 내부 파일 250개도 확인돼야 성공입니다. 생략된 HTTP 시험이 있으면 전체 통과로 간주하지 않습니다. 기본 실행은 VSIX까지 정리합니다. 새 파일을 보관하려면 별도 출력 경로에 `--keep-vsix`를 사용합니다. ZIP 작성 시각 등으로 지문이 달라질 수 있습니다.

### 검증한 VSIX로 Mac에서 재실행

Apple Silicon과 화면 세션이 있는 시험 장비에서 아래 절차를 사용합니다. 시험한 패키지와 `summary.json`, `verified.json` 세 파일이 같은 폴더에 있어야 합니다. 이 파일들은 개발 장비의 로컬 산출물입니다. `0.5.38` 표기만으로 판단하지 마세요. 실행기는 아래 SHA-256만 허용합니다. 다른 빌드라면 먼저 별도 검토와 지문 갱신이 필요합니다.

```sh
set -eu
umask 077
py="$PWD/.cache/asgi-acceptance/bin/python"
vsix="$PWD/build/ide-receipt85/preview02/autograde-vscode-0.5.38-local-preview.vsix"
expected="45eca5c34e191e8b06d68736c544b087ae3a0eac8523e23f628c3fa6763eb817"
test "$(shasum -a 256 "$vsix" | cut -d ' ' -f 1)" = "$expected"
trial="/private/tmp/ag85-$(uuidgen | cut -c1-12)"
"$py" -IB tests/isolated/ide_receipt85/host.py --vsix "$vsix" --output "$trial"
cat "$trial/summary.json"
```

실행기는 새 임시 프로필·확장 디렉터리를 지정하고 합성 수업의 빈 폴더만 신뢰합니다. 테스트 성공 후 [검증 기록을 다시 읽고 정리](../operations/build-storage.md)합니다. 실패한 프로필은 일회용 인증 정보가 포함될 수 있으니 공유하지 마세요. Mac 시험만으로 배포를 승인하지 않습니다. 별도 출시 버전, 라이선스·서명 검토와 Windows·Ubuntu·공용 좌석에서의 실제 시험이 남아 있습니다.
