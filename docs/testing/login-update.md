# 로그인 개선판 갱신·복귀 시험

이 기록은 Mac에서 진행한 설치 시험입니다. [Ubuntu 가상 서버에서 재제출 채점 중 로그인까지 확인한 결과](ubuntu-login-update.md)는 별도로 제공합니다.

2026년 12월 29일 한국 시간 · [전산 담당자 안내](../operations/login-update.md) · [표준판 기록](assets/seat114/standard.json) · [Google 연동판 기록](assets/seat114/google.json) · [시험 파일 지문](assets/seat114/SHA256SUMS)

**평가 범위** · Apple Silicon Mac 한 대에서 `98d4db2c0858`의 기존 수업을 `d833beb51633`으로 갱신했습니다. 갱신 후 40명이 재제출한 다음 직전 프로그램으로 복귀했습니다. 두 종류의 기관 설치판을 한 판씩 새로 설치하고 독립된 합성 수업으로 시험했습니다.

## 수업 자료와 로그인

| 확인 항목 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 갱신 전 / 갱신 후 / 복귀 후 동시 로그인 성공 | 40 / 40 / 40 | 40 / 40 / 40 |
| 운영자에게 새 로그인 집계 표시 | 갱신 후만 | 갱신 후만 |
| 갱신판의 로그인 성공 / 기타 응답 | 40 / 0 | 40 / 0 |
| 첫 제출 후 갱신 전후 백업 대조 | 40건씩 2회 | 40건씩 2회 |
| 갱신 후 재제출한 학생 중 점수 상승 / 하락 | 20 / 20 | 20 / 20 |
| 직전 실행 환경으로 복귀 전후 백업 대조 | 80건씩 2회 | 80건씩 2회 |
| 학생 본인 원본 다운로드 대조 | 120건 | 120건 |
| 타 학생의 원본 요청 거부 | 40건 | 40건 |
| 복귀 후 최신·최고점 내보내기와 원본 비교 | 통과 | 통과 |
| 최종 백업에 포함된 제출 | 80건 | 80건 |

- 설치된 서버를 루프백 HTTPS와 Nginx, Next.js, SQLite, Python 작업자 2개와 격리된 Linux 채점 이미지로 실행했습니다. 기존 판과 새 판, 복귀한 판에서 각각 내부 8개, HTTPS 8개 경로를 확인했습니다. 수업을 시작하고 학생을 등록한 뒤 40개 클라이언트를 동시에 출발시켰습니다.
- 학생 포털 학번 로그인, IDE 프로토콜을 통한 수령·제출, 학생 본인 점수·코드 버전·원본, 교수자용 내보내기, MFA를 거친 운영 계정의 집계와 교수자 계정의 운영 상태 조회 제한을 확인했습니다. 갱신판의 로그인 성공 집계는 중복 없이 40건이었습니다. [503과 429 재현](login-pressure.md)은 별도의 의도적인 혼잡 시험입니다.
- 첫 점수 60점과 100점을 반씩 배정한 뒤 두 번째 제출에서 바꿨습니다. 100점에서 60점으로 바뀐 학생은 최신 60점과 이전 최고 100점이 구분됐습니다. 학생별로 갱신 뒤 첫 원본 한 건, 복귀 뒤 두 버전을 모두 내려받아 대조했습니다.
- 이전 백업을 다시 쓰려는 갱신 요청을 거부하는지 확인했습니다. 갱신판에 같은 갱신을 다시 요청해도 설치 기록과 자료가 바뀌지 않았습니다. 두 방향 모두 전환 직전과 직후에 원본 DB·루브릭 DB·배포·프록시·수업 설정 지문이 같았습니다. 재제출 후 복귀한 서버에서 80건의 답안과 공개 내역을 다시 대조했습니다.
- 실제 Google 인증, 외부 DNS, 여러 실습실 PC, Ubuntu 장비에서의 해당 전환, 이전 버전부터의 연속 갱신, 다른 서버로의 복원, 상용 서명이나 인증은 이번 시험으로 판정할 수 없습니다. 기존 수업 운영 서버는 변경하지 않았습니다.

## 원본 파일

| 배포 파일 | SHA-256 |
| --- | --- |
| Autograde-Update-d833beb51633.pyz | `0420d15e324aa7ee3febf71037261b963375d82d41e63525ea10896c38a77cb4` |
| Autograde-Portal-standard.zip | `4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66` |
| Autograde-Portal-google.zip | `285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02` |

양쪽의 설치 목록 459개 중 Python 모듈 11개, 웹 파일 4개와 서버 wheel만 바뀌었습니다. [빌드 입력 차이](assets/seat113/changes.json)의 README는 설치할 때 두 버전 모두 동일한 운영 안내로 대체됩니다. 설치판의 서버 패키지 안에서는 해당 11개와 RECORD만 바뀌었습니다. 설치 도구는 [지정된 버전과 판](../../scripts/portal_update/login_release.py)으로 제한합니다. [직전 도구](progress-update.md)는 종전과 같은 지문으로 재생성해 검증했습니다.

