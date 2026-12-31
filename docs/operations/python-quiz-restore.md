# Python 수업 복원과 재제출 · R10.49.45

**기관의 신규 설치 평가용입니다.** 교수자 시연은 [5분 수업과 학생용 Python 실습](python-streak-class-45.md)에서 시작합니다. 전산 담당자와 함께 장애 복구를 보려면 아래 순서를 이어서 진행하세요. [Ubuntu 동시 제출 시험](python-ubuntu-field-1049-45.md)과 [x86-64 채점·복원 시험](python-quiz-amd64.md)은 별도로 기록했습니다. 이전 설치를 덮어쓰거나 .44 백업을 .45에 직접 복원하지 마세요.

## 교수자에게 보여 줄 두 장면

1. 70점 이상 최장 연속 통과 과제에서 첫 제출이 60점입니다. 학생이 코드를 고치다가 저장한 뒤 수업 서버를 백업합니다. 복구 후 학생은 다시 로그인해 본인 저장본으로 이어서 작성합니다. 재제출하면 최신 100점, 이전 최고 60점, 교수자 화면에는 코드 차이와 40점 상승이 표시됩니다. 미제출 두 명의 CSV 점수는 빈칸입니다.
2. 복구 뒤에 더 낮은 점수를 받으면 어떻게 되는지도 확인했습니다. 별도 모의 수업에서 60점, 100점까지 제출한 후 서버를 새로 설치해 복원했습니다. 다음 제출은 60점이고 이전 최고는 100점으로 유지됩니다. 교수자는 MFA로 다시 로그인했습니다.

첫 장면은 설치한 Python 패키지에서 Chrome과 Docker로 검증했고, 두 번째는 macOS에서 Nginx, HTTPS, Next.js, API와 채점기를 함께 구동했습니다. 두 장면 모두 로컬의 임시 수업과 모의 학생을 사용했습니다. 상세 시험 기록은 아래에서 확인할 수 있습니다.

| 검증 | 표준판 | Google 연동판 |
|---|---|---|
| 저장본·공식 제출 복구, 이전 세션 거부, 다른 학생 접근 차단, 재제출 | [수업 결과](evidence/python-quiz-restore/standard-classroom.json) | [수업 결과](evidence/python-quiz-restore/google-classroom.json) |
| 같은 경로의 새 설치, 복원, MFA, 성적표와 재제출 | [설치 결과](evidence/python-quiz-restore/standard-installation.json) | [설치 결과](evidence/python-quiz-restore/google-installation.json) |
| 오프라인 점검표와 잘못된 입력 27종 | [브라우저 결과](evidence/python-quiz-restore/standard-console.json) | [브라우저 결과](evidence/python-quiz-restore/google-console.json) |

### 수업을 보관할 때

수업 보관은 학생별 자료를 파기하는 작업입니다. 시험에서 보관 후 SQL 조회에 나타나지 않는 제출 ID가 SQLite의 사용하지 않는 공간에 남아 새 백업에도 복사되는 경우를 재현했습니다. .45에서는 수업 보관과 삭제 시 주 데이터베이스와 별도 루브릭 데이터베이스를 다시 작성한 뒤 이전 변경 로그를 정리합니다. 디스크 여유와 다른 수업의 쓰기 중단 가능성을 고려해 수업이 없는 시간에 진행하세요. 작업이 실패하면 정리 대기 상태에서 재시도하며 백업은 차단됩니다.

두 설치판에서 보관 전후의 DB 파일과 새 백업을 읽어 모의 학생의 제출 ID가 사라졌는지 확인했습니다. [기본 DB와 루브릭 DB 검사](evidence/python-quiz-restore/installed-markers.json)와 [추가 시험](../../tests/unit/test_erasure_compaction.py)에서는 정리 차단, 재시도와 다른 수업 데이터 보존도 검증했습니다. **이미 복사한 백업·내보낸 파일은 별도로 관리**하세요. 파일시스템과 저장장치 전체에서 복구할 수 없도록 지우는 기능은 제공하지 않습니다.

## 전산 담당자에게 전달할 파일

저장소와 나란히 있는 `output`에서 **Autograde-Python-Setup-R10.49.45.zip**을 사용하세요. SHA-256은 `95e808fb8a8f614522083663e511dd24a0838a7edf2ceae966771a04b5f1901b`입니다. [파일별 지문](evidence/python-quiz-restore/release.json)을 별도 경로로 전달합니다. 지문은 파일 대조에 사용하며 배포자 서명은 포함하지 않습니다.

- 빈 폴더에 풀고 **START.html**을 엽니다. 설치 파일과 **Python-Class.html**에는 풀이가 포함되므로 학생에게 공유하지 마세요. 시연용 화면 6장은 .44에서 촬영했습니다.
- **BACKUP.html** 또는 [운영 안내 원문](python-quiz-recovery-operator.md)에서 백업과 복원 연습을 확인합니다. 정기 점검은 3단계에서 대조 후 5단계로 이동합니다. 실제 복원은 대체 서버에서만 진행합니다. **수업 보관**은 학생 정보를 파기하므로 백업을 대신할 수 없습니다.
- **CHECK.html**에서 3단계 `rehearse-restore`의 JSON 결과 하나를 선택합니다. 이 화면은 파일에 기록된 결과를 읽기만 합니다. 백업 자체를 검증하거나 서버를 제어하지 않습니다. 신뢰할 수 있는 담당자가 직접 생성한 결과를 사용하고 백업 번호도 별도 대장과 대조하세요.

