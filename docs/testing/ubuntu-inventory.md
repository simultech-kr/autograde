# Ubuntu 설치 전후 패키지 대조

**2026년 12월 30일 · 기관 평가판 `3405e7cc80d5` · 운영 출하 보류**

[설치 절차](../operations/portal-offline.md) · [결과 파일 만들기](../operations/installed-pack.md) · [학교에서 결과 확인하기](../operations/offline-disclosure.md) · [출하 판단](../operations/commercial-readiness.md)

## 검증 결과

**Ubuntu 24.04 ARM64에서는 새로 설치한 두 판 모두 모의 수업을 마친 뒤에도 설치 명세가 일치했습니다.** 설치 직후와 서비스 종료 후에 같은 `Installed-Pack.pyz`로 기본 점검과 `--cyclonedx`를 실행했습니다. 시각이 들어가는 기본 점검 파일은 각 시점의 원본 지문과 대조했습니다. 시각이 없는 CycloneDX 1.6 파일은 판별로 두 시점의 바이트가 일치했습니다.

| 실제 설치한 환경 | 설치 후 점검 시각 KST | 종료 후 점검 시각 KST | 일치 항목 | 점검 중 변경 없는 경로 수 |
| --- | --- | --- | ---: | ---: |
| [ARM64 표준판](assets/grade200/pair/standard/summary.json) | 22:54:14 | 22:54:54 | 79 | 16,622 |
| [ARM64 Google 연동판](assets/grade200/pair/google/summary.json) | 22:55:50 | 22:56:32 | 87 | 17,409 |

