# 기관 포털 신규 설치가 멈췄을 때

**설치 계정으로 작업을 멈춘 상태에서 확인합니다.** 설치 폴더, 처음 사용한 설정 파일과 전달받은 원본을 보존하세요. 새 폴더를 만들거나 기존 폴더·캐시를 지우지 마세요.

대상은 Mac 또는 Ubuntu의 기관용 Python 포털 `e0d6c0c18db4`와 `abc69d6ee0b9`입니다. **처음 설치하는 중**에 오류가 난 경우에만 사용합니다. 갱신, 복원, Git 파일럿, 학생 IDE 설치에는 각각의 운영 절차를 따르세요. 이 자료는 기관 검토용입니다.

## 1. 점검 도구 준비

배포 담당자에게 받은 ZIP과 별도로 전달받은 지문을 대조하고 빈 폴더에 풉니다. 도구 폴더의 `SHA256SUMS` 지문도 대조하세요. Mac에서는 `shasum -a 256 -c SHA256SUMS`, Ubuntu에서는 `sha256sum --strict -c SHA256SUMS`를 실행합니다. 두 파일 모두 일치해야 합니다.

`Install-Check.pyz`가 있는 폴더에서 같은 터미널에 다음 값을 지정합니다. 설치 당시와 같은 계정과 PATH를 사용하세요. `python3.12`가 설치할 때 사용한 Python을 가리키는지 먼저 확인합니다.

```bash
check="$(pwd -P)/Install-Check.pyz"
python3.12 -ISB "$check" --help
```

점검은 로컬에서 끝납니다. 설치 파일이나 설정을 수정하지 않고, 서버를 시작하지 않습니다. 사이트의 프로그램을 불러오거나 데이터베이스를 열지 않습니다.

## 2. 실패한 출력이 남아 있는 경우

오류 출력이 없으면 3단계로 이동하세요. `private_log`는 설치 한 번의 오류 출력을 보관한 **기존 파일의 경로**입니다. 비공개 파일은 설치 장비에 두고 원문을 전송하지 마세요.

```bash
python3.12 -ISB "$check" diagnose < "$private_log"
```

- `npm_signal`은 npm 단계에서 종료 신호가 관측됐다는 뜻입니다. `web_signal`은 Next.js 빌드 작업자의 종료가 출력에 명시된 경우입니다. 두 경우 모두 신호만으로 원인을 확정할 수 없습니다.
- `unknown`, `read_error`, `output_limit`이면 분류하지 못했습니다. 8 KiB를 넘는 한 줄은 건너뛰며 전체가 32 MiB를 넘으면 분류를 중단합니다.
- 출력 분류는 재시도 여부를 결정하지 않습니다. 설치 명령과 파이프로 연결하지 마세요.

## 3. 같은 설치를 이어갈 수 있는지 확인

처음 전달받은 `Autograde-Institution-Python/source`로 이동합니다. 설치 경로 아래의 `source`를 선택하지 마세요. 아래에서 `profile`은 첫 설치에 사용한 파일, `release`는 전달판 버전, `edition`은 설치한 판입니다. Google 기능을 꺼 두어도 Google 연동판이면 `google`입니다.

```bash
profile="$PWD/../classroom.local"
release=e0d6c0c18db4
edition=standard
python3.12 -ISB "$check" inspect --source "$(pwd -P)" --profile "$profile" \
  --release "$release" --expect "$edition"
```

| 점검 코드 | 다음 작업 |
| --- | --- |
| `check_prerequisites` | 실패 원인을 해결한 후 4단계로 진행합니다. 실행 환경과 재시도 성공은 아직 확인되지 않았습니다. |
| `busy` · `changed` | 다른 작업이 완료되면 다시 확인합니다. 실행 중인 프로세스를 강제로 종료하지 마세요. |
| `installed` | 설치 완료 기록이 있습니다. 원래 설치 안내서의 `setup-status`로 첫 관리자 상태를 확인합니다. 설치 무결성은 별도의 현장 점검으로 확인합니다. |
| `upgrade` · `restore` | 신규 설치 중단. 갱신 또는 복원 기록을 보존하고 해당 절차로 돌아갑니다. |
| `data` · `service` | 신규 설치 중단. 운영 이력과 수업 자료부터 확인합니다. |
| `profile` · `profile_changed` · `root` · `settings` | 최초 설정, 계정, 설치 폴더와 실행 환경을 대조합니다. 값이나 권한을 임의로 바꾸지 마세요. |
| `state` · `record_mismatch` · `source` · `snapshot` · `paths` | 설치 기록, 원본, 사본 또는 작업 폴더를 확인할 수 없습니다. 원래 설치판과 폴더를 보존하고 지원을 요청하세요. |

**대조 범위** · 설치 기록과 설정, 원본과 설치 사본의 등록 파일, 프로그램 폴더(`scripts`, `src`, `web`, `release`)의 추가 항목을 확인합니다. 설치 중 생성되는 `.next`와 `node_modules`의 빌드 결과, Python 캐시의 내용, 인증서, 네트워크와 실행 환경은 이 지문 비교 범위에 들지 않습니다. 추가 파일을 발견해도 자동으로 삭제하지 않습니다.

## 4. 신규 설치 환경 점검

**3단계에서 `check_prerequisites`가 나온 경우에만** 원래 설치 안내서의 사전 점검을 다시 합니다. Ubuntu에서는 아래 한 줄을 사용합니다. Mac에서는 `ubuntu.sh`를 `macos.sh`로 바꿉니다.

```bash
bash scripts/deploy/ubuntu.sh preflight --profile "$profile"
```

사전 점검 성공 후 처음 설치했던 담당자가 전달판과 설정을 그대로 유지해 원래 안내서의 **신규 설치**를 재개합니다. 설치 프로그램이 다시 상태를 확인하고 필요한 빌드를 수행합니다. 같은 오류가 반복되면 추가 설치를 멈추세요.

**지원 요청** · 각 명령 끝에 `--json`을 붙이면 제한된 요약만 출력됩니다. `inspect`의 버전과 판은 요청한 값입니다. `ok`는 해당 명령의 점검 또는 분류 성공만 의미합니다. 승인 전에는 운영에 사용하지 마세요. 명령 종료값 0은 점검 또는 분류 성공, 1은 중단 또는 분류 불가, 2는 명령 형식 오류입니다. 요약 이외의 원문, 비밀번호, 설정 파일이나 경로를 공유하지 마세요.
