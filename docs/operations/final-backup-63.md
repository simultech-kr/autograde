# 장비 반납 전 최종 백업과 복원 · R10.49.63

**전산 담당자와 교수자를 위한 격리된 모의 수업 절차입니다.** 원본 장비를 반납하기 전에 .63 최종 백업과 원본을 대조해 기록을 발급합니다. 분리 후에는 백업 파일 한 개, 기록 파일 두 개와 기관이 별도로 관리하는 대장을 이용해 새 장비에서 복원을 연습합니다.

**미서명 내부 시험본입니다.** 실수업·운영 서버 적용, 실제 학생 자료 사용과 학생 배포를 금지합니다. 이 절차를 완료해도 독립 검토나 정식 배포·판매 승인을 받은 것으로 간주하지 않습니다.

## 어디서 시작할까요?

| 현재 상황 | 다음 단계 |
| --- | --- |
| 중지한 원본의 최신 `data` 전체와 계속 대조할 수 있습니다. | **.63 교체 도구**의 `README.md`에 따라 `Autograde-Operate.pyz`와 `--compare-data-root`로 직접 대조하세요. |
| R10.49.62에서 R10.49.63으로 갱신했고 원본 장비를 반납할 예정입니다. | 원본을 보존한 상태에서 아래 **1단계**부터 진행합니다. |
| 원본에서 .63 최종 기록을 발급한 뒤 장비를 분리했습니다. | **1단계**에서 도구를 대조하고 **3단계**로 이동하세요. 최신 백업, 최종 기록과 독립 대장, 원본을 계속 중지했다는 근거가 필요합니다. |
| 최종 기록 발급 전에 원본을 잃었거나 발급 뒤 변경 여부를 알 수 없습니다. | **중단합니다.** 백업을 풀어 최신 원본으로 사용하거나 과거 기록을 복제해 발급을 대신하지 마세요. |

발급 뒤 원본에서 제출, 자료 철회, 수강 취소, 권한 회수, 비밀번호 변경이나 개인정보 파기가 있었는지 새 장비는 알 수 없습니다. **원본 재기동이나 추가 쓰기가 있었다면 이전 기록을 사용하지 마세요.** 원본을 다시 중지해 새 백업과 기록을 발급하세요. 가능하면 새 장비에서 권한과 재제출을 확인할 때까지 원본을 보존하세요.

## 1. 두 장비에서 판과 도구 확인

먼저 별도 신뢰 경로로 받은 기관 대장과 ZIP 파일 각각의 전체 SHA-256을 대조합니다. Ubuntu에서는 `sha256sum`, Mac에서는 `shasum -a 256`을 사용합니다. 대장 값이 없거나 하나라도 다르면 중단합니다. 동봉한 `SHA256SUMS`는 압축을 푼 파일의 손상 여부를 확인할 때 사용합니다.

| 준비물 | 용도 |
| --- | --- |
| `Autograde-Continuity-R10.49.63.zip` | 이 안내서가 들어 있는 최종 백업 도구입니다. 전용 폴더에 압축을 풀면 `Autograde-Continuity.pyz`, `Autograde-CheckCopy.pyz`, `CHECKLIST.html`, `README.md`, `SHA256SUMS`가 있습니다. |
| `Autograde-Replacement-R10.49.63.zip` | **다른 폴더**에 풉니다. 교체 안내서 2절에 따라 .62 통합 설치 ZIP 한 개 또는 그 안의 `server/`에 있는 Compact ZIP과 `Autograde-Portal-Update-R10.49.63.zip`으로 .63 설치 파일을 만듭니다. |
| .63 설치 파일 폴더 | `Autograde-Setup.pyz`, `Autograde-Operate.pyz`, 해당 기종의 Compact ZIP 한 개만 둡니다. 원본 장비와 새 장비에서 같은 조합을 씁니다. |
| 원본 설치 설정 | 원래 `classroom.json`의 `installation_id`와 `install_dir` 절대 경로가 같아야 합니다. 표준판·Google 연동판, 운영체제와 CPU도 원본과 맞춥니다. TLS 인증서와 키, 프록시, 필요한 Google 설정, 승인된 채점 이미지는 별도로 보호해 준비하세요. |

.62 통합 ZIP은 설치 재료로만 사용합니다. **.62용 설치·운영·최종 백업 도구, 갱신 직전 백업과 .62 기록은 혼용하지 마세요.** 기존 설치나 중단된 작업 폴더를 덮어쓰지 않습니다.

설치 소유자인 일반 계정으로 가상환경을 끈 Bash에서 Python 3.12를 사용합니다. 경로는 링크를 거치지 않는 실제 절대 경로로 바꿉니다. 각 장비에서 같은 터미널을 유지하고 명령이 실패하면 즉시 중단합니다.