- 일치 수는 서버 프로그램 1개, Python 의존성 12개 또는 20개, 설치된 웹 패키지 66개를 합친 값입니다. 설치 도구 pip 24.0을 포함하면 각각 80개와 88개입니다. 허용된 미설치 항목은 각 32개입니다. 파일 수와 패키지 수는 다릅니다.
- 두 가상 서버는 운영체제 준비 뒤 외부망을 끊고 한 대씩 실행했습니다. [설치 및 모의 수업](portal-offline.md#ubuntu-arm64-신규-설치와-모의-수업)의 신규 설치, 반복 설치, HTTPS 접속, 교수자 권한, 채점 작업자, 보고서와 백업 검사를 같은 순서로 수행했습니다. 재제출 결과는 최신 60점과 이전 최고 100점, 백업에 남은 접수는 2건이었습니다. 합성 계정을 사용했고 외부 Google 계정은 연결하지 않았습니다.
- 추가한 [패키지 관찰 코드](../../tests/isolated/classroom_vm/observe_packages.py)는 Python 가상환경의 `site-packages`와 웹 `node_modules`의 경로·파일 상태를 각각의 점검 전후에 비교합니다. 두 경로의 모든 파일 내용을 시간대별로 보관하지 않습니다. 학번·학생 코드·인증 정보도 수집하지 않습니다.
- 두 시험 환경과 공통 준비 디스크는 [자동 정리](assets/grade200/pair/result.json)했습니다. 재검증 시 [기존 명세 대조용 합성 자료](assets/grade199/fixtures.json)의 Mac용 pip 행을 사용하지 않습니다. 각 Ubuntu 환경에서 확인한 설치 도구 정보와 고정된 원본에서 [두 결과 파일을 재구성](../../tests/isolated/ubuntu_inventory_replay.py)해 SHA-256을 대조합니다.

## AMD64 빌드 검사 범위

[Ubuntu 24.04 AMD64 패키지 시험](../../tests/isolated/check_ubuntu_package_tree.py)은 Mac의 Docker에서 기종 변환을 사용합니다. 빈 컨테이너에 운영체제 도구를 준비할 때만 네트워크를 허용합니다. 이후 각 판을 호스트 경로 연결 없이 일반 계정으로 빌드합니다. 공급사 ZIP의 파일, 서버 wheel, 오프라인 의존성으로 실제 Python 환경과 Next.js 빌드를 만들고 임시 설치 상태 파일을 추가해 점검합니다. 서버·채점 작업자는 실행하지 않습니다.

첫 시도에서 점검기의 임시 폴더가 완전히 비어 있어야 한다는 조건 때문에 검증이 중단됐습니다. 다시 확인한 결과 명세 도구는 정상 종료했고, Apple Silicon의 Rosetta가 빈 `.cache/rosetta`를 만들었습니다. 같은 환경에서 `python3.12 -ISB -c pass`만 실행한 대조군과 임시 폴더를 비교합니다. 둘 다 비었거나 둘 다 동일한 빈 디렉터리 구조일 때만 통과합니다. 파일, 링크, 다른 소유자나 다른 경로는 거부합니다. ARM64용 검사와 배포용 프로그램은 변경하지 않았습니다.

[AMD64 표준판과 Google 연동판](assets/grade200/amd64.json) 모두 빌드·점검을 통과했습니다. 설치 도구를 제외한 일치 항목은 각각 79개와 87개였습니다. 임시 컨테이너와 추가 운영체제 이미지는 제거했습니다. 실제 AMD64 장비의 설치·기동·HTTPS·채점·복원은 여전히 미검증입니다.

## 결과 파일과 화면

- [대조 결과](assets/grade200/result.json)에서 ARM64 두 판의 두 시점, AMD64 두 판의 빌드 시점까지 총 6개 기본 점검 파일과 해당 명세를 재구성해 원본과 동일함을 확인했습니다. [CycloneDX 1.6 형식 검사](assets/grade200/schema.json)는 서로 다른 명세 네 개 모두 통과했습니다.
- [오프라인 Chrome 159 시험](assets/grade200/browser.json)에서 두 화면의 일치 수를 비교했습니다. 밝은 테마와 어두운 테마, 320~1,440px 범위의 화면·상태 조합 288건을 확인했습니다. 파일 형식 혼동 8건, 다른 설치판 4건, 다른 CPU 4건 모두 거부됐고 16건 모두 올바른 파일을 다시 선택해 복구했습니다. 외부 요청이나 브라우저 저장소에 남은 데이터는 없었습니다.
- [자동 시험 232건](assets/grade200/tests.json)은 이전 판 검증, 관찰값 변경, 빈 캐시 이외 파일의 생성, 빌드 결과를 실물 서버 설치로 잘못 표시하는 경우 등을 검사합니다. [정리 도구 78건](assets/grade200/storage-tests.json)을 더해 총 310건이 통과했습니다. 생략한 시험은 없습니다.

![Ubuntu ARM64 표준판의 설치 명세 일치 판정과 별도 고지 검토 항목](assets/grade200/review.png)

두 화면에서 미설치 허용 개수가 다르게 보일 수 있습니다. `START.html`은 원래 웹 잠금 목록 98개에서 설치한 66개를 뺀 32개를 표시합니다. `components.html`은 해당 기종의 설치 전 명세 68개 중 실제 설치되지 않은 선택 패키지 2개를 표시합니다. 이번 네 환경 모두 같은 방식으로 계산됩니다.

## 현장 인수에서 확인할 항목

1. 실제 장비에서 [설치 패키지 점검](../operations/installed-pack.md#2-결과-만들기)을 실행합니다. 종료 코드가 0이고 설치판과 기종이 일치할 때만 다음 단계로 넘어갑니다.
2. 기본 점검 결과 `review.json`은 `START.html`에서, `installed.cdx.json`은 해당 주문의 `components.html`에서 엽니다. 다른 기종이나 다른 설치판의 파일을 섞으면 해당 장비에서 두 파일을 다시 생성합니다.
3. 첫 모의 과제를 제출하고 재제출 점수와 백업을 확인한 뒤 두 번째 결과를 새 경로에 저장합니다. 같은 설치본이라면 두 시점의 `installed.cdx.json`을 `cmp`로 비교할 수 있습니다. 차이가 나면 점검 결과에서 패키지 이름, 버전과 상태를 확인하고 배포를 보류합니다.
4. 웹 패키지 5개의 직접 고지 검토는 여전히 필요합니다. 설치 명세에는 운영체제, IDE, 채점 이미지, 모든 내장 라이브러리와 생성 파일이 포함되지 않습니다. 배포 권리와 서명, 실제 Google 로그인 및 별도 실습실 장비에서의 인수는 [출하 판단](../operations/commercial-readiness.md)에 따릅니다.

## 기록 대조

저장소 루트에서 진행합니다. 첫 묶음은 이전 제출물이나 설치 매체를 읽지 않습니다. 두 번째 묶음은 보관한 공급사 원본과 재구성한 파일을 대조합니다. 어느 쪽도 서버를 기동하거나 주문, 설치 사본, 가상 디스크를 만들지 않습니다.

```bash
set -eu
proof=docs/testing/assets/grade200
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/classroom_vm/check_package_lesson.py --output "$proof/pair" --verify
```

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB tests/isolated/check_ubuntu_inventory.py --media "$media" --verify
```

[저장 기록 검사](../../tests/isolated/check_ubuntu_inventory.py)는 보관된 브라우저 및 형식 검사 결과를 확인합니다. 화면이나 명세 처리 변경 후에는 해당 시험을 다시 실행하세요. 개발 Mac의 Chrome, Playwright, 기존 CycloneDX 1.6 스키마 검증 환경을 사용합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_ubuntu_inventory.py --media "$media" --browser
python3.12 -ISB tests/isolated/check_ubuntu_inventory.py --media "$media" --schema
```

기존 [ARM64 검증](../../tests/isolated/classroom_vm/check_package_lesson.py)은 `build/grade200/pair`에서 `--verify`로 원본 준비 폴더까지 확인할 수 있습니다. 기록이 정상이라면 가상 서버를 다시 만들지 마세요. AMD64의 기존 [두 차례 중단 기록](history-x86.md)은 보존하며 다음 설치 시험은 실물 장비에서 진행합니다.
