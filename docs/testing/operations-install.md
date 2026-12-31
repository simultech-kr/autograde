# 운영 점검 이력과 실습 보고서가 포함된 설치판

**2026년 12월 30일 · 3405e7cc80d5 · Apple Silicon Mac 시험용**

[관리자 점검 이력](../operations/institution-operations.md#완료된-점검-비교와-장애-접수) · [교수자 보고서 화면](../operations/python-lab-reports.md#교수자가-확인할-내용) · [출하 판단](../operations/commercial-readiness.md)

관리자는 직전 점검과 달라진 항목을 비교하고 지원 요청용 TXT를 받을 수 있습니다. 교수자는 보고서를 저장한 학생과 코드를 제출한 학생을 따로 확인할 수 있습니다. 코드를 재제출해도 기존 보고서에 연결한 실행 결과는 바뀌지 않습니다.

## 설치판 선택

기관에서 서명된 전달 폴더를 받았다면 [통합 설치 도우미](../operations/history-desk.md)를 사용하세요. 아래는 개발 장비에서 보존한 원본으로 시험하는 절차입니다.

1. 개발 장비의 `../output/Autograde-Portal-Review-3405e7cc80d5/candidate/portal/START.html`을 엽니다. 신규 설치에는 표준판 또는 Google 연동판 ZIP 하나를 사용합니다. 두 판의 ZIP 이름이 이전 버전과 같으므로 상위 폴더와 아래 지문을 함께 확인하세요.
2. `e0d6c0c18db4`에서 갱신한다면 `../output/Autograde-Portal-Maintenance-3405e7cc80d5.zip`을 별도 폴더에 풀고 **Mac.html**을 엽니다. 설치된 판과 같은 종류를 선택합니다. 기존 장비의 같은 판에서만 갱신과 직전 버전 복귀를 시험했습니다. Git 파일럿, 다른 기종으로 이전, 표준판과 Google 연동판 간 전환에는 사용하지 마세요.
3. 안내서에서 **계획 확인 → 중지와 백업 → 갱신 → 프록시 점검 → 수업 검증** 순서로 진행합니다. 복귀 전에도 새 백업과 복원 점검이 필요합니다. 두 방향 모두 오래된 백업으로 진행하면 중단됩니다. 중단됐을 때는 안내서의 오류 코드와 복구 순서를 확인하세요.
4. **서버·실습실 운영 → 설치·지원**에서 설치 기록 일치 여부와 지문을 확인합니다. 화면에 **판 이름 미등록**이 표시될 수 있습니다. 16자리 값은 설치한 원본 목록을 기준으로 한 값입니다. 다운로드 파일은 전체 SHA-256으로 확인하세요.

| 종류 | 갱신 전 설치본 | 갱신 후 설치본 | 새 ZIP 파일 SHA-256 |
| --- | --- | --- | --- |
| 표준판 | `f3c3c096ccf0c347` | `0ad88b327a9f9230` | `d4089d1bc84044868c0e9132ea35b40d9e176f8940645ea82179ae8170b2ba4b` |
| Google 연동판 | `d79256cd843abe43` | `4f838f86eedd63ef` | `74f24e44ae50545cf4d2209a131afba2676cb257f2eb32cf046254a3e460eb63` |

갱신 도구 ZIP의 SHA-256은 `fb9df992246e6ea84db2b416ed557971bea65788d6440739a9fdf82b60e9b62a`입니다. [설치본 전체 지문](assets/grade188/manifests.json)과 [안내서 및 실행 파일 지문](assets/grade188/guide.json)을 함께 확인하세요. 지문 대조만으로 공급사 서명 확인을 대신할 수 없습니다.

## 확인한 동작

| 검증 | 결과 |
| --- | --- |
| [이전 판과 차이](assets/grade188/current.json) | 설치 입력 484개와 빌드 입력 19개를 대조했습니다. 이전 판보다 2개 추가, 15개 변경입니다. 두 ZIP에서 같은 서버 패키지와 Python 파일 280개를 확인했습니다. 판 번호는 검증용으로 분리한 소스의 식별자입니다. |
| [표준판 신규 설치](assets/grade188/standard.json) · [Google 연동판 신규 설치](assets/grade188/google.json) | 로컬 HTTPS와 내부 경로 각 8개, 관리자 MFA 등록, 채점 작업자 2개, 정답 100점·오답 0점을 확인했습니다. 짧은 시험 인증서의 만료 경고, 점검 두 건과 TXT를 확인했고 교수자 계정은 관리자 상세 이력에 접근할 수 없었습니다. |
| 보고서와 코드 | 합성 학생 2명 중 1명이 보고서 3개 버전을 저장했습니다. 최신 점수 60점과 이전 최고점 100점, 보고서별로 연결된 100점과 60점을 확인했습니다. 다른 학생의 조회는 거부됐습니다. |
| [표준판 갱신·복귀](assets/grade188/standard-switch.json) · [Google 연동판 갱신·복귀](assets/grade188/google-switch.json) | 학생별로 100→60점, 60→100점의 제출 4건, 보고서 2개 버전과 개인 자료 2건을 유지했습니다. 보고서 저장 1명, 코드 제출 2명을 구분했고 기존 보고서에 연결된 점수는 100점이었습니다. 최신·최고 점수 내보내기, 미공개 성적 초안 보존, IDE 연결 해제 유지와 백업 복원도 확인했습니다. |
| [자동 시험](assets/grade188/tests.json) · [오프라인 안내서](assets/grade188/guide.json) | 21개 시험 파일에서 504건 통과, 건너뜀 0건. Mac과 Ubuntu 안내서에서 8개 너비와 두 테마, 두 판을 조합한 64개 화면, 인쇄와 키보드 이동을 검사했습니다. 외부 요청은 없었습니다. |

**남은 현장 시험** · Google 연결과 해제는 모의 인증 제공자를 사용했습니다. [인수·현장 도구](history-desk.md)의 자료 준비 검증 후 [Ubuntu ARM64 가상 서버](history-ubuntu.md)에서도 두 판의 설치와 갱신을 확인했습니다. 기관 Google 계정, Ubuntu AMD64 설치·갱신, 교내망 두 좌석 교대와 동시 제출, 이 버전의 재배포 고지 검토와 서명 인수는 남아 있습니다. 이번 판의 [40명 모의 수업](history-class.md), [AMD64 설치 시험 상태](history-x86.md)와 [구성 명세·고지 대조](history-supply.md)를 확인하세요.

## 기록과 배포 파일 대조

저장소 루트에서 실행합니다. 보존한 두 버전을 읽으며 서버를 시작하거나 임시 설치본을 만들지 않습니다.

```bash
proof=docs/testing/assets/grade188
media="$(cd ../output && pwd -P)"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
(cd "$media" && shasum -a 256 -c -) < "$proof/media.sha256"
python3.12 -ISB tests/isolated/check_operations_candidate.py --media "$media"
python3.12 -ISB scripts/build_operations_history_update.py \
  --output "$media/Autograde-Portal-Maintenance-3405e7cc80d5" --pack --check
```

현재 개발 파일도 이 버전과 같아야 하는 경우에만 다음 두 검사를 추가합니다. 다음 개발로 바뀐 파일이 있으면 차이가 납니다. 보존한 버전의 기록을 덮어쓰지 마세요.

```bash
shasum -a 256 -c docs/testing/assets/grade188/source.sha256
python3.12 -ISB tests/isolated/check_operations_candidate.py --media ../output --current
```

## 변경 후 재시험

안내서만 고쳤다면 전용 Mac의 Chrome과 Playwright로 아래 검사만 실행합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_update_guide.py --media ../output
```

설치 동작을 다시 확인할 때는 오프라인 의존성과 채점 이미지를 준비한 전용 Mac에서 한 번에 한 판만 실행합니다. 다음 예시는 표준판 신규 설치입니다. Google 연동판은 `edition=google`, 갱신·복귀 시험은 마지막 명령에 `--switch`를 추가합니다. 이전 작업이 진행 중이면 중복 실행하지 마세요.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
edition=standard
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
printf '%s\n' "$run/test"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_installed_operations.py \
  --media "$(cd ../output && pwd -P)" --operator "$edition" --output "$run/test" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
```

[네 시험의 정리 확인](assets/grade188/storage.json)에서 작업 폴더의 파일은 0개입니다. Docker와 공유한 빈 경로가 남아 `scratch_removed`가 `false`로 기록됐습니다. 시험 기록은 작업 폴더 바깥에 두었습니다. [보관할 파일과 정리 대상](../operations/build-storage.md)을 확인하세요.
