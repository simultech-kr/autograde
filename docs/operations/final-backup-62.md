# 장비 반납 전 최종 백업과 복원 · R10.49.62

**기관 내부 모의 수업 전용**　중지한 원본을 읽을 수 있을 때 마지막 수업 상태를 대조하고 기록을 발급합니다. 이후 격리된 새 설치에서는 원본의 `data` 사본 없이 백업과 기록, 독립 대장으로 복원을 연습할 수 있습니다. 원본은 가능하면 새 장비에서 재제출과 권한을 확인할 때까지 보존합니다.

| 현재 상황 | 선택할 절차 |
| --- | --- |
| 중지한 원본의 최신 자료 전체와 비교 가능 | 교체 도구의 안내서에 따라 `Autograde-Operate.pyz`의 `--compare-data-root`로 직접 대조하세요. |
| 장비 반납 예정이고 복구용 별도 기록이 필요 | 아래 1단계부터 진행합니다. |
| 원본에서 최종 기록을 발급했고 백업·기록·최신 대장을 확보 | 3단계부터 진행합니다. 발급 뒤 변경이 없었는지 독립 기록으로 확인해야 합니다. |
| 사전 기록 없이 원본을 잃었거나 이후 변경 여부가 불분명 | 중단하세요. 백업을 풀어 최신 원본으로 간주하거나 과거 기록을 복사해 새 기록을 만들지 마세요. |

발급 뒤 추가 제출·자료 철회·학생 삭제·비밀번호 변경 등을 자동으로 알 수 없습니다. **서비스 재시작이나 쓰기가 있었다면 이전 기록 사용을 중단하고 새로 백업하세요.** 중지 이력과 독립 대장을 확인할 수 없으면 복원하지 마세요.

## 1. 설치판과 도구 확인

일반 설치 계정과 Python 3.12를 사용합니다. 별도 경로로 확인한 파일 지문과 대조한 미서명 내부 시험본만 사용합니다. 도구와 수업 백업을 학생에게 공유하지 마세요.

- `Autograde-Continuity-R10.49.62.zip`은 이 안내, `CHECKLIST.html`, 최종 기록 발급·복원 도구와 복사본 대조 도구를 담고 있습니다. 독립 폴더에 풉니다.
- `Autograde-Replacement-R10.49.62.zip`을 별도 폴더에 풉니다. 해당 안내서 2절을 따라 .61 설치 원본과 .62 갱신 ZIP으로 같은 판의 **.62 설치 도구 폴더**를 만듭니다. 그 폴더에는 Setup·Operate와 해당 기종의 Compact ZIP 한 개만 둡니다. 기존 .61 도구를 혼용하지 마세요.
- 원본의 `classroom.json`, 설치 ID, 절대 설치 경로, 표준판 또는 Google 연동판, 운영체제·CPU를 기록합니다. TLS 인증서와 키, 프록시 설정, Google 설정, 승인된 채점 이미지 등은 별도로 보호합니다.
- 아래 경로와 대장 값은 실제 값으로 바꾸세요. 심볼릭 링크를 거치지 않는 절대 경로를 사용합니다. 단계마다 명령 결과를 확인하고 하나라도 실패하면 멈추세요.

```bash
umask 077
tools=/srv/media/final-62
helper=/srv/media/replacement-62
kit=/srv/media/kit-62
profile=/srv/private/classroom.json
(
  cd "$tools" || exit 1
  if command -v sha256sum >/dev/null
  then sha256sum -c SHA256SUMS
  else shasum -a 256 -c SHA256SUMS
  fi
) && python3.12 -ISB "$helper/Autograde-Replacement.pyz" --verify "$kit"
```

## 2. 중지한 원본에서 백업과 최종 기록 만들기

**수업 보관을 누르지 마세요.** 보관은 학생 정보 파기를 수반합니다. 접수와 쓰기를 닫고 채점·공개를 끝낸 뒤 교수자와 마지막 제출·점수·권한 및 철회 이력을 대조합니다. 서비스, 자동 재기동과 예약 작업을 중지합니다. `updater`는 검증한 .62 갱신 ZIP을 푼 폴더입니다.

```bash
root=/srv/autograde
updater=/srv/media/unpacked-update-62
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" stop --profile "$root/deployment.json" &&
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" status --profile "$root/deployment.json" &&
python3.12 -ISB "$updater/maintain.py" --root "$root" upgrade-plan
```

`running=false`, 현재 설치판 `R10.49.62`와 `up-to-date`를 확인합니다. 설치 폴더 밖에 백업과 기록을 각각 보관할 별도 위치를 준비합니다. 아래 예에서는 부모 폴더가 이미 있으며 `vault`, `records`는 새 경로입니다.

```bash
vault=/srv/backups/final-62
records=/srv/records/final-62
mkdir -m 700 "$vault" "$records" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" backup \
  --profile "$profile" --kits "$kit" --destination "$vault" --json
```

`backed_up`을 확인하세요. 방금 만든 파일명, 백업 ID와 백업 파일의 SHA-256을 독립 대장에 적습니다. 기록 폴더는 도구가 새로 만듭니다.

```bash
archive="$vault/실제백업파일명.tar.gz"
digest=백업파일의64자리SHA256
sid=이번백업ID
record="$records/$sid"
python3.12 -ISB "$tools/Autograde-Continuity.pyz" seal \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --record "$record" --json
```

