# 외부 패키지 저장소 없이 설치하기 · 검증 기록

**2026년 12월 30일 · 기관 평가판 `3405e7cc80d5` · 운영 출하 보류**

[설치 절차](../operations/portal-offline.md) · [안내 화면](../guide/portal-offline.html) · [Ubuntu 설치 화면](assets/grade197/guide.png) · [출하 판단](../operations/commercial-readiness.md)

서버와 별도 패키지, 안내 화면을 함께 확인하는 [두 서명 수령 시험](offline-order.md)에는 새 서버 설치가 포함되지 않습니다. 이 문서는 실제 설치 범위를 설명합니다. 새로 설치한 직후와 수업 종료 후의 명세는 [후속 Ubuntu 시험](ubuntu-inventory.md)에서 비교했습니다.

## Ubuntu ARM64 신규 설치와 모의 수업

**두 판 모두 통과했습니다.** Ubuntu 24.04 ARM64 가상 서버 두 대에 한 판씩 설치했습니다. [표준판 결과](assets/grade197/pair/standard/summary.json)와 [Google 연동판 결과](assets/grade197/pair/google/summary.json)에는 모의 수업의 비교값과 검증한 파일 지문만 기록합니다.

| 확인 항목 | 실제 결과 |
| --- | --- |
| 설치 자료 | 기존 설치 ZIP과 `Portal-Offline.pyz`를 대조했습니다. 보조 파일은 표준판 106,415,135바이트, Google 연동판 107,445,325바이트입니다. |
| 신규 설치 | 시스템 Python 3.12.3과 Node.js 26.15.1을 사용했습니다. 빈 홈·임시 경로에서 기본 `classroom.local`로 `verified → checked → installed → already-installed`를 확인했습니다. 서비스는 설치 직후 정지 상태였고 재실행 전후에 설정, 설치 기록과 웹 빌드 지문이 일치했습니다. |
| 수업 준비 | 실제로 서비스와 로컬 HTTPS 프록시를 기동해 판별로 내부 8곳과 HTTPS 8곳을 확인했습니다. 개인 관리자 MFA, 일반 교수자의 관리 이력 접근 제한, 채점 작업자 2개와 Python 검증 점수 100점·0점을 확인했습니다. |
| 수업 진행 | 학생의 첫 제출 100점, 재제출 60점으로 최신 60점과 이전 최고 100점이 구분됐습니다. 보고서 이력 3개, 제출본 연결, 교수자 이력 조회 및 다른 학생의 보고서 접근 제한을 확인했습니다. |
| 수업 종료 | 각 판의 백업에서 제출 접수 2건을 확인했습니다. 서비스 종료 후 남은 컨테이너는 0개였습니다. [가상 디스크 정리](assets/grade197/pair/result.json)와 [같은 경로 재사용](assets/grade197/reuse.json)을 확인했습니다. |

**오프라인 범위**는 설치와 수업 진행입니다. Ubuntu 이미지 구성에는 패키지 공급원을 이용했습니다. 이후 게스트에는 루프백만 연결했습니다. 채점 이미지는 시험용 자료에서 별도로 등록했습니다. 검사기 전용 Python 환경과 설치용 프로세스를 분리했습니다. 별도 빌드 시험, 교체 장비의 복원 대기, OS 설치까지 포함한 망 분리 배포는 이 Ubuntu 시험 범위에 포함하지 않았습니다.

