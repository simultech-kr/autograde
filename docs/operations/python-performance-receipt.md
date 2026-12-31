# Python 수업 서버 갱신 기록 남기기

이 안내는 **기관 시험판 R10.49.38에서 같은 판의 .39로 한 번 전환할 때만** 사용합니다. 새 설치나 이미 끝난 갱신에는 적용하지 마세요. 대조표 작성을 위해 갱신을 다시 실행하지 마세요.

## 시작 전

1. 전산 담당자가 전체 묶음을 새 폴더에 풀고 기관에서 별도 경로로 확인한 SHA-256과 대조합니다. 설치 폴더와 별개인 이 폴더에서 Bash를 여세요. `START.html`에서 현재 설치와 배포판을 고르고 **안쪽** `Autograde-Python-Update-R10.49.39.zip`을 선택합니다.
2. 아래 첫 블록으로 파일을 대조합니다. 하나라도 실패하면 진행을 멈추세요. `update`라는 폴더가 이미 있다면 기존 파일을 덮어쓰지 말고 별도 위치에서 시작하세요.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

```bash
tools="$(pwd -P)/receipt"
mkdir -m 700 update &&
  unzip -q Autograde-Python-Update-R10.49.39.zip -d update &&
  cd update
```

3. 안쪽 `README.md`의 준비, B1과 B2를 따릅니다. 접수를 중지하고 기존 서비스와 쓰기 작업을 멈춘 뒤 새 백업과 파기 이력을 보관합니다. B2의 `root`, `archive`, `digest`를 입력한 뒤 같은 셸에서 아래 절차를 진행합니다. **B2 마지막 복원 연습부터 B3 끝까지** 아래 명령으로 대체하세요. 각 블록은 한 번씩만 실행합니다.

## 1. 전환 전

```bash
records=$(mktemp -d "$(pwd -P)/../records.XXXXXXXX") &&
  records=$(cd "$records" && pwd -P) &&
  printf '점검 결과를 %s 폴더에 저장합니다.\n' "$records"
```

점검 폴더가 생성됐는지 확인하세요. 아래 명령은 같은 이름의 결과를 덮어쓰지 않습니다. 각 결과가 비어 있거나 `ok`가 `true`가 아니면 다음 단계로 넘어가지 마세요.

```bash
( set -C
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
    --sha256 "$digest" --compare-data-root "$root/data" > "${records:?}/before.json"
) && cat "$records/before.json"
```

B2에 나온 백업 번호, 복원 연습 성공과 제출 이력 대조를 확인합니다. 전환이 끝나면 자동 복귀할 수 없습니다. 준비가 되지 않았다면 여기에서 중지하세요.

## 2. 실제 갱신 한 번

```bash
( set -C
  python3.12 -ISB maintain.py --root "$root" upgrade \
    --backup "$archive" --backup-sha256 "$digest" > "${records:?}/upgrade.json"
) && cat "$records/upgrade.json"
```

`status=upgraded`, `installed_version=R10.49.39`, `started=false`와 B3의 확인 사항을 대조합니다. 실패했거나 응답이 끊기면 **갱신 명령을 반복하지 마세요.** 진행 중인 작업이 끝나면 B1의 `upgrade-plan`으로 실제 상태를 확인하고 README의 복구 절차를 따릅니다.

## 3. 전환 후

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`up-to-date`와 같은 배포판인지 확인하고, **서버를 기동하기 전** 같은 백업으로 복원 연습을 반복합니다.

```bash
( set -C
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
    --sha256 "$digest" --compare-data-root "$root/data" > "${records:?}/after.json"
) && cat "$records/after.json"
```

```bash
python3.12 -ISB "$tools/performance_receipt.py" --receipts "$records"
```

전산 담당자와 교수자는 점검 폴더의 **REPORT.html**에서 수치를 확인하고 B4~B5와 C의 프록시·기동·모의 수업 시험을 진행하세요. 보고서의 집계는 백업에 포함된 설치 전체의 과제 배포 기록, 접수 건수와 자료 객체입니다. 한 분반의 학생 수나 현재 공개 중인 과제 수와 다를 수 있습니다.

## 불일치가 발생하면

- 수업을 열기 전에 원본 기록의 백업 번호, 설치판, 실제 기동 상태와 명령 성공 여부부터 확인하세요. 서버를 건드리지 않고 기록만 검사하는 도구입니다. 백업이나 설정을 자동 교체하지 않습니다.
- 보고서에는 개인별 결과, 설치 식별자와 경로를 넣지 않습니다. 원본 JSON은 기관 내부에만 보관하고 공개 화면에는 표시하지 마세요.
- 점검 폴더에 파일을 추가하지 마세요. 저장 순서, 소유자나 권한을 확인할 수 없으면 자동 대조를 보류합니다. 복사 과정에서 시각이 사라졌다면 원본 저장 위치에서 확인하세요. 시각이나 JSON을 임의로 수정하지 마세요.
- 복원 연습 결과는 전후에 완전히 같을 수 있습니다. 파일 순서와 백업 번호의 일치는 명령 실행 시각이나 진위를 증명하지 않습니다. 이 보고서는 서명된 감사 기록이나 가동 승인서가 아닙니다.
