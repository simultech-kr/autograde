# 통합 설치본 검증 기록 · R10.49.61

[전산 담당자와 교수자 절차](../operations/classroom-61.md) · [설치 화면](assets/classroom74/install-1366.png) · [모바일 수업 준비](assets/classroom74/classroom-375.png) · [운영·검토](assets/classroom74/operate-1366.png)

**내부 모의 수업용입니다.** [원본 대조와 재조립](assets/classroom74/audit.json)은 통과했습니다. [개발 소스와의 대조](assets/classroom74/drift.json)에서는 서버 5개 파일, 학생 화면 2개와 웹 시험 1개가 달라 검사를 중단했습니다. .61 설치 원본은 유지했습니다. [제출 집중 시 대기 처리, 운영 통계, 학생 포털의 접수번호 자동 조회](receipt-pressure.md)를 포함한 [.62 갱신본은 별도로 검증했습니다](receipt-update-62.md).

## 무엇을 검사했나

| 구간 | 결과와 검증 한계 |
| --- | --- |
| [설치 파일](assets/classroom74/catalog.json) | Ubuntu 24.04 x86-64·ARM64와 Apple Silicon Mac의 표준판·Google 연동판을 한 조합씩 재조립했습니다. ZIP별 19개 파일, 전체 크기와 SHA-256, 8 MiB 단위의 지문을 수령 목록과 대조했습니다. |
| [Mac 표준판](assets/classroom74/mac-standard.json)과 [Google 연동판](assets/classroom74/mac-google.json) | 사전 등록된 ARM64 Python 채점 이미지를 사용해 설치, 기동, 복원, 재제출을 진행했습니다. 최신 60점과 이전 최고 100점을 구분했고 IDE 저장 이력, 자료와 다운로드 기록을 확인했습니다. 교수자의 운영 전용 접근은 403으로 거절됐습니다. 두 판 모두 최초 이미지 등록과 실제 Google 인증은 시험하지 않았습니다. |
| [좌석 점검](campus-61.md) | 판마다 새 설치 20석과 복원 후 40석을 한 Mac의 로컬 HTTPS에서 순차 실행했습니다. 좌석별 10개 항목을 통과했고 누락과 중복도 검출했습니다. 동시 접속 처리량과 물리 PC의 네트워크는 별도 시험 대상입니다. |
| [Ubuntu용 ZIP 4종](assets/classroom74/linux.json) | 네트워크를 끈 Debian ARM64 컨테이너에서 구성 파일과 세 지문 목록을 확인했습니다. 다른 CPU의 채점기, 누락된 PAIR.html, 크기가 같은 변조 파일을 거부하고 정상 파일로 복구한 뒤 재검사했습니다. 다른 호스트에서의 실행도 차단됐습니다. 이번 시험에서는 Ubuntu에 통합 ZIP을 설치하지 않았습니다. [Ubuntu 서버 설치와 복원 시험](ubuntu-ide-61.md)은 서버 전용 배포본을 대상으로 했습니다. |
| [수령 도구](assets/classroom74/receipt.json)와 [전달 시험](assets/classroom74/transfer.json) | 통합 6종, 서버 전용 6종, 갱신 1종의 대상 목록을 검증했습니다. Ubuntu x86-64 표준판 한 개에 일회성 시험 서명을 사용해 오프라인 브라우저와 명령줄에서 복사본을 확인했습니다. 다른 서명·목록 혼용을 거부하고 명령줄 오류 조건 21개를 확인했습니다. 정식 발행자 서명은 없습니다. |
| [시작 화면](assets/classroom74/home.json) | Chrome 오프라인, 폭 320~1600px 13종, 밝은·어두운 테마, 메뉴 3개로 78개 화면을 확인했습니다. 위쪽 메뉴 위치, 키보드와 뒤로·앞으로, 안내 9곳, ZIP 3개를 실제로 내려받은 뒤 지문을 대조했습니다. 외부 요청과 브라우저 오류는 0건입니다. 스크립트 차단 시 시작 화면 세 영역은 모두 표시됩니다. 설정 생성과 별도 안내 저장은 JavaScript를 사용합니다. |

[설치 확인](assets/classroom74/installation.png) → [교수자 안내](assets/classroom74/lesson.png) → [학생에게 전달할 파일](assets/classroom74/student.png). 설치 ZIP은 전산 담당자만 보관합니다. 학생용 저장 결과에 개인 수령 코드와 교수자용 비공개 자료를 넣지 않습니다.

## 설치본을 다시 확인하려면

아래 명령은 제작 담당자용입니다. 저장소에서 Python 3.12를 사용하며 원본 모음은 저장소와 같은 상위 폴더의 `output/`에 있다고 가정합니다. [시험 기록 지문 목록](assets/classroom74/SHA256SUMS)과 [설치본 6종 지문](assets/classroom74/listing.sha256)을 구분하세요. 지문 목록은 시험 기록을 대조하는 용도입니다. 발행자 인증은 별개입니다.

```sh
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Classroom-R10.49.61"
receiver="$media/Autograde-Receipt-R10.49.61"
python3.12 -IB scripts/check_institution_release.py --media "$media" --release 61
python3.12 -IB scripts/check_institution_release.py --media "$media" --release 61 --rebuild
```

