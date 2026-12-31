# 기관별 설치 자료와 첫 수업 시험

[학교와 공급사 안내](../operations/school-dispatch.md) · [수령 도구 지문](assets/grade203/receiver.json) · [시험 코드 목록](assets/grade203/source.sha256)

**2026년 12월 31일** · Python 서버 `3405e7cc80d5` · 기관 평가 자료. 수령 도구의 독립 ZIP은 91,996바이트입니다. 발급 명세가 서명한 11개 파일은 학교별로 별도 전달합니다. 실제 발급 건은 없습니다.

## 시험 범위

| 대상 | 표준판과 Google 연동판 모두에서 확인 | 이번에 실행하지 않은 범위 |
| --- | --- | --- |
| [Apple Silicon Mac](assets/grade203/macos-arm64.json) | 실제 기종 판별, 서명 3개, 신청한 기관·발급 번호, 자료 준비·파일 검증, 기존 Docker 이미지로 격리 Python 실행 | 새 이미지 등록, Google 외부 서비스, 실물 학생 좌석 교대 |
| [Ubuntu 24.04 ARM64](assets/grade203/ubuntu-arm64.json) | 네트워크 없는 임시 사용자 컨테이너에서 수령, 준비, 서버 설치 패키지 및 채점기 파일 검증 | 이번 발급본으로 서버 기동 및 채점기 실행 |
| [Ubuntu 24.04 AMD64](assets/grade203/ubuntu-amd64.json) | 위와 같은 수령 절차. Apple Silicon 호스트에서 x86_64 사용자 환경을 사용 | [실물 AMD64의 신규 설치·갱신 및 기동](history-x86.md) |

- 표준판 520개, Google 연동판 521개 파일을 각각 새 경로에 준비했습니다. 서버 준비 파일 503·504개와 설치 도우미 12개, 채점기와 고지문, 구성 안내, 인수 기록, 시작 화면 5개입니다. 수령 절차에서는 설치나 자동 기동을 하지 않습니다.
- 준비 시도마다 기관·발급 번호 불일치, 다른 판·다른 기종, 공개키 지문 차이, 명세·서명 변경, 구성 안내·채점기·고지·도우미 변경, 다른 용도의 서명, 기존 출력 경로 등 13건을 차단했습니다. 6개 조합에서 총 78건입니다. 명세 서명 누락, 다른 도구 지문, 사용자 취소도 각각 별도로 확인했습니다. 최초 시험에서 기관 서명이 빠지면 오류 안내가 누락돼 단계별 안내를 수정하고 다시 검증했습니다.
- 두 CPU의 기존 채점기 파일을 공급사 보관본과 대조했습니다. 내장 고지 124개와 pip 소스 대조 고지 21개를 묶었습니다. 원문 일치가 재배포 승인이나 모든 의무 검토를 의미하지 않습니다.
- 두 Mac 준비 화면의 실제 로컬 연결 6개와 명령 표시를 확인했습니다. 320·390·768·1280px에서 밝은·어두운 테마, 상세 설명 펼침·닫힘을 조합해 두 판 합계 32개 배치를 검사했습니다. 외부 요청과 브라우저 오류가 없었습니다. [표준판](assets/grade203/start-standard.png) · [Google 연동판](assets/grade203/start-google.png)
- [공급사 명령 시험](assets/grade203/commands.json)에서 안내서에 있는 주문 준비, 명세 초안 생성과 확인 명령을 실행했습니다. 서명 전 확인과 같은 위치에 재발급을 거부하고, 발급 후 승인된 시험 서명을 확인했습니다.
- [기능 시험 234건](assets/grade203/tests.json) 및 [수령 ZIP 시험 6건](assets/grade203/archive-tests.json)이 통과했습니다. 개발 자료 루트 아래의 지정된 출력 위치를 생성하지 못했던 문제도 수정했습니다. 두 시험 모음 모두 생략한 사례가 없습니다.

## Mac 표준판에서 실제 수업까지

[기동과 채점 기록](assets/grade203/class-verified.json) 및 [종료 후 정리 확인](assets/grade203/class-summary.json)을 남겼습니다. 승인된 실제 주문을 사용하지 않고 한시적으로 만든 시험 키로 서명했으며 수령 전에 개인키를 지웠습니다.