```bash
umask 077
tools=/srv/media/final-63
helper=/srv/media/replacement-63
kit=/srv/media/kit-63
profile=/srv/private/classroom.json
(
  cd "$tools" || exit 1
  if command -v sha256sum >/dev/null
  then sha256sum -c SHA256SUMS
  else shasum -a 256 -c SHA256SUMS
  fi
) && python3.12 -ISB "$helper/Autograde-Replacement.pyz" --verify "$kit"
```

내부 파일이 모두 일치하고 `ok=true`, `release=R10.49.63` 및 원본과 같은 `edition`·`target`인지 확인합니다. 아래 단계의 명령도 **종료 코드 0과 각 단계의 결과를 함께** 확인하세요. 폴더·도구·프로필이 바뀌면 이 단계부터 다시 확인합니다.

## 2. 중지한 원본에서 최종 백업과 기록 발급

### 쓰기 종료

**수업 보관은 누르지 마세요.** 보관하면서 학생 정보가 파기됩니다. 교수자와 새 접수를 닫고 진행 중인 제출·채점·저장·공개를 마칩니다. 마지막 접수번호·시각, 점수·코드, 수강·권한 변경, 자료 철회와 IDE 저장 이력을 별도 대장과 대조합니다. 외부 쓰기와 서비스의 자동 재기동, 예약 작업을 중지합니다.

`root`는 원래 설치 절대 경로입니다. `updater`는 지문과 내부 파일을 대조한 `Autograde-Portal-Update-R10.49.63.zip`을 푼 경로입니다.

```bash
root=/srv/autograde/classroom
updater=/srv/media/unpacked-update-63
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" stop --profile "$root/deployment.json" &&
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" status --profile "$root/deployment.json" &&
python3.12 -ISB "$updater/maintain.py" --root "$root" upgrade-plan
```

`running=false`, 현재 설치판 `R10.49.63`과 `up-to-date`를 확인합니다. 갱신 또는 복귀가 진행 중이면 중단합니다. 중지 시각과 자동 재기동 차단 여부를 기록해 두세요.

### 마지막 백업

설치와 도구 밖에서 백업과 기록을 분리합니다. 아래 `vault`와 `records`는 부모만 준비한 새 경로입니다. 임시 복원본과 백업을 위한 여유 공간을 확인하세요.

```bash
vault=/srv/backups/final-63
records=/srv/records/final-63
mkdir -m 700 "$vault" "$records" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" backup \
  --profile "$profile" --kits "$kit" --destination "$vault" --json
```

`backed_up`을 확인하고 `filename`, `snapshot_id`와 백업 파일의 `sha256`을 **저장장치와 별개인 기관 대장**에 기록합니다. 파일명은 `autograde-backup-백업ID.tar.gz` 형식입니다.

### 원본과 대조하고 최종 기록 발급

계속 중지한 상태에서 방금 기록한 값을 입력합니다. `record` 하위 폴더는 도구가 새로 만듭니다.

```bash
read -r -p '방금 만든 백업의 snapshot_id  ' sid &&
read -r -p '백업 파일의 sha256  ' digest &&
archive="$vault/autograde-backup-$sid.tar.gz" &&
record="$records/$sid" &&
python3.12 -ISB "$tools/Autograde-Continuity.pyz" seal \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --record "$record" --json
```

`sealed`, `latest_data_compared=true`와 같은 `snapshot_id`를 확인합니다. `sealed_utc`는 발급 시각입니다. 발급 시각과 `record_sha256`, 제출·채점·공개 건수와 최종 변경 근거를 같은 대장 항목에 추가합니다.

| 별도 보존할 파일 | 대조 기준 |
| --- | --- |
| `autograde-backup-백업ID.tar.gz` | 백업 결과의 `sha256`입니다. 복사본을 검사할 때 `--archive-sha256`에 입력합니다. |
| `proof.json` | 발급 결과의 `record_sha256`입니다. `--record-sha256`에 입력합니다. |
| `closures.json` | 수업 보관·파기 이력입니다. 도구가 `proof.json`에 기록한 지문과 대조합니다. |

세 파일을 편집하지 마세요. 백업과 기록 폴더를 각각 승인된 보호 저장장치에 복사합니다. 대장은 별도로 보호합니다. **대장에 적을 값을 복사본에서 새로 계산해 대체하지 마세요.** 원본은 중지 상태를 유지하고 복사본을 검사할 때까지 반납하지 마세요.

## 3. 옮긴 사본을 독립 대장과 대조

