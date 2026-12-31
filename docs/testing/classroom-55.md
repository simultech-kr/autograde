# R10.49.55 서버와 Python 채점기 통합 설치 시험

[전산 담당자 설치 절차](../operations/classroom-55.md) · [교수자 계정 화면](portal-accounts.html) · [기존 수업 갱신·복귀](server-accounts-release.md) · [시험 파일 지문](assets/classroom55/SHA256SUMS)

**판정은 기관 내부 모의 수업용입니다.** 새 서버 1대에는 운영체제·CPU와 로그인 방식에 맞는 ZIP 한 개를 전달합니다. 기존 수업 서버의 데이터, 실계정, 학교 네트워크와 발행자 키를 사용하지 않았습니다. 이 시험의 채점기는 Python 3.12 표준 입출력용입니다.

## 어떤 화면이 달라졌나

![상단의 네 작업을 유지하고 왼쪽에는 장비와 설치판 선택을 배치한 서버 설치 선택 화면](assets/classroom55/flow/select-install-1366.png)

| 화면 | 검증한 내용 |
| --- | --- |
| [새 설치](assets/classroom55/flow/select-install-1366.png) · [수업 갱신](assets/classroom55/flow/select-update-390.png) | 상단 네 메뉴가 고정되고 왼쪽 선택은 신규 설치에만 적용된다. Chrome에서 실제 저장한 설치 파일 6개와 갱신·수령 파일 2개의 지문이 목록과 일치했다. |
| [장비 준비](assets/classroom55/layout/prepare-1100.png) · [서버 설치](assets/classroom55/layout/install-390.png) | 외부 ZIP 대조를 표시하기 전에는 명령 복사를 잠근다. 기존 프록시 선택은 점검·설치에만 반영된다. 클립보드 거부와 성공을 모의한 60쌍, 키보드와 이전·다음 이동을 확인했다. |
| [서버 설정](assets/classroom55/flow/setup.png) | 설치판·대상·채점기 주소를 ZIP과 대조했다. 서버 도구가 설정 12건을 읽었고 경로가 붙은 주소, 같은 접속 주소 등 잘못된 입력 42건을 거부했다. |
| [첫 수업](assets/classroom55/layout/classroom-390.png) · [역할 선택](assets/classroom55/flow/roles-1366.png) · [모바일](assets/classroom55/flow/roles-390.png) | 표준판은 포털 로그인, 연동판은 포털과 Google 로그인을 표시한다. 잘못된 IDE 주소 14건을 거부했다. 역할별 저장본 18개를 다시 열고 [학생 안내](assets/classroom55/flow/student-390.png)에 운영자용 링크가 없는지 확인했다. |
| [운영·복원](assets/classroom55/layout/operate-1100.png) | 장비 준비와 동일한 메뉴에서 이동할 수 있다. 실제 복원은 별도 설치 시험에서 확인한다. |

[설치 안내 시험](assets/classroom55/layout/guide-layout.json)은 6개 ZIP × 너비 14종 × 테마 2종 × 4단계 × 확인 전후로 총 1,344개 조합이다. 메뉴 위치 이동, 잘린 문구, 가로 넘침, 외부 요청, 콘솔 오류가 모두 0건이었다. [선택부터 안내 저장까지](assets/classroom55/flow/flow.json)는 320~1,366px에서 파일 선택 128개, 설정 96개, 역할 화면 192개를 검사했다. 메뉴 위치 이동과 외부 요청, 콘솔 오류가 0건이었다. 실제 학교의 네트워크 접속과 브라우저 권한 검사는 현장에서 진행한다.

## 장비별 시험 범위

