# 공용 좌석용 Ubuntu 설치 자료 검증

대상은 `2dd0e0b5835f`입니다. [기관용 설치 절차](../operations/ubuntu-seat-intake.md) · [수령 화면](assets/seat151/receive.html) · [설치 전 점검](assets/seat151/readiness.html) · [인수 점검표](assets/seat151/handover.html)

## 검증 범위

동일 장비의 갱신·복귀와 중단 복구는 [Ubuntu x86-64 에뮬레이션 시험](ubuntu-seat-x86.md)과 [Ubuntu ARM64 가상화 시험](ubuntu-seat-update.md)에서 검증했습니다.

| 대상 | 실제 확인한 내용 |
| --- | --- |
| 원본 | [두 설치판의 시험 기록](installed-shared-seat.md)과 같은 포털·서버를 사용합니다. 같은 장비의 갱신 도구와 신규 설치 도구가 같은 소스를 지정하는지 확인했습니다. |
| [통합 시험](assets/seat151/evaluation.json) | 회귀시험 761건 통과, 누락·건너뜀 0건입니다. 표준판과 Google 연동판 각각 amd64·arm64로 발행, 서명 확인, 준비를 진행했습니다. 잘못된 발행자·CPU·판·과거 서명, 변경된 파일 등을 포함해 72건을 거부했습니다. |
| [Ubuntu x86-64](assets/seat151/linux/standard-amd64/summary.json) · [Google 연동판](assets/seat151/linux/google-amd64/summary.json) | 별도 시험 이미지에 OpenSSH를 준비한 후 네트워크와 호스트 마운트를 차단했습니다. 일반 계정으로 수령하고 합성 설치에 실제 Python 배포 패키지를 오프라인 설치했습니다. 원본 477개와 설치 대상 파일 306개를 대조하고 각각을 변경하면 거부하는지 확인했습니다. 변경을 되돌린 뒤 다시 통과했습니다. |
| [ARM64](assets/seat151/delivery/standard-arm64/summary.json) · [Google 연동판](assets/seat151/delivery/google-arm64/summary.json) | Mac ARM64에서 설치 준비와 합성 설치 기록 대조를 진행했습니다. Ubuntu ARM64 서버의 실제 갱신·재제출 검증은 [별도 시험](ubuntu-seat-update.md)에 기록했습니다. |
| [수령 및 시작 안내](assets/seat151/pages/summary.json) | Chrome에서 화면 6종, 7개 너비, 밝은 테마와 어두운 테마까지 84개 조합을 확인했습니다. 명령 복사 권한이 거부되면 직접 복사할 수 있습니다. |
| [장비 점검](assets/seat151/education/readiness/summary.json) · [인수 점검](assets/seat151/education/handover/summary.json) | 각각 5개 너비와 2개 테마에서 외부 요청이 없었습니다. 인수 화면 자체의 입력 시험에는 표준판 ARM64 수령 도구의 출력과 나머지 세 조합의 모의 기록을 사용했습니다. 잘못된 입력 23건과 파일 변경 2건을 거부했습니다. 인쇄와 클립보드는 모의 동작으로 검사했습니다. |
| [기존 설치판](assets/seat151/previous-catalog.json) | `f199b2ad85c3` 수령 도구, 기존 설치·교체 검증 자료를 다시 읽어 결과가 일치했습니다. 기존 전달 자료를 재발행하지 않았습니다. |

화면 예시 · [수령 PC](assets/seat151/pages/receive-1366.png) · [수령 모바일](assets/seat151/pages/receive-375.png) · [장비 점검 오류](assets/seat151/education/readiness/issues-375.png) · [인수 PC](assets/seat151/education/pages/field-1366.png) · [인수 모바일](assets/seat151/education/pages/field-375.png)

시험용 서명과 모의 계정을 사용했습니다. 기관의 실제 서명 발행·외부 Google 인증·실물 서버의 신규 설치·좌석 교대는 별도 인수 항목입니다. `production_approved=false`입니다.

## 기록만 대조

저장소 루트에서 검토 당시 매체와 소스를 사용합니다. 다음은 서명 발행, 설치용 ZIP 생성, 서버 기동 없이 대조합니다. `--check`는 미완료 항목을 생성하지 않습니다.

```bash
set -euo pipefail
umask 077
media=../output
r=2dd0e0b5835f
catalog="$media/Autograde-Ubuntu-Intake-$r"
proof=docs/testing/assets/seat151
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_current_portal_records.py
(cd "$media" && shasum -a 256 -c -) < "$proof/media.sha256"
python3.12 -ISB scripts/build_seat_intake.py --media "$media" --check | cmp "$proof/prepared.json" -
python3.12 -ISB tests/isolated/check_guided_records.py --release "$r" --media "$media" \
  --catalog "$catalog" --records "$proof" | cmp "$proof/evaluation.json" -
```

