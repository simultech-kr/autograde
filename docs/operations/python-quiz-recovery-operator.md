# Python 수업 백업과 대체 서버 복원

**Ubuntu 24.04 기관 평가판 R10.49.44·R10.49.45를 설치한 전산 관리자용입니다.** 모의 분반에서 연습하세요. 교수자는 제출·채점 종료와 복원 후 성적을 확인합니다. 평소에는 1~3단계만 진행합니다. 4단계는 장애로 대체 서버가 필요할 때만 사용합니다.

| 상황 | 선택할 절차 |
|---|---|
| 수업이 끝났거나 채점 한 건이 중단됨 | 수업 종료는 백업, 채점 중단은 교수자 화면의 **중단된 채점 확인**을 이용합니다. **수업 보관**은 학생 정보를 파기합니다. |
| 최신 데이터가 온전히 남아 있음 | 3단계 A에서 백업과 중지된 기존 설치의 최신 데이터를 대조합니다. |
| 원본 디스크가 유실됨 | 최신 외부 사본이 있으면 A를 사용합니다. 사본이 없으면 B의 별도 대조가 가능한 경우에만 진행합니다. |
| 설치 ZIP이나 소스 복구본만 남음 | 학생 코드와 성적이 들어 있지 않습니다. 수업 백업을 확보하기 전에는 복원할 수 없습니다. |

**버전별 주의점** R10.49.44는 A에서 대조에 성공해도 교수자의 과제 초안, 과제 삭제와 브라우저 실습 허용 변경을 모두 감지하지 못합니다. 담당 교수자가 마지막 변경 기록을 확인해야 합니다. 이력이 불분명하면 중단하세요. 새 설치에 R10.49.45를 사용하면 A에서 과제 이력 불일치도 차단합니다. B에서는 이 비교가 실행되지 않습니다. .44 백업을 .45에 직접 복원하지 마세요.

## 1. 설치 위치와 책임자 확인

설치 당시 사용한 기관판의 `Autograde-Institution-Python/source`에서 설치 계정으로 Bash를 사용합니다. Setup ZIP의 `prepare.sh`로 준비한 경우에는 `installation` 아래에 있습니다. 각 장비에서 같은 터미널로 진행하세요. 이제부터 **오류가 나면 다음 단계로 넘어가지 않습니다**. 상위 경로를 포함해 링크가 없는 실제 절대 경로를 사용합니다.

```bash
umask 077
read -r -p '설치에 사용한 classroom.local 절대 경로 > ' profile
root=$(python3 -IB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")
deploy=(bash scripts/deploy/ubuntu.sh)
ops=("$root/.venv/bin/python" -I -m autograde.operations_cli)
"${deploy[@]}" plan --profile "$profile"
"${deploy[@]}" status --profile "$profile"
```

설치 경로, 기관, 웹·API 주소와 표준판 또는 Google 연동판을 확인합니다. 설치 원본과 지문, 프로필, 채점 이미지 참조, TLS·Nginx 설정, Google 클라이언트 파일은 별도 보관합니다. 백업과 임시 복원에 필요한 디스크 여유를 확인하세요. **백업에는 학생 자료와 인증 키가 함께 들어 있습니다.** 접근을 제한한 암호화 저장소에 두고 파일 지문과 백업 번호는 별도의 관리 대장에 기록합니다.

## 2. 기존 서버에서 중지하고 백업

**수업을 보관하거나 삭제했다면 정리 상태부터 확인하세요.** .45는 이때 SQLite 파일을 다시 작성해 빈 공간에 남은 이전 기록을 지웁니다. 다른 수업의 쓰기 작업도 잠시 대기할 수 있어 수업이 없는 시간에 진행하세요. 디스크에 여유가 없거나 다른 연결이 파일을 점유해 정리가 대기 중이면 여유 공간과 연결을 확인하고 정리를 재시도하세요. 완료 전에는 백업을 진행하지 마세요. 이전에 만든 백업과 외부 복사본은 자동으로 지워지지 않습니다.

학생의 **서버 저장**과 공식 제출이 끝났는지 확인하세요. 브라우저에만 남은 편집 내용은 복원되지 않습니다. 마지막 제출 시각·접수 건수·점수, 과제별 공개 상태와 변경 사항을 교수자가 확인합니다. 채점 대기와 실행 중인 작업이 모두 끝나면 신규 접수, 외부 쓰기와 자동 재시작을 중지합니다.