| 대상 | 결과와 근거 |
| --- | --- |
| 3개 장비 × 2개 설치판 | [Mac에서 58건 통과](assets/classroom55/media.json). ZIP당 파일 18개를 확인했다. 누락·같은 크기의 변조·이전 판 도구·다른 CPU 채점기·심볼릭 링크·디렉터리 링크·하드 링크를 각각 거부했다. 복원 후 사용자 설정을 추가해도 통과했다. 다른 OS의 실행 요청은 거부했다. |
| Apple Silicon Mac | [표준판](assets/classroom55/mac-standard.json)과 [Google 연동판](assets/classroom55/mac-google.json) 실설치. 기존 Docker 이미지 재사용, 모의 관리자 MFA, 일반 교수자의 관리 이력 접근 거부(403), 제출·재제출 60 → 100 → 60, 이전 최고 100, 백업에서 복원, 이전 IDE 세션 거부, 판별 정상 종료 2회. 각 판의 포털 메뉴 36개와 계정 화면 30개 조합을 검사했다. |
| Ubuntu 24.04 ARM64 가상 장비 · 채점기 | [빈 Docker에서 첫 등록](assets/classroom55/grader-arm64.json). 두 판 모두 미설치를 감지했다. 표준판에서 한 번 등록 후 두 판에서 같은 이미지를 사용했다. 임시 경로 삭제, 잔여 컨테이너 0개를 확인했다. |
| Ubuntu 24.04 ARM64 가상 장비 · 전체 설치 | [별도 초기 디스크에서 두 판 검증](assets/classroom55/ubuntu-arm64.json). 각 ZIP 안의 서버·설치 도구와 채점기를 사용했다. [판별 결과](assets/classroom55/ubuntu-results.json)에서 모의 관리자 MFA, 교수자 권한 검사, 백업 복원, 이전 IDE 세션 거부, 포털·API의 60 → 100 → 60과 이전 최고 100을 확인했다. 표준판 267초, Google 연동판 271초는 합성 시험 전체 시간이다. |
| Ubuntu 24.04 x86-64 | ZIP 조립·파일 검증·설정·화면·다운로드를 확인했다. [별도 단일 파일 도구](ubuntu-practice-55.md)는 에뮬레이션에서 두 판의 모의 수업을 통과했다. x86-64 통합 ZIP을 실물 서버에 설치하는 시험은 남아 있다. |

Mac의 좌석 점검은 한 장비의 로컬 HTTPS에서 첫 기동과 복원 뒤에 각 10항목을 확인했다. Ubuntu 가상 장비에서는 브라우저 없이 HTTP 응답과 API를 대조했다. 단기 시험 인증서에 대한 외부 연결 경고가 표시됐다. 독립 PC 두 대의 [학교망 점검](../operations/seat-check-55.md)은 남아 있다. Google 연동판도 시험 계정과 로컬 설정으로 설치했다. 기관 OAuth 클라이언트, 실제 동의·취소와 Classroom 수강 정보 연결은 현장 검증 대상이다.

## 통합판에 포함된 구성물

[기관 수령 시험](receipt-55.md)에서는 이 ZIP을 열기 전에 별도 도구로 발행자 서명과 파일을 대조하고, Ubuntu에서 갱신용으로 재구성한 파일을 같은 판의 신규 설치 ZIP과 비교했다.

[설치 ZIP별 구성 목록](assets/classroom55/components.json)은 `packages`에서 설치 ZIP의 지문으로 서버 원본, 내부 파일 18개, 원본 검토 항목 ID와 채점기 CPU를 연결한다. 6개 ZIP에서 확인한 서버 검토 ID는 중복을 제거하면 43개다. 각 판에 해당하는 항목만 그 판의 목록에 있다.

`graders`에서 CPU별로 이미지 지문, Python 3.12.14, pip 25.0.1과 Debian 패키지 105개, pip 내장 라이브러리 18개를 확인할 수 있다. 압축을 푼 이미지의 실제 레이어에서 구성 목록을 다시 만들고 동봉된 고지 원문 124개와 바이트 단위로 대조했다. 이 과정에서는 이미지를 실행하지 않는다. 완전한 소프트웨어 자재 명세, 라이선스 검토, 발행자 서명과 재배포 승인은 여전히 미완료 상태다.

## 시험 재현

저장소 루트에서 새 시험 경로를 사용한다. 아래 `PIN`은 이번 내부 대조용 [배포 파일 목록](assets/classroom55/media.sha256)의 SHA-256이다. 기관 전달 시 별도 승인한 지문과 발행자 서명이 필요하다.

