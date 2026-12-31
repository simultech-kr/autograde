# 수업 개요가 포함된 Ubuntu 24.04 기관 설치판 검증

**대상은 `ac34029ae9c2` 내부 검토판입니다.** [설치판 선택](assets/seat130/choose.html) · [기관 수령 및 설치 절차](../operations/ubuntu-course-delivery.md) · [수업 개요 화면](assets/seat129/overview/deadlines-1280.png)

이전 포털 ZIP 자체의 [웹 제출과 IDE 수락 이력 시험](course-deadlines.md)에 더해, 이번에는 새 포털과 같은 판의 설치기·CPU별 채점기·운영 도구를 묶었습니다. 출시 전 기관 전산 담당자와 교수자가 함께 확인할 항목은 아래와 같습니다.

## 시험 결과와 인수 조건

| 대상 | 직접 확인한 내용 | 기관에서 확인할 내용 |
| --- | --- | --- |
| [ARM64 가상 서버](assets/seat130/arm64/update.json) | Mac에서 Ubuntu 24.04 ARM64 가상 서버를 부팅했습니다. 표준판과 Google 연동판을 별도 경로에 순서대로 설치하고 재실행, 변경된 설정 거부, 최초 관리자와 MFA, 서비스 재기동, 내부 및 HTTPS 8개 경로, Docker 채점기를 확인했습니다. 게스트의 네트워크 인터페이스는 루프백뿐입니다. | 실제 기관의 프록시·인증서·외부 좌석 접근, 전원 재부팅 이후 서비스와 동시 사용자 부하 |
| 두 판의 수업 | 합성 수강생 1명이 IDE용 API로 과제를 수령해 시작 파일을 받았습니다. 수업 개요의 (IDE 수락, 전체 제출)은 (0,0) → (1,0) → (1,1) → (1,1)이었습니다. 서로 다른 공식 답안 두 건의 학생 포털·API 점수와 교수자 정산 CSV를 대조해 최신 60점과 이전 최고 100점을 구별했습니다. 로그아웃 후 토큰도 거부됐습니다. | 실습실 IDE 창을 이용한 두 좌석 수업, 좌석 교대 후 이전 학생 파일·인증 삭제, 실제 Google 로그인·Classroom 권한 부여 및 철회 |
| 백업 | 서비스 정지 후 백업했습니다. 잘못된 SHA-256은 거부됐고 임시 복원 연습으로 계정 이력과 접수·채점·공개 각 2건이 일치했습니다. | 다른 물리 장비에서의 실제 복원 및 기동, 재제출, 원래 장비로 복귀. 이번 기록의 `restored=false`는 영구 복원을 하지 않았다는 뜻입니다. |
| [Intel·AMD 64비트](assets/seat130/amd64.json) | Apple Silicon에서 Ubuntu AMD64 컨테이너로 두 판의 오프라인 빌드, 원본과 런타임 변조 거부, 합성 빈 수업으로 분리 기동한 ASGI와 Next.js의 HTTP 경로 8개, 프로세스 종료를 확인했습니다. 준비용 APT 컨테이너에만 네트워크를 허용했습니다. | 물리 x86-64에서 채점기 등록, 전체 서비스 HTTPS 시작, 채점·백업과 복원. 시험 컨테이너에는 Docker 소켓이 없으며 전체 기동은 `runner_image_runtime_unavailable`로 거부됩니다. `component_http`와 `full_service_started`를 구분하세요. |
| [오프라인 선택 화면](assets/seat130/choice/summary.json) | 5개 화면 폭과 밝은·어두운 테마에서 4개 조합, 총 40가지 선택 상태를 확인했습니다. ZIP 이름·지문, 이전 선택 초기화, 복사 거부 시 선택 영역을 확인했습니다. | 실제 클립보드와 인쇄는 사용자 기기에서 확인합니다. 자동 시험은 복사·인쇄 호출을 대체해 시스템 값을 바꾸지 않았습니다. |
| ZIP 전달 | 일회용 시험 키로 4개 조합을 한 개씩 서명하고 브라우저·터미널로 검증했습니다. 다른 발행자 지문 및 마지막 1바이트 변경을 거부했습니다. [설치 안내의 수업 점검](assets/seat130/guide/lesson-1280.png)은 7개 폭, 2개 테마, 4개 조합에서 확인했습니다. | 승인된 공급사 서명, 신뢰 경로로 검증 도구·지문 전달, 기관 검수 확인과 지원 연락처. 임시 키는 폐기했으며 공급사 서명은 발급하지 않았습니다. |

[표준판 AMD64](assets/seat130/signed/standard-amd64/summary.json) · [표준판 ARM64](assets/seat130/signed/standard-arm64/summary.json) · [Google 연동판 AMD64](assets/seat130/signed/google-amd64/summary.json) · [Google 연동판 ARM64](assets/seat130/signed/google-arm64/summary.json)

## 회귀시험과 보관 용량

[573건의 시험](assets/seat130/regression/verified.json)에서 실패·건너뜀이 없었습니다. 초기 시험에서 백업 안내에 남은 이전 버전 표기를 발견해 수정했습니다. 변경된 운영 ZIP을 포함해 새로 생성한 네 가지 배포 목록과 서명·기동 기록만 사용합니다. 구판의 설치기와 운영 ZIP은 원래 지문을 유지합니다.