1. 최종 독립 ZIP에서 수령 도구를 꺼내 원본과 대조했습니다. 도구의 `guided` 절차로 생성한 `classroom/ready`에서 새 서버를 설치했습니다. 출력한 `runner_image`와 기존 로컬 Docker에서 직접 실행한 결과가 일치했습니다.
2. 설치를 다시 실행했을 때 기존 설치를 인식했습니다. 개인 계정 설정과 서버 초기 기동 후 중지·백업·검증·재기동까지 수행했습니다. Nginx와 Next.js, Uvicorn, SQLite, 작업자 2개를 사용했습니다. 인증서는 시험 전용이며 서버 주소는 루프백입니다.
3. 관리자가 MFA를 등록하고 담당 교수자에게 시험 분반 권한을 부여했습니다. 준비된 시작 화면에서 도우미로 이동했습니다. 관리자 진단 JSON과 현장 검사 결과에서 7개 상태 모두 통과했고, 예제 채점은 정답 100점과 오답 0점입니다. 교수자에게 통과 안내가 표시됐습니다. 담당자 확인은 자동 승인하지 않았습니다.
4. 시험 학생 두 명을 등록하고 한 명이 IDE HTTP 제출 경로로 두 번 제출했습니다. 최신 60점, 이전 최고 100점과 실습 보고서 3개 버전, 다른 학생과 자료 분리, 담당 교수자의 이력 조회를 확인했습니다. 내부 및 HTTPS 각 8개 경로를 점검했습니다.
5. 서버를 종료하고 새 백업에 접수 2건이 포함됐는지 검증했습니다. 실제 기관망, 외부 OAuth나 Classroom 연결, 다른 장비에서 운영 복원까지 성공했음을 뜻하지 않습니다.

## 기록 대조

저장소 최상위에서 실행합니다. Mac 사용자와 공급사 보관 자료 기준입니다. `../output`에 서버·도우미·고지·채점기 원본과 수령 도구 ZIP 및 폴더가 필요합니다. 시험 호스트나 서버를 띄우지 않고 원본과 기록을 확인합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade203"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_dispatch_records.py --media "$media"
```

## 변경 후 필요한 시험

기존 인수 자료를 덮어쓰지 마세요. 새 도구는 먼저 별도 폴더에서 `scripts/build_school_dispatch.py tool --media … --output …`으로 시험합니다. 검토본을 조립할 때 `scripts/school_dispatch/package.py`가 `../output/Autograde-Dispatch-3405e7cc80d5`에서 구성과 지문을 확인합니다. 조립 후에는 아래 두 명령으로 확인할 수 있습니다.

```bash
tool="$media/Autograde-Dispatch-3405e7cc80d5"
python3.12 -ISB scripts/build_school_dispatch.py verify --media "$media" --output "$tool"
python3.12 -ISB scripts/school_dispatch/package.py --media "$media" --output "$tool.zip" --check
```

실제 수령 과정이 바뀐 경우에만 시험 키를 사용해 필요한 기종을 한 번에 하나씩 검사하세요. 아래 예시는 Mac입니다. 저장된 기록과 다른 새 결과 경로를 사용합니다.

```bash
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
python3.12 -ISB tests/isolated/check_school_dispatch.py --media "$media" --tool "$tool" \
  --target macos-arm64 --result "$run/receipt.json" --browser "$PWD/.cache/asgi-acceptance/bin/python"
```

Ubuntu 수령 시험은 `--browser`를 빼고 `--target ubuntu-arm64` 또는 `--target ubuntu-amd64`를 선택합니다. 로컬 Docker에 기존 [지정 Ubuntu 이미지](../../tests/isolated/prepare_installed_ubuntu50.py)가 있어야 합니다. 비어 있는 환경에 Python·OpenSSH를 준비할 때만 패키지 저장소에 연결합니다. 전달 자료를 다루는 컨테이너에서는 네트워크와 호스트 마운트를 사용하지 않습니다. 전체 서버 설치 시험과 구분하세요.

공급사 명령만 바뀌었으면 `python3.12 -ISB tests/isolated/check_dispatch_docs.py --media "$media"`로 해당 예시를 검사합니다. 시험 전용 서명만 사용합니다. 실제 기관 명세는 만들지 않습니다.

수령 이후 설치 구조가 바뀌었을 때만 [Mac 시험 환경](opening-desk.md#설치-절차가-바뀐-경우)에서 아래 명령을 실행합니다. 기존 결과와 승인된 설치 경로를 지정하지 마세요.

```bash
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_dispatch_class.py --media "$media" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/standard" --output "$run/test"
```

[정리 기록](assets/grade203/cleanup.json)에서 중간 사본과 빈 폴더를 구분합니다. [운영 승인 전 확인 사항](../operations/commercial-readiness.md)은 별도 관리합니다.