### 서버 없이 점검표 연습하기

아래 모의 결과를 저장해 CHECK.html에서 하나씩 여세요. 설치 ZIP에 저장된 실제 수업 데이터는 없습니다. 모의 결과 파일로 운영 복원을 승인할 수 없습니다.

| 모의 결과 | 화면과 조치 |
|---|---|
| [최신 사본 일치](evidence/python-quiz-restore/synthetic/rehearsal.json) | [대조 완료](evidence/python-quiz-restore/verified-1366-light.png) 후 담당자가 접속 재개 전 네 항목을 확인합니다. |
| [과제 삭제 후 이전 백업](evidence/python-quiz-restore/synthetic/assignment_history_mismatch.json) | [복원 중단](evidence/python-quiz-restore/assignment-stale-320-dark.png) 후 변경 이후의 백업을 확인합니다. |
| [재제출 후 이전 백업](evidence/python-quiz-restore/synthetic/submission_history_mismatch.json) | 복원하면 최신 제출이 사라질 수 있어 중단합니다. |
| [최신 파기 이력만 확보](evidence/python-quiz-restore/synthetic/closure-only.json) | [추가 확인](evidence/python-quiz-restore/manual-1366-light.png)이 필요합니다. 과제, 점수, 접근 권한의 최신 상태를 입증할 수 없으면 중지합니다. |

### .44에서 변경한 부분

기존 .44에서는 제출 이력이 같아도 교수자의 새 초안이 사라지거나 삭제한 과제가 되살아나는 경우가 있었습니다. .45에서는 `--compare-data-root`로 **중지한 설치의 최신 데이터**를 지정하면 과제 초안, 생성과 삭제 기록, 검증, 배포와 마감, 실습 허용을 두 방향으로 대조합니다. 이미 제한된 공개 범위를 넓히는 복원을 차단하며 더 제한적으로 유지할 수 있습니다. 교수자가 올린 학생용·정답·오답 ZIP은 내용을 실행하지 않고 등록된 역할과 파일 지문을 확인합니다.

과제 이력 불일치에는 `assignment_history_mismatch`, 등록 기록과 ZIP 불일치에는 `assignment_upload_invalid`가 표시됩니다. 이전 백업과 새 백업을 섞거나, 대조에 실패한 후 파기 이력만 확인하는 방식으로 전환하지 마세요. 파기 이력만 확인했을 때는 `assignment_history_compared=false`입니다.

## 개발사 재현 절차

Python 3.12와 프로젝트 테스트 의존성, Chrome, Playwright, Git, Node.js, 로컬 Docker와 지정 채점 이미지, Nginx, 오프라인 wheels·npm 캐시가 필요합니다. 독립 시험 장비의 18080~18082 포트가 비어 있어야 합니다. 아래 명령은 저장소 루트의 Bash에서 실행합니다. 생성한 폴더는 개발사 내부에서만 사용하세요.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
read -r -p 'wheels와 npm이 있는 오프라인 캐시 절대 경로 > ' cache
work=$(mktemp -d "$PWD/restore45.XXXXXXXX")
pair="$work/Autograde-Python-Institution-R10.49.45"
kit=Autograde-Python-Setup-R10.49.45
python3.12 -ISB scripts/build_quiz_recovery_institution.py \
  --vault "$out/Autograde-Private-Recovery-R10.49.44/Autograde-Python-Vendor-Source-R10.49.44.zip" \
  --issued "$out/Autograde-Python-Institution-R10.49.44/server" \
  --wheelhouse "$cache/wheels" --output "$pair"
python3.12 -ISB scripts/pack_quiz_restore.py --server "$pair" --output "$work/$kit.zip"
unzip -q "$work/$kit.zip" -d "$work"
python3.12 -IB tests/isolated/check_quiz_handoff.py "$work/$kit.zip" \
  --sha256 95e808fb8a8f614522083663e511dd24a0838a7edf2ceae966771a04b5f1901b
python3.12 -IB tests/isolated/check_quiz_restore.py --server "$pair/server" \
  --wheelhouse "$cache/wheels" "$work/lesson"
for edition in standard google
do
  python3.12 -IB tests/isolated/check_quiz_recovery_console.py --folder "$work/$kit" \
    --reports "$work/lesson/$edition" --output "$work/console-$edition"
  python3.12 -IB tests/isolated/check_quiz_installation_restore.py --server "$pair/server" \
    --edition "$edition" --offline "$cache" > "$work/install-$edition.json"
done
```

[소스 복구 대조](evidence/python-quiz-restore/rebuild.json)에서 입력 425개와 두 서버 압축 파일, Python wheel이 일치했습니다. Next.js 9개 경로를 다시 빌드했고 생성된 웹 파일 전체의 바이트 일치까지 검증하지는 않았습니다. [잘못된 복구 입력 8종](evidence/python-quiz-restore/refusals.json)과 [설치 안내 화면](evidence/python-quiz-restore/handoff.json)도 확인했습니다. 개발용 소스 복구는 [기존 기준 자료](python-quiz-recovery.md)와 .45에 맞춘 복구 도구를 사용합니다.

**판매 승인 전 남은 검증**에는 기관의 실제 Google 인증·Classroom 권한, 대상 Ubuntu x86-64 실습실의 동시 제출과 장비 교체, 재배포 권리 및 서명 확인이 있습니다. .44의 부하 시험 결과는 .45 현장 성능을 보증하지 않습니다. 이번 검사에서 Google 연동판은 클라이언트 로딩과 로컬 수업만 확인했습니다.
