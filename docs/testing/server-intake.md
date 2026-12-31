# R10.49.52 단일 설치·갱신 파일 수령 시험

[전산 담당자와 발행 담당자 절차](../operations/server-intake.md) · [원본 설치 시험](server-delivery.md) · [갱신·복귀 시험](portal-menu-update.md) · [검사 기록 지문](assets/intake52/SHA256SUMS)

2026년 12월 27일 한국 시간에 기존 설치본 6종과 갱신본을 그대로 사용했다. 서명 기능은 **시험 중에만 생성한 임시 키**로 검증했다. 실제 발행자의 서명을 받지 않았고 기관에 파일을 전달하지 않았다. [생성](assets/intake52/build.json)과 [독립 재생성](assets/intake52/repeat.json)의 파일별 지문이 일치했다.

## 검증 범위

| 환경 | 검증한 자료 | 관찰한 결과 |
| --- | --- | --- |
| [Mac 터미널](assets/intake52/mac.json) | 표준·Google 연동 각 3종, 공용 갱신 ZIP | 발행 준비, 수령 사본과 기록 생성, 재검사, 같은 크기의 마지막 바이트 변경 거부 |
| [Ubuntu 24.04 ARM64](assets/intake52/ubuntu-arm64.json) | ARM64 표준 설치와 갱신 | 전용 권한, 복사·재검사, 잘못된 지문·작업, 서명 변경, 마지막 바이트 변경과 기존 폴더 덮어쓰기 거부 |
| [Ubuntu 24.04 AMD64](assets/intake52/ubuntu-amd64.json) | x86-64 표준 설치와 갱신 | 위와 같은 경로를 Apple Silicon의 에뮬레이션에서 통과 |
| [Chrome 오프라인](assets/intake52/browser.json) | ZIP 7개, 오류 10건 | 외부 요청 0건. 대상 변경 시 이전 결과를 지우고 마지막 구간 검증 중 초기화한 뒤 늦은 응답이 도착해도 성공으로 전환되지 않음 |

Ubuntu 시험은 빈 OS의 APT 준비 단계에만 네트워크를 사용했다. 검증 도구와 모의 전달 폴더를 입력한 시험 컨테이너는 외부 네트워크와 호스트 마운트 없이 일반 사용자로 실행했다. 해당 결과는 **설치 전 수령 검사**만 입증한다. 서버 설치나 실장비 수업 검증 결과로 집계하지 않는다.

[데스크톱](assets/intake52/verify-1366.png)과 [모바일 너비](assets/intake52/verify-320.png)의 검증 화면에서 상단 메뉴를 사용해 검사 단계로 이동할 수 있다. 320·375·768·1024·1366px와 두 테마 조합에서 설치·갱신을 전환해도 상단 3개 메뉴의 경계와 위치가 유지됐다. Enter로 이동 시 해당 영역으로 초점이 옮겨졌다.

## 판단 기준

1. 기존 [설치 ZIP 지문](assets/compact52/delivery.sha256)과 [갱신 ZIP 지문](assets/update52/packaging.json)을 저장소에서 확인했다. 전달 폴더에서 읽어 신뢰한 값은 없다. [원본 목록](../../scripts/portal_intake/delivery.json)은 7개 파일의 전체 지문과 8 MiB 구간 지문 87개를 포함한다.
2. CLI와 브라우저가 동일한 고정 목록을 사용한다. 일치 여부를 확인할 때는 외부 지문, 용도 문자열과 서명이 필요하다. 브라우저는 선택한 파일의 모든 구간을 대조한다. CLI는 전체 지문, 전달받은 공개키와 목록 원본, 파일 및 폴더 구조까지 대조한다.
3. CLI는 복사 과정에서 손상, 읽기·쓰기 실패나 원본 변경이 발생하면 새 보관 폴더를 공개하지 않는다. 복사한 ZIP과 증빙을 다시 확인하며 기존 폴더를 대체하지 않는다. 별도 확인 기록은 서명된 증명서로 사용할 수 없다.
4. [고지 자료 대조](assets/intake52/notices.json)에서 설치본의 바깥 및 내부 ZIP에 들어 있는 검토·고지 자료 12개를 대조했다. 갱신본의 두 서버 원본도 세 기종의 각 설치본과 일치했다. 6종의 검토 항목 합집합 43건 중 공통 항목은 29건이다. 별도 고지 모음은 설치본의 원문을 유지하며 발행자 서명, 완전한 SBOM 또는 재배포 승인을 대신하지 않는다.

## 다시 시험하기

[회귀 결과 212건](assets/intake52/regression.txt)에는 [단일 파일 수령 시험](../../tests/unit/test_portal_intake.py)과 [고지 자료 시험](../../tests/unit/test_portal_intake_notices.py), 종전 수령 도구·서명 검사·서버 설치와 갱신 관련 회귀 시험이 포함된다. 전체 매체가 없으면 일부 시험은 건너뛸 수 있다. 이전 회귀 시험 수와 합산하지 않는다.

저장소 루트의 Bash에서 Python 3.12 시험 환경으로 실행한다. [수령 도구 제작](../operations/server-intake.md)을 마치고 원본 매체와 검증 도구를 함께 준비한다. 기존 서명 키나 학생 계정은 사용하지 않는다.

```bash
python3.12 -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_{portal_intake,portal_intake_notices,institution_receiving,build_delivery_signature,delivery_signature_cli,server_delivery,menu_release,portal_ops_update,portal_menu_guide}.py
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Intake-R10.49.52"
trial="$(mktemp -d)"
digest=1797ab5ead7614afab92b9149d995d4e62a4bc35d9dbf0dfdf6052e5c742991b
python3.12 -ISB tests/isolated/check_portal_intake_cli.py \
  --media "$media" --kit "$kit/Autograde-Intake-R10.49.52.zip" \
  --sha256 "$digest" --output "$trial/cli.json"
python3.12 -IB tests/isolated/check_portal_intake.py \
  --media "$media" --manifest "$kit/delivery.json" --html "$kit/VERIFY.html" \
  --output "$trial/browser"
```

[CLI 실행기](../../tests/isolated/check_portal_intake_cli.py)는 실제 도구 ZIP의 지문을 확인하고 그 안의 명령 파일을 실행한다. [화면 실행기](../../tests/isolated/check_portal_intake.py)는 Chrome과 Playwright를 사용한다. [Ubuntu 실행기](../../tests/isolated/check_portal_intake_ubuntu.py)는 고정된 Ubuntu 이미지가 있는 로컬 Docker 시험 장비에서 실행한다.

```bash
for arch in arm64 amd64
do
  python3.12 -ISB tests/isolated/check_portal_intake_ubuntu.py \
    --media "$media" --kit "$kit" --arch "$arch" --output "$trial/ubuntu-$arch.json" || break
done
```

**남은 확인**은 기관이 승인한 실제 발행 키와 신뢰 경로, 재배포 권리 검토, 기관 실장비와 네트워크에서의 검수다. [상용화 점검표](../operations/commercial-readiness.md)에서 관리한다.
