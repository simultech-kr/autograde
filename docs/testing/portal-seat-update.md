# 기존 수업을 유지한 포털 갱신과 복귀

[전산 담당자 절차](../operations/portal-seat-update.md) · [표준판](assets/seat149/standard.json) · [Google 연동판](assets/seat149/google.json) · [안내서 검사](assets/seat149/guide.json) · [회귀시험](assets/seat149/tests.txt) · [후속 Ubuntu 갱신 중단·복구 시험](ubuntu-seat-update.md)

2026년 12월 29일, Apple Silicon Mac에서 기존 기관용 `f4ae05bfd427`을 새로 설치해 합성 수업을 만들었습니다. 같은 장비에서 `2dd0e0b5835f`로 갱신하고 재제출을 받은 뒤, 직전 프로그램으로 복귀했습니다. 두 판에서 각각 세 차례 기동해 HTTPS와 내부 경로를 확인했습니다. 새 제출물까지 유지됐습니다.

## 무엇을 확인했나

| 항목 | 관찰 결과 |
| --- | --- |
| 두 버전·두 설치판 구분 | ZIP 4개의 설치 목록 각 477개와 서버 패키지를 확인했습니다. 변경은 입력 10개와 새 Python wheel입니다. 다른 판의 ZIP, 변경된 파일, 승인되지 않은 전환 방향을 거부했습니다. |
| 기존 수업 | MFA 등록, 교수자에게 분반 권한 부여, 학생 두 명 활성화, Python 과제, 학생별 PDF, 공개 성적, 비공개 열, 보고서 템플릿을 준비했습니다. |
| 백업 | 실행 중 읽기 전용 갱신 계획을 확인했습니다. 중지 후 오래된 백업을 거부하고 최신 백업으로 복원 연습을 수행했습니다. 갱신·복귀 각각 백업을 두 차례 대조하고 기동 전 새 백업의 복원도 연습했습니다. |
| 수업과 설정 | 전환 전후 설정과 수업 데이터 파일의 지문을 비교했습니다. 갱신 44개, 복귀 47개가 일치했습니다. SQLite 공유 메모리는 비교에서 제외했습니다. 활성 Nginx 설정은 그대로 유지됐습니다. |
| 학생 A | 100점 답안을 먼저 제출하고 갱신 후 60점 답안을 제출했습니다. 복귀 후에도 최신 60점, 이전 최고 100점이었습니다. |
| 학생 B | 60점에서 100점으로 재제출했습니다. 복귀 후에도 최신 100점, 이전 최고 60점이었습니다. |
| 공개 범위 | 각 판에서 본인 코드 12회 다운로드 후 원본과 대조하고 다른 학생의 코드 요청 8회가 차단됨을 확인했습니다. 학생 A의 개인 PDF, 본인 성적, 교수자 비공개 열과 타인 성적의 비노출도 확인했습니다. |
| 보고서와 연구 동의 | 보고서 두 버전을 읽고 최초 제출과 100점 결과를 가리키는 연결이 유지되는지 확인했습니다. 동의 후 철회한 두 사건과 연구 활용 불가 상태가 일치했습니다. |
| 학기 정산 | 갱신 후와 복귀 후에 각각 최신·최고점 정책으로 CSV와 학생별 코드 ZIP을 받아 접수번호와 원본까지 대조했습니다. |
| 로그인 | 직전 학생 웹 로그인 쿠키로 재시작 후 인증을 이어갈 수 없었습니다. 이미 열린 구형 탭의 내용을 없애려면 갱신 전에 창을 닫아야 합니다. IDE와 교수자 인증의 일괄 폐기는 시험하지 않았습니다. |

[초기 표준판 시험](assets/seat149/first-standard.json) 이후 기동 중 계획 조회, 기동 전 새 백업의 복원 연습과 이전 로그인 확인을 추가해 두 판 모두 재검증했습니다. 기존 `material_objects`는 공통 콘텐츠 수입니다. 학생별 PDF 두 개가 있는 반에서도 이 값은 0입니다. 갱신 도구가 백업의 학생별 자료와 시험지 파일 수를 분리해 보여 줍니다. 이 반에서는 `individual_material_files=2`, `exam_paper_files=0`입니다.

