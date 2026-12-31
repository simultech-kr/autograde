# Python 웹 답안 접수 확인과 복귀 시험 · R10.49.62

[전산 담당자 갱신 절차](../operations/receipt-update-62.md) · [학생 문의 대응](receipt-pressure.md#수업-중-대응) · [이전 설치본](classroom-61.md) · [검증 파일 목록](assets/receipt75/SHA256SUMS)

**결론**　Apple Silicon Mac의 격리된 모의 수업에서 두 판 모두 답안 전송 직후 응답이 끊겼을 때 한 번의 제출로 점수를 받았습니다. 이전 서버 프로그램으로 복귀한 뒤에도 3회차의 소스와 점수가 남았습니다. 이 시험은 원본 R10.49.61 기관 설치에만 적용됩니다. Git 파일럿·운영 서버에 적용하거나 학생에게 ZIP을 보내지 마세요.

## 제출한 학생이 실제로 본 결과

| 시점 | 학생 포털 | 교수자·관리자 확인 |
| --- | --- | --- |
| .61에서 두 번 제출 | 1차 60점, 2차 100점 | 접수 2건과 각 답안 보관 |
| .62에서 3차 제출 후 응답 유실 | 같은 접수 요청을 자동 조회하고 최신 60점과 이전 최고 100점을 구분 | 접수 3건. 답안 재전송 없음 |
| .61로 프로그램 복귀 | 3차 점수 60점과 이전 최고 100점 유지 | 3개 소스, 점수 내보내기, 실습 저장본 2개, 공개한 확장 1개 확인 |

Chrome 159에서 375px 어두운 화면으로 실제 Python 답안을 전송했습니다. 서버가 접수한 HTTP 202 응답을 브라우저에 전달하기 직전에 시험 도구가 차단했습니다. 포털은 같은 요청 번호로 접수 상태를 조회했습니다. 각 판에서 소스 전송 1회, 접수 조회 1회를 기록했습니다. 학생 화면과 IDE API, 교수자의 CSV와 ZIP을 대조했습니다. IDE 앱 자체의 화면 시험은 포함하지 않았습니다.

| 시험 기록 | 자동 조회 시점 | 전체 시험 소요 시간 | 인증 범위 |
| --- | ---: | ---: | --- |
| [표준판](assets/receipt75/mac-standard.json) | 2,761ms | 158.0초 | 로컬 모의 계정과 관리자·교수자 MFA |
| [Google 연동판](assets/receipt75/mac-google.json) | 2,762ms | 166.7초 | 모의 계정, 연동 구성과 로컬 경로 |

루프백 HTTPS, Next.js, Python 서버와 Docker 채점기를 함께 실행했습니다. 각 판에서 4회 기동 시마다 내부 경로 8개와 HTTPS 경로 8개를 확인했습니다. 정상 종료 4회, 백업 읽기 6회, 복귀 직전 새 백업과 복귀 후 보관 자료를 확인했습니다. 조회 시점은 한 번씩 측정한 값이며 서비스 지연 보장 기준으로 사용하지 않습니다.

## 관리자 화면

실제 설치 시험에서는 지연·거절 집계가 비어 있을 때 패널이 숨겨졌습니다. 별도 [브라우저 시험](assets/receipt75/board.json)은 갱신 ZIP에 들어 있는 서버 패키지를 사용했습니다. 지연·거절 상태를 재현하기 위해 모의 요청 수를 넣고, 새 집계 표시와 초기화 시 숨김을 확인했습니다. 320~1,366px 사이 7개 너비에서 밝은 화면과 어두운 화면을 모두 점검했습니다. 14개 화면에서 브라우저 오류와 외부 요청은 없었습니다.

[넓은 화면 1,366px](assets/receipt75/requests-1366.png) · [모바일 375px](assets/receipt75/requests-375.png)

## 어떤 파일을 확인했나

- 갱신 전용 `Autograde-Portal-Update-R10.49.62.zip`은 21,083,108바이트입니다. SHA-256은 `fb00ce12fae5086ccba31ccf1ebded7be6bb28facdcba2aa04fa37f4e675668a`입니다.
- [.61 원본에서 발견한 차이](assets/classroom74/drift.json)와 [.62 변경 목록](assets/receipt75/rebuild.json)이 같습니다. 서버 5개, 학생 웹 2개, 웹 시험 1개입니다. 두 판 모두 작업 폴더의 입력 444개, Python 패키지의 원본 286개와 내부 파일 290개를 검사했습니다. [의존성 고정 파일과 각 산출물의 지문](assets/receipt75/comparison.json)도 비교했습니다.
- [보관한 두 판의 갱신 파일로 재조립](assets/receipt75/media.json)하고 [당시 작업 폴더로 다시 빌드](assets/receipt75/rebuild.json)한 ZIP은 원본과 바이트 단위로 일치했습니다. 최종 폴더로 옮긴 후 한 번 더 빌드해 같은 결과를 받았습니다.
- Python은 [설치·백업·운영 회귀 시험 542건](assets/receipt75/regression.json), [접수·제출 내역 시험 93건](assets/receipt75/guard.json), [검증 자료 대조 6건](../../tests/unit/test_receipt_update_evidence.py)을 통과했습니다. [웹 시험 573건](assets/receipt75/web.json)도 통과했습니다. 실행 중단 후 복구는 파일 교체 단계를 모의한 시험이며 전원 차단 시험은 별도로 필요합니다.

## 검증 담당자의 재시험

저장소 루트에서 일반 계정으로 실행합니다. Mac에서 `../output`에 .61과 .62의 갱신 ZIP이 각각 같은 이름의 폴더 안에 있어야 합니다. 원본을 덮어쓰지 않고 매번 새로운 출력 위치를 만듭니다.

```sh
set -eu
umask 077
media=$(cd ../output && pwd -P)
run=$(mktemp -d /private/tmp/autograde-check62.XXXXXXXX)
python3.12 -IB scripts/check_receipt_update.py --media "$media" --output "$run/media"
(cd docs/testing/assets/receipt75 && shasum -a 256 -c SHA256SUMS)
```

당시 소스 입력, 빌드 도구와 Git 상태까지 동일할 때만 다음 명령으로 소스 재빌드를 확인합니다. 이 시험본은 기준 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3` 위의 수정 파일을 포함합니다. 커밋 번호만으로 같은 상태를 복원할 수 없습니다. [별도 보관한 Git 번들로 두 서버 재빌드](server-source-62.md)를 사용하면 당시 입력을 새 작업 폴더에 복원할 수 있습니다. 소스가 달라졌다면 이전 지문을 수정하지 말고 새 후보를 따로 만들어야 합니다.

```sh
python3.12 -IB scripts/check_receipt_update.py --from-source --media "$media" --output "$run/source"
```

다음 시험은 별도 Apple Silicon Mac의 .61 서버 설치 원본 두 개와 해당 갱신 파일, 사전 확인한 로컬 ARM64 채점 이미지, Docker, Git, Nginx, Node.js와 npm, Python 3.12 환경의 Playwright와 Chrome이 필요합니다. 모의 수업에만 사용하고 두 판을 차례로 실행하세요.

```sh
python3.12 -IB tests/isolated/check_receipt_board.py --media "$media" --output "$run/browser"
for edition in standard google
do
  python3.12 -IB tests/isolated/check_mac_receipt_release.py \
    --media "$media" --edition "$edition" --with-ide-data --output "$run/$edition"
done
```

각 결과의 `summary.json`에서 `passed`와 `scratch_removed`가 참인지 확인합니다. 실패하면 해당 실행의 폴더를 보존합니다. 이번 검증에서 시험 도구는 임시 파일 5,457,497,183바이트를 정리했습니다. 원본과 결과를 대조한 후 중간 복제본과 로그 28,363,347바이트도 정리했습니다. 누적 파일 크기이며 실제 디스크 여유 공간의 증가량과 다를 수 있습니다. [정리 범위와 예외](../operations/build-storage.md)를 확인하세요.

## 출시 전에 남은 확인

이 갱신 ZIP만으로 새 설치를 할 수 없습니다. 후속 [Ubuntu 갱신과 Mac 교체 시험](ubuntu-receipt-62.md) 및 [별도 교체 설치 도구](../operations/receipt-replacement-62.md)의 조건을 확인하세요. 실물 Ubuntu와 학교 네트워크, 외부 Google 로그인, 물리 장비 간 복원은 별도 확인이 필요합니다. [출시 점검](../operations/commercial-readiness.md)의 소스 확정, 재배포 검토, 정식 서명과 독립적인 수령 확인이 끝나기 전에는 실수업과 판매에 사용하지 않습니다.