**Google 연동**은 모의 제공자로 로그인과 Classroom 동의, 연결 해제 및 오래된 요청 거부를 확인했습니다. 실물 AMD64, 기관 계정과 교내망, 공급사 서명·재배포 권리는 [출하 전 확인](../operations/commercial-readiness.md#현재-출하-판단) 항목입니다.

**재시험과 정리** · 첫 표준판 검사에서 기존 배포 명령의 `grader_executed` 필드를 참조해 점검 직후 중단됐습니다. [실패 기록](assets/grade197/retry.json)을 보존하고 검사 항목을 이 도구의 `node_version`으로 수정했습니다. 새 시험 입력에서 검사 한 줄 외의 모든 파일이 같음을 확인한 뒤 기존 실패 사본의 정리 기록에 연결했습니다. 동일 준비 디스크에서 수정한 검사가 통과한 뒤에만 이전 작업 사본을 정리했습니다. [시험 전](assets/grade197/storage-before.txt)과 [시험 후](assets/grade197/storage-after.txt)를 대조하면 기존 점유·대기 파일은 그대로이고 이번 ARM64 시험 디스크는 남아 있지 않습니다. 성공한 시험의 임시 파일 논리 크기 합계는 52,317,975,115바이트입니다. 희소 디스크와 공유 블록을 포함하므로 실제 여유 공간의 변화와 다릅니다.

[설치·증빙 대조 시험 355건](assets/grade197/tests.json), [정리·복원 시험 84건](assets/grade197/storage-tests.json), [구판 자료 회귀시험 74건](assets/grade197/reproduction-tests.json)을 건너뜀 없이 통과했습니다. [안내 화면 시험](assets/grade197/browser.json)은 240개 화면과 6개 조합의 후속 절차를 확인했습니다. `restore_pending=true`에서 복원으로 안내하며 `false`인 신규 설치에서는 설정에 사용하던 터미널로 돌아갑니다.

## Mac 설치와 장비별 보조 파일 검사

[공급사 생성기](../../scripts/build_portal_offline.py)는 보존한 설치 ZIP의 파일 목록과 잠금 파일, [구성 명세](history-supply.md)의 패키지 지문을 대조합니다. [장비별 결과](assets/grade196/profiles.json)에서 표준판과 Google 연동판의 Mac ARM64·Ubuntu ARM64·AMD64 조합을 각각 두 번 생성했습니다. 같은 조합은 양쪽 SHA-256이 일치했고, 다른 CPU의 파일 네 개는 Mac에서 빌드 전에 중단됐습니다.

[설치 명령](../../scripts/portal_offline.py)은 새로운 임시 폴더에서 원본 지문이 일치한 파일만 사용합니다. pip에 인덱스 사용 금지와 wheel 경로를 지정합니다. npm은 잠긴 패키지의 SHA-512를 키로 쓰는 새 캐시에서 오프라인으로 동작합니다. 원래 설치 절차의 의존성 해시 확인, Next.js 내장 구성 요소 교체, 설치 경로 잠금과 재시도 검사를 사용합니다. 준비 폴더와 사용자 설정을 고치지 않습니다.

| Apple Silicon 실측 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 보조 파일 크기 | 105,058,144바이트 | 106,088,334바이트 |
| 외부 Python 패키지 수 | 12 | 20 |
| 웹 패키지 준비 / 해당 Mac에서 설치 | 68 / 66 | 68 / 66 |
| 네트워크 차단 상태의 시험 빌드 | 26.49초 | 28.86초 |
| 안내 명령으로 신규 설치 / 재실행 | 24.95초 / 1.49초 | 28.42초 / 1.62초 |
| 설치 패키지 대조 행 수 | 112 | 120 |
| 재실행 전후 일치한 파일·경로 항목 | 17,216 | 18,005 |

각 시간은 시험 장비 한 대에서 해당 명령을 한 번 측정한 값입니다. 장비 성능이나 처리량을 보장하는 수치로 사용할 수 없습니다.

- [외부 연결 차단 시험](assets/grade196/blocked.json)은 설치 프로세스 전체에 Mac의 네트워크 금지 정책을 적용했습니다. 빈 홈과 캐시에서 공식 서버 wheel 설치·모듈 로딩, `npm ci --include=dev --ignore-scripts`, Next.js 프로덕션 빌드와 설치 목록을 대조했습니다. Python에는 자체 서버 wheel 한 개가 추가됩니다. 웹 잠금 목록 98개 중 32개는 이 장비에서 설치되지 않는 선택 항목으로 확인했습니다. 다른 판, 변경된 준비 파일, 의존성 한 바이트 변조를 거부했습니다.
- [안내 명령과 실제 설치](assets/grade196/commands.json)는 로컬 Docker의 등록 이미지 조회를 허용하는 별도 시험입니다. 화면과 동일한 셸 명령으로 `verify`, `preflight`, `install`, `install`을 실행하고 [설치 패키지 대조](installed-pack.md) 도구로 확인했습니다. 잘못된 설정은 설치 전에 거부했고, 이미 설치한 장비의 복원 대기 전환도 거부했습니다. TLS와 서비스를 기동하지 않았습니다.
- [교체 장비 준비](assets/grade196/restore.json)는 새 경로에 `--for-restore`로 설치했습니다. 재시도에서 옵션을 생략해도 복원 대기가 유지됐고 일반 설치로 여는 요청이 거부됐습니다. 실제 데이터 복원은 [별도 모의 수업 시험](history-class.md)에서 확인하세요.
- [Ubuntu 24.04 컨테이너 시험](assets/grade196/linux.json)은 일반 계정으로 호스트 경로 연결과 외부 통신 없이 진행했습니다. AMD64에서 두 파일의 확인과 준비 폴더 누락 거부를 검증했습니다. 최소 ARM64 이미지에서는 `json`과 `zipfile`이 없어 두 판 모두 Python 전체 설치 안내와 종료 코드 2를 확인했습니다. ARM64 전체 설치는 위 가상 서버에서 확인했습니다. [실물 AMD64 시험](history-x86.md)은 남아 있습니다.
- [이전 안내 화면](assets/grade196/desktop.png)의 [오프라인 Chrome 시험](assets/grade196/browser.json)은 6개 조합, 320·390·768·1280px와 두 테마에서 설치 확인 전후를 포함한 화면 240개를 검사했습니다. 명령 24개의 구문과 누락·변경·링크 파일 거부 72건, 선택 변경 시 확인 해제, 복사 권한 거절 시 직접 선택을 확인했습니다. 클립보드 허용·거절은 모의 처리했습니다.
- [자동 시험 246건](assets/grade196/tests.json)이 통과했습니다. 실제 기관 주문과 공급사 서명, 재배포 승인, Google 계정 연동, 채점·접속 시험은 이 Mac 설치 검증 범위 밖입니다.

## 기록 확인

저장소 루트에서 먼저 실행하세요. 대형 파일을 생성하지 않습니다. 이전 시험의 화면 원본은 지문 검사용 텍스트로 보존했습니다. 첫 번째 대조에서는 이 사본을 사용하고, 두 번째 대조에서는 현재 화면을 검사합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade196"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
sed 's|  docs/guide/portal-offline.html$|  docs/testing/assets/grade197/guide-196.txt|' "$proof/source.sha256" | shasum -a 256 -c -
proof="$PWD/docs/testing/assets/grade197"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
tool=tests/isolated/classroom_vm/check_portal_kit_ubuntu.py
python3.12 -ISB "$tool" --output "$proof/pair" --verify
```

공급사 원본이 있는 장비에서는 다음 두 명령도 실행합니다. 첫 번째는 현재 소스와 원본을 대조하고 두 번째는 보관한 포털 ZIP과 검사기 지문까지 확인합니다. 보조 파일의 대조에는 기존 판별 지문을 사용합니다.

```bash
python3.12 -ISB tests/isolated/check_history_supply.py --media ../output --current
python3.12 -ISB tests/isolated/classroom_vm/check_portal_kit_ubuntu.py \
  --media ../output --output docs/testing/assets/grade197/pair --verify
```

## 안내 화면 시험

Chrome과 Playwright가 있는 개발용 Mac에서 진행합니다. 테스트용 명령은 허용한 명령문과 일치해야 합니다. 파일 누락과 불일치를 시험할 때 실제 설치 명령이 호출되면 실패합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_portal_kit_guide.py \
  --records docs/testing/assets/grade196/profiles.json
```

## Ubuntu 가상 서버에서 재시험

[전용 Apple Silicon 장비 준비](ubuntu-connection-update.md#변경-후-재시험)를 확인하고 기존 경로를 사용하세요. 아래 명령은 통과 기록이 있으면 `reused=true`로 끝납니다. 새 작업에서는 순서대로 한 판씩 시험합니다. 실행이 중단됐을 때는 이전 프로세스가 종료된 것을 확인하고 `--node`와 경로를 준비 완료 시 표시된 `--resume`과 지문으로 교체하세요. 다른 입력으로 바뀐 경우에 기존 실패 기록을 수정하거나 임의로 추가 디스크를 만들지 마세요.

```bash
set -eu
umask 077
mkdir -p build/grade197
python3.12 -ISB tests/isolated/classroom_vm/check_portal_kit_ubuntu.py \
  --media ../output --output "$PWD/build/grade197/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
```

## 설치 도구 변경 후 시험

제작한 파일의 바이트가 달라지면 새 조합별 지문과 안내 화면을 함께 검토합니다. 이전 기록을 덮어쓰지 마세요. 매번 필요한 조합만 준비하며, 각 시험은 종료 시 해당 시험의 캐시와 사본을 정리합니다. 명령별로 중단 여부를 확인한 뒤 다음 단계로 진행합니다.

```bash
set -eu
python3.12 -ISB tests/isolated/check_portal_offline_profiles.py --media ../output
python3.12 -ISB tests/isolated/check_portal_offline_mac.py --media ../output
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_portal_offline_install.py --media ../output
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_portal_offline_install.py --media ../output --restore-only
python3.12 -ISB tests/isolated/check_portal_offline_linux.py --media ../output
```

Mac 시험에는 지정된 Node.js·npm·Nginx 실행 파일과 로컬 Docker Desktop의 검증된 ARM64 채점 이미지가 필요합니다. 마지막 명령은 기존 Ubuntu 컨테이너 이미지 두 개로 사용자 공간만 확인합니다. 새 VM, 기관 계정, 외부 주문을 만들지 않습니다.