[첫 정리 결과](assets/seat130/regression/summary.json)는 사용 중으로 나왔습니다. 같은 프로세스에서 제한된 횟수만 기다리고 원래 폴더의 장치·소유자·파일 정보와 시험 결과를 다시 확인했습니다. 점유가 풀려 [후속 정리](assets/seat130/regression/cleanup.json)에 성공했습니다. 파일이 추가·변경되거나 경로가 교체되면 정리하지 않습니다. 다음 실행에서 임의의 예전 폴더를 찾지 않습니다.

[용량 기록](assets/seat130/storage.json) 기준으로 전달 ZIP 네 개의 합계는 약 651MB입니다. 목록과 독립 검증 도구 합계는 57,144바이트입니다. 요청 시 선택한 한 개만 만듭니다. ARM64 시험의 임시 파일 논리 크기 합계는 34,841,236,460바이트입니다. 가상 디스크의 논리 크기는 물리 디스크 여유 공간 변화와 다릅니다.

## 기록만 대조

먼저 저장소 루트에서 아래를 실행합니다. 브라우저나 VM, 컨테이너를 기동하지 않고 새 ZIP을 디스크에 만들지 않습니다. 소스 지문은 이번 검토 시점과의 차이를 알리기 위한 것입니다. 구판 소스 지문은 당시 기록으로 보존하며, 현행 도구로 구판 산출물의 동일성도 별도로 확인합니다.

```bash
set -eu
release=ac34029ae9c2
proof=docs/testing/assets/seat130
media=../output
catalog="$media/Autograde-Ubuntu-Delivery-$release"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c ../autograde/docs/testing/assets/seat130/media.sha256)
python3.12 -ISB tests/isolated/check_publication_records.py --media "$media" --release "$release" --evidence "$proof" | cmp - "$proof/storage.json"
python3.12 -ISB scripts/ubuntu_choice.py --release "$release" --catalog "$catalog" --verify "$media/Autograde-Ubuntu-Select-$release.html"
python3.12 -ISB scripts/build_publication_operations.py --media "$media" --release "$release" --verify "$media/Autograde-Ubuntu-Operations-$release.zip"
python3.12 -ISB scripts/build_publication_handoff.py catalog --media "$media" --release "$release" --catalog "$catalog" --check
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py --release "$release" --media "$media" --verify "$proof/arm64/update.json"
python3.12 -ISB tests/isolated/check_publication_amd64.py --release "$release" --media "$media" --verify "$proof/amd64.json"
```

원래 판의 재현 확인에는 다음을 사용합니다. 위 명령과 달리 이 블록은 구판의 기본 옵션을 의도적으로 사용합니다.

```bash
set -eu
python3.12 -ISB scripts/build_publication_operations.py --media ../output --verify ../output/Autograde-Ubuntu-Operations-43753621c90a.zip
python3.12 -ISB scripts/build_publication_handoff.py catalog --media ../output --catalog ../output/Autograde-Ubuntu-Delivery-43753621c90a --check
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py --media ../output --verify docs/testing/assets/seat129/lesson/update.json
python3.12 -ISB tests/isolated/check_publication_amd64.py --media ../output --verify docs/testing/assets/seat128/amd64.json
```

## 변경한 부분만 다시 시험

선택 화면을 수정하면 첫 블록의 경로 변수를 설정하고 새 시험 폴더에 HTML을 만들어 Chrome으로 확인합니다. Python 3.12 QA 환경과 Playwright, Chrome이 필요합니다. 설치 안내를 수정했다면 설치 묶음의 지문도 바뀌므로 화면 검사와 함께 최종 ZIP 검증을 다시 진행합니다.

```bash
set -eu
qa=.cache/asgi-acceptance/bin/python
run=$(mktemp -d "$PWD/build/ubuntu-course.XXXXXXXX")
python3.12 -ISB scripts/ubuntu_choice.py --release "$release" --catalog "$catalog" --output "$run/choose.html"
"$qa" -IB tests/isolated/check_ubuntu_choice.py --page "$run/choose.html" --catalog "$(cd "$catalog" && pwd -P)" --output "$run/choice"
"$qa" -IB tests/isolated/check_course_handout.py --output "$run/guide"
"$qa" -IB scripts/maintenance/publication_regression.py --media "$media" --output "$run/regression"
```

새 수업 서버나 설치 도구를 시험할 경우에만 아래 단계를 실행합니다. Apple Silicon Mac, 가상화, 로컬 Docker와 기존 Ubuntu 이미지, 해당 Linux Node.js 원본, 준비 단계용 네트워크, 최소 48GiB의 여유 공간이 필요합니다. 기존 시험 폴더·운영 서버·수업 자료를 사용하지 마세요.

```bash
set -eu
"$qa" -IB tests/isolated/check_publication_handoff.py --release "$release" --media "$media" --output "$run/signed"
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py --release "$release" --media "$media" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$run/arm64"
python3.12 -ISB tests/isolated/check_publication_amd64.py --release "$release" --media "$media" \
  --node build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz --output "$run/amd64.json"
python3.12 -ISB tests/isolated/check_publication_records.py --release "$release" --media "$media" --evidence "$run"
```
