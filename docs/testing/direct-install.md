# 새 장비용 오프라인 설치 시험

[수령과 설치 방법](../operations/direct-install.md) · [결과 요약](assets/grade228/summary.json) · [첫 설치 도구 명세](assets/grade228/kit.json)

기관 평가판 `81c570880dc0`을 새 장비에 직접 준비했습니다. 기존 학교의 설치, 수령 기록, 계정과 성적 데이터는 사용하지 않았습니다. 공급 측은 앞선 시험에서 보존한 의존성 원본을 재사용하고 신규 설치판의 해시 및 구성 명세를 대조합니다.

| 시험 | 관찰 결과 |
| --- | --- |
| [파일 구성과 재생성](assets/grade228/offline/profiles.json) | 두 판 × 세 기종 × 두 번으로 총 12회 생성했습니다. 조합별 두 파일의 크기·지문이 일치했습니다. |
| [Mac 표준판](assets/grade228/standard.json) · [Mac Google 연동판](assets/grade228/google.json) | 임시 서명 두 개로 수령해 507개·508개 파일을 각각 준비했습니다. 네트워크를 차단한 별도 빌드 시험에서 Python 13개·21개와 npm 66개가 설치됐습니다. 이어서 빈 위치에 실제 설치하고 같은 명령으로 다시 시도해 설치 상태와 파일을 대조했습니다. |
| 두 Mac의 예외 처리 | 장비·판·발행자 불일치, 다른 서명, 변조한 설치 패키지·안내서, 기존 출력 폴더를 모두 거부했습니다. 잘못된 설정에서 설치 경로를 만들지 않았습니다. 설치 후 점검 결과는 `installed`이며 복원용 전환을 거부했습니다. |
| [Ubuntu용 전달 자료](assets/grade228/receiving.json) | ARM64·AMD64 각각 두 판을 한 건씩 순차 발급했습니다. Mac에서 네 건의 서명 8개와 파일을 확인했습니다. 네 건 모두 대상이 다른 Mac에서 준비를 거부하고 중복 발급 때 기존 폴더를 유지했습니다. Ubuntu에서 실행하지 않았습니다. |
| [첫 설치 안내](assets/grade228/first.json) · [판별 안내 화면](assets/grade228/guide.json) | 압축을 푼 수령 도구에서 한글·공백 경로, 취소, 잘못된 지문·다른 판, 중복 준비, 수령기 변경을 확인했습니다. 첫 화면은 16가지 조합, 준비 후 안내는 240가지 조합입니다. Chrome에서 외부 요청은 없었습니다. |
| [단위·회귀 검사](assets/grade228/regression.json) | 11개 모듈 208건 통과, 건너뜀 0건입니다. 신규 설치 실패 기록의 읽기 전용 대조, 복원·갱신 감지, 최초 사본의 변경 감지 및 [구판 작업 사본 정리](../operations/build-storage.md#새-학교-최초-설치와-구판-작업-사본)를 포함합니다. |

임시 키는 서명 직후 폐기했습니다. Mac의 `receipt.installed=false`는 최초 파일 준비 시점입니다. 이어서 같은 준비 폴더로 설치한 결과는 상위 `installed=true`와 `installation.status=installed`입니다. 설치 후 서버를 기동하거나 학생 계정을 만들지 않았습니다. 구동과 모의 수업은 [동일 서버 버전의 별도 시험](service-lab.md)에서 확인했습니다. 실제 Google 인증, 학교망 접속, 실물 좌석, 기관 발급 및 운영 출하는 미승인 상태입니다.

## 기록 대조

기존 개발 장비에서 저장소 루트의 Bash를 사용합니다. 검증 자료와 공급사 보관 폴더가 필요합니다. 새 설치, 대용량 패키지 생성, 서명 발급과 서비스 실행은 없습니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade228"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json |
  cmp - docs/testing/assets/grade225/final/freshness.json
python3.12 -ISB scripts/build_service_delivery.py verify --media "$media" \
  --desk "$media/Autograde-Portal-Intake-81c570880dc0" | cmp - "$proof/intake/verify.json"
python3.12 -ISB scripts/build_service_order.py verify --media "$media" \
  --desk "$media/Autograde-Offline-Intake-81c570880dc0" | cmp - "$proof/verify.json"
python3.12 -ISB scripts/build_service_first.py --media "$media" --check | cmp - "$proof/kit.json"
python3.12 -ISB tests/isolated/check_service_offline.py --media "$media" --verify |
  cmp - "$proof/offline/profiles.json"
python3.12 -ISB tests/isolated/check_service_order_receipt.py --media "$media" --verify |
  cmp - "$proof/receiving.json"
python3.12 -ISB tests/isolated/verify_service_first.py --media "$media" | cmp - "$proof/summary.json"
```

## 수령 도구 재생성

공급 자료와 설치 ZIP을 보존한 장비에서 새 출력 위치가 필요할 때만 사용합니다. 이미 있는 파일에는 `--check`를 사용하세요.

```bash
set -eu
media="$(cd ../output && pwd -P)"
dest=$(mktemp -d)
python3.12 -ISB scripts/build_service_first.py --media "$media" \
  --output "$dest/Autograde-First-Install-81c570880dc0.zip"
printf '%s\n' "$dest"
```

두 목록의 생성 순서는 `scripts/build_service_delivery.py catalog`, `scripts/build_service_order.py catalog`입니다. 각각 기록 대조의 `--media`와 `--desk`를 사용하며 기존 결과는 덮어쓰지 않습니다. 키나 학교별 주문 자료는 생성하지 않습니다.

## 새 시험이 필요할 때

격리된 개발 Mac에서만 진행합니다. 일반 사용자, Python 3.12와 저장소 시험 의존성, 검증한 Node와 Nginx, 오프라인 Chrome을 사용합니다. 실제 설치 시험은 로컬 Docker의 검증된 Python 채점 이미지가 필요합니다. 실행한 시험마다 새 경로를 사용하세요.

- `tests/isolated/check_service_first.py --media "$media"`는 첫 ZIP의 화면 및 두 설치판의 수령을 확인합니다.
- `tests/isolated/check_service_order.py --media "$media"`는 여섯 안내 화면을 확인합니다. 실제로 설치할 때만 `--edition standard` 또는 `--edition google`과 `--output /private/tmp/ag-direct-새이름`을 추가합니다. 두 검사기는 시험용 Python에서 `-IB`를 사용합니다. 성공하면 해당 작업 사본을 정리하고 통과 기록을 남깁니다.
- `check_service_offline.py`는 `--verify` 대신 `--work`에 비어 있는 시험 경로를 지정해야 실제 패키지를 만듭니다. `check_service_order_receipt.py`의 `--test`는 Mac에서 서명과 기종 확인만 합니다. 두 스크립트는 `python3.12 -ISB`로 실행합니다.