장비가 바뀌면 1단계를 다시 진행합니다. **대상 저장장치에서 읽을 실제 경로**를 지정하세요. 아래 예에서 백업은 `/srv/received/backups`에, 기록은 `/srv/received/records/백업ID`에 있습니다.

- 백업 상위 폴더와 기록 폴더는 소유자 전용 `700`, 파일은 `600` 또는 `400`으로 유지하세요. 소유자와 권한을 보존할 수 있는 저장 위치를 사용하세요.
- 기록 폴더에는 `proof.json`과 `closures.json`만 둡니다. 숨김 파일, 링크, 다른 백업이나 대장을 함께 두지 않습니다.
- 대장에서 **같은 최신 건의 ID와 지문 두 개**를 직접 확인해 입력합니다. SHA-256 지문은 각각 64자리입니다.

```bash
received=/srv/received/backups
witnesses=/srv/received/records
read -r -p '독립 대장의 snapshot_id  ' sid &&
read -r -p '독립 대장의 백업 파일 sha256  ' digest &&
read -r -p '독립 대장의 record_sha256  ' proof &&
archive="$received/autograde-backup-$sid.tar.gz" &&
record="$witnesses/$sid" &&
python3.12 -ISB "$tools/Autograde-CheckCopy.pyz" \
  --profile "$profile" --archive "$archive" --record "$record" \
  --snapshot-id "$sid" --archive-sha256 "$digest" --record-sha256 "$proof" --json
```

**`matched`는 복사한 세 파일과 대장의 일치만 확인합니다.** 이 검사는 압축을 풀거나 서버를 기동하지 않습니다. `latest_data_compared=false`, `restore_tested=false`가 정상입니다. 새 장비로 다시 복사했다면 1단계와 이 단계를 그 장비에서 반복합니다.

## 4. 새 장비에서 복원 연습과 권한 검토

### 격리된 빈 설치 준비

**.63 교체 도구의 `README.md` 4절**에 따라 같은 설치 ID·절대 경로·판·기종으로 빈 .63 서버를 설치하고 검사합니다. 설치 직후 관리자 생성과 최초 기동은 보류하세요. 기존 자료가 있거나 기동 이력이 있으면 경로와 잠금 파일을 지우지 말고 중단하세요.

교체 안내서에서 원본의 최신 사본을 요구하는 절차는 직접 대조할 때 사용합니다. 최종 기록을 발급했다면 교체 안내서 5절 대신 **이 안내서의 3단계**에서 확인한 사본과 대장 값으로 아래 명령을 실행하세요. 터미널을 바꿨다면 1·3단계부터 확인해 변수를 다시 지정합니다.

```bash
python3.12 -ISB "$tools/Autograde-Continuity.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --record "$record" --record-sha256 "$proof" --json
```

`rehearsed`, `restored=false`, `started=false`와 대장에 적은 ID·발급 시각을 확인합니다. `latest_data_compared=false`이고 `access_review_required=true`입니다. 이 단계에서 백업과 최종 기록의 파기 이력·집계가 맞더라도 개인별 권한과 발급 이후 변경까지 자동으로 확인할 수 없습니다.

### 교수자와 전산 담당자의 독립 검토

`CHECKLIST.html`을 열어 **복원 전 9개 항목**을 대조합니다. 원본 중지·발급·복사 확인 3개와 복원 연습·마지막 변경·개인정보와 수강·접근 권한·과제와 자료·실습실 확인 6개입니다.

1. 원본 중지 이력과 변경 기록에서 발급 이후 재기동·추가 제출·수동 변경이 없었는지 확인합니다.
2. 수강 취소와 동의 변경, 개인정보 파기, 계정 비활성화, 교수자 권한 회수, 비밀번호와 MFA 변경이 누락되지 않았는지 확인합니다.
3. 마지막 접수와 점수·재채점·공개 범위, 과제와 보고서 이력, 학생별 자료 철회, 좌석 정책, IDE 저장·삭제 및 확장 배포·철회를 대조합니다.

**건수가 같아도 사람별 권한이나 내용이 다를 수 있습니다.** 미확인 항목이 있으면 중단합니다. 검토자, 시각과 시간대, 대장 근거, 결론을 별도 기록에 남깁니다. 확인표는 전송·저장되지 않으며 다시 열거나 안내서에서 돌아오면 표시가 초기화됩니다. 인쇄한 확인표에는 문서 번호만 연결하고 학생 정보·비밀번호·실제 지문을 쓰지 마세요.

## 5. 검토 후 한 번만 복원하고 모의 수업 확인

**아래 명령은 새 장비의 빈 설치에 데이터를 씁니다.** 4단계 검토가 끝나고 담당자가 허용한 경우에만 독립 대장의 백업 ID를 다시 입력하세요.

