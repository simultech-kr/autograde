# 설치 전 발급 확인과 재실행 시험

2026년 12월 31일 · 수업 서버 `3405e7cc80d5` · 기관 평가용

[학교 절차와 지문](../operations/school-intake.md) · [학교 화면](assets/grade205/guide.png) · [공급사 발급 대장](../operations/dispatch-ledger.md)

## 판정

[이전 상태 도구](dispatch-ledger.md)에서 확인한 서명·자료 검증 코드를 그대로 사용하고, 신청 정보 대조와 재시작을 처리하는 화면을 추가했습니다. 최종 ZIP `Autograde-School-Intake-3405e7cc80d5.zip`의 SHA-256은 `402cf530d00659bb23f182ef7393f3dcbf342769ce1a7d6c71aae9d93036e483`입니다. 조합별로 시험한 ZIP과 최종 보관 ZIP의 전체 바이트를 대조했습니다.

| 학교 측 실행 환경 | 표준판 | Google 연동판 | 확인한 범위 |
| --- | --- | --- | --- |
| [Apple Silicon Mac](assets/grade205/macos-arm64.json) | 520개 준비 | 521개 준비 | 로컬 Python 3.12.7 |
| [Ubuntu 24.04 ARM64](assets/grade205/ubuntu-arm64.json) | 520개 준비 | 521개 준비 | 네트워크를 끈 aarch64 컨테이너, Python 3.12.3 |
| [Ubuntu 24.04 AMD64](assets/grade205/ubuntu-amd64.json) | 520개 준비 | 521개 준비 | Apple Silicon에서 x86_64 컨테이너, Python 3.12.3 |

6개 조합에서 각각 CLI를 새 프로세스로 14번 실행했습니다. **총 84회**이며 아래의 실패 확인도 포함합니다. Ubuntu의 빈 운영체제에 Python과 OpenSSH를 설치할 때만 APT를 사용합니다. 자료가 들어가는 컨테이너에는 네트워크, 호스트 경로, Docker 소켓과 서명 개인키를 연결하지 않습니다. Mac은 로컬 일반 사용자 환경에서 실행했습니다.

1. 안내서에 표시한 지문 대조 명령과 Python 실행 명령을 확인했습니다. 학교에서 요청을 만들고 프로세스를 종료했습니다. 다시 열면 응답을 기다리며 원래의 번호가 표시됐습니다.
2. 학교가 직접 만든 요청 복사본과 서명된 응답을 프로세스 간 표준 입출력으로 교환했습니다. 시험용 발급 대장 하나의 동일 시점에서 분리한 임시 복원본으로 취소와 교체를 각각 수행했습니다. 운영 대장이나 실제 기관 주문을 사용하지 않았습니다.
3. 답변만 있고 서명이 없을 때, 취소·교체 응답이 왔을 때, 새 요청에 이전의 유효 응답을 붙였을 때 새 결과 폴더가 생성되지 않았습니다. 요청 순서를 바꾸거나 이전 응답을 사용해 준비를 계속할 수 없었습니다.
4. 확인만 하고 종료한 뒤 다시 열어 준비했습니다. 서명 4개와 전달 자료 11개를 확인했고, 서버 준비 파일 503·504개를 포함해 수업 자료 520·521개가 생성됐습니다. 두 내부 지문 목록과 공급한 채점기·고지·구성 안내를 대조했습니다.
5. 준비한 `Portal-Offline.pyz verify` 및 Python 채점기의 `--verify-only --json`이 통과했습니다. 이미 준비한 위치에 다시 쓰지 않았으며 전달 원본과 준비한 자료가 그대로였습니다. 시험용 대장·키·결과 폴더를 정리했고 [중간 ZIP 두 개](assets/grade205/cleanup.json)는 최종 파일과 대조 후 정리했습니다.

[자동 시험 193건](assets/grade205/tests.json)이 생략 없이 통과했습니다. 새 화면·압축 도구 시험 37개와 기존 발급·수령 회귀시험 156개를 포함합니다. 신청 정보 오류, 읽는 중 자료 변경, 손상된 요청, 승인 만료, 동시에 두 번 실행, 이전 응답 재사용, 링크와 덮어쓰기 거부 등을 다룹니다.

[안내 화면 시험](assets/grade205/guide.json)은 오프라인 Chrome에서 320·390·768·1280px, 밝은·어두운 테마와 도움말 열림·닫힘을 조합한 16개 상태입니다. 명령 5개와 키보드 조작을 확인했습니다. 브라우저에서 명령을 실행하지 않았고 외부 요청과 오류가 없었습니다.

**이 시험은 준비 단계까지입니다.** Ubuntu 실물 장비 부팅, 이번 준비 폴더로 서버 기동·실제 채점, Google 계정 동의 및 Classroom 통신은 포함하지 않습니다. 기존 [Mac 표준판 첫 수업 시험](school-dispatch.md#mac-표준판에서-실제-수업까지)은 별도 기록입니다. 실제 공급사 서명과 재배포 권리, 학교의 계약과 인수 검토가 남아 있습니다.

## 기록 대조

저장소 루트에서 실행합니다. 보관 매체가 다른 위치에 있으면 `media`를 그 실제 경로로 바꾸세요. 아래 명령은 새 주문을 발급하거나 컨테이너를 기동하지 않습니다. `prior_tests`와 `prior_school_runs`는 보관 기록의 건수입니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade205"
media="$(cd ../output && pwd -P)"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_intake_records.py --media "$media"
```

## 변경 후 확인

`.cache/asgi-acceptance`는 이 작업 환경의 시험용 Python입니다. 가상환경 경로가 다르면 해당 경로를 사용하세요.

```bash
export AUTOGRADE_ASSISTED_MEDIA="$(cd ../output && pwd -P)"
export PYTHONPATH="src:tests/unit:tests/integration:."
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.cache/asgi-acceptance/bin/python -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_school_{intake_desk,intake_package,ledger_store,ledger_cli,ledger_status,ledger_gate,dispatch,receiver_archive}.py
```

새 ZIP은 기존 판을 덮어쓰지 않고 별도 위치에서 만듭니다. 화면만 바뀌었다면 새 ZIP의 지문과 브라우저 레이아웃을 확인하세요. Chrome과 Playwright를 사용합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
work="$(mktemp -d "$PWD/build/intake-XXXXXXXX")"
python3.12 -ISB scripts/school_intake/package.py --media "$media" --output "$work/intake.zip"
.cache/asgi-acceptance/bin/python -IB - "$work/intake.zip" <<'PY'
from pathlib import Path
import sys, tempfile, zipfile
sys.path.insert(0, str(Path("tests/isolated").resolve()))
from check_intake_guide import check
with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(sys.argv[1]) as archive:
    page = Path(tmp).resolve()
    for name in ("School-Intake.pyz", "START.html"):
        (page / name).write_bytes(archive.read("tool/" + name))
    print(check(page / "START.html"))
PY
echo "$work"
```

발급 절차가 변경된 경우에만 위 셸에서 필요한 기종을 한 번에 하나씩 실행합니다. `macos-arm64`는 Apple Silicon 장비용입니다. `ubuntu-arm64`와 `ubuntu-amd64`에는 [기존 고정 Ubuntu 이미지](../../tests/isolated/prepare_installed_ubuntu50.py)와 로컬 Docker 엔진이 필요합니다. 공급사 시험은 임시 키만 사용합니다.

```bash
target=macos-arm64
python3.12 -ISB tests/isolated/check_ledger_intake.py --media "$media" \
  --archive "$work/intake.zip" --target "$target" --output "$work/$target.json"
```