- `../output`에는 같은 판의 Server, Guide, Seats, Practice와 원본 갱신·수령 도구 Portal-Update, Intake가 필요하다. [조립 결과](assets/classroom55/build.json)와 [원본 재대조](assets/classroom55/compared.json)에서 각 서버 원본과 채점기, 배포 ZIP의 지문을 구분한다.
- QA 장비에 Python 3.12 테스트 가상환경, Playwright와 Chrome을 준비한다. 파일 혼입 거부 시험은 .54 Intake, Ubuntu 통합 시험은 .46 Ubuntu-Field의 검사용 휠 25개도 사용한다. 과거 판 서버나 검사용 휠은 학생용 안내와 설치 ZIP에 추가하지 않는다.
- [관련 회귀 시험 771건과 실행 명령](assets/classroom55/tests.txt)은 이번 변경에 관계된 범위다. 포털 전체 기능이나 실사용자 수용 시험을 대신하지 않는다.

```bash
set -eu
umask 077
OUT="$(cd ../output && pwd -P)"
mkdir -p "$PWD/build"
RUN="$(mktemp -d "$PWD/build/classroom55.XXXXXXXX")"
KITS="$RUN/kits"
PIN=12f7d09464f604541be1798c880be759a579e402c018f32855d5bc06921e4da8
python3.12 -ISB scripts/build_classroom55.py --media "$OUT" --output "$KITS" --with-update
python3.12 -ISB scripts/build_classroom55.py --media "$OUT" --output "$KITS" --with-update --check
test "$(shasum -a 256 "$KITS/SHA256SUMS" | cut -d' ' -f1)" = "$PIN"
(cd "$KITS" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/check_classroom55_components.py \
  --media "$OUT" --kits "$KITS" --sha256 "$PIN" > "$RUN/components.json"
cmp docs/testing/assets/classroom55/components.json "$RUN/components.json"
python3.12 -ISB tests/isolated/check_classroom55_media.py \
  --media "$OUT" --kits "$KITS" --sha256 "$PIN" --output "$RUN/files"
python3.12 -IB tests/isolated/check_classroom55_guide.py --kits "$KITS" --output "$RUN/layout"
python3.12 -IB tests/isolated/check_classroom55_flow.py \
  --media "$OUT" --kits "$KITS" --sha256 "$PIN" --output "$RUN/flow"
```

Mac 실설치는 전용 시험 계정으로 한다. 로컬 Docker에 해당 ARM64 채점기가 이미 있는 상태에서 진행한다. 준비와 첫 등록은 [설치 절차](../operations/classroom-55.md)를 참고한다.

```bash
for ed in standard google; do
  name="Autograde-Classroom-R10.49.55-$ed-macos-arm64.zip"
  digest="$(awk -v file="$name" '$2 == file {print $1}' "$KITS/SHA256SUMS")"
  python3.12 -IB tests/isolated/check_classroom55_install.py \
    --kit "$KITS/$name" --sha256 "$digest" --edition "$ed" --output "$RUN/mac-$ed"
done
```

Ubuntu ARM64 시험은 Apple Silicon에서 [가상 장비 준비 조건](../../tests/isolated/classroom_vm/practice/PRACTICE55.md)을 갖추고 진행한다. `ARM_NODE`에 Linux ARM64용 Node 26.15.1 원본 경로를 설정한다. 게스트는 준비된 디스크 사본을 사용한다. 시험 중 외부 네트워크와 호스트의 Docker 소켓은 연결하지 않는다.

```bash
P="$PWD/tests/isolated/classroom_vm/practice"
python3.12 -ISB "$P/prepare.py" arm64 "$RUN/base" --node "$ARM_NODE"
for mode in deploy55 classroom55_full; do
  args=(--kits "$KITS" --sha256 "$PIN" --work "$RUN/base" --output "$RUN/$mode")
  if [ "$mode" = classroom55_full ]; then args+=(--media "$OUT"); fi
  python3.12 -ISB "$P/$mode.py" "${args[@]}"
  python3.12 -ISB "$P/$mode.py" "${args[@]}" --verify
done
```

검증용 원본 로그와 복원 자료는 시험 경로에만 보관한다. 배포본의 합격 여부는 [원본 서버 구성 검토](../operations/server-sources-55.md)와 별도로 통합판의 구성·재배포 검토, 발행자 서명, 실장비 인수로 판단한다.
