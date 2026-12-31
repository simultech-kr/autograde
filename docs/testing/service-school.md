# 학교별 발급 및 오프라인 인수 시험

[학교별 최초 수령 및 공급 절차](../operations/service-school.md) · [결과 요약](assets/grade229/summary.json) · [합성 대장 화면](assets/grade229/registry/report.png)

기관 평가판 `81c570880dc0`으로 **Apple Silicon Mac에서 두 차례 수령**했습니다. 같은 합성 기관이 표준판을 받은 뒤 Google 연동판으로 교체하고 취소하는 순서입니다. 실제 기관의 주문이나 서명 키를 사용하지 않았습니다.

## 수령할 파일

아래 값은 평가판 파일의 비교용입니다. 별도 연락 경로로 공급사 발급 정보와 공개키 지문을 확인합니다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-School-Intake-81c570880dc0.zip` (125,899바이트) | `905f122e19473e86583f504703d6d04ef37afff5b093b0e67ce356d677283bf6` |
| `tool/School-Intake.pyz` | `e9dcc3ef620369c717c2b58baca2f1a332e6459f2cd3f0e72235eb0bdab1a295` |
| 명세에 포함된 설치 안내 묶음 `Autograde-School-81c570880dc0.zip` | `786669b14b334952e3793ce8a300115fee8607fd0f89319f1a757c076e533346` |

[검토된 입력](assets/grade229/school.json)에는 설치 안내 5개 파일, 기종별 채점기와 고지, 조합별 구성 화면 6개가 지정됩니다. [수령 ZIP](assets/grade229/verify.json)에 주문과 대장은 들어 있지 않습니다.

## 확인한 동작

| 진입점 | 시험 결과 |
| --- | --- |
| [공급사 발급 대장](assets/grade229/registry/screen.json) | 합성 26건, 설치판 3개, 교체 관계, 통합 검색, 버전·상태 필터, 결과 건수, 페이지 이동을 확인했습니다. |
| [발급부터 수령까지](assets/grade229/trial.json) | 실제 명령과 임시 서명으로 두 건 모두 서명 4개·파일 11개를 대조했습니다. 확인만 한 뒤 다시 실행해 표준판 507개, Google 연동판 508개를 준비했습니다. |
| 예외와 복구 | 미서명 확정, 잘못된 기관, 일부만 도착한 응답, 기존 준비 폴더 덮어쓰기, 상태 변경 후 예전 응답 확인을 거부했습니다. 서명한 새 응답으로 교체·취소를 확인하고 기존 수령본을 보존했습니다. 대장 백업을 새 경로에 복원해 이력을 비교했습니다. |
| [구성 및 고지](assets/grade229/components/review.json) | 두 판과 기종 세 가지의 조합에서 다운로드 18건, 불일치 96건과 수정 후 재확인 96건, 이전 파일 읽기 12건을 확인했습니다. 설치 대조 입력 6개는 합성 자료이고 Mac 2개는 기존 설치 기록의 지문과 맞았습니다. |
| [첫 화면](assets/grade229/welcome.json)과 [설치 안내](assets/grade229/opening/ui.json) | Chrome에서 화면 폭 320·390·768·1280px와 밝고 어두운 테마, 키보드 조작을 확인했습니다. 총 976개 화면 조건은 첫 화면·대장·설치 안내 각각 16개, 수령 후 16개, 구성 화면 912개입니다. 외부 요청은 없었습니다. |
| [발급·수령 회귀](assets/grade229/regression.json)와 [파일 정리 회귀](assets/grade229/cleanup/tests.json) | 201건과 87건이 각각 통과했고 건너뛴 시험은 없습니다. 임시 시험 경로를 정리했습니다. |

**검증 경계** · 수령 후 서버를 설치·실행하거나 채점기를 기동하지 않았습니다. [직접 설치 시험](direct-install.md)과 구분합니다. 이번 학교별 상태 응답은 Ubuntu에서 실행하지 않았습니다. 교내망, 실물 PC, 외부 계정, 실제 기관의 발급 승인과 재배포 권리 검토가 남습니다. 응답 이후 취소는 오프라인으로 자동 반영되지 않습니다.

## 기록 대조

검토한 Mac 작업 공간의 저장소 루트에서 Bash로 실행합니다. 새 주문이나 서버를 만들지 않습니다. 소스와 전달 파일의 보존 지문, 실제 ZIP, 고지 및 서명 시험 기록을 대조합니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade229"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json |
  cmp - docs/testing/assets/grade225/final/freshness.json
python3.12 -ISB scripts/build_service_opening.py --media "$media" --check |
  cmp - "$proof/opening/kit.json"
python3.12 -ISB tests/isolated/check_service_components.py --media "$media" --verify |
  cmp - "$proof/components/review.json"
python3.12 -ISB scripts/build_service_intake.py --media "$media" --check |
  cmp - "$proof/verify.json"
python3.12 -ISB tests/isolated/verify_service_school.py --media "$media" |
  cmp - "$proof/summary.json"
```

원본과 채점기 고지를 다시 검토하려면 `python3.12 -ISB scripts/build_service_intake.py --media "$media" --check --review | cmp - "$proof/build.json"`을 사용합니다. [중복 작업 사본의 보존 기록](../operations/build-storage.md#학교별-수령과-구판-시연-사본)은 별도로 확인합니다. 지문이 달라지면 새 검토 대상과 변경 원인을 확인하세요.

## 합성 수령 시험 재현

실제 동작을 변경했을 때만 별도 Mac 시험 환경에서 실행합니다. Python 3.12와 Playwright, Chrome, OpenSSH가 필요합니다. `python3.12`는 Playwright가 설치된 가상환경에서 실행합니다.

```bash
media="$(cd ../output && pwd -P)"
python3.12 -IB tests/isolated/check_service_school.py --media "$media"
```

임시 폴더에만 서명 키와 모의 대장을 만들고 끝나면 삭제합니다. 시험 중 임시 파일의 논리 크기는 이번 실행에서 683,235,836바이트였습니다. 실제 수업 자료와 기관별 서명 파일은 사용하지 마세요.
