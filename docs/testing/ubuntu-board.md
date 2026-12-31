# Ubuntu 24.04 수업 현황판 검증

대상은 Python 수업용 검토판 `f199b2ad85c3`입니다. [기관의 설치와 인수 절차](../operations/ubuntu-board.md)와 아래 개발팀 재검증 절차를 구분합니다. 실제 수업 명단, 고객 키, 공용 서버와 외부 Google 계정은 사용하지 않았습니다. 운영 승인 상태는 `production_approved=false`입니다.

## 기록만 대조

저장소 루트의 일반 계정에서 실행합니다. 이 절차는 기존 설치본을 실행하거나 가상 디스크를 만들지 않습니다. 파일 지문은 보관한 검증 자료의 일치 여부를 확인합니다. 발행자 신뢰와 설치 승인은 별도로 확인하세요.

```bash
set -eu
media=../output
records=docs/testing/assets/seat138
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$records/media.sha256"
python3.12 -ISB tests/isolated/check_board_ubuntu_records.py --media "$media" --records "$records"
```

검토 당시의 소스와 도구, 포털 원본 폴더, 운영 ZIP 및 수령 목록이 필요합니다. 자료가 바뀌었다면 이전 지문을 바꾸지 말고 달라진 단계부터 조사하세요. [기록 목록](assets/seat138/SHA256SUMS)과 [전달 파일 목록](assets/seat138/media.sha256)을 분리했습니다. 사용한 포털은 [제작 기록](assets/seat138/build.json)의 소스 스냅숏입니다.

## 검증 범위

| 확인 대상 | 성공 기준과 근거 |
| --- | --- |
| 수령과 설치 대조 | [회귀시험 628건](assets/seat138/tests/summary.json), 네 조합의 일회성 키 서명, 발행자·파일·설치 경로 오류 등 거부 72건. [잘못된 시험 기록 11건](assets/seat138/rejections/summary.json)도 거부 |
| 재실행과 이전 입력 검증 | [추가 시험 148건](assets/seat138/support/summary.json) 통과. 완료된 판 건너뛰기, 점유·실패·불완전한 기록 보존, 이전 58~61판 시험 보조 파일의 원래 지문 대조 |
| 설치 전 점검 | [다섯 화면 폭과 두 테마](assets/seat138/review/summary.json)에서 브라우저가 내려주는 도구와 독립 점검기의 일치 확인. 환경별 오류 표시는 모의 입력으로 확인 |
| 수령 화면과 준비 폴더 | [오프라인 화면 84개](assets/seat138/pages/summary.json)에서 수령, 명령 복사, 잘못된 선택 처리와 준비된 안내서를 확인 |
| 설치 후 현장 점검 | [열 가지 화면 조합](assets/seat138/handover/summary.json)에서 실제 표준판 ARM64 시험 도구가 만든 `installed --json`과 다른 세 조합의 모의 입력을 대조. 잘못된 입력 22개 거부, 외부 요청 0건. 인쇄 버튼 호출을 시험했으며 종이 출력은 미확인 |
| Linux 설치 파일 확인 | [표준판](assets/seat138/linux/standard-amd64/summary.json)과 [Google 연동판](assets/seat138/linux/google-amd64/summary.json)의 Ubuntu x86-64 컨테이너에서 네트워크 없이 설치한 패키지와 원본 대조. 도구 시험에서는 서비스 미기동 |
| Ubuntu ARM64 | [두 판의 신규 설치와 모의 수업](assets/seat138/arm64/update.json). Apple Silicon의 격리된 Ubuntu 가상 서버와 Node.js 26.15.1 사용. 파일명 `update.json`은 기존 시험 형식이며 운영 중 업데이트를 뜻하지 않음 |
| Ubuntu x86-64 | [표준판](assets/seat138/amd64/standard/summary.json)과 [Google 연동판](assets/seat138/amd64/google/summary.json)의 독립 가상 서버. QEMU 에뮬레이션과 Node.js 24.18.0 사용. 장비 사전 점검 16개, 설치와 모의 수업을 판별로 확인 |

**x86-64 Google 연동판 첫 설치 중단** · [초기 실행](assets/seat138/google-first.json)은 장비 점검과 의존성 설치 후 Next.js의 webpack 작업자가 `SIGSEGV`로 종료됐습니다. 설치와 수업 검증은 끝나지 않았습니다. 시험 엔진이 꺼진 뒤 [두 번의 입력 대조](assets/seat138/google-recheck-inputs.json)에서 세 실행 스크립트와 입력 TAR, Node.js 아카이브가 바이트 단위로 동일한 것을 확인했습니다. 두 번째 가상 서버에서 설치·채점·재제출·백업 대조와 종료 후 정리를 완료했습니다. 첫 실패 자료는 성공한 작업의 정리 대상에서 제외했습니다. 신호만으로 원인을 확정할 수 없습니다. 실제 x86-64 장비에서 반복 설치를 별도로 확인하세요.

과거 58판 재검사에서 배포 보조 파일 변경으로 3건이 실패했습니다. QA 도구는 검토한 입력 5개의 원래 내용만 메모리에서 복원하고 변경 전후 지문을 모두 대조합니다. 실제 배포 스크립트나 과거에 승인한 지문은 바꾸지 않았습니다. 위 148건은 수정을 적용한 뒤 다시 실행한 결과입니다.

