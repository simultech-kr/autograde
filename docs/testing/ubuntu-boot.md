# Ubuntu 재부팅부터 재제출까지

[기관 전산 담당자 안내서](../operations/ubuntu-boot.md) · [도구 지문](assets/seat123/media.sha256) · [시험 기록 지문](assets/seat123/SHA256SUMS)

**판정** · 표준판 두 개의 격리 시험을 통과했습니다. Ubuntu 24.04 ARM64 가상 서버에서 판별로 한 번 설치하고 같은 디스크로 두 번 부팅했습니다. 각 판에서 첫 제출 60점, 재부팅 후 재제출 100점, 이전 최고점 60점을 확인했습니다.

| 시험 | 오프라인 설치판 | 첫 분반 검토판 |
| --- | --- | --- |
| 설치 원본 | [08ca712571a0](../operations/ubuntu-offline-install.md) | [6e6e9655ee88](../operations/first-course-release.md) |
| 기동 방식 | systemd 255, 시스템 D-Bus 없음 | systemd 255, 시스템 D-Bus 있음 |
| 두 번째 부팅에서 감지한 시각 차이 | 63초 | 54초 |
| 판별 판정과 입력 파일 지문 | [오프라인 기록](assets/seat123/offline/summary.json) | [검토판 기록](assets/seat123/candidate/summary.json) |
| 두 번의 부팅과 전원 종료 | [가상 콘솔](assets/seat123/offline/console.json) | [가상 콘솔](assets/seat123/candidate/console.json) |

## 시험한 동작

1. 설치 계정과 관리자 계정을 분리했습니다. 관리자 권한으로 설정하는 경우, 다른 서버가 내부 포트를 점유한 경우, 기존 자동 시작 설정을 덮어쓰는 경우 모두 거부했습니다.
2. 교수자 MFA 등록, 분반 생성, 합성 학생의 가입·수강 활성화, Python 과제 검증과 공개를 실행했습니다. 정답과 오답은 각각 100점과 0점이었습니다. 웹에서 수령 코드를 발급한 후 IDE와 같은 API로 과제를 받고 첫 코드를 채점했습니다.
3. 첫 서버를 전원 종료했습니다. 두 번째 부팅에서 실제 부팅 ID가 바뀌었고, 운영체제 시계가 마지막 쓰기 시각보다 이른 동안 내부 3개와 외부 2개 포트가 열리지 않았습니다. 시계가 따라오면 일반 사용자의 로그인이나 서비스 시작 명령 없이 전용 Nginx와 포털이 준비됐습니다. 새 사용자 세션을 만들기 전에 HTTPS 학생 포털과 IDE API를 확인했습니다.
4. 학생이 새 세션에서 다시 수령하고 이전 제출본을 받아 원본 SHA-256과 대조했습니다. 재제출 후 점수와 이력 순서, 이전 최고점을 API와 학생 포털에서 확인했습니다.
5. 시험 서비스에 속한 Next.js만 비정상 종료해 systemd가 한 번 재기동한 뒤 내부 8개, HTTPS 8개 경로를 재점검했습니다. 전용 Nginx와 채점 작업자의 정상 종료 응답을 확인했습니다. 별도로 띄운 Nginx를 기존 프록시로 사용해 서비스 전환 전후의 설정과 PID를 대조하고 수동 기동과 정상 종료를 시험했습니다.

가상 장비는 루프백 인터페이스만 사용했습니다. 첫 분반 검토판은 자체 ZIP의 설치 명령을 실행했습니다. 고정한 Linux 의존성과 채점 이미지만 공통으로 사용했습니다. 실제 IDE GUI·교내망·기관 DNS와 인증서·443 포트·물리 서버 성능·전원 손실 중 제출 복구는 이 시험 범위에 포함되지 않습니다. Google 연동판은 두 원본 ZIP의 설치 대상 파일과 지원 목록을 대조했습니다. Google 연동판의 자동 시작과 실제 OAuth·Classroom은 현장에서 별도로 확인하세요.

## 현장에서 구분할 두 가지 장애

