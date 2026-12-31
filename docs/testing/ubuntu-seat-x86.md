# Ubuntu 24.04 x86-64 갱신과 복구 검증

[표준판 기록](assets/seat151-x86/pair/standard/summary.json) · [Google 연동판 기록](assets/seat151-x86/pair/google/summary.json) · [정리와 재실행 결과](assets/seat151-x86/reused.json) · [ARM64 시험](ubuntu-seat-update.md) · [기관 점검표](../operations/ubuntu-seat-update.md)

2026년 12월 29일, `f4ae05bfd427`에서 `2dd0e0b5835f`로 같은 서버를 갱신하고 재제출한 뒤 프로그램을 복귀했습니다. 표준판과 Google 연동판에 각각 별도 가상 서버를 사용했습니다. 두 판 모두 전환 중단 후 이전 실행 환경과 수업 데이터를 복구했습니다.

| 단계 | 두 판에서 각각 확인한 결과 |
| --- | --- |
| 원본 확인 | 가상 학생 2명의 자료, 성적, 동의 상태, 보고서와 PDF를 대조했습니다. 실제 부팅 ID는 두 시험이 서로 달랐습니다. |
| 갱신과 복귀 | 백업 이후 수업 데이터가 바뀐 경우 이전 백업으로 진행할 수 없었습니다. 새 백업 복원 연습과 설치·설정 대조 후 HTTPS로 재기동했습니다. |
| 재제출 | 첫 학생은 100점에서 60점으로, 둘째는 60점에서 100점으로 변경했습니다. 최신 점수는 60점·100점, 이전 최고점은 100점·60점이었습니다. 최신·최고점 내보내기와 각 학생의 답안 두 건이 복귀 후에도 유지됐습니다. |
| 학생 구분 | 본인 코드 12회 다운로드를 원본과 대조했습니다. 다른 학생의 코드 요청 8회를 거부했고 비공개 성적 열이 보이지 않았습니다. 재기동 전의 학생 쿠키를 거부했습니다. |
| 중단 후 처리 | 소스 폴더 이동 후 시험용 전환 프로세스를 중단했습니다. 기존 실행 환경·데이터·설정을 복구한 뒤 같은 복구 절차를 반복하면 처리할 작업이 없었습니다. 보고서 버전 2건이 보존됐습니다. |
| 종료 후 정리 | 각 게스트의 채점 컨테이너 잔여 수는 0개였습니다. 표준판 238,485,276바이트, Google 연동판 238,515,990바이트의 호스트 전용 시험 파일을 정리했습니다. 같은 출력 경로에 다시 실행하자 새 시험 없이 기존 파일의 지문·수정 시각·파일 식별자가 유지됐습니다. |

위 크기는 시험에 사용한 입력·기록 등 호스트 파일의 합계입니다. 가상 디스크 사용량이나 시스템 여유 공간 증가는 포함하지 않습니다. 성공한 실행은 판별 `verified.json`과 `summary.json`만 남깁니다.

## 시험 조건과 한계

Apple Silicon에서 QEMU로 x86-64 가상 CPU 2개를 에뮬레이션했습니다. Ubuntu 24.04, Python 3.12.3, Node.js 24.18.0, 로컬 HTTPS, CPU에 맞는 채점 이미지와 작업자 2개를 사용했습니다. 네트워크 인터페이스는 `lo`만 허용했습니다. 시험 클라이언트의 대기 시간과 합성 자료의 유효 시간을 늘렸습니다. 제품의 채점 시간 제한과 배포 ZIP은 유지했습니다.

전환 동작과 데이터 보존을 검사했습니다. 실제 x86-64 장비의 처리량, 전원 차단 후 저장 장치 복구, 기관 방화벽과 인증서, 외부 Google 로그인과 Classroom 권한, 실제 공용 PC의 학생 교대는 현장에서 확인하세요. `production_approved=false`입니다.

## 기록만 대조

저장소 루트에서 일반 사용자로 실행하세요. 기록 확인에는 검토 당시의 두 버전 설치 원본, 갱신 도구, CPU별 오프라인 확인 도구가 필요합니다. 가상 서버를 시작하지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/seat151-x86"
media=$(cd ../output && pwd)
check=tests/isolated/classroom_vm/check_seat_x86.py
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_current_portal_records.py
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB "$check" --media "$media" --output "$proof/pair" --verify
```

현재 시험 도구에서 달라진 정리 코드는 [기존 지문 대조](first-start.md#기록만-대조)를 위해 임시 경로에서만 되돌립니다. 판별 기록은 부팅 식별자와 게스트 보고서·콘솔·입력 파일의 지문을 보관합니다. 종료된 VM의 콘솔 원문은 정리되므로 기록 대조에서 다시 읽는 대상은 보관한 결과와 원본입니다.

## 변경 후 재시험

검증팀이 준비한 전용 amd64 빌더와 Linux용 Node 원본이 있는 Mac에서만 진행합니다. 위의 `media`와 `check`를 설정한 뒤 시험 전용 경로를 한 번 정합니다. 고객 서버와 같은 경로를 사용하지 마세요.

```bash
umask 077
run=$(mktemp -d "$PWD/build/seat-x86.XXXXXXXX")
python3.12 -ISB "$check" --media "$media" --output "$run/pair" \
  --work "$PWD/build/fresh80-amd/builder3" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz"
```

같은 `run` 경로에 재실행할 때는 마지막 명령만 사용하세요. 표준판의 검증과 정리가 끝나야 Google 연동판이 시작됩니다. 기존 결과가 불완전하거나 입력이 다르면 남은 사본을 보존하고 중단합니다. 별도 재시험은 원인을 확인한 뒤 새로 만든 전용 경로에서 진행하세요.
