# 기관 설치판 성적표 복원 검증

**2026년 12월 30일 · `abc69d6ee0b9` · 기관 검토용**

[설치와 복귀](../operations/gradebook-install.md) · [성적표 사용법](../operations/course-gradebook.md#이전-공개본으로-되돌리기) · [이전 개발본의 화면 검사](gradebook-recovery.md)

Apple Silicon Mac에서 두 설치판을 각각 새로 설치하고, 직전 판에서 각각 갱신했습니다. 같은 장비의 서로 다른 설치 경로를 사용했습니다. 실제 배포 서버와 학생 계정에는 접근하지 않았습니다. 소스 식별자는 검토용 Git 묶음에 속하며 원격 브랜치에 공개된 커밋을 뜻하지 않습니다.

| 경로 | 표준판 | Google 연동판 | 확인한 내용 |
| --- | --- | --- | --- |
| 새 설치 → 다른 경로에 백업 복원 → 재시작 | [통과](assets/grade175/replace-standard.json) | [통과](assets/grade175/replace-google.json) | 공개 이력 2건과 비공개 초안 1건의 SQLite 세 테이블 전 행 대조. 복원 뒤 교수자가 다시 확인해 3차 공개 |
| `6927bcf50145` → 갱신 → 재제출 → 직전 판 복귀 | [통과](assets/grade175/upgrade-standard.json) | [통과](assets/grade175/upgrade-google.json) | 이전 수업 자료 보존. 오래된 백업과 미처리 초안이 있는 복귀 거부. 재공개 후 복귀하고 4건의 접수·제출물 재확인 |

새 판 소스로도 교수자 Chrome 시험을 다시 진행했습니다. 엑셀 표지 오류 후 시트 선택, 공개 중지, 복원 초안, 학생 미공개 확인과 재공개가 통과했습니다. [모바일](assets/grade174/browser/review-390.png)·[PC](assets/grade174/browser/review-1366.png) 이미지와 [검사 결과](assets/grade174/browser/check.json)가 직전 시험과 바이트 단위로 같아 새 사본은 남기지 않았습니다.

두 시험 모두 Nginx, 로컬 HTTPS, Next.js, ASGI, SQLite와 격리된 채점 작업자 2개를 사용했습니다. 교수자·학생 HTTP 요청, 과제 다운로드와 제출, 학생별 조회, 개인 자료와 보고서 2개 버전을 확인했습니다. 합성 학생의 재제출 점수는 각각 60점과 100점, 이전 최고점은 100점과 60점입니다. 최신·최고 제출물 각각의 내보내기와 연결 해제된 IDE의 접근 거부도 확인했습니다.

성적표는 자동채점과 따로 확인했습니다. 처음에는 학생 본인의 중간고사 값과 확인 문구만, 2차에는 각각 `95.0%`와 `87.5%`만 보였습니다. 복원 초안을 저장한 뒤에도 학생에게 2차 공개본이 유지됐습니다. 교수자가 3차로 공개한 뒤에는 첫 공개 항목만 보였고 다른 학생의 값과 비공개 메모는 제외됐습니다. 갱신 시험에서는 초안이 있을 때 유효한 백업을 사용해도 `rollback-plan`과 `rollback`이 모두 `UPD-GRADEBOOK-DRAFT`를 반환하고 데이터와 설치 정보가 유지됐습니다.

## 기록과 배포 파일 대조

`abc69d6ee0b9`의 소스 목록과 배포 파일은 당시 지문으로 대조합니다. 현재 작업 폴더에서 달라진 서버 파일 4개는 [수업 준비 점검판](course-submission-readiness.md)의 지문으로 따로 확인합니다.

저장소 루트에서 실행합니다. 아래 명령은 서버를 띄우거나 설치 파일을 재생성하지 않습니다. 배포 파일이 다른 디렉터리에 있다면 `media`만 그 절대 경로로 바꾸세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade175"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_gradebook_baseline.py
python3.12 -ISB tests/isolated/check_gradebook_records.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_gradebook_baseline.py --media "$media"
python3.12 -ISB tests/isolated/check_gradebook_records.py --media "$media"
```

설치 매체가 없으면 `media=` 직전까지만 실행합니다. `reviewed_installations=4`와 `passed=true`를 확인하세요. 매체까지 대조하면 `media_checked=true`입니다. `live_install=false`는 이 명령이 새 설치를 하지 않았다는 뜻입니다. `production_approved=false`는 운영 출하 승인이 남았다는 뜻입니다. 파일을 변경했다면 과거 기록의 지문을 바꾸지 마세요.

- [배포본 대조 결과](assets/grade175/candidate.json)에서 빌드 입력 19개와 설치 입력 482개를 확인했습니다. 직전 판과 달라진 파일은 `course_gradebook.py`, `gradebook_excel.py`, `instructor_gradebook.py`입니다. 설치 ZIP마다 서버 소스 480개와 wheel의 Python 모듈 278개를 대조했습니다.
- [회귀 시험 491건](assets/grade175/verified-tests.json)과 [갱신·기록·ZIP 시험 42건](assets/grade175/supplement.json)이 통과했습니다. 두 묶음의 시험 파일에 중복이나 건너뛴 시험은 없습니다. 설치 시험 4회와 [안내서 검사](assets/grade175/guide.json)는 이 수치에 포함하지 않았습니다.
- [작업 파일 확인](assets/grade175/cleanup.json)에서 성공한 네 번의 임시 작업 파일 4,995,931,355바이트를 정리했습니다. 논리 크기 합계로, 디스크 여유 공간 증가량은 별도로 측정하지 않았습니다. 성공한 네 경로의 빈 디렉터리 22개와 아래 두 실패 경로의 빈 디렉터리 8개는 Mac 파일 공유 경로 보호를 위해 남겼습니다.
- 표준판 첫 복원 시험은 이미 저장된 동의 이력을 최초 생성하려는 검사에서, 첫 갱신 시험은 복귀 명령의 백업 지문 인자 오류에서 중단됐습니다. 검사 코드를 고쳐 같은 설치 ZIP으로 처음부터 재시험했습니다. 실패 경로 두 곳은 해당 재시험이 성공한 뒤 소유권과 파일 목록·메타데이터가 바뀌지 않았음을 확인하고 정리했습니다. 6개 경로 모두 작업 파일은 0개입니다.

## 안내서만 검사

Mac에서 이미 준비한 검증 환경을 사용합니다. ZIP과 안내서 일치를 먼저 확인하고 Chrome에서 외부 연결과 JavaScript를 끈 채 검사합니다. Ubuntu용·Mac용 각 12개 명령의 Bash 문법, 오류별 바로가기, 키보드와 인쇄, 320~1366px 8개 폭·두 테마·두 설치판을 확인합니다. 새 스크린샷이나 서버 복사본은 만들지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Portal-Maintenance-abc69d6ee0b9"
python3.12 -ISB scripts/build_gradebook_update.py --output "$kit" --pack --check
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_gradebook_guide.py --guide "$kit"
```

갱신 도구를 처음 준비할 때만 완전히 빈 별도 상위 경로에 `--output "$kit"`으로 안내 폴더를 만든 다음 같은 명령에 `--pack`을 붙여 ZIP을 한 번 만듭니다. 기존 파일을 덮어쓰지 않습니다.

## 설치 동작이 달라진 경우

[기존 전용 장비의 캐시와 채점 이미지](portal-connection-update.md#합성-수업-재시험)를 준비합니다. 아래는 표준판의 복원 한 건입니다. 시험할 조합에 따라 `mode`를 `replace` 또는 `upgrade`로, `edition`을 `standard` 또는 `google`로 정합니다. 한 번에 한 건만 진행하세요. 설치 파일 지문이 바뀌면 이 검토판의 검사기를 그대로 사용할 수 없습니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
mode=replace
edition=standard
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
echo "$run"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_gradebook_install.py \
  --media "$media" --mode "$mode" --operator "$edition" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
cat "$run/test/summary.json"
```

`verified.json`이 기록된 뒤에 작업 파일이 정리되고, 결과는 `summary.json`에 따로 남습니다. 중단된 시험은 해당 경로를 보존한 채 원인부터 확인합니다. 다른 시험의 작업 경로나 실제 수업 서버를 정리하지 않습니다.

## 운영 전 남은 확인

Google은 모의 제공자, 시스템 서비스 기록은 모의 환경으로 확인했습니다. Ubuntu용 안내서 검사는 Mac에서 실행했습니다. 새 판의 Ubuntu ARM64·AMD64 실기, 실제 Google 계정과 기관 네트워크, 실습실 좌석 교대, 공급사 서명·기관 인수 및 행이 사라진 구판 성적표와 원본의 대조는 별도입니다. [직전 설치판의 Ubuntu 기록](assisted-delivery.md)으로 대체하지 않습니다.
