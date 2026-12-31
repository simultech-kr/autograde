# Ubuntu 첫 수업판 웹 빌드와 대기 사본 검증

[후속 시험](first-class-prebuilt.md)에서는 같은 설치판의 웹을 공급자 환경에서만 빌드하고 별도 서버에서 응답을 대조했습니다.

[기관 담당자 절차](../operations/first-class-build-check.md) · [점검 화면](assets/seat156/guide.png) · [가상 서버에서 관찰한 오류](first-class-x86.md) · [공간 관리](../operations/build-storage.md#현재-시험용-디스크-확인)

2026년 12월 30일, 검토판 `7b9bba1fb0d4`의 실제 Ubuntu AMD64용 설치판을 비교했습니다. 이전 QEMU 가상 서버에서 관찰한 웹 빌드 중단은 이번 네 조합에서 재현되지 않았습니다. **AMD64 출하 보류를 유지합니다.** 운영체제 실행 방식, CPU 노출과 자원 조건 등이 달라 특정 원인이나 해결책을 단정할 수 없습니다.

| 설치판 | Node.js 24.18.0 · npm 11.16.0 | Node.js 26.15.1 · npm 11.21.3 | Node.js 26 구성요소 응답 |
| --- | --- | --- | --- |
| 표준판 | [통과, 모의 오류 별도](assets/seat156/standard-24.json) | [통과](assets/seat156/standard-26.json) | [8개 통과](assets/seat156/standard-http.json) |
| Google 연동판 | [통과](assets/seat156/google-24.json) | [통과](assets/seat156/google-26.json) | [8개 통과](assets/seat156/google-http.json) |

- Apple Silicon에서 기존 해시로 고정된 Ubuntu 24.04 AMD64 컨테이너를 한 번에 하나만 실행했습니다. 일반 계정, 메모리 4,608 MiB, 외부망·호스트 마운트·호스트 Docker 소켓 없이 진행했습니다. 실물 x86 장비나 ARM64용 도구의 현장 검증을 포함하지 않습니다.
- **빌드 4건**은 실제 기관용 ZIP과 별도 도구를 사용했습니다. 점검 전후에 여섯 파일을 대조하고 `/tmp`의 항목이 원상 복구되는지 검사했습니다. 표준판 24에서 추가로 npm 대역이 작업자 종료 한 줄과 비공개 시험 문구를 출력하고 실패하도록 했습니다. 도구가 `web_signal`·`SIGSEGV`로 분류하고 문구를 노출하지 않았습니다. 두 번째 실행은 대역을 제거한 별도 성공 시험입니다. 의도적으로 생성한 메시지와 이전 가상 서버의 실제 관찰 기록을 구분합니다.
- **응답 시험 2건**은 배포한 설치기와 설치판 안의 ASGI·Next.js를 사용했습니다. API·웹 준비 상태, API 경로, 교수자 로그인 화면, 학생 초기화, Next.js 상태, 교수자·학생 포털을 각각 확인했습니다. 변형한 압축 파일과 런타임을 거부하고 종료 후 임시 런타임을 정리했습니다. 이 환경에는 Docker 명령은 있지만 엔진이 없습니다. 최초 시험 코드가 명령 자체가 없는 경우를 기대해 중단됐고, 실제 배포판의 `runner_image_missing` 거부 동작을 명시해 다시 검증했습니다. 채점 엔진 없이 통합 서비스를 시작하지 않는 동작을 유지했습니다.
- 로그인 성공이나 외부 Google 인증, 실제 채점과 복구는 이 시험의 범위에서 제외했습니다. Google 설정은 합성 데이터입니다. [현장 인수](../operations/first-class-intake.md) 시 독립된 Ubuntu 서버 두 대에서 원본과 복원 후 재제출까지 확인해야 합니다. 도구와 시험 결과에는 발행자 서명이 없습니다.

## 화면과 저장 공간

- 로컬 Chrome 159.0.8154.113의 320·390·834·1366px에서 밝은 화면과 어두운 화면을 나누어 확인했습니다. 네 판·CPU 조합을 각 너비에서 바꿔 본 16건에서 명령과 지문, 새로고침 시 확인 해제, 입력 정렬과 가로 넘침을 검사했습니다. 브라우저 외부 요청은 0건입니다. 클립보드는 대역으로 복사 성공과 수동 선택을 모두 검사했습니다.
- [15개 모듈, 461건 통과](assets/seat156/summary.json). 과거 시험 3건이 정리 대기 중에도 완료를 기대해 실패했습니다. 현재의 `waiting.json`과 `pending-*.json`을 구분하고 사용 중인 파일의 보존, 해제 후 새 빌드 없이 양쪽 사본 정리까지 검증했습니다. 이전 최초 실패 기록은 같은 입력의 성공을 확인한 후 자동 정리했습니다. [과거 검증 입력](assets/seat156/previous.diff)은 당시 지문과 일치하도록 임시 경로에서만 복원합니다. 이전 기록에서 대조하는 원래 테스트는 실행하지 않습니다. 기존 검증 지문은 그대로 유지합니다.
- 이번 작업에 대형 호스트 VM은 만들지 않았습니다. 비교 시험의 중간 ZIP과 전송 파일은 임시 파일로 열고, 컨테이너는 시험별로 제거했습니다. 지정한 기록 폴더에는 작은 결과, 지문 목록과 화면만 남깁니다. [기존 시험용 디스크](../operations/build-storage.md#현재-시험용-디스크-확인)는 별개입니다.

## 기록만 대조

[현재 포털의 변경 기록](assignment-navigation.md#이전-설치판의-기록-대조)을 이용해 기존 검증에 필요한 세 파일만 임시 폴더에서 원래 지문으로 되돌려 대조합니다. 당시 설치판과 현재 개발판의 결과는 따로 확인하세요.

저장소 루트에서 실행합니다. 과거 기록과 현재 입력이 일치하는지 대조합니다. 서명, 시험 재현 또는 설치 승인을 대신하지 않습니다. Docker를 호출하지 않고 새로 빌드하지 않습니다.

```bash
set -e
media="$(cd ../output && pwd)"
kit="$media/Autograde-Ubuntu-Build-Check-7b9bba1fb0d4"
records="$PWD/docs/testing/assets/seat156"
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_current_portal_records.py
python3.12 -ISB scripts/build_first_class_doctor.py --media "$media" --verify "$kit"
python3.12 -ISB tests/isolated/classroom_vm/first_class_build_matrix.py \
  --media "$media" --doctor "$kit/Autograde-Build-Check.pyz" --reports "$records"
```

검증 시 도구 폴더의 `SHA256SUMS` 지문은 `dbebc6489b8f3d610037b1704142449fa680648d8059c0b51d7eeec8c34f12a4`입니다. 이 판의 단일 실행 도구 지문은 `4271f767c000214c2a8ef1d310e91d1bfba8786dca5ddfa56e90029e82fda9cb`입니다.

## 중단 후 재개

새 시험에는 앞의 `media`와 `kit`을 설정하고 별도의 전용 경로를 사용합니다. 처음에는 `mkdir -m 700 "$PWD/build/first-class-compare"`로 만듭니다. 중단 후에는 같은 경로로 아래 명령만 실행합니다. 입력과 결과가 일치하면 건너뛰고 비어 있는 조합만 실행합니다. 이전 기록에 불일치가 있으면 새 실행 전에 중단합니다. 중복 실행은 폴더 잠금으로 차단합니다. 검토한 전용 빌더와 Node.js 원본 두 개가 있을 때만 사용합니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/first_class_build_matrix.py \
  --media "$media" --doctor "$kit/Autograde-Build-Check.pyz" \
  --reports "$PWD/build/first-class-compare" --work "$PWD/build/fresh80-amd/builder3" \
  --node24 "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz" \
  --node26 "$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz"
```

도구를 새로 만들 때만 아래 명령을 사용합니다. 기존 도구와 안내 파일은 덮어쓰지 않습니다. 브라우저 시험은 로컬 Playwright 환경과 Chrome이 필요합니다.

```bash
python3.12 -ISB scripts/build_first_class_doctor.py --media "$media" --output "$kit"
.cache/asgi-acceptance/bin/python -IB tests/isolated/classroom_vm/check_first_class_doctor_guide.py \
  --media "$media" --kit "$kit"
```