```bash
"${deploy[@]}" stop --profile "$profile" && "${deploy[@]}" status --profile "$profile"
```

`ok=true`와 `result.running=false`를 확인합니다. Nginx는 계속 실행될 수 있습니다. 설치 경로 밖의 **아직 없는** 백업 폴더를 지정합니다. 파기 이력은 서버와 분리해 보관할 새 파일로 발급합니다.

```bash
(
  set -eu
  read -r -p '새 백업 폴더 절대 경로 > ' dest
  read -r -p '외부 보관용 새 파기 이력 JSON 절대 경로 > ' ledger
  [[ "$dest" = /* && "$ledger" = /* ]]
  mkdir -m 700 -- "$dest"
  "${deploy[@]}" backup --profile "$profile" --destination "$dest"
  "${ops[@]}" export-closure-history --config "$root/pilot.csv" --output "$ledger"
)
```

첫 출력의 `result.archive`, `result.sha256`, `result.snapshot_id`와 두 번째 출력의 파기 이력 `result.sha256`을 구분해 기록합니다. 수업 보관·삭제 직후에는 **최신 파기 이력**과 검증값을 갱신하세요. 백업 생성 당시의 파기 이력이 최신이라고 가정하면 안 됩니다.

## 3. 임시 복원으로 검사

원본이나 대체 서버의 설치 계정에서 실행합니다. 대체 서버는 4단계의 설치 조건을 먼저 갖추고 1단계에서 경로를 설정합니다. 백업을 전달받은 경우 파일이 놓인 현재 경로와 **발급 당시 별도로 보관한 값**을 입력하세요. 설치 ZIP 지문이나 방금 내려받은 파일에서 계산한 값으로 대신하지 마세요.

```bash
read -r -p '수업 백업 tar.gz 절대 경로 > ' archive
read -r -p '수업 백업 SHA-256 > ' digest
"${ops[@]}" verify-backup "$archive" --sha256 "$digest"
```

`ok=true`와 `result`의 백업 번호, 생성 시각, `source_root`, `release_id`를 확인합니다. **A 또는 B 중 하나만** 실행하세요.

### A. 최신 사본 대조

기존 서버에서 중지 직후에는 `$root/data`의 실제 경로를 입력합니다. 대체 서버에서는 기존 설치의 최신 데이터 폴더 전체를 별도 위치에 보존한 사본을 사용합니다. 빈 폴더나 같은 백업에서 꺼낸 사본은 대조 근거가 될 수 없습니다.

```bash
read -r -p '중지된 최신 data 폴더 절대 경로 > ' reference
comparison=(--compare-data-root "$reference")
"${ops[@]}" rehearse-restore "$archive" --sha256 "$digest" "${comparison[@]}"
```

`result.offline_checks_passed=true`, `restored=false`, `services_started=false`를 확인합니다. `result.checks`에서 `submission_history_compared`, `identity_history_compared`, `seat_history_compared`, `closure_history_compared`가 모두 true여야 합니다. **.45에서는 `assignment_history_compared=true`도 확인합니다.** .44에는 이 항목이 없습니다. 정상 백업 점검은 여기까지입니다. 기존 서버를 재개하려면 5단계로 이동하세요.

### B. 최신 사본이 없는 경우

최신 파기 이력 파일과 외부 대장의 지문이 모두 있어야 합니다. **A에서 발견한 불일치를 우회하기 위해 B를 사용하지 마세요.**

```bash
read -r -p '최신 파기 이력 JSON 절대 경로 > ' ledger
read -r -p '최신 파기 이력 SHA-256 > ' ledger_digest
comparison=(--closure-history "$ledger" --closure-sha256 "$ledger_digest")
"${ops[@]}" rehearse-restore "$archive" --sha256 "$digest" "${comparison[@]}"
```

`offline_checks_passed=true`, `checks.closure_history_source=record`, `access_review_required=true`를 확인합니다. **제출·점수·권한은 자동 대조하지 않았습니다.** 교수자와 관리자가 백업 시점부터 장애까지 별도로 유지한 기록으로 다음 변경을 대조합니다.

- 공식 제출과 채점, 학생 임시 저장·삭제, 교수자 과제 초안·삭제·마감·브라우저 허용, 피드백과 성적표·개별 자료 공개 철회
- 교수자 권한과 인증 수단 교체, 학생 수강·동의 철회, Google 계정·Classroom 연결, 실습실 좌석 토큰과 정리 정책