## 기존 기록 대조

개발·품질 담당자가 원본 소스 번들 두 개와 각 판의 설치 파일, 새 갱신 도구 폴더가 있는 경로를 지정합니다. [대조 도구](../../scripts/check_login_update.py)는 ZIP을 메모리에서 확인합니다. 서버나 추가 디스크 사본이 필요하지 않습니다.

```bash
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/check_login_update.py --media "$media"
(cd docs/testing/assets/seat114 && shasum -a 256 -c SHA256SUMS)
```

`verified=true`와 모든 파일의 `OK`를 확인하세요. 기동, 실제 로그인과 접수는 별도 장비 시험이 필요합니다.

## 갱신 도구와 안내서 재생성

도구와 안내서, 지문 목록만 필요할 때는 [생성기](../../scripts/build_login_update.py)를 새 경로로 실행합니다. 기존 파일을 덮어쓰지 않습니다.

```bash
mkdir -p build
out=$(mktemp -d "$PWD/build/update-kit.XXXXXXXX")
python3.12 -ISB scripts/build_login_update.py --output "$out/kit"
(cd "$out/kit" && shasum -a 256 -c SHA256SUMS)
```

[Chrome 검사](assets/seat114/guide/summary.json)는 최종 START.html을 JavaScript 없이 열었습니다. 두 설치판을 각각 선택하고 너비 320~1366px 7종과 밝은·어두운 테마, 내부 링크 14개와 Bash 구문 12개를 확인했습니다. 외부 요청은 0건이었습니다. [모바일](assets/seat114/guide/guide-390.png) · [데스크톱](assets/seat114/guide/guide-1366.png)

## 재현 절차

[격리 시험](../../tests/isolated/check_login_upgrade.py)에 최초 설치용 ZIP과 갱신 대상 ZIP을 둘 다 제공합니다. Mac의 전용 시험 계정에 Python 3.12 시험 환경, Node.js·npm, Nginx, 판별 오프라인 wheels와 npm 캐시, 미리 받은 격리 채점 이미지가 필요합니다. 다른 서버를 실행 중인 PC에서 사용하지 마세요. 새 경로를 지정하고 한 번에 한 판씩 실행합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
previous="$media/Autograde-Portal-Python-98d4db2c0858"
current="$media/Autograde-Portal-Python-d833beb51633"
work=$(mktemp -d /private/tmp/aug.XXXXXXXX)
for edition in standard google
do
  python3.12 -IB tests/isolated/check_login_upgrade.py \
    --operator "$edition" --image "${IMAGE:?로컬 채점 이미지와 고정 지문}" \
    --offline "${OFFLINE:?판별 오프라인 의존성 상위 폴더}/$edition" \
    --archive "$previous/Autograde-Portal-$edition.zip" \
    --target "$current/Autograde-Portal-$edition.zip" \
    --updater "$current-Update/Autograde-Update-d833beb51633.pyz" \
    --output "$work/$edition"
  python3.12 -ISB -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["passed"] and d["scratch_removed"]' "$work/$edition/summary.json"
done
```

## 중단 시험과 보관 용량

[회귀시험 95건](assets/seat114/switch.json), [배포 도구 시험 8건](assets/seat114/package.json), [원본 대조 도구 시험 8건](assets/seat114/proof.json)을 통과했습니다. 기존 도구와 새 도구를 각각 갱신 중 6개, 복귀 중 7개 지점에서 중단했습니다. 중단 시험은 실제 파일 이동과 저장된 전환 기록을 사용하고, 빌드·기동·백업 함수에는 시험 대역을 사용했습니다. 확정 전 중단은 변경 직전 상태, 확정 후 중단은 반영된 상태로 복구하는지 확인했습니다. 실제 설치 두 건에서는 정상 갱신과 복귀, 오래된 백업 거부, 같은 버전 재적용을 확인했습니다. 명령 안내를 그대로 실행하는 별도 기관 인수 시험은 남아 있습니다.

```bash
PYTHONPATH="$PWD:$PWD/src:$PWD/tests/integration" python3.12 -B -m pytest -p no:cacheprovider -q \
  tests/unit/test_progress_update.py tests/unit/test_progress_check.py \
  tests/test_progress_preservation.py tests/unit/test_login_update_distribution.py \
  tests/unit/test_login_update_check.py
```

[정리 내역](assets/seat114/storage.json)에서 확인되는 임시 일반 파일의 논리 크기 합계는 2,569,353,096바이트입니다. 정리한 시험 환경에는 모의 계정, 임시 수업 DB와 백업, 원래 프로그램과 새 실행 환경이 포함됩니다. 최종 오프라인 안내서와 도구, 지문 목록은 합계 179,060바이트입니다. 사용 중인 바깥쪽 임시 폴더 세 개는 빈 상태로 두고 사용 종료 여부를 재확인합니다. 물리 디스크 여유 공간 변화는 측정하지 않았습니다.
