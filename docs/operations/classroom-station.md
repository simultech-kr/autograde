# Ubuntu 시험 장비에서 첫 수업과 복원 확인

**R10.49.54 기관 설치본 한 개를 시험합니다.** 학기 시작 전에 설치, 교수자 로그인, 학생 제출, 백업, 복원, 재제출까지 이어지는지 확인하세요. 합성 데이터만 사용합니다. 기관 설치 절차는 [서버 설치 안내](server-54.md), 기존 시험 증빙은 [출시 후보 검증 기록](../testing/server-menu-fit-release.md)에 있습니다.

## 시험 서버에 파일 하나만 가져가려면

새 시험은 [Ubuntu 단일 파일 모의 수업](ubuntu-practice.md)을 권장합니다. 해당 기종용 실행 파일 하나에 서버 설치본, 채점기, QA 환경이 들어 있습니다. 이 문서의 세 파일 구성은 이미 받은 자료를 재사용할 때 이용하세요.

## 기존 세 파일로 시작하기

1. 내부 배포 담당자에게 받은 `Autograde-Station-R10.49.54` 폴더의 파일 지문을 별도 경로로 대조하고 **START.html**을 여세요. [큰 화면](../testing/assets/x86-room54/guide-1100.png) · [모바일](../testing/assets/x86-room54/guide-390.png)
2. 시험 서버에서 `dpkg --print-architecture`로 확인한 CPU와 설치판을 선택합니다. 새로 시작할 때마다 비어 있는 회차를 고르세요. 세 파일의 이름과 배치 위치가 상단에 표시됩니다.
3. **파일 확인 → 도구 준비 → 채점기 → 모의 수업** 순서로 진행합니다. 각 단계에서 **명령 복사**를 누르고 시험 서버의 일반 사용자 터미널에서 실행하세요. 복사가 허용되지 않으면 선택된 내용을 직접 복사할 수 있습니다. 채점기가 이미 있으면 채점기 등록 단계에서 `--install` 줄은 빼고 확인합니다.
4. 마지막 단계에서 출력한 **RESULT.html**을 열어 확인하세요. 표준판 1회차를 x86-64에서 실행했다면 `~/qa54-standard-amd64-01/result/RESULT.html`입니다.

아래는 개별 명령으로 직접 점검하는 방법입니다. 위에서 성공한 단계를 같은 회차에 다시 실행할 필요는 없습니다.

| 목적 | 명령에 추가할 옵션 | 생성하는 파일과 서비스 |
| --- | --- | --- |
| 설치 ZIP을 전달받아 확인 | `--verify-only` | 없음. Mac에서도 파일 확인 가능 |
| 기존 현장 진단 ZIP에서 시험 도구 준비 | `--prepare-qa 진단_ZIP 새_도구_폴더` | 채점 도구 한 개와 Python 패키지 25개 복사. 설치와 실행은 생략 |
| 시험 장비가 준비됐는지 확인 | 옵션 생략 | 없음. 포트 사용 여부와 로컬 Docker 상태 등을 조회 |
| 합성 수업과 복원 실습 | `--rehearse 새_결과_폴더` | 임시 설치본과 루프백 서비스. 성공 시 새 폴더에 인쇄용 `RESULT.html`과 검증용 `rehearsal.json` 보존 |

## 1. 시험 전용 장비 준비