하나라도 대조할 수 없거나 백업이 최신 변경을 누락했다면 **복원을 중지**합니다. 모두 확인한 경우에만 다음 명령으로 해당 복원 시험의 번호를 지정합니다.

```bash
read -r -p '담당자가 대조를 마친 복원 시험의 snapshot_id > ' reviewed
comparison+=(--confirm-access-review "$reviewed")
```

## 4. 대체 서버에만 복원

원본은 중지 상태로 보존합니다. **별도 시험 장비**에서 같은 판·버전·`installation_id`·절대 설치 경로로 `START-HERE.md` 1~3단계의 `install`까지만 실행합니다. `init-admin`, 서비스 시작, `pilot.csv` 편집은 하지 않습니다. 배포 도구가 만든 빈 `data` 폴더를 그대로 둡니다. 기존 데이터를 지워 빈 위치를 만들지 마세요.

대체 서버에서 1단계와 3단계를 다시 완료한 경우만 실행합니다. 다음 명령은 실제로 데이터를 씁니다.

```bash
"${deploy[@]}" restore --profile "$profile" --archive "$archive" --sha256 "$digest" "${comparison[@]}"
```

`result.restored=true`, `started=false`와 백업 번호를 확인합니다. 이전 설정은 `result.configuration`에 별도로 남습니다. 기존 설정 파일을 새 설치에 덮어쓰지 마세요. 자동 복원된 포털 분반 범위와 기관별 설정을 확인합니다.

## 5. 학생 접속 허용 전 확인

1. Google을 사용하는 경우 기관 인증 파일을 복구하고 `bash scripts/deploy/ubuntu.sh check-google --profile "$profile"`로 로컬 설정을 확인합니다. 채점 이미지 지문과 HTTPS 설정을 확인합니다. 원본과 대체 서버를 동시에 열지 마세요.
2. 승인된 시험 경로만 허용하고 아래 명령을 실행합니다. 새 장비의 HTTPS 연결은 `START-HERE.md` 4단계를 따르세요. 이미 사용하는 프록시를 중복 실행하지 마세요.

```bash
"${deploy[@]}" start --profile "$profile" && "${deploy[@]}" status --profile "$profile"
# HTTPS 연결을 준비한 뒤 실행
"${deploy[@]}" check --profile "$profile"
```

3. `running=true`와 내부·HTTPS 점검 성공을 확인합니다. 실제 복원 시 이전 로그인 세션과 진행 중인 기기 인증, 발급된 수령 코드는 무효화됩니다. 교수자는 MFA로 다시 로그인하고 학생은 필요한 코드를 새로 발급받습니다. Google 연동은 별도 시험 계정으로 확인합니다.
4. 시험 분반에서 복원 전후의 제출 시각·코드·점수·피드백 및 미제출 상태를 비교합니다. **최장 연속 통과** 예제에서 첫 제출 60점, 수정 후 100점, 이전 최고 60점, 교수자 코드 비교 +40점을 확인합니다. 다른 학생의 답안이 보이지 않는지 확인한 뒤에만 접수를 재개합니다.

| 오류 | 조치 |
|---|---|
| `backup_digest_mismatch`, `closure_digest_mismatch` | 외부 기록에서 백업과 파기 이력의 각각의 지문을 다시 확인합니다. |
| `offline_database_required` | 쓰기 작업과 정상 종료를 확인합니다. WAL과 저널을 수동 삭제하지 않습니다. |
| `assignment_upload_invalid`(.45) | 교수자의 학생용·정답·오답 ZIP과 등록 기록이 일치하지 않습니다. 손상된 원본과 대조 사본의 상태를 확인하고, 등록 기록과 파일이 함께 보전된 자료로 다시 점검합니다. |
| `assignment_history_mismatch`(.45), `submission_history_mismatch`, `practice_draft_mismatch`, `student_publication_mismatch` | 마지막 변경 이후의 백업을 확보하고 A부터 재검사합니다. |
| `restore_would_revive_data`, `cleanup_pending` | 파기 완료 이후의 백업과 최신 파기 기록을 확인합니다. |
| `restore_release_mismatch`, `reference_mismatch` | 원래 설치 판·기관 ID·경로와 같은 설치에서 나온 보존 사본인지 확인합니다. |

지원 요청에는 판·버전, 실패 단계와 오류 코드만 전달하세요. 원본 백업, 학생 정보, 인증 키·토큰과 전체 로그는 보내지 않습니다.
