# Ubuntu 수업 서버 설치 실패·재시도 시험

[기관 담당자 안내](../operations/ubuntu-install-recovery.md) · [이전의 실제 빌드 종료 기록](ubuntu-course-readiness.md) · [결과 요약](assets/seat132/storage.json)

대상은 `ac34029ae9c2` 전용 보조 도구입니다. 두 CPU의 기존 설치 ZIP과 원래 설치기 지문은 그대로 유지합니다. 기존 원본에서 검사기와 설정 생성기를 읽어 검증한 뒤 별도 도구를 빌드했습니다. 실제 학교 서버나 학생 데이터는 사용하지 않았습니다.

| 확인 항목 | 환경과 판정 |
| --- | --- |
| 실제 과거 중단 | x86-64 Google 연동판의 첫 시험 로그를 기존 지문과 대조했습니다. 비공개 로그를 1·2·7·400·8192바이트씩 나눠 읽어 모두 [웹 빌드 작업자 SIGSEGV](assets/seat132/diagnosis.json)로 분류했습니다. 종료 원인은 미확인입니다. |
| 중단 재현 | 시험용 npm 래퍼가 실제 Python 환경 구성과 npm 설치 뒤에만 부분 빌드 파일을 만들고 신호 문구를 출력한 뒤 오류로 종료했습니다. 실제 충돌을 일으키지 않았습니다. 응답에 시험용 비공개 문구가 포함되지 않았습니다. |
| [ARM64 Ubuntu 24.04 가상 서버](assets/seat132/arm64/update.json) | 표준판과 Google 연동판을 각각 새 경로에 설치했습니다. 변경한 `pilot.csv`는 거부됐고 설정과 부분 빌드가 보존됐습니다. 시험에서 만든 변경만 되돌리고 `inspect → retry`를 실행해 같은 경로에서 실제 빌드와 설치를 마쳤습니다. 부분 빌드가 제거됐습니다. |
| 수업 및 복원 연습 | 각 판에서 Python 정답·오답, 관리자 생성과 MFA, HTTPS, 합성 분반과 학생, IDE용 API 수락·다운로드, 공식 제출 100점과 재제출 60점을 확인했습니다. 학생 화면과 교수자 정산, 로그아웃, 재기동 및 종료 후 임시 복원 연습을 확인했습니다. 다른 장비에 영구 복원하지 않았습니다. |
| [x86-64 Ubuntu 24.04 에뮬레이션](assets/seat132/x86.json) | 네트워크·호스트 공유 폴더·Docker 소켓이 없는 컨테이너에서 표준판 모의 실패와 두 판의 실제 `build-check`를 실행했습니다. 이번에는 x86-64에서 보조 도구로 설치·채점하지 않았습니다. |
| [회귀시험](assets/seat132/verified-tests/summary.json) | 30개 시험 모듈 1,043건이 통과했습니다. 첫 실행에서 PowerShell 미탐지로 누락된 Windows 인수 전달 2건은 Microsoft 서명을 확인한 로컬 PowerShell 7.7.1을 경로에 추가하고 전부 재시험했습니다. Windows 실물 시험은 포함하지 않습니다. |

**운영 배포 보류.** 기관 장비의 반복 설치와 빌드 중단 원인 조사, 실제 Google 인증, 외부 HTTPS, 좌석 교대, 부하와 별도 장비 복원, 배포자 서명과 인수 확인이 남았습니다. 현재 개발 소스의 `deploy.py`는 직접 설치할 때의 재개 조건도 강화했습니다. 문서의 가상 서버 결과는 기존 ZIP과 별도 보조 도구로 검증한 범위입니다.

## 기록만 대조

저장소 루트에서 실행합니다. 원본과 시험 입력, 결과 지문을 비교합니다. 설치하거나 Docker·가상 서버를 시작하지 않습니다. 비공개 로그는 이 대조에 필요하지 않습니다. 결과 기록의 해시는 배포자 인증을 대신할 수 없습니다.