- Ubuntu 24.04 x86-64 또는 ARM64, 전용 일반 사용자 계정, 실행 가능한 `/tmp`에 여유 공간 6 GiB 이상이 필요합니다. `sudo`로 실행하지 마세요.
- 학기 DB나 운영 설정이 없는 별도 장비에서 실행하세요. 기존 설치 경로, 수업 자료, 학생 계정, 인증 키, 운영 백업을 전달할 필요가 없습니다. 기존 서비스를 내리거나 컨테이너를 지워서 점검을 통과시키지 마세요.
- Python 3.12와 `python3.12-venv`, Git, Nginx, 정식 Node.js 24.15 이상 24.x 또는 26.x와 npm을 준비하세요. `PATH`에는 절대 경로만 사용합니다. `python3.12`로 실행하면 별도 `python3` 명령은 필요 없습니다.
- 로컬 Unix 소켓으로 접근할 수 있는 동일 CPU의 Linux Docker 엔진이 필요합니다. 실행 중이거나 정지된 컨테이너가 있으면 중단합니다. 첫 채점 이미지 등록에는 containerd 이미지 저장소가 필요합니다.
- 로컬 TCP 18080~18082와 UDP 18082를 비워 둡니다. 시험 서버와 임시 HTTPS 프록시는 루프백으로만 접근합니다. 방화벽, 학교 DNS, 시스템 Nginx 설정을 바꾸지 않습니다.
- **내부 시험용** 도구를 사용합니다. 도구의 지문은 배포 담당자로부터 별도 경로로 받아 확인하세요. 기관에서 발행자 서명과 배포를 승인하기 전에는 고객에게 전달하지 마세요.

아래 명령은 같은 셸에서 차례로 실행합니다. 실패하면 다음 단계로 넘어가지 마세요. 도구와 결과를 보관할 홈 폴더에 추가 여유 공간이 필요합니다.

## 2. 설치본과 오프라인 도구 준비

개발 저장소를 복사할 필요가 없습니다. 내부 시험 담당자에게 다음 파일 세 개를 받아 `$HOME/media54`에 원래 파일명으로 둡니다. 파일이나 상위 폴더가 링크인 경우 거부합니다. 원본을 풀거나 이전 판의 서버를 실행할 필요가 없습니다.

| 파일 | 용도 |
| --- | --- |
| `Autograde-Station-R10.49.54.pyz` | Ubuntu 두 CPU 공용 점검 도구. 서버 설치본과 별도 파일 |
| `Autograde-Server-R10.49.54-판-ubuntu-CPU.zip` | 시험할 서버 한 개. `standard` 또는 `google`, `amd64` 또는 `arm64` 선택 |
| `Autograde-Ubuntu-Field-R10.49.46.zip` | 기존 **전체 현장 진단 ZIP**. 채점 도구와 QA 가상환경에 필요한 wheel만 사용. .46 설치 ZIP이나 CPU별 내부 ZIP을 주면 중단 |

Google 연동판은 `EDITION=google`로 바꾸세요. `CPU`가 `amd64` 또는 `arm64`인지 확인합니다. 도구 폴더는 ZIP 폴더 밖에 새로 생성합니다. 다음 명령은 Docker와 네트워크를 사용하지 않습니다.

```sh
umask 077
EDITION=standard
CPU=$(dpkg --print-architecture)
MEDIA="$HOME/media54"
TOOL="$MEDIA/Autograde-Station-R10.49.54.pyz"
sha256sum "$TOOL"
```

출력된 64자리 지문이 전달받은 값과 정확히 일치할 때만 진행하세요. 같은 폴더에 들어 있는 목록만으로 발행자를 확인할 수는 없습니다.

```sh
ZIP="$MEDIA/Autograde-Server-R10.49.54-$EDITION-ubuntu-$CPU.zip"
FIELD="$MEDIA/Autograde-Ubuntu-Field-R10.49.46.zip"
TOOLS="$HOME/qa54-$EDITION-$CPU-01"
GRADER="$TOOLS/Autograde-Python-Grader-linux-$CPU.pyz"
python3.12 -ISB "$TOOL" --archive "$ZIP" --edition "$EDITION" --verify-only
python3.12 -ISB "$TOOL" --archive "$ZIP" --edition "$EDITION" \
  --prepare-qa "$FIELD" "$TOOLS"
sha256sum "$GRADER"
```

ZIP 검사에서는 외부 파일의 SHA-256을 대조한 후 그 안의 설치 도구, 운영 도구, 서버 묶음만 메모리에서 읽고 지문을 각각 대조합니다. 채점 도구는 **실행 전에** 아래 SHA-256과 일치하는지 확인하세요. 다른 값이 나오면 원본을 다시 받으세요.