- 시스템 D-Bus가 없는 최소 설치에서 일반 사용자의 서비스 상태 확인 명령이 실패했습니다. 이 구성에서는 실제 부팅 등록 링크, 서비스 그룹, 부모 프로세스와 실행 명령을 확인합니다. D-Bus가 있는 경우 등록 상태와 실행 사용자, 주 프로세스 번호, 설정 다시 읽기 필요 여부까지 확인합니다.
- 재부팅 시 시계가 뒤로 가면 이미 저장된 결과도 아직 공개 시각이 되지 않은 것으로 처리됩니다. 마지막 기록 시각을 확인하는 동안 `clock_wait`를 표시합니다. 운영체제 시각과 기존 공개 규칙은 변경하지 않습니다. 이 감지로 모든 시계 오차를 확인할 수는 없습니다. 기관의 시각 동기화가 필요합니다.

## 기록만 대조

개발팀은 원본을 보관한 프로젝트 루트에서 다음 명령을 실행합니다. 기록 검사는 새 가상 서버나 설치 복사본을 만들지 않습니다. 두 콘솔의 순서·종료 상태와 디스크 기록, 실제 시험에 넣은 원본과 시험 도구의 지문을 대조합니다. ZIP 배포자의 승인이나 서명을 대신하는 절차로 사용할 수 없습니다.

```sh
media=$(cd ../output && pwd -P)
records="$PWD/docs/testing/assets/seat123"
check=tests/isolated/classroom_vm/check_boot_service.py
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c "$records/media.sha256")
python3.12 -ISB scripts/build_ubuntu_boot.py --media "$media" \
  --verify "$media/Autograde-Ubuntu-Boot" --bundle "$media/Autograde-Ubuntu-Boot.zip"
python3.12 -ISB "$check" --media "$media" --verify "$records/offline"
python3.12 -ISB "$check" --media "$media" --candidate --verify "$records/candidate"
```

## 새 도구 제작과 시험

공급사는 빈 출력 경로를 사용합니다. 두 판의 표준·Google ZIP 총 네 개가 필요합니다. 전달용 ZIP 안에는 운영 안내, systemd 템플릿, 실행 프로그램과 파일 목록만 들어 있습니다. 기관에는 승인한 별도 경로로 지문을 전달합니다.

```sh
umask 077
trial=$(mktemp -d "$PWD/build/ubuntu-boot.XXXXXXXX")
python3.12 -ISB scripts/build_ubuntu_boot.py --media "$media" \
  --output "$trial/Autograde-Ubuntu-Boot" --bundle "$trial/Autograde-Ubuntu-Boot.zip"
```

새 부팅 시험은 가상화가 가능한 Apple Silicon QA 장비에서만 수행합니다. ARM_NODE에 지정할 파일은 Linux ARM64 Node.js 26.15.1 tar.gz 원본입니다. 준비용 Docker에는 지정된 Ubuntu 원본과 패키지 저장소 연결이 필요합니다. 두 번째 시험은 보관한 ARM64용 의존성 원본도 필요합니다. 첫 시험의 성공과 정리를 확인한 뒤 다음 시험을 실행합니다.

```sh
python3.12 -ISB "$check" --media "$media" --node "$ARM_NODE" --output "$trial/offline"
python3.12 -ISB "$check" --media "$media" --node "$ARM_NODE" --candidate --output "$trial/candidate"
```

각 결과의 `summary.json`에서 `passed`와 `scratch_removed`를 확인합니다. 별도 준비 폴더의 `summary.json`에서 `blank_disk_files_removed`를 확인합니다. 호스트가 준비 스크립트를 사용 중이면 디스크를 정리한 뒤 작은 준비 파일만 보존할 수 있습니다. 이번 시험에서는 빈 디스크를 따로 준비한 뒤 검증이 끝난 판별로 정리했습니다. [오프라인 설치판](assets/seat123/pilot-storage.json)과 [첫 분반 검토판](assets/seat123/candidate-storage.json)의 빈 디스크 정리 전후 사용 가능한 공간은 약 14.4GB 증가했습니다. 희소 파일·복제본의 표시 크기는 실제 여유 공간 변화와 다릅니다.

[회귀시험 655건](assets/seat123/regression.json)이 모두 통과했습니다. 자동 기동과 전달 도구, 배포, 백업, 검사 기록과 정리를 포함합니다. PowerShell은 로컬 시험용 실행 파일과 모의 WSL 명령을 사용합니다.
