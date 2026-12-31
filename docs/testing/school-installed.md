# 학교 서버 설치 패키지 대조 검증

**학생별 마감판 `3d1ca87cd4ba` · 2026년 12월 31일 · 기관 평가용**

[운영 절차](../operations/school-installed.md) · [설치 전 구성과 고지](school-evidence.md) · [정리·복구 기록](../operations/build-storage.md#학교-설치-점검과-구판-mac-작업-파일)

수령한 `components.html`은 `Installed-Pack.pyz`에서 출력한 명세를 받습니다. 이전에 별도로 배포했던 [직전 판 도구](installed-pack.md)는 `3405e7cc80d5`용입니다. 이번에는 학교 현장 점검기의 구성 파일과 실행 모듈 20개를 그대로 사용하고 시작 명령만 교체했습니다. 서버, 발급 대장, 수령 ZIP, 학교별 서명 원본은 변경하지 않았습니다.

## 전달 파일

[생성 결과](assets/grade215/package.json)의 ZIP 크기는 614,574바이트입니다. 최종본과 시험 ZIP의 전체 바이트가 일치합니다. 파일명과 SHA-256은 다음과 같습니다.

```text
897e97ccb3c5d4be6b11011ffcbe9881a3e6cbef79e910ec9c3312cbf9178e86  Autograde-Installed-Pack-3d1ca87cd4ba.zip
2cd5835b4cfccc45f288e5324df19cfd31f94ea889d855c366bcda2e997c7818  Installed-Pack.pyz
e4d64432aa0eb275e058aef7a3eed5a8fe66027d651b5269a640c45d26d2cc5c  START.html
```

ZIP은 위의 실행 파일, 화면과 `SHA256SUMS`만 포함합니다. 도구 단독으로 서버를 열거나 기존 설치본을 갱신하지 않습니다. 별도 서명은 없으며 전달받은 기관은 신뢰할 수 있는 경로에서 지문을 대조해야 합니다.

## 설치 시험

| 환경 | 정상 결과 | 차이가 있을 때 |
| --- | --- | --- |
| [Mac 표준판](assets/grade215/mac/standard/summary.json) · [Google 연동판](assets/grade215/mac/google/summary.json) | Apple Silicon에서 합성 설정으로 실제 새 설치와 반복 설치를 수행했습니다. 설치 직후 저장한 결과와 학교 점검기 명세가 일치했습니다. | 필수 웹 패키지 `client-only`를 제거하자 누락 1건을 보고했습니다. |
| [Ubuntu 24.04 ARM64](assets/grade215/ubuntu/ubuntu-arm64.json) · [AMD64](assets/grade215/ubuntu/ubuntu-amd64.json) | 두 판씩 4개 조합입니다. 네트워크와 호스트 마운트 없이 컨테이너에서 실제 배포 패키지를 빌드했습니다. 설치 상태 기록은 시험용으로 만들었고 AMD64는 에뮬레이션했습니다. | Python `h11`과 웹 `client-only`에서 한 바이트씩 바꿨습니다. 길이와 수정 시각이 유지돼도 두 패키지에서 내용 차이를 확인했습니다. |

각 환경에서 정상본과 복구본의 명세가 바이트 단위로 일치했습니다. 차이가 있을 때 `--save`로 생성된 파일은 `review.json` 하나입니다. 기록에서는 해당 요약을 `difference.json`으로 구별했습니다. `--cyclonedx`는 차이가 있으면 명세를 출력하지 않습니다.

[독립 대조](assets/grade215/schema.json)에서 여섯 설치 명세의 패키지·버전·지문·경로와 CycloneDX 1.6 형식을 확인했습니다. 표준판 112행에는 일치 79개, 설치 도구 1개, 미설치 허용 32개가 있었습니다. Google 연동판은 120행 중 87개, 1개, 32개였습니다. 설치된 수는 각각 80개와 88개입니다. pip는 환경에 따라 달라질 수 있고 다른 기종용 30개와 선택 항목 2개는 이 시험에서 설치하지 않았습니다.

## 화면과 회귀 시험

[오프라인 Chrome 시험](assets/grade215/browser.json)에서 외부 요청은 0건이었습니다. [시작 화면](assets/grade215/screens/start.png), [일치 결과](assets/grade215/screens/matched.png), [설치 차이](assets/grade215/screens/difference.png), [모바일 배치](assets/grade215/screens/mobile.png)를 남겼습니다.

- 6개 조합에서 요약과 명세 12개를 개별로 열고 같은 점검에서 만든 6쌍을 대조했습니다. 차이 요약 6개에서 첫 화면은 문제가 있는 항목만 보여 줍니다.
- 구판·설치 전 명세, 다른 설치판과 CPU, 요약 중복, 중복 키, 누락·변조, 읽기 지연 후 새 파일 선택을 확인했습니다. 기존 학교 안내 화면 6종은 정상 명세를 수락하고 다른 판의 명세를 거부했습니다.
- 320~1280px 여섯 너비, 밝은 테마와 어두운 테마에서 14개 상태의 가로 배치를 확인했습니다. 총 168개 조건입니다. 데스크톱 Chrome의 화면 크기를 바꿔 진행했습니다. Mac 표준판의 전체 목록과 미확인 5개로 필터링한 목록의 A4 PDF를 메모리에서 생성해 여러 페이지와 한 페이지로 구별했습니다.
- [설치와 수령 관련 시험 248건](assets/grade215/suite/summary.json), [중간 파일 보존과 복구 시험 67건](assets/grade215/storage-tests/summary.json)이 통과했습니다. 두 시험 모두 건너뛴 사례가 없고 임시 폴더를 정리했습니다.

## 기록 대조

저장소 루트에서 시작합니다. 보관 매체는 `../output`입니다. 첫 세 명령은 보관한 기록, 입력 및 실제 전달 파일의 지문을 확인합니다. 독립 대조는 기존의 스키마 검사 환경과 학교 배포 원본이 필요합니다. 실물 서버나 주문을 만들지 않습니다.

```bash
evidence=docs/testing/assets/grade215
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$evidence/source.sha256"
(cd ../output && shasum -a 256 -c -) < "$evidence/media.sha256"
build/notices52/schema-venv/bin/python -IB tests/isolated/check_school_installed_records.py \
  --media ../output --schemas build/notices52/schemas
```

[생성기](../../scripts/build_school_installed.py)는 학교 ZIP과 풀어 둔 검사기, 여섯 설치 조합을 대조합니다. `--check`는 저장하지 않습니다. `--recompute`는 패키지 파일 지문을 다시 계산합니다. 새 매체에 최초 한 번 생성하려면 `--check`를 `--create`로 변경합니다. 기존 ZIP을 덮어쓰지 않습니다.

```bash
python3.12 -ISB scripts/build_school_installed.py --media ../output --check --recompute
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_school_installed_ui.py --media ../output
```

[구판 기록](assets/grade215/legacy.json)은 당시 설치 원본과 검증 코드로 대조합니다. 현재 작업 중인 배포 코드를 구판용으로 되돌리지 않습니다.

```bash
python3.12 -ISB tests/isolated/check_archived_installed.py --media ../output --recompute
```

설치 점검기를 수정했다면 [Mac 설치 시험](../../tests/isolated/check_school_installed_mac.py)과 [Ubuntu 오프라인 시험](../../tests/isolated/check_school_installed_ubuntu.py)을 승인된 시험 환경에서 다시 진행합니다. 도구 지문이 달라졌다면 기존 기록과 분리하고 새 작업 폴더를 사용합니다. Mac은 기존 수업 시험 환경과 로컬 채점기 이미지, Ubuntu는 고정한 컨테이너와 CPU별 Node.js 파일이 필요합니다.

## 남은 검증

이 시험은 파일 대조를 확인했습니다. 실제 수업, 학교 계정과 Google 인증, 채점 서비스 기동 및 Ubuntu 실물 장비 인수는 포함하지 않았습니다. 보고서 자체에 발행 서명이나 고유 서버 ID가 없어 내용이 같은 두 서버의 파일을 구별할 수 없습니다. 전산 담당자는 출처와 점검 시각을 별도로 관리합니다. 기종별 직접 고지 5건과 재배포 범위, [운영 출하 조건](../operations/commercial-readiness.md#현재-출하-판단)은 계속 검토합니다.