모의 수업에서는 개인 교수자 MFA와 학생 로그인, IDE API 수락, 첫 제출과 재제출, 점수 공개를 실행합니다. 수강생 한 명의 제출 인원은 0 → 0 → 1 → 1, 재제출 인원은 0 → 0 → 0 → 1입니다. 공개 점수는 **100점 → 60점**입니다. 최신 점수 CSV는 60점, 최고점 CSV는 100점이어야 합니다. 수업 전체와 특정 과제의 집계, 로그아웃한 세션의 접근 거절, 재기동과 백업 대조까지 검사합니다. 백업 파일과 복원 전 점검은 실제 데이터 복원과 구분합니다. [40명 동시 제출 시험](board-capacity.md)은 다른 환경의 결과입니다.

**별도 검증이 필요한 항목**은 기관 발행자의 공식 서명, 실제 Google 로그인과 Classroom 권한, 기관 내부망·프록시·인증서, 실물 장비의 재부팅·좌석 교대, 별도 서버로의 복원, 이전 설치판에서의 갱신과 되돌리기입니다. 실제 장비에서 [현장 점검표](assets/seat138/handover.html)를 사용하세요.

## 공급사 발행 준비

검토한 원본에서만 실행합니다. 기본 대상이 다른 도구가 있으므로 판을 명시합니다. 기존 카탈로그는 수정하지 않습니다.

```bash
set -eu
umask 077
r=f199b2ad85c3
media=../output
catalog="$media/Autograde-Ubuntu-Intake-$r"
python3.12 -ISB scripts/build_guided_delivery.py catalog --release "$r" --media "$media" --catalog "$catalog" --check
python3.12 -ISB scripts/ubuntu_course_review.py --release "$r" --catalog "$media/Autograde-Ubuntu-Delivery-$r" \
  --verify "$media/Autograde-Ubuntu-Readiness-$r.html"
python3.12 -ISB scripts/ubuntu_handover.py --release "$r" --media "$media" --catalog "$catalog" \
  --verify "$media/Autograde-Ubuntu-Handover-$r.html"
```

통합 수령 폴더의 `SHA256SUMS` 지문은 `aa30ab58ee68ec66d0a4535b736be2b4ea4f8b02f203f8ade2990be6b041d3d8`입니다. 발행 담당자가 이 폴더의 `delivery.json` 원문에 Ed25519 서명(`autograde-evaluation-v1@simultech-kr`)을 제공해야 합니다. 단일 ZIP 목록, 이전 판 서명, 일회성 시험 키는 사용할 수 없습니다. 다음 명령은 서명과 공개키가 있을 때만 사용합니다. 전달용 폴더는 새 이름으로 지정하고 주문한 조합만 만드세요.

```bash
read -r -p "확인된 발행자 공개키 지문 " fingerprint
python3.12 -ISB scripts/build_guided_delivery.py issue --release "$r" --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory ../output/order-new \
  --signature ../approved/delivery.json.sig --public-key ../approved/publisher.pub \
  --fingerprint "$fingerprint"
```

## 변경 후 재시험

Mac ARM64 개발 장비의 검증용 Python 3.12 환경에서 위의 `media`, `r`, `catalog` 값을 사용합니다. 화면만 변경했다면 검토한 버전의 해당 HTML을 새 폴더에 만들고 해당 브라우저 시험만 실행하세요. 시험은 Chrome을 사용합니다. 수령 대조에서 사용하는 임시 서명과 키는 저장하지 않습니다.

```bash
run=$(mktemp -d "$PWD/build/board-ubuntu.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_course_review.py --release "$r" --catalog "$media/Autograde-Ubuntu-Delivery-$r" \
  --page "$media/Autograde-Ubuntu-Readiness-$r.html" --output "$run/review"
"$py" -IB tests/isolated/check_board_handover.py --media "$media" --catalog "$catalog" \
  --page "$media/Autograde-Ubuntu-Handover-$r.html" --output "$run/handover" --pages "$run/handover-pages"
```

수령 도구 변경 시 선택해서 실행합니다. Linux 시험에는 검증용 전용 빌더가 필요합니다. 설치 ZIP을 몰아서 만들지 않습니다.

```bash
"$py" -IB tests/isolated/check_guided_units.py --media "$media" --release "$r" --output "$run/tests"
"$py" -IB tests/isolated/check_guided_pages.py --media "$media" --catalog "$catalog" --release "$r" --output "$run/pages"
python3.12 -ISB tests/isolated/check_guided_delivery.py --media "$media" --catalog "$catalog" \
  --release "$r" --output "$run/delivery"
python3.12 -ISB tests/isolated/check_guided_linux.py --media "$media" --catalog "$catalog" \
  --work build/fresh80-amd/builder3 --release "$r" --output "$run/linux"
python3.12 -ISB tests/isolated/check_guided_records.py --media "$media" --catalog "$catalog" \
  --release "$r" --records "$run"
```

설치·수업 경로를 바꿨을 때만 필요한 CPU별 시험을 진행합니다. 검증된 빌더와 Node 아카이브는 원본을 유지합니다. 두 CPU 시험은 각각 앞선 실행이 종료되고 전용 디스크가 정리된 후에 진행합니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py --release "$r" --media "$media" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$run/arm64"
```

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_board_pair.py --media "$media" \
  --work build/fresh80-amd/builder3 --node build/field82/node-v24.18.0-linux-x64.tar.gz --output "$run/amd64"
```

마지막 명령은 표준판의 검증과 임시 사본 정리까지 확인한 뒤에만 Google 연동판을 시작합니다. 같은 전용 폴더에서 재실행하면 완료된 판은 대조만 합니다. 실패한 작업, 사용 중인 파일과 출처가 불명확한 폴더가 있으면 중단합니다. 재현을 위한 진단 자료는 보존하세요. [용량 관리와 실제 정리 결과](../operations/build-storage.md#ubuntu-수업-현황판-설치-시험)