`sealed`가 나온 뒤 백업 ID·발급 시각과 `record_sha256`을 대장에 추가합니다. 이 지문은 기록 폴더의 `proof.json`을 가리킵니다. `closures.json`에는 수업 보관·파기 이력이 들어 있습니다. 파일을 편집하지 마세요. 백업, 두 기록 파일, 독립 대장은 서로 분리하고 각각 접근을 제한합니다. **대장 값이나 인증 파일은 지원 요청에 첨부하지 마세요.**

## 3. 복사한 저장장치에서 대조

승인된 보호 저장장치에 백업과 기록을 복사한 뒤 대상 위치에서 실행합니다. 기록 폴더에는 위 두 파일만 두세요. 백업 상위 폴더와 기록 폴더는 소유자 전용 700, 파일은 600 또는 400으로 유지합니다. 별도 대장에서 최신 건의 값 세 개를 직접 가져옵니다. 검증기가 압축을 풀거나 서버를 실행하지 않습니다.

```bash
umask 077
tools=/srv/media/final-62
kit=/srv/media/kit-62
profile=/srv/private/classroom.json
archive=/srv/received/backups/실제백업파일명.tar.gz
record=/srv/received/records/이번백업ID
sid=독립대장의백업ID
digest=독립대장의백업파일SHA256
proof=독립대장의기록SHA256
python3.12 -ISB "$tools/Autograde-CheckCopy.pyz" \
  --profile "$profile" --archive "$archive" --record "$record" \
  --snapshot-id "$sid" --archive-sha256 "$digest" --record-sha256 "$proof" --json
```

종료 코드 0과 `matched`를 모두 확인합니다. 이 결과는 세 파일과 대장의 일치만 뜻합니다. 실제 복원과 권한 검토가 남았습니다. 장비를 옮기면 1단계에서 도구를 대조하고 이 단계를 다시 진행합니다.

## 4. 격리된 새 설치에서 복원 연습

교체 도구 안내서 **4절**을 따라 동일한 환경과 동일한 절대 경로에 빈 .62 설치를 준비합니다. 해당 안내서 5절의 직접 비교 방식과 섞지 마세요. 새 관리자 계정을 만들지 말고 서버도 시작하지 마세요. 이미 쓰기 작업이 있었다면 그 경로를 지우지 말고 중단하세요. 위 3단계에서 확인한 동일한 사본과 대장 값을 사용합니다.

```bash
python3.12 -ISB "$tools/Autograde-Continuity.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --record "$record" --record-sha256 "$proof" --json
```

`rehearsed`, 백업 ID와 기록 시각을 확인합니다. 이 절차에서는 `latest_data_compared=false`이고 `access_review_required=true`입니다. **CHECKLIST.html**을 열어 최종 제출·재채점·공개 범위, 자료 철회, 개인정보 파기, 계정과 권한 변경, IDE 저장본과 확장 이력을 독립적으로 검토합니다. 건수가 같아도 개인별 접근 권한이 다를 수 있습니다. 검토자, 검토 시각, 대장 근거와 결론을 기관의 별도 기록에 남깁니다.

## 5. 담당자 검토가 끝난 후에만 복원

아래 명령은 지정한 빈 설치에 수업 데이터를 씁니다. 검토를 마친 백업 ID를 다시 직접 입력합니다. 미확인 항목이 하나라도 있으면 진행하지 마세요.

```bash
confirmed=검토를마친백업ID
test "$sid" = "$confirmed" &&
python3.12 -ISB "$tools/Autograde-Continuity.pyz" restore \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --record "$record" --record-sha256 "$proof" --confirm-access-review "$confirmed" --json
```

`restored`와 백업 ID, `access_review_confirmed=true`, `started=false`를 확인합니다. 서버는 중지 상태입니다. 교체 도구 안내서 **6절**에 따라 새 백업을 만들고 새 서버의 실제 데이터와 직접 대조합니다. 격리망에서 이전 세션 거부, 관리자 MFA, 수강과 자료 접근, IDE 복원, 재제출·최신 점수와 이전 최고점, 내보내기를 확인합니다. 원본과 교체 장비가 동시에 제출을 받지 않게 하세요. 재개와 장비 반납은 담당자가 별도로 결정합니다.

## 중단 시 확인할 사항

| 결과 | 조치 |
| --- | --- |
| `final_source`, `destination` | 원본의 서비스·쓰기 중지, 백업 시점과 새 기록 경로를 확인합니다. 변경됐다면 새 백업과 기록을 만듭니다. |
| `ledger`, `profile`, `record`, `mismatch` | 원래 설정, 설치판, 발급 시점, 독립 대장의 백업 ID와 두 지문, 파기 이력을 대조합니다. 기존 기록을 고쳐 맞추지 마세요. |
| `archive`, `changed`, `interrupted` | 원본과 중단 기록을 보존합니다. 복사 완료와 권한을 확인한 후 새 폴더에 다시 복사하고 대조합니다. |
| `fresh`, `confirmation`, `restore` | 새 설치의 상태와 담당자 검토 기록을 확인합니다. 결과를 확정할 수 없으면 재시도·기동을 보류하고 원본과 작업 폴더를 보존합니다. |
