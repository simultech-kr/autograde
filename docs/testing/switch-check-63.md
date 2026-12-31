# 중단된 기관 서버의 설치 상태 점검 시험

[운영 담당자 절차](../operations/switch-check-63.md) · [검증한 프로그램 지문](assets/switch90/archive.json) · [검사 소스 지문](assets/switch90/inputs.json) · [기록 대조 목록](assets/switch90/SHA256SUMS)

**대상은 R10.49.62와 R10.49.63 사이의 전환입니다.** 표준판과 Google 연동판 모두 시험 계정만 사용했습니다. 서명과 기관 운영 승인은 남아 있습니다. 이 보조 도구는 기존 배포 ZIP과 별도입니다.

## 전환 중단 후 같은 서버로 돌아오는지

[표준판](assets/switch90/mac-standard.json)과 [Google 연동판](assets/switch90/mac-google.json)은 Apple Silicon Mac에서 각각 임시 설치본, 로컬 HTTPS, Nginx, Next.js와 채점기를 사용했습니다. 외부 접속과 실제 Google 계정 인증은 시험하지 않았습니다.

| 단계 | 읽기 전용 진단 | 별도 확인 |
| --- | --- | --- |
| .62 기동과 종료 후 | `installed`, .62 | 권한, 임시본, PDF와 접수 2건 |
| .63 전환 후 | `installed`, .63 | 원래 접수번호 조회, 세 번째 제출과 이력 |
| .62 복귀 후 | `installed`, .62 | 제출 원본 3개, 학생 화면의 최신 60점과 이전 최고 100점 |
| 다시 갱신하며 첫 원본 이동 직후 중단 | `pending`, 판정 보류 | 원래 설치 위치의 `source`가 사라져도 진단 가능 |
| 공식 중단 복구 후 | `installed`, .62 | 기존 프로그램과 가상환경 복구, DB와 설정 유지, 두 번째 복구에서는 대기 기록 없음 |

[시험 프로그램](../../tests/isolated/check_portal_switch_trial.py)이 분리된 합성 설치에서 전환 기록 저장 후 첫 이동이 끝났을 때 **시험용 자식 프로세스만 종료**합니다. 전원 차단이나 디스크 손상까지 재현하지는 않았습니다. 진단 전후 설치 기록과 전환 기록 지문이 같아야 합니다. `recover-upgrade` 실행 후 백업 번호와 일곱 이력, 제출 3건과 IDE 저장본 2개, 공개 확장 1개를 대조합니다. 진단 성공만으로 복구 성공을 기록하지 않습니다.

## 지원 범위와 검증 방법

- [독립 실행 기록](assets/switch90/files.json)에는 Mac과 Ubuntu ARM64, 에뮬레이션한 Ubuntu x86-64에서 각각 별도 프로세스로 확인한 16건이 있습니다. 각 환경에서 실제 배포판 네 조합의 원본 447개씩을 사용했습니다. 합성 설치 기록, 잠금, 파일 변경과 원본 회복을 확인했습니다. Ubuntu 두 환경에서는 네트워크를 차단한 컨테이너로 파일 검사만 수행했습니다.
- [회귀시험](assets/switch90/tests.json)에는 전환 양방향의 중단 시점, 제어 경로 잔존과 잠금, 배포 구성과 DB 스키마 검사 기록 불일치, 링크 및 지문 변경이 포함됩니다. 점검 도구와 설명서만으로 ZIP을 다시 만들고 파일 변조·기존 폴더 덮어쓰기도 거부합니다.
- 서버 갱신과 복원 자체의 다른 시험은 [갱신과 복귀](lookup-update-63.md) 및 [장비 교체와 최종 백업](lookup-recovery-63.md) 기록을 사용하세요. 개발 중인 교수자 목록 개선은 [포털 시험](portal-checkout.md)에 별도로 기록합니다.

[최종 단위시험 369건](assets/switch90/tests.json)에서 중단 점검기, ZIP 생성과 대조, 포털 검사, 가상 머신 시험의 정리 조건을 함께 확인했습니다. [교수자 결과 조회 관련 147건](assets/switch90/faculty.json)은 전체 포털 시험과 일부 겹치므로 합산하지 않습니다.

## 개발팀에서 재현

저장소 루트에서 실행합니다. 첫 명령은 저장소 밖에 아직 없는 새 폴더를 요구합니다. 이미 결과가 있으면 마지막 대조 명령만 사용하세요.

```sh
set -eu
tool="../output/Autograde-Switch-Check-R10.49.63"
python3.12 -ISB scripts/build_switch_check.py --output "$tool"
python3.12 -ISB scripts/build_switch_check.py --output "$tool" --check
```

Mac 전체 시험에는 [기존 설치 시험 환경과 원본](lookup-recovery-63.md)이 필요합니다. 파일 시험의 Ubuntu 두 조합에는 해당 아키텍처의 Docker 이미지가 필요합니다. 기존 서버나 학생 정보를 입력하지 않습니다. 성공한 작업의 정리 내역은 [용량 기록](assets/switch90/storage.json)에 남겼습니다.

```sh
set -eu
umask 077
py="$PWD/.cache/asgi-acceptance/bin/python"
media="$(cd ../output && pwd -P)"
work="$(mktemp -d /private/tmp/ag-sw.XXXXXX)"
for arch in macos arm64 amd64
do
  "$py" -ISB tests/isolated/check_switch_files.py --arch "$arch" --media "$media" --output "$work/$arch.json"
done
for edition in standard google
do
  "$py" -IB tests/isolated/check_portal_switch_trial.py --media "$media" --edition "$edition" --output "$work/$edition"
done
```
