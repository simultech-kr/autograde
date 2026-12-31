# 운영 화면과 설치판 확인 시험

[관리자 사용법](../operations/institution-operations.md#설치판-확인과-지원-요청) · [중간 파일 자동 정리](../operations/build-storage.md#운영-화면과-설치판-대조)

개발 소스의 **서버·실습실 운영 → 설치·지원**을 확인했습니다. 메뉴의 위치와 경고 확인, 전달할 내용의 범위, 다운로드한 파일의 값, 관리자 권한 종료와 작업 폴더 정리까지 점검했습니다.

| 확인 항목 | 시험 결과 |
|---|---|
| [운영 화면](assets/seat133/desktop.png) · [모바일](assets/seat133/mobile.png) | 로컬 HTTP 서버, SQLite, 합성 좌석 8개와 제출 2건을 사용했습니다. [Chrome 시험](assets/seat133/report.json)에서 320~1920px의 17가지 너비와 밝은·어두운 테마를 조합했습니다. 여섯 바로가기 정렬, 자동 갱신, 미공개 결과, 오프라인 복귀, 로그인 변경에 따른 내용 지우기와 JavaScript 없이 읽기를 확인했습니다. |
| [설치·지원](assets/seat133/support-1366.png) · [모바일](assets/seat133/support-375.png) | [오프라인 화면 6개](assets/seat133/panel-report.json)에서 검토 중인 문구 유지와 최신 집계 반영, 복사 허용·거부 시 동작, UTF-8 다운로드 내용 일치, 운영 메뉴 복귀를 확인했습니다. 클립보드 응답만 모의 처리했습니다. 실제 OS 클립보드에 쓰지 않았습니다. |
| [두 버전의 표준판과 Google 연동판](assets/seat133/inventory/summary.json) | 원본 포털 ZIP과 내부 서버 파일 지문을 확인한 뒤 각각의 실제 파일 목록으로 합성 설치 기록을 만들어 독립 도구로 대조했습니다. 설치 ID, 기관명이나 경로를 출력하지 않았습니다. |
| [표준판](assets/seat133/standard/summary.json) · [Google 연동판](assets/seat133/google/summary.json) | 개발 소스에서 한 판씩 오프라인 시험 패키지를 만들고 265개 모듈의 내부 참조를 확인했습니다. 각 wheel을 임시 경로에 설치하고 설치된 모듈로 운영 화면과 상태 응답을 생성했습니다. |
| [전체 1,310건](assets/seat133/full-tests.txt) · [운영 검사 922건 재실행](assets/seat133/tests/summary.json) | 개인 관리자 MFA, 조회·교수자 권한 거부, 세션 폐기와 응답 캐시 금지, 설치 경로와 손상된 기록, 자동 정리 중 파일·폴더·증적 교체, 점유와 오류를 포함했습니다. 전체 시험은 운영 검사와 설치용 소스 선택 시험 388건의 합입니다. 재실행한 건수는 중복 집계하지 않습니다. |

처음 지정한 이전 실습 ZIP의 지문이 달라 빌드가 거부됐습니다. 기존 파일을 유지하고 로컬 런타임에서 다시 만든 ZIP이 승인된 지문과 일치하는지 확인했습니다. wheel을 ZIP 상태로 직접 불러오면 채점기가 옆에 있는 파일을 읽을 수 없어 검증기를 수정했습니다. 두 패키지 모두 실제 설치 형태로 다시 검증했습니다.

[정리 결과](assets/seat133/retirement/summary.json)는 첫 전체 시험과 화면 검사, 재시험으로 대체한 임시 사본의 합입니다. 일반 파일 179,745개의 논리 크기는 367,664,920바이트입니다. 별도로 실행한 판별·패키지·운영 검사도 각 기록의 `scratch_removed`가 참입니다. 실제 디스크 여유 공간 변화는 측정하지 않았습니다.

**판매용 배포 승인은 보류 중입니다.** 기존 Ubuntu 평가판에는 새 화면이 포함되지 않습니다. 화면의 판 이름은 합성 예시입니다. 새 시험판의 파일 목록은 기존 판과 달라 새 판을 등록하기 전에는 지문만 표시됩니다. 기관 장비에서의 실제 계정, 설치·갱신·복원, 외부 HTTPS, 부하, 서명과 인수는 [출시 전 점검](../operations/commercial-readiness.md)에서 관리합니다.

[최신 개발 소스의 지원 사유와 패키지 대조](portal-support-review.md)에는 수업 준비 점검에서 바로 지원 요약을 열고 항목별 코드를 확인하는 시험이 포함됩니다. 아래의 이전 결과는 최초 지원 화면 검증 기록입니다.

## 기록만 대조

저장소 루트에서 실행합니다. 기존 파일을 읽기만 합니다. 원본 전달 도구를 보유한 환경에서는 해당 파일도 대조합니다. 해시는 기록의 일치 여부를 확인하며 배포자 인증은 별도입니다.

```bash
set -eu
proof=docs/testing/assets/seat133
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB - <<'PY'
from hashlib import sha256
import json
from pathlib import Path
root = Path("docs/testing/assets/seat133")
def data(item):
    return json.loads((root/item).read_bytes())
for check in ("tests", "inventory", "standard", "google", "retirement"):
    result = data(check + "/summary.json")
    assert result.pop("scratch_removed") is True and result["passed"] is True
    assert result["production_approved"] is False
    assert result == data(check + "/verified.json")
    assert not list((root/check).glob("work-*"))
assert data("tests/summary.json")["tests"] == 922
assert data("retirement/summary.json")["tests_passed"] == 1310
assert data("report.json")["layouts"] == 34 and data("panel-report.json")["views"] == 6
assert data("standard/summary.json")["wheel_sha256"] == data("google/summary.json")["wheel_sha256"]
catalog = data("inventory/summary.json")
assert len(catalog["verified"]) == 4
source = Path("src/autograde/operations_identity.py").read_bytes()
assert sha256(source).hexdigest() == catalog["tool_sha256"]
tool = Path("../output/Autograde-Installation-Info.py")
if tool.exists():
    assert source == tool.read_bytes()
    print("전달 도구 일치")
print("운영 화면과 정리 기록 일치")
PY
```

## 새로 확인할 때

개발 Mac에서 Python 3.12 시험 환경, pytest, Playwright와 Chrome을 준비합니다. 파일 사용 확인에는 `/usr/sbin/lsof`가 필요합니다. 아래에서 필요한 검사만 실행하세요. 압축 파일 선택 검사를 생략하면 임시 Git 저장소 수백 개를 만들지 않습니다.

```bash
set -eu
run=$(mktemp -d "$PWD/build/operations.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
runner=scripts/maintenance/operations_regression.py
"$py" -IB "$runner" --check tests --media ../output --output "$run/tests"
"$py" -IB tests/isolated/check_operations_board.py "$run/board"
"$py" -IB tests/isolated/check_operations_support.py "$run/support"
```

화면 검사는 검토용 PNG를 남깁니다. 설치용 파일 선택을 변경한 경우 같은 셸에서 별도 검사합니다.

```bash
"$py" -IB "$runner" --check packaging --media ../output --output "$run/packaging"
```

기존 전달본을 확인하려면 `../output`에 두 판의 원본 포털 자료와 `Autograde-Installation-Info.py`가 있어야 합니다. 도구는 저장소의 `src/autograde/operations_identity.py`와 동일한 파일입니다. 새 시험 패키지 빌드는 uv 0.10.9, 파일 지문이 고정된 setuptools 84.2.1 wheel과 브라우저 실습 런타임 캐시가 필요합니다. 승인된 실습 ZIP이 있으면 `--python-lab`으로 지정할 수 있습니다. 시험용 서버와 설치 사본은 확인 후 자동으로 지워집니다.

```bash
set -eu
for item in inventory standard google; do
  "$py" -IB "$runner" --check "$item" --media ../output --output "$run/$item"
done
```
