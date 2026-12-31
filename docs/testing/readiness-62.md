# 설치·복원 후 서버 연속 점검 검증 · R10.49.62

[설치 담당자용 실행 절차](../operations/readiness-62.md) · [설치판별 확인 범위](classroom-62.md) · [검증 지문](assets/server81/SHA256SUMS)

**서버가 기동한 직후 중지되거나, 웹은 열리지만 학생용 주소만 열리지 않는 두 상황을 구분합니다.** 내부·HTTPS 경로를 세 회차 모두 확인한 경우에만 성공합니다. 결과는 내부 평가용입니다. 이 시험은 동일한 개발 장비에서 수행했습니다.

| 실제 설치 시험 | 신규 설치 | 백업 복원 | 학생 제출 이력 |
| --- | --- | --- | --- |
| [Apple Silicon Mac 표준판](assets/server81/mac-standard.json) | 중지 → HTTPS 미연결 → 3회 정상 | 같은 순서로 판정 | 60 → 100 → 60점 |
| [Apple Silicon Mac Google 연동판](assets/server81/mac-google.json) | 중지 → HTTPS 미연결 → 3회 정상 | 같은 순서로 판정 | 60 → 100 → 60점 |
| [Ubuntu 24.04 ARM64 가상 머신 표준판](assets/readiness81-arm/standard.json) | 중지 → HTTPS 미연결 → 3회 정상 | 같은 순서로 판정 | 60 → 100 → 60점 |
| [Ubuntu 24.04 ARM64 가상 머신 Google 연동판](assets/readiness81-arm/google.json) | 중지 → HTTPS 미연결 → 3회 정상 | 같은 순서로 판정 | 60 → 100 → 60점 |

두 판에서 프로세스가 없을 때는 `stopped`, 프록시를 시작하기 전에는 내부 8개 항목만 통과해 `https`, 프록시 연결 후에는 내부·HTTPS 16개 항목을 연속 3회 통과해 `stable`이 나와야 합니다. 각 상태는 시험기가 의도적으로 조성합니다. 점검 도구는 `status`와 `check`만 호출하고 상태를 바꾸지 않습니다.