| CPU | 채점 도구 SHA-256 |
| --- | --- |
| amd64 | `f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60` |
| arm64 | `e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c` |

## 3. QA 가상환경과 채점 이미지 점검

두 판 모두 같은 QA 코드를 사용하므로 표준판에서도 pytest와 Google 클라이언트가 포함된 시험 환경을 준비합니다. 서버의 Google 연동 설정은 바뀌지 않습니다. 다음 명령은 새 도구 폴더에 전용 가상환경을 만들고 검증한 로컬 패키지만 설치합니다.

```sh
python3.12 -m venv "$TOOLS/venv"
QA="$TOOLS/venv/bin/python"
"$QA" -IB -m pip --isolated --disable-pip-version-check --no-cache-dir install \
  --no-index --only-binary=:all: "$TOOLS"/wheels/*.whl
"$QA" -IB -m pip --isolated --disable-pip-version-check check
"$QA" -ISB "$GRADER" --verify-only
```

**채점 도구와 전용 QA 환경이 이미 준비된 경우** 진단 ZIP과 `--prepare-qa`는 생략할 수 있습니다. `QA`는 QA 가상환경의 Python 경로, `GRADER`는 위 지문에 일치하는 도구 경로로 설정하세요. 별도 가상환경을 직접 구성할 때는 승인된 패키지 저장소에서 저장소의 `.[dev,server]` 의존성을 설치합니다.

**새 시험 장비에 채점 이미지가 없을 때만** 장비 담당자가 다음 명령으로 로컬 Docker에 이미지를 등록합니다. 이 단계가 영구적으로 이미지 한 개를 추가합니다. 별도의 점검 명령은 이미지를 설치하거나 다운로드하지 않습니다.

```sh
"$QA" -ISB "$GRADER" --install
```

아래 첫 명령은 기존 채점 이미지로 임시 컨테이너 실행을 시험합니다. 두 번째 명령은 설치 파일과 장비 상태만 점검합니다.

```sh
"$QA" -ISB "$GRADER" --check
"$QA" -ISB "$TOOL" --archive "$ZIP" --edition "$EDITION" --json
```

`"action": "preflight"`와 `"ok": true`를 확인하세요. 이 단계에서는 `rehearsal_passed`가 `false`입니다. 도구는 선택한 경로 상위의 운영 설정과 DB 흔적, 일부 환경 변수, 포트, 기존 컨테이너를 확인합니다. 다른 위치나 다른 계정의 설치본까지 모두 탐지할 수 없으므로 장비 담당자가 전용 장비인지 확인해야 합니다.

## 4. 합성 수업과 복원 시험 실행

설치 ZIP 폴더 밖에 **존재하지 않는 새 결과 폴더**를 지정하세요. 상위 폴더가 이미 존재하고 쓰기 가능해야 합니다. 이전 결과가 있으면 `result-02`처럼 새 이름을 사용하세요.

```sh
RESULT="$TOOLS/result"
"$QA" -ISB "$TOOL" \
  --archive "$ZIP" --edition "$EDITION" --rehearse "$RESULT" --json
```

1. 사전 점검을 다시 실행합니다. 검증한 도구와 설치본만 비공개 임시 폴더로 복사합니다.
2. 새 임시 경로에서 서비스와 Next.js를 설치하고 합성 교수자의 MFA, 학생의 과제 수령과 제출, 관리자 준비 상태, 메뉴와 결과 내보내기를 점검합니다.
3. 시험 서비스를 종료하고 백업합니다. 기존 임시 설치본을 별도로 옮기고 같은 시험 경로에 새로 설치한 뒤 시험 백업을 복원합니다. 이전 IDE 세션 무효화와 학생의 재제출도 확인합니다.
4. 두 번째 종료 후 검증된 결과만 저장합니다. 임시 설치본, 합성 계정과 백업은 정리됩니다. 표준 출력으로 비밀번호, 인증 키, 자식 프로세스 로그를 내보내지 않습니다.