첫 명령은 시작 화면과 11개 폴더, 기본 통합 ZIP, 수령 목록, 서버 설치본 6개와 갱신본의 서버 모듈, 검토 범위를 확인합니다. 두 번째 명령은 원본 제작 자료로 통합 6종과 수령 도구를 다시 조립해 대조합니다. 별도 제작 원본에는 `Autograde-Practice-R10.49.55`의 검증된 Linux 채점기와 `Autograde-Intake-R10.49.61`도 필요합니다. 다른 기관에 전달할 파일을 만드는 명령은 아닙니다.

```sh
python3.12 -IB scripts/check_institution_release.py --media "$media" --release 61 --compare-source
```

마지막 명령은 현재 작업 폴더의 설치 대상 소스까지 비교합니다. 일치하지 않으면 종료 코드 1과 변경 수를 반환합니다. 양쪽에 있는 서버·웹 모듈 중 경로 형식이 허용된 파일만 최대 20개 표시합니다. 이 기록의 검사 결과는 8개 차이입니다. 빌드 당시에도 커밋되지 않은 변경이 있었으므로 커밋 번호만으로 재현을 판단하면 안 됩니다.

### 조합 한 개만 만들기

기본 선택은 Ubuntu 24.04 x86-64 표준판입니다. 원본 모음의 기본 파일은 164,684,182바이트입니다. 여섯 조합을 모두 파일로 보관하면 978,056,143바이트가 필요합니다. 아래 예에서는 새 비공개 폴더에 Mac용 Google 연동판만 만듭니다. 동일 출력 위치에는 다시 쓰지 않습니다.

```sh
umask 077
work="$(mktemp -d "$PWD/build/classroom61.XXXXXXXX")"
out="$work/Autograde-Classroom-R10.49.61"
python3.12 -IB scripts/build_classroom61.py --media "$media" --catalog
python3.12 -IB scripts/build_classroom61.py --media "$media" --target macos-arm64 --edition google --output "$out"
python3.12 -IB scripts/build_classroom61.py --media "$media" --target macos-arm64 --edition google --output "$out" --check
```

`--target`은 `macos-arm64`, `ubuntu-amd64`, `ubuntu-arm64` 중 하나입니다. `--edition`은 `standard` 또는 `google`을 선택합니다. `--catalog`는 6종의 지문을 계산하며 설치 ZIP을 저장하지 않습니다. 직접 생성한 배포 파일은 자동 정리하지 않습니다.

### 구간별 재검사

```sh
python3.12 -IB scripts/build_classroom61.py --media "$media" --guides --check
python3.12 -IB scripts/build_classroom55_receipt.py prepare --release 61 --media "$media" --output "$receiver" --check
python3.12 -IB scripts/build_evaluation_start.py --media "$media" --release 61 --check
```

실행 시험은 Apple Silicon Mac의 별도 계정에서 진행했습니다. Python 3.12 시험 환경에 Playwright, Chrome, 로컬 Docker, 승인한 ARM64 채점 이미지와 사전에 확보한 검사 이미지, 서버 실행 도구가 필요합니다. 공용 서버나 실제 학생 계정은 사용하지 않습니다. 아래 절차는 기본 ZIP을 포함한 원본 폴더 구조를 전제로 합니다.

```sh
umask 077
run="$(mktemp -d /private/tmp/ag-classroom.XXXXXXXX)"
python3.12 -IB tests/isolated/check_evaluation_start.py --release 61 --media "$media" --output "$run/home"
python3.12 -IB tests/isolated/check_classroom61_transfer.py --media "$media" --kit "$kit" --receiver "$receiver" --output "$run/transfer"
image="$(docker image inspect python:3.12-slim-bookworm --format '{{.Id}}')"
python3.12 -IB tests/isolated/check_classroom61_linux.py --media "$media" --image "$image" --output "$run/linux"
python3.12 -IB tests/isolated/check_classroom61_install.py --media "$media" --edition standard --output "$run/standard"
python3.12 -IB tests/isolated/check_classroom61_install.py --media "$media" --edition google --output "$run/google"
```

## 회귀시험과 정리

[기본 회귀시험](assets/classroom74/regression.json) 443개에 설치본·증빙 일치, 수령 목록 교체 거절, 소스 불일치 처리 등 9개를 추가했습니다. 최종 14개 모듈의 452개가 모두 통과했습니다. 소스 차이를 감지해 전달을 중단하는 동작도 통과 조건입니다. 재시험은 앞선 회차와 합산하지 않습니다.

[임시 파일 정리 기준](../operations/build-storage.md)에 따라 성공한 격리 시험은 결과를 다시 확인한 뒤 전용 작업 파일을 지웠습니다. 실패했던 회차의 파일은 원인 수정과 재시험 성공 후 원본과 대조해 정리했습니다. 자동 정리 4,529,841,476바이트와 마지막 정리 363,889,656바이트를 합한 누적 파일 크기는 4,893,731,132바이트입니다. 마지막 정리 직전과 직후의 디스크 여유 공간은 각각 445,626,167,296바이트와 446,009,499,648바이트였습니다. 전체 시험 기간의 여유 공간 변화는 측정하지 않았습니다.

## 다음 승인 조건

서버 구성품 43건의 검토와 통합 채점기·IDE의 배포 조건 확인, 변경 소스 확정과 재빌드, 발행자 서명과 별도 담당자의 수령 시험이 남았습니다. 실물 Ubuntu 장비에서 채점 이미지 최초 등록부터 백업·복원까지 진행하고, 기관 교내망에서 학생 PC 교대와 실제 Google 인증을 확인하세요. 외부 전환 여부는 [출시 점검표](../operations/commercial-readiness.md)에 따라 결정합니다.