```bash
read -r -p '검토를 마친 백업의 snapshot_id  ' confirmed &&
test -n "$confirmed" && test "$sid" = "$confirmed" &&
python3.12 -ISB "$tools/Autograde-Continuity.pyz" restore \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --record "$record" --record-sha256 "$proof" --confirm-access-review "$confirmed" --json
```

`restored`와 같은 백업 ID, `access_review_confirmed=true`, `started=false`를 확인합니다. 이때도 `latest_data_compared=false`입니다. 서버는 계속 중지 상태입니다. 확인 표시나 성공 코드가 자료의 무손실 또는 운영 승인을 보증하지는 않습니다.

이제 **교체 도구 안내서 6~7절**에 따라 아래 **복원 후 3개 항목**을 점검합니다. `root`가 새 장비의 설치 절대 경로이고 `profile`이 설치에 사용한 `classroom.json`인지 먼저 확인하세요.

1. **새 백업** · 기동 전에 복원한 장비에서 새 백업을 만들고 그 장비의 현재 `data`와 직접 대조합니다. 새 ID와 지문을 별도로 기록하고 원본 백업과 기록을 보존합니다.
2. **다시 로그인** · 격리망에서 새 서버만 기동합니다. 내부·HTTPS 접속, 이전 세션과 수령 코드 거부, 관리자의 MFA와 학생 로그인, 수강 분반, 철회한 권한·자료의 접근 거부를 확인합니다.
3. **모의 재제출** · 기존 접수번호·제출 시각·코드, 점수와 IDE 저장본을 대조합니다. 새 답안을 한 번 제출하고 양쪽 화면에 같은 접수 한 건만 추가됐는지 확인합니다. 예를 들어 이전 최고 100점 뒤 60점 답안을 냈다면 최신 60점과 이전 최고 100점이 구분돼야 합니다. 교수자 내보내기까지 확인하세요.

별도로 준비한 VS Code 확장 0.5.39 시험판에서 새 전송 뒤 **접수 확인 필요**가 보이면 같은 창에서 **접수 여부 확인**을 누릅니다. 조회만으로 제출·채점 요청이 늘지 않아야 합니다. **같은 요청으로 다시 보내기**는 실제 전송입니다. 조회할 기회가 없었다면 미점검으로 기록합니다.

원본과 교체 장비에서 동시에 제출을 받지 마세요. 결과를 독립 대장에 기록하고 **장비 반납과 서비스 재개는 각각 별도로 승인**받으세요.

## 중단 시 확인할 사항

| 결과 | 다음 조치 |
| --- | --- |
| `configuration`, `installation`, `integrity`, `version` | 원래 `classroom.json`, 설치 ID·절대 경로·판·기종과 .63 도구 및 설치 파일을 확인합니다. |
| `busy`, `final_source`, `destination`, `backup` | 서버·예약 작업·쓰기 중지, 여유 공간과 경로·소유권을 확인합니다. 원본이 달라졌다면 새 경로로 백업과 최종 기록을 다시 만듭니다. |
| `ledger`, `profile`, `record`, `mismatch`, `digest` | 같은 최신 건의 ID와 두 지문, 발급 시각, 기록 폴더의 두 파일과 파기 이력을 대조합니다. 기존 기록은 수정하지 마세요. |
| `archive`, `changed` | 복사 완료와 소유자 전용 권한을 확인합니다. 원본을 보존하고 새 보호 폴더에 다시 복사해 3단계부터 확인하세요. |
| `history`, `roster_changed`, `roster_unavailable`, `ide_incomplete`, 이력 불일치 | 발급 전후의 실제 수강·제출·삭제·공개·IDE 변경 기록을 대조합니다. 누락을 해결할 수 없다면 복원하지 않습니다. |
| `fresh`, `confirmation` | 새 설치의 관리자 생성·기동 이력과 4단계 검토 기록을 확인합니다. 파일을 지우거나 확인 인수를 바꿔 우회하지 마세요. |
| `restore`, `result_changed`, `interrupted`, 시간 초과 또는 결과 누락 | 새 서버 기동과 재시도를 보류합니다. 원본·백업·기록·작업 폴더를 보존하고 실제 완료 단계를 확인합니다. |
| 기동 후 권한·자료·접수·점수 불일치 | 새 접수를 닫고 재기동을 막습니다. 원본 서버를 동시에 열지 말고 교수자와 대장 기준 시점을 확인합니다. |

지원 요청에는 **마지막 완료 단계와 오류 코드**만 전달합니다. 백업·기록·대장 값, 학번과 답안, DB, 인증 파일, 요청 키나 로그 원문을 첨부하지 마세요.