모의 학생의 마지막 답안은 복원 후 다시 제출했습니다. 최신 60점과 이전 최고 100점을 확인했고 이전 IDE 세션은 사용이 거부됐습니다. Mac에서는 각 판을 두 번 정상 종료한 뒤 제어 소켓과 시험 포트를 확인했습니다. Ubuntu에서는 원본을 읽을 수 없는 상태로 백업을 복원했습니다. **실물 좌석, 외부 기관망, Google 실계정, 별도 장비 복원은 시험 범위 밖입니다.** Ubuntu x86-64의 설치 여부는 [장비별 기록](classroom-62.md#확인한-범위)을 따릅니다.

Ubuntu ARM64에서 정상 판정까지 걸린 시간은 최초 설치와 복원 후 순서로 표준판 20.878초와 20.836초, Google 연동판 20.860초와 20.910초였습니다. 설치 사전 대조 시간은 제외합니다. 인터넷이 차단된 가상 머신에서 자체 HTTPS 경로를 확인한 결과입니다. 운영 화면의 외부망 연결 경고는 남습니다. [원본 보고서 대조](assets/readiness81-arm/verified.json) · [두 판에서 변조 104건 거부](assets/readiness81-arm/negative.json) · [지문](assets/readiness81-arm/SHA256SUMS)

## 담당자가 보는 점검표

| 결과 | 검증 항목 |
| --- | --- |
| [세 번 정상](assets/server81/stable.png) | 16개 결과와 학생 PC에서 확인할 항목을 함께 표시 |
| [2회차 학생 화면만 실패](assets/server81/https.png) | 처음의 정상 결과를 폐기하고 실패 회차와 해당 HTTPS 경로의 안내 표시 |
| [2회차 중지](assets/server81/stopped.png) | 앞선 정상 결과를 현재 점검표로 재사용하지 않음 |
| 내부·HTTPS 전체 실패 | 16개가 모두 실패했을 때도 내부 서비스 복구를 먼저 안내 |

[Chrome 시험](assets/server81/browser.json)은 최종 도구에 포함된 보고서 생성 코드에 모의 응답을 전달합니다. 네 가지 상태 × 320·375·768·1366 CSS 픽셀 × 밝은 테마와 어두운 테마의 32가지 배치를 확인했습니다. 각 상태의 인쇄 결과는 A4 한 쪽이었고 외부 요청과 브라우저 오류는 없었습니다. 이 그림은 실제 기관 주소나 계정을 쓰지 않습니다.

## 통합 검사와 정리

- [최종 파일 대조](assets/server81/tool.json)에서 독립 실행 파일은 40,263바이트입니다. 원래의 설치·교체 도구와 457개 고정 소스, 여섯 설치 ZIP의 기준값은 바꾸지 않았습니다. [기관용 자료 대조](assets/server81/institution.json)에는 새 도구의 바이트 비교 결과가 추가됩니다.
- [회귀시험 831건](assets/server81/tests.json) 중 Python 717건, Windows·WSL2 관련 Node.js 114건입니다. [점검 도구 관련 130건](assets/server81/cli.json)은 이 수에 포함됩니다. 브라우저 배치와 설치 시험 횟수는 합산하지 않습니다.
- 설정·실행 상태 변경, 끊긴 연결, 판정할 수 없는 응답, 도중 중단과 교체, 과대 CSV 필드도 검사했습니다. 첫 실패에서 종료하며 이전 회차의 결과를 성공 근거로 사용하지 않습니다. 경로와 프로세스 번호 등이 오류 문구로 전달되는지도 검사합니다.
- [임시 공간 정리 내역](assets/server81/storage.json)의 `server_test_run_total_bytes`는 점검 도구 준비와 재검사에서 정리한 일반 파일의 누적 논리 크기입니다. 같은 파일을 다른 시험에서 다시 만들 수 있으며, 동시에 필요한 공간이나 실제 회수된 디스크 공간을 나타내지 않습니다. 시험이 통과하고 결과를 다시 읽은 뒤 각 실행 전용 임시 폴더만 정리합니다. 실패·중단된 시험은 보존합니다. 이전 모의 시험에서 따로 확인한 사본은 [작업 공간 관리](../operations/build-storage.md)에 구분해 기록했습니다.

## 개발 환경에서 재현

`autograde/`에서 Python 3.12로 실행합니다. 기관용 원본과 교체본이 있는 사내 자료 폴더가 필요합니다. 서버에서 매 수업 전에 실행하는 명령은 [운영 안내](../operations/readiness-62.md)에 있습니다.

```sh
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Ready-R10.49.62.pyz"
pin=55a0c17beeafbf2a0c6504bb47a0a7f712fc2b77eb309fb929591a6d126ac292
python3.12 -ISB scripts/build_readiness62.py --media "$media" --output "$tool" --check
```

새 자료 폴더에 처음 조립할 때만 마지막 `--check`를 뺍니다. 사내 원본과 다른 위치나 다른 판에서 가져온 도구는 실행하지 마세요. [실습실 통합 회귀시험](ubuntu-station-62.md#회귀시험과-자동-정리)으로 Ubuntu, Windows·WSL2, 시간 비교 도구와 함께 재검사합니다.

Apple Silicon Mac에 [신규 설치 시험의 준비물](classroom-62.md)과 시험용 Nginx, 로컬 채점 이미지, Playwright 및 Chrome을 준비합니다. Python 3.12 가상환경에서 실행하고 `node`, `npm`, `nginx`가 준비됐는지 확인하세요. 제어 소켓 길이 때문에 짧은 새 경로가 필요합니다. 두 판이 같은 포트를 사용하므로 순서대로 실행합니다.

```sh
(
  set -eu
  umask 077
  out="$(mktemp -d /private/tmp/ag.XXXXXXXX)"
  printf '검증 결과 %s\n' "$out"
  python3.12 -IB tests/isolated/check_readiness62_page.py \
    --media "$media" --tool "$tool" --output "$out/page"
  for edition in standard google; do
    python3.12 -IB tests/isolated/check_readiness62_mac.py \
      --media "$media" --tool "$tool" --sha256 "$pin" \
      --edition "$edition" --output "$out/$edition"
  done
)
```

각 결과 폴더에서 `summary.json`의 `passed`와 `scratch_removed`가 모두 참인지 확인합니다. [정리 중단 시 확인할 파일](../operations/build-storage.md#정리-중-문제가-생기면)을 참고하세요. 보고서에는 실패에 대한 해결 방법이 포함되며, 실제 운영 로그와 학생 자료는 시험 증빙에 복사하지 않습니다.

### Ubuntu ARM64 가상 머신에서 재현

개발용 Apple Silicon Mac에서 [Ubuntu 가상 머신 준비](../../tests/isolated/classroom_vm/FIRST_CLASS.md)를 먼저 진행합니다. 위의 `media`, `tool`, `pin`을 유지합니다. 원래 설치 시험의 고정된 입력과 별도로 [서버 점검을 추가한 입력 목록](assets/readiness81-arm/staged.sha256)을 대조합니다. 최초 설치·복원·재제출에는 원래 .62 통합 ZIP을 사용합니다.

```sh
set -e
run="$(mktemp -d "$PWD/build/ready-arm.XXXXXXXX")"
vm=tests/isolated/classroom_vm/readiness62_arm64.py
python3.12 -ISB "$vm" "$run/test" --media "$media" --tool "$tool" --sha256 "$pin" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" "$run/test" --media "$media" --tool "$tool" --sha256 "$pin" --verify
```

성공 후 가상 디스크와 입력 TAR는 정리됩니다. `--verify`는 남은 보고 디스크와 단계별 결과를 다시 대조합니다. [정리량과 관측한 여유 공간](assets/readiness81-arm/storage.json)은 개발 PC의 반복 시험 집계와 구분했습니다.