당시 도구의 소스는 [정리 기능 변경 목록](assets/seat152/previous.diff)과 [이전 변경 목록](assets/seat151/previous.diff)을 임시 폴더에 역으로 적용해 [당시 지문](assets/seat151/source.sha256)과 [이전 지문](assets/seat151/previous.sha256)을 순서대로 확인합니다. 위 명령은 기존 설치 자료나 원래 작업 폴더를 수정하지 않습니다. [새 기록 확인 절차](first-start.md#기록만-대조)도 참고하세요.

## 공급사 준비

이미 수령 자료가 있으면 위 기록 대조부터 진행합니다. 처음 준비하려면 `$media` 아래 `Autograde-Portal-Review-2dd0e0b5835f/candidate`와 `Autograde-Ubuntu-Check-08ca712571a0`의 두 CPU용 원본이 필요합니다. 설치에 쓰는 채점기와 의존성 두 항목만 지문을 대조해 사용합니다. 새 운영 도구와 수령 자료는 검토한 버전에만 연결됩니다.

```bash
python3.12 -ISB scripts/build_seat_intake.py --media "$media"
```

기존 항목은 다시 대조하고 빠진 단계만 생성합니다. 이미 있는 파일이 다르거나 카탈로그 일부가 손상된 경우 해당 경로를 보존하고 중단합니다. 정상 결과 [prepared.json](assets/seat151/prepared.json)에서 `orders_created=0`을 확인하세요. 네 종류의 설치 ZIP을 디스크에 미리 쌓지 않습니다.

기관에 별도 경로로 전달할 수령 폴더의 `SHA256SUMS` 지문은 `78585269390fead1eedfb9d0991b1ee2598e33fc7554917f06216d794445d39a`입니다. 발행 담당자가 `$catalog/delivery.json`을 확인하고 평가용 네임스페이스 `autograde-evaluation-v1@simultech-kr`로 서명해야 합니다. 승인한 자료가 있는 경우에만 아래 예시로 주문한 한 조합을 발행하세요. 발행자의 개인키와 시험 서명은 사용 기관에 전달하지 않습니다.

```bash
read -r -p "확인된 발행자 공개키 지문 " fingerprint
python3.12 -ISB scripts/build_guided_delivery.py issue --release "$r" --media "$media" \
  --catalog "$catalog" --edition standard --arch amd64 --directory ../output/order-new \
  --signature ../approved/delivery.json.sig --public-key ../approved/publisher.pub \
  --fingerprint "$fingerprint"
```

## 변경 후 재검증

Mac ARM64 검증 환경에서 변경한 단계만 새 경로로 실행합니다. 위 `media`, `r`, `catalog`를 사용합니다. Linux 수령 시험은 전용 amd64 빌더를 사용합니다. 시험용 서명과 전용 이미지, 성공한 주문 사본은 검증 후 정리됩니다.

```bash
run=$(mktemp -d "$PWD/build/seat-receive.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_guided_units.py --media "$media" --release "$r" --output "$run/tests"
"$py" -IB tests/isolated/check_guided_pages.py --media "$media" --catalog "$catalog" --release "$r" --output "$run/pages"
"$py" -IB tests/isolated/check_course_review.py --release "$r" --catalog "$media/Autograde-Ubuntu-Delivery-$r" \
  --page "$media/Autograde-Ubuntu-Readiness-$r.html" --output "$run/readiness"
"$py" -IB tests/isolated/check_board_handover.py --release "$r" --media "$media" --catalog "$catalog" \
  --page "$media/Autograde-Ubuntu-Handover-$r.html" --output "$run/handover" --pages "$run/handovers"
python3.12 -ISB tests/isolated/check_guided_delivery.py --media "$media" --catalog "$catalog" \
  --release "$r" --output "$run/delivery"
python3.12 -ISB tests/isolated/check_guided_linux.py --media "$media" --catalog "$catalog" \
  --work build/fresh80-amd/builder3 --release "$r" --output "$run/linux"
python3.12 -ISB tests/isolated/check_guided_records.py --media "$media" --catalog "$catalog" \
  --release "$r" --records "$run"
```

수령 회귀시험의 `tests` 폴더에 실패 표식만 있는 경우 같은 명령과 경로로 재시도합니다. 매체, 판, 시험 목록과 이전 사본이 일치할 때만 재시험과 [성공 후 정리](../operations/build-storage.md#ubuntu-수령-시험)를 허용합니다.
