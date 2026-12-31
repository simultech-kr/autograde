# Python 기관 평가판 R10.49.41·42 재빌드 기록

**개발사 내부용입니다.** 외부 전달용 자료는 [교수자 시연](python-faculty-meeting.md)과 [기관 시험용 설치·갱신](python-shared-ip-1049-42.md)으로 구분합니다. 복구 자료에는 서버 코드, 비공개 테스트와 정답이 있습니다. 학생 자료와 운영 서버 백업은 포함하지 않습니다.

## 복원할 때

`Autograde-Private-Recovery-41-42` 폴더의 `Autograde-Python-Vendor-Source-41-42.zip`을 사용합니다. 기관의 원격 저장소와 연결하거나 기존 서버 폴더 위에 풀지 마세요. 아래 기준값을 별도로 보관하고 전체 ZIP의 해시를 확인한 뒤 [내부 복원 절차](../../scripts/python_trial_vault.md)를 따르세요.

| 검증 대상 | SHA-256 |
|---|---|
| 내부 복구 ZIP | `cc6b6253d711985418e01ce4f91b5e4f7510efabb887bad0766ddaac3d81c89b` |
| source.bundle | `51ce23c81d9a8d2f5e249b58597e52f07804e79853186f9c6276655c0302ed0f` |
| 브라우저 실습 ZIP | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |
| Python 서버 wheel | `f4622171cb484c26e2532358c51964953ce83dd495a9dd94d34e87511f1390fa` |

복구 ZIP은 아직 서명되지 않았습니다. 별도 전달한 지문은 보관본 대조에 사용합니다. 기관 시험용으로 복원한 과거 문서에는 예시 서버 주소가 남아 있으므로 실제 설정 파일은 기관별로 준비하세요.

## Git 기준과 실제 입력의 차이

두 평가판을 만들었던 Git 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3`에는 설치 입력 422개 중 47개가 없고 151개가 달랐습니다. GitHub에서 그 커밋을 내려받는 것만으로는 두 평가판을 구성할 수 없습니다.

복구용 Git에는 당시 설치본에서 양쪽 판이 일치한 422개 파일과 [별도 승인 입력](../../scripts/python_trial_inputs.json) 중 도구·가이드 14개, 실습 제작 자료 21개, 빌드 의존성 경로 1개를 제외하는 .gitignore를 담았습니다. 매 버전마다 458개를 추적합니다. 패키지에는 실습 런타임과 고지 10개, setuptools 빌드 의존성, 설치·갱신용 안내 및 도구도 별도로 있습니다. 완성된 서버 wheel이나 서버 압축 파일은 복구 ZIP에 담지 않습니다.

| 복원용 태그 | 복원한 커밋 | 원본 설치 입력 대조 |
|---|---|---|
| R10.49.41 | `f926081448a00f0cbda8e269d08d395d3d5870e4` | [422개 일치, 변경·누락 0개](evidence/python-trial-recovery/git-41.json) |
| R10.49.42 | `762da9f8e4fc905f94c7d3b5e1f068d3fd496489` | [422개 일치, 변경·누락 0개](evidence/python-trial-recovery/git-42.json) |

두 커밋은 전체 개발 이력과 분리해 만든 스냅샷입니다. 실제 작성자와 작성 시각, 상용 승인 근거로 사용하지 않습니다. 원래 저장소의 브랜치와 태그는 바뀌지 않았습니다.

## 검증한 범위

| 환경 | 서버 빌드 및 임시 설치 | Next.js |
|---|---|---|
| [개발용 Mac](evidence/python-trial-recovery/mac.json) | 두 버전 각각 표준판과 Google 연동판을 빌드해 4회 설치 | 양쪽 버전 모두 Node.js 26.13.0으로 오프라인 빌드, 각 9개 경로 확인 |
| [Ubuntu 24.04.5 amd64 컨테이너](evidence/python-trial-recovery/ubuntu.json) | 네트워크를 끈 상태에서 동일한 4회 설치, Mac과 서버 빌드 해시 일치 | [.42 추가 시험](evidence/python-trial-recovery/ubuntu-web.json)에서 Node.js 26.15.1로 오프라인 빌드, 9개 경로 확인 |

두 환경 모두 Git 작업 폴더에서 실습 ZIP, 서버 wheel, 의존성 목록과 설치 아카이브를 다시 만들었습니다. 새 빌드가 기록하는 Git 커밋과 `modified=false`는 검증 기록에 그대로 남겼습니다. 이 두 이력 필드를 당시 값으로 바꾸고 체크섬을 재계산한 결과 전체 파일이 발행본과 일치할 때만 과거 파일로 복원합니다. 당시 안내 문구와 운영 스크립트를 합쳐 신규 설치·갱신 ZIP도 대조했습니다.

| 버전 | 표준판·Google 연동판 | 신규 설치·갱신 ZIP |
|---|---|---|
| .41 | 두 파일 모두 원본과 일치 | 두 파일 모두 원본과 일치 |
| .42 | 두 파일 모두 원본과 일치 | 두 파일 모두 원본과 일치 |

환경별 의존성은 시험 전에 별도로 준비했습니다. Ubuntu 시험은 동일 Mac의 Docker에서 실행했습니다. 별도 학교 장비에서의 인수와 실제 학생 수업, 웹 빌드 산출물의 바이트 비교, 외부 Google 계정·Classroom 권한 검증은 포함하지 않습니다. 배포 서명, 고지와 재배포 범위 검토, 기관 승인 전까지 평가본으로 관리합니다.

## 복구 자료를 다시 발행할 때

동일한 원본을 가진 개발사만 사용합니다. `../output`에 .41과 .42의 각 기관판 폴더 및 신규 설치·갱신 ZIP이 있어야 합니다. [생성 도구](../../scripts/build_trial_vault.py)는 추가 입력이 바뀌면 멈춥니다. 이후 출시본은 별도의 검토 기록을 만드세요.

```sh
set -eu
WORK="$(mktemp -d "$PWD/build/source-recovery.XXXXXX")"
python3.12 -ISB scripts/build_trial_vault.py --issued "$(cd ../output && pwd -P)" --output "$WORK/internal"
cd "$WORK/internal/Autograde-Python-Vendor-Source-41-42"
python3.12 -ISB verify.py --check
python3.12 -ISB verify.py --rebuild "$WORK/rebuilt"
```