```bash
set -eu
proof=docs/testing/assets/seat132
media=../output
assist="$media/Autograde-Ubuntu-Recovery-ac34029ae9c2/Autograde-Install-Assist.pyz"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c ../autograde/docs/testing/assets/seat132/media.sha256)
python3.12 -ISB tests/isolated/check_install_recovery_records.py \
  --media "$media" --evidence "$proof" --assist "$assist" | cmp - "$proof/storage.json"
```

## 변경 시에만 다시 시험

원본 설치 ZIP의 검증 자료를 준비하고 위의 `media`와 `assist`를 지정합니다. 새 프로그램을 만들 때는 원본 폴더 밖의 새 출력 경로에 같은 파일명으로 생성합니다. 변경하면 이전 지문을 보존하고 새 판의 승인 절차를 거치세요.

```bash
python3.12 -ISB scripts/build_course_install_assist.py --media "$media" --verify "$assist"
```

재시험은 해당 CPU의 전용 환경에서 하나씩 진행합니다. ARM64는 Apple Silicon, 지정한 Ubuntu 이미지, 로컬 Docker와 Node 아카이브가 필요합니다. 가상 장비를 준비할 때에만 Ubuntu 패키지를 내려받습니다. 시험은 외부 네트워크 없이 진행합니다. `--output`에는 비어 있는 상위 폴더 아래 아직 없는 경로를 지정합니다.

```bash
set -eu
vm=tests/isolated/classroom_vm
trial=$(mktemp -d "$PWD/build/assist-trial.XXXXXXXX")
python3.12 -ISB "$vm/check_install_assist.py" --media "$media" --assist "$assist" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$trial/arm64"
python3.12 -ISB "$vm/check_install_assist.py" --media "$media" --assist "$assist" \
  --verify "$trial/arm64/update.json"
python3.12 -ISB "$vm/check_install_assist_x86.py" --media "$media" --assist "$assist" \
  --work build/fresh80-amd/builder3 --node build/field82/node-v24.18.0-linux-x64.tar.gz \
  --output "$trial/x86.json"
```

회귀시험에는 프로젝트 시험용 Python 3.12 환경, Node.js, npm과 `pwsh`가 필요합니다. 실행 전에 `command -v pwsh`로 확인합니다. 시험의 누락이나 실패가 있으면 완료로 처리하지 않습니다.

```bash
python3.12 -IB - "$media" "$trial/verified-tests" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, ".")
from scripts.maintenance import publication_regression as check
check.MODULES += ("ubuntu_course_preflight", "ubuntu_course_review", "course_x86", "install_assist",
                  "install_assist_bundle", "install_assist_storage", "install_diagnosis",
                  "deployment_runner", "deployment_web_environment")
target = Path(sys.argv[2]).absolute()
result = check.exercise(Path(sys.argv[1]).resolve(), target)
assert not list(target.glob("work-*"))
print(result["unit_tests"])
PY
```

## 용량과 보존 범위

- 새 방식은 Ubuntu 가상 서버 준비 도구 세 개와 Node 아카이브를 표준 입력으로 전달합니다. 각 파일의 길이와 지문을 확인하고 이후 입력을 기본 디스크 조립에 사용합니다. 호스트의 작업 폴더를 컨테이너에 연결하지 않습니다.
- [가상 서버 전체](assets/seat132/arm64/summary.json)의 `temporary_file_bytes`에는 [복제본과 입력 TAR](assets/seat132/arm64/vm/summary.json)가 포함됩니다. 두 값을 더하지 마세요. 파일의 논리 크기는 물리 디스크에서 회수된 용량과 다를 수 있습니다.
- [시험용 사본 정리](assets/seat132/local-tests.json)는 전체 재시험을 통과한 다음 앞선 실행의 XML·시험 목록과 점유 여부를 확인한 기록입니다. 최초 시험에서 이미 제거한 디스크와 이전 빌드의 비공개 원인 조사 자료는 최종판 용량에 합산하지 않았습니다.
