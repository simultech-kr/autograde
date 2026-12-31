# R10.49.60 설치본과 첫 수업 안내 검증

**표준판과 Google 연동판 모두 합성 수업으로 진행한 235개 시험을 통과했다.** macOS arm64에서 R10.49.59와 새 기관 평가판의 서버 wheel을 각각 독립된 가상환경에 설치했다. 실제 학생 자료와 기관 계정은 사용하지 않았다. 이 기록의 범위는 내부 검증까지다.

## 설치본에서 확인한 동작

| 한 판의 시험 | 확인 결과 |
| --- | --- |
| 버전 간 복원 1건 | .59 백업에서 실습 보고서 버전 1을 읽었다. 추가 저장과 양식 비활성화 후에는 이전 백업 사용을 중단했다. 원본을 별도 보존하고 새 백업을 원래 경로에 복원한 뒤 보고서 버전 2개와 공식 제출 접수증 1건을 다시 대조했다. |
| 복원·변경 감지 163건 | 수강 중지, 동의 철회, 성적 공개 변경, Git 버전 손상 등을 점검했다. 접수·채점 건수가 같아도 점수나 공개 기록의 차이를 감지했다. |
| 학생 포털 HTTP 39건 | 공용 좌석에서 다른 학생이 로그인하거나 로그아웃할 때 이전 요청의 성적표·자료 응답과 쿠키가 다음 사용자에게 전달되지 않는지 확인했다. |
| 운영자 HTTP 32건 | 개인 관리자 권한, 수업 보관 후 백업 경고, 준비 상태 새로고침과 작업자 부족 안내를 확인했다. 외부 서비스 응답은 모의 처리했다. |

[설치본 검사 기록](assets/field-installed60/summary.json)에서 복원 명령은 표준판 0.372초, Google 연동판 0.357초가 걸렸다. 합성 사본 1회 측정값이며 백업 전송, 서비스 재시작과 로그인 시간은 제외했다.

## 좁은 화면과 인쇄

Chrome 159에서 320~1366px의 밝은·어두운 화면을 검사했다. 운영 화면은 8개 폭에서 키보드 이동, 새로고침 후 초점, 시각과 요약 정렬을 확인했다. 375px에서는 스크립트를 끈 상태도 확인했다. 복원 보고서 10개는 오프라인에서 스크립트를 끄고 7개 폭의 열 정렬과 인쇄 모드를 확인했다.

[첫 수업 안내](../guide/first-class-60.html)는 역할 3개와 로그인 방식 2개를 조합해 96개 화면, 파일 저장 24건, 잘못된 주소 30건의 거절을 [확인했다](assets/field-installed60/report.json). 모의 초대 링크를 넣은 안내 6종은 각 A4 한 장에 인쇄됐다.

## 재현 방법과 현장 확인

[중간 빌드 정리 후 재검사](assets/field-installed60/recheck.json)에서도 .59 Mac 서버 ZIP 두 개와 .60 갱신 ZIP을 사용해 각 판의 235건이 다시 통과했다. 복원 소요 시간을 제외한 판별 결과는 첫 검사와 같았다. `scratch_removed`가 참이고 각 검사 폴더에 검증 기록과 요약만 남은 것을 확인했다. 같은 시험을 반복했으므로 건수는 합산하지 않는다. [세 기록의 SHA-256](assets/field-installed60/SHA256SUMS)으로 파일을 대조할 수 있다.

Apple Silicon Mac에서 Python 3.12와 pytest, Playwright, Chrome, uv를 준비한다. 저장소의 상위 `output` 폴더에는 `Autograde-Server-R10.49.59`의 Mac ZIP 두 개와 `Autograde-Portal-Update-R10.49.60`의 갱신 ZIP이 필요하다. 저장소 루트에서 시험용 Python 환경을 활성화한 뒤 실행한다.

```sh
set -eu
mkdir -p build
out="$(mktemp -d "$PWD/build/field-recheck.XXXXXXXX")"
python -IB tests/isolated/check_installed_field.py --media ../output --output "$out/installed"
python -IB tests/isolated/check_start_handbook.py \
  --page docs/guide/first-class-60.html --output "$out/guide"
printf '%s\n' "$out/installed/summary.json" "$out/guide/report.json"
```

갱신 ZIP과 그 안의 두 서버 원본을 [고정 지문](../../scripts/portal_update/field_release.py)으로 확인한 뒤 이번 실행의 전용 폴더에만 풀어 쓴다. 두 판이 모두 통과하면 재설치용 압축 파일, 패키지 사본, 가상환경과 합성 수업 파일을 정리한다. 이전에 만들었던 중간 빌드 폴더를 보관할 필요가 없다. 확인할 항목은 `summary.json`의 `passed`와 `scratch_removed`이다. 중단되면 `installed/work-*`를 보존한다.

[검사기](../../tests/isolated/check_installed_field.py)는 고정된 의존성을 오프라인으로 설치하고 `uv pip check`와 서버 모듈의 로딩 경로를 확인한다. 현장에서는 전체 설치·갱신, 실기기 터치·확대, 실제 Google 인증, Next.js와 프록시, 채점 컨테이너를 별도로 확인한다. [복원 절차](field-operations.md)에 따라 별도 장비에서 로그인·제출·점수 조회까지 시간을 잰다.