**결과 폴더의 `RESULT.html`을 브라우저로 열어 보세요.** 최신 점수와 이전 최고점, 복원 수업 수가 상단에 표시됩니다. 아래쪽의 교내망과 학생 좌석 점검은 실제 장비에서 마무리하세요. 보고서에는 네트워크 연결이 필요 없고 A4 한 장으로 인쇄할 수 있습니다. [표준 화면 예시](../testing/assets/x86-room54/preview-1100.png) · [좁은 화면 예시](../testing/assets/x86-room54/preview-390.png)

성공 조건은 종료 코드 0, `action=rehearse`, `rehearsal_passed=true`, `restored=true`, `clean_stops=2`입니다. `rehearsal.json`의 `portal_and_api_history`가 `[60, 100, 60]`, `previous_best`가 `100`인지 확인하세요. 현재 점수와 이전 최고점이 구분돼야 합니다. 기존 시험 증빙 폴더와 별도로 보관하세요.

## 중단했을 때

| JSON 코드 | 확인할 내용 |
| --- | --- |
| `python`, `tools`, `qa` | 일반 계정, Python 3.12, 명령의 `-ISB`, 가상환경, 설치 도구와 실행 경로 |
| `media`, `target` | R10.49.54 판, Ubuntu CPU, 파일명과 원본 지문, 링크 여부 |
| `field` | 전체 현장 진단 ZIP의 정확한 이름과 지문. `R10.49.46` 진단 ZIP에서 채점 도구와 QA 패키지만 사용 |
| `station`, `ports`, `space` | 운영 흔적과 기존 컨테이너가 없는 전용 장비, 다른 점검의 종료, 임시 공간 |
| `engine`, `grader` | 로컬 소켓 접근 권한, 엔진 CPU, 앞 단계 채점 도구의 `--check` 결과 |
| `output` | 원본과 기존 결과 밖에 새 폴더명 지정. 링크 경유 금지 |
| `trial`, `restore`, `receipt` | 설치·실습, 재설치·복원, 최종 결과 대조 중 실패한 단계. 장비와 점검 도구 버전을 확인한 뒤 새 경로에서 재시험 |
| `interrupted`, `internal` | 장비 담당자가 남은 시험 프로세스와 임시 경로를 확인한 뒤 재시험 |

실패하면 종료 코드 1, 잘못된 명령은 2를 반환합니다. 보고할 때는 오류 코드, 판, CPU만 전달하세요. 강제 종료 후에는 임시 폴더와 프로세스가 남을 수 있습니다. 다른 서비스나 사용자의 폴더를 일괄 삭제하지 마세요.

Google 연동판에서는 임시 값으로 로컬 OAuth 설정만 확인합니다. 외부 Google 계정 로그인, 실습실 좌석에서의 접속, 기관 인증서, 실사용자 부하와 운영 승인은 별도로 검증합니다. 결과의 `external_google_account_tested`와 `production_approved`는 항상 `false`입니다.


## 내부 배포 담당자

소스 저장소에서 전용 도구를 다시 만들려면 아래 명령을 사용합니다. 서버 폴더와 같은 위치에 새 폴더를 만들며 기존 폴더를 덮어쓰지 않습니다. `--server`에는 검증된 표준판 Ubuntu x86-64 ZIP이 있어야 합니다. 두 CPU와 두 판의 점검에 쓰는 공통 서버 소스와 시험 코드만 조립합니다. 채점용 이미지와 패키지, 기관 설정, 수업 데이터는 도구에 포함하지 않습니다.

```sh
python3.12 -ISB scripts/build_classroom_station.py \
  --server ../output/Autograde-Server-R10.49.54 \
  --output ../output/Autograde-Station-R10.49.54
```

기존 전체 QA 저장소에서 실행하려면 저장소 루트에서 `TOOL="$PWD/scripts/check_portal_classroom.py"`로 지정할 수 있습니다. 이 경우 점검 도구의 단일 파일 지문 확인 대신 전체 소스가 검토한 판과 일치하는지 확인하세요.
