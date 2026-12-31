# R10.49.21 기관 검토 자료 재현

이 절차는 내부 검토 담당자용입니다. 독립적으로 확보한 배포 원본만 사용하고, 실서비스 계정이나 서명 키를 사용하지 않습니다. 배포자 서명은 조직의 별도 절차에서 진행합니다.

## 필요한 원본

- R10.49.21 설치 ZIP 한 개와 프로젝트의 검토용 소스, Next.js 내장 semver 교체용 파일
- R10.49.18의 `operations/offline` 아래 표준판·Google 선택판의 Mac arm64 및 Ubuntu x86-64 의존성 원본 네 개
- R10.49.17의 `review-v2` 디렉터리에서 `sources` 아래 npm·Next.js 원문 보충 ZIP, `evidence.json`, `evidence/small`의 string-hash 1.1.3 선언 및 참조문, `babel`의 고지 및 입력 근거

작업에 사용한 Mac의 저장소 루트에서 Bash로 다음을 실행합니다. 원본 디렉터리 구조가 다르면 앞의 세 경로를 조정하세요. 검증기는 복사본 경로의 심볼릭 링크와 하드 링크를 허용하지 않습니다.

```bash
set -eu
umask 077
root="$(cd ../output && pwd -P)"
release="$root/Autograde-Python-First-Class/operations/R10.49.21"
offline="$root/Autograde-Python-R10.49.18/operations/offline"
evidence="$root/Autograde-Python-R10.49.17-review-v2"
opening="$release/Autograde-Python-Opening-R10.49.21.zip"
review="$release/Autograde-Python-Review-R10.49.21.zip"

python3.12 -ISB scripts/build_opening_inventory.py \
  --opening "$opening" --offline "$offline" --evidence "$evidence" \
  --output "$review" --check
```

`--check`는 원본을 읽고 다시 구성해 검토 ZIP과 바이트 단위로 대조합니다. 새 폴더에 처음 생성할 때만 `--check`를 빼고 같은 파일명을 사용합니다. 생성과 검증 모두 사전 검토한 파일 지문이 일치해야 하며 기존 파일은 덮어쓰지 않습니다. 지문이 다르면 입력·빌드 환경·소스 변경을 확인하세요. 자동으로 새 지문을 받아들이지 않습니다.

## 검증 도구와 서명 대상 생성

```bash
stage="$(mktemp -d "$release/receipt.XXXXXXXX")"
python3.12 -ISB scripts/build_institution_handoff.py \
  --artifact "$opening" --artifact "$review" --output "$stage/verifier"
cp scripts/opening_receipt.md "$stage/기관 인수 절차.md"
unzip -q "$review" -d "$stage/검토"
(cd "$stage/verifier" && shasum -a 256 -c SHA256SUMS)
(cd "$stage/검토" && shasum -a 256 -c SHA256SUMS)
```

생성된 `verifier/delivery.json`만 서명 대상입니다. 원본 ZIP 둘의 파일명, 크기와 지문이 함께 고정됩니다. 별도 채널로 배포하는 검증 도구에는 같은 목록이 내장됩니다. 키, 서명, 수령 기록은 생성되지 않습니다. 검증기와 제공자 지문을 독립적으로 확보한 뒤 진행하는 방법은 생성된 폴더의 **기관 인수 절차.md**에 있습니다.

## 로컬 검증 결과

| 항목 | 확인 결과 |
| --- | --- |
| 설치 ZIP | 19,680,832바이트, 기존 파일 그대로 유지 |
| 검토 ZIP | 525,289바이트, 두 경로의 동일한 의존성 원본으로 재생성해 일치 |
| 구성 목록 | 전체 261개 행, 기본 고지 원문 199개, Babel 입력 고지 별첨 |
| 검토 필요 | 36개 행 중 직접 연결한 원문이 없는 행 6개, 독립 버전 미확인 8개. 조건 중복 가능 |
| 장비별 범위 | 표준판 각 248개, Google 선택판 각 256개. 각 목록에 설치 시험용 5개 포함 |
| 구조 확인 | 전체 및 교체 전후 CycloneDX 1.6 명세 총 9개 스키마 검사와 5개 체크섬 목록 대조 통과 |
| 검토 화면 | Mac Chrome 오프라인, 필터 검색, 키보드 펼치기, 링크, 밝은 화면과 어두운 화면, 너비 320~1366px |
| 서명 시험 | 폐기한 임시 키로 Chrome과 터미널에서 실물 ZIP 대조. 임의 지문 및 한 바이트 변경 거부. 기존 수령 기록 보호 |
| 승인 | 정식 발행자 서명, 고지 및 계약 검토, 별도 설치 장비와 외부 인증 검증은 미완료 |

설치 구성 검토는 실제 장비의 설치 상태, 별도 채점기 및 IDE 배포본을 포함하지 않습니다. 수업 시연 결과와 수령 확인, 상용 배포 승인은 각각 구분합니다.