회귀시험 **646건**이 통과했습니다. 그중 중단 복구는 합성 설치에서 단계별로 프로세스를 중단하고 후속 실행이 직전 프로그램 복원과 확정된 변경 유지를 구분하는지 확인한 시험입니다. 물리 전원 차단, 실제 기관망, 외부 Google 인증 및 Classroom, 다른 운영체제, 임의 버전의 이전과 상용 서명은 별도 검증 대상입니다. 새 Nginx 정책을 적용했을 때의 [60석 모의 시험](installed-shared-seat.md#같은-네트워크의-60석)과 기존 설정을 유지한 이번 갱신 시험은 구분해야 합니다.

## 기록만 대조

저장소 루트에서 실행합니다. 마지막 세 줄에는 개발 장비에서 보관한 기존 배포 파일이 필요합니다. 갱신 프로그램의 SHA-256은 `271beab84897cd3258f6d650374d7ebb79a1925389599943cf4cb6347b01a73f`입니다.

```sh
set -eu
proof="$PWD/docs/testing/assets/seat149"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
media=$(cd ../output && pwd)
kit="$media/Autograde-Portal-Update-2dd0e0b5835f"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_seat_update.py --check --output "$kit"
```

전달 폴더가 없는 별도 개발 장비에서 동일한 도구와 안내서를 재생성할 때만 비어 있는 새 이름으로 `--output`을 지정하고 `--check`를 생략합니다. 양쪽 서버와 배포 ZIP은 실행하거나 수정하지 않습니다.

## 안내서만 검사

위의 `media`와 `kit`을 설정한 상태에서 실행합니다. JavaScript와 외부 요청을 차단한 Chrome에서 [밝은 화면](assets/seat149/light-1366.png)과 [어두운 화면](assets/seat149/dark-390.png)을 포함해 32개 배치, 인쇄, 16개 키보드 링크와 명령 12개를 확인합니다. 경로에 공백이 있을 때의 명령 인수 전달은 별도 단위시험에서 검증했습니다.

```sh
PY="$PWD/.cache/asgi-acceptance/bin/python"
"$PY" -IB tests/isolated/check_seat_guide.py --guide "$kit/START.html" \
  --tool "$kit/Autograde-Update-2dd0e0b5835f.pyz" \
  --updater-sha256 271beab84897cd3258f6d650374d7ebb79a1925389599943cf4cb6347b01a73f
```

## 합성 수업 재시험

일반 사용자로 실행합니다. 시험 전용 Mac에 네 설치 ZIP, 각 판의 오프라인 wheels와 npm 캐시, [설치 시험 도구와 고정된 채점 이미지](installed-shared-seat.md#재시험)가 필요합니다. 시험 도구는 기존 설치 경로를 인수로 받지 않습니다. 사용 중인 수업 서버에서 실행하지 마세요.

```sh
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  testdir=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  "$PY" -IB tests/isolated/check_seat_update.py \
    --updater "$kit/Autograde-Update-2dd0e0b5835f.pyz" \
    --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" \
    --output "$testdir/test"
  cat "$testdir/test/summary.json"
done
```

[정리 기록](assets/seat149/retired.json)의 4,958,492,256바이트는 시험별 사본과 중간 프로그램의 누적 논리 크기입니다. 동시에 사용한 디스크 크기와 다릅니다. Docker가 잡고 있던 네 경로에는 빈 디렉터리 16개만 남았습니다. 이전 집계 항목을 조사하느라 중지했던 설치 사본도 두 판이 통과한 뒤 별도로 원본·종료·점유·파일 변경 여부를 대조하고 정리했습니다. 실제 운영자의 직전 실행 환경과 백업은 자동 정리 대상에 포함하지 않습니다.
