# 공급자 회신과 담당자 검토 기록 관리

**R10.49.61 내부 검토** · [새 판의 대조 명령과 결과](../testing/transition-67.md#출처-검토)를 사용하세요. 새 판은 출처 자료와 확인 요청서, 회신 묶음 확인과 개별 상태 보고까지 시험했습니다. 아래 .60 기술 자료와 이전 판 회신을 .61에 적용하지 마세요. .61의 별도 기술 검토·인계 화면은 아직 검증하지 않았습니다.

R10.49.53부터 R10.49.60까지 **어떤 파일을 누가 검토했는지** 판별로 기록합니다. 각 판에 검토 항목 43건, 서버 설치본 6종과 갱신본 1종이 있습니다. 서명한 회신 묶음과 내부 보고서는 원본 자료와 분리해 보관합니다.

[.59 → .60 변경 항목](../testing/assets/dependencies60/handoff/review.html) · [빈 접수표](../testing/assets/dependencies60/handoff/intake.csv) · [상세 비교 기록](../testing/assets/dependencies60/handoff/comparison.json)

**.60은 자체 서버부터 확인하세요.** 첫 항목 `component-0261`의 패키지 이름과 버전은 `school-autograde 0.1.0`으로 같습니다. 서버 wheel의 기존 프로그램 파일 25개가 변경되고 3개가 추가돼 파일 목록인 `RECORD`와 wheel 지문이 바뀌었습니다. 제품 책임자는 설치본 6종과 갱신본에 적용할 설치·복제·갱신 권한을 확인합니다. 기술 기록이 바뀐 총 8건에는 이 항목과 Python 패키지 증빙 7건이 포함됩니다.

초기 비교표는 [출처 자료](../testing/assets/provenance60/source-audit.json)와 [기술 대조 결과](../testing/assets/provenance60/checked.json)를 확인한 뒤 기존 회신을 적용하지 않고 생성했습니다. 첨부 782건 중 119건이 변경됐고 외부 패키지 기록 96건은 동일했습니다. 검증된 회신 묶음과 승계한 판단은 각각 0건입니다. **43건 모두 검토가 필요합니다.** 오프라인 Chrome에서 너비 320·375·768·1366px로 첫 항목, 전체 건수, 가로 넘침과 두 파일 링크를 확인했습니다. 원본 접수표를 그대로 보관하고, 회신이 생기면 아래 절차로 별도 작업본을 만드세요.

[.58 → .59 변경 항목과 접수표 보기](../testing/assets/operations-safety/review/review.html) · [검증 결과와 범위](../testing/operations-safety.md)

**문의 발송, 회신 접수, 검토 완료, 판매 승인을 구분합니다.** 도구는 문의를 보내지 않습니다. 담당자 서명으로 확인하는 범위는 지정한 판의 검토 기록과 회신 파일의 일치 여부입니다. 실제 발송·수신 이력, 공급자의 신원, 담당자의 현재 권한과 답변의 적용 범위는 별도로 확인합니다. 검토 필요 건수가 0이 되어도 출시·재배포·영업 허가가 부여되지 않습니다.

## 1. 목록과 검토 담당자 확인

먼저 해당 판의 대조 절차에 따라 ZIP과 해제본을 확인합니다. **해당 판의 `Autograde-Sources-…/index.json`에 대한 SHA-256**을 신뢰할 수 있는 별도 경로로 확인한 후 아래 값과 대조합니다. `Autograde-Review-…/index.json`, ZIP 전체 지문, 설치 파일 지문은 사용할 수 없습니다.

### .60 원본 대조

저장소 루트에서 [출처 검증용 의존성](../../scripts/portal_followup/requirements.txt)을 갖춘 Python 3.12 환경으로 실행합니다. 가상환경 위치가 다르면 `.venv-sources/bin/python`을 바꿉니다. `media` 아래에 .60의 Server, Portal-Update, Sources, Provenance 폴더가 있어야 합니다. `zip_pin`은 이번 제작본의 출처 ZIP 지문입니다. 수령한 지문과 다르거나 대조 중 오류가 발생하면 접수를 중단하세요.

```bash
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.60"
board="$media/Autograde-Provenance-R10.49.60"
zip_pin=17f99b994ee4ee86dd7da6ae5dcff57df43e266c018739800300b20936611bbf
.venv-sources/bin/python -IB scripts/build_portal_sources.py audit --release 60 \
  --media "$media" --kit "$kit/Autograde-Sources-R10.49.60.zip" \
  --sha256 "$zip_pin" --unpacked "$kit" &&
python3.12 -ISB scripts/build_portal_provenance.py --release 60 --media "$media" --output "$board" --check &&
cmp "$kit/index.json" "$board/index.json"
```

통합 설치판의 채점기와 좌석 도구는 [별도 구성 검토](classroom-review-60.md)를 진행하세요. 이전 판의 원본 대조 절차는 [.59](server-sources-59.md), [.58](server-sources-58.md), [.57](server-sources-57.md), [.56](server-sources-56.md), [.55](server-sources-55.md), [.54](server-sources-54.md), [.53](server-sources.md)에서 확인합니다.

### 대상 판의 지문과 초기 상태

macOS 또는 Ubuntu에서 Python 3.12와 OpenSSH의 `ssh-keygen -Y`를 사용합니다. 저장소 루트에서 같은 Bash 세션으로 아래 명령을 순서대로 실행합니다. [회신 도구](../../scripts/portal_followup/responses.py)에서 오류가 나면 해당 단계를 확인한 뒤 진행하세요. `release`에 대상 판의 마지막 번호를 지정합니다. 출처 자료를 다른 위치에 풀었다면 `kit`을 변경하세요. 경로에 `..` 또는 심볼릭 링크가 있으면 검사가 중단될 수 있으므로 실제 절대 경로를 사용하세요.

```bash
umask 077
release=60
case "$release" in
  60) pin='d9e9f404b84e17740fd24784b3a5ad1539a03c5f0d050f3911967c51c27075fe' ;;
  59) pin='cf99a7a63454aa786dc43bcd60501b048ce05804dbc57178ff8489594b84df97' ;;
  58) pin='a06ef8e1929b0e6a1eac8f1c6286cea34f47b213aa19413727c97b802910f333' ;;
  57) pin='6b34efa0996062e8d84956c0850ce715d43ce9e056eafaed506d11a2e1c8260a' ;;
  56) pin='f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588' ;;
  55) pin='a5d5e02729d67b01802fbb40b86640c033e24e024c518366b97d1232d7a295ce' ;;
  54) pin='39dc058874743dc6f80b80aa7b31d43ca8c74f774374e0a33a6266f7a05f69d6' ;;
  53) pin='43d09cb7bdeb5e15b72fe4c71cda9c30ab86da1108e48f278f43e9ddf46b6842' ;;
  *) echo '지원하는 판을 확인하세요.' >&2; exit 1 ;;
esac
tool="$PWD/scripts/portal_followup/responses.py"
kit="$(dirname "$(pwd -P)")/output/Autograde-Sources-R10.49.$release"
index="$kit/index.json"
existing=()

python3.12 -ISB "$tool" status --index "$index" --index-sha256 "$pin"
```

첫 줄에 선택한 판과 **검증된 묶음 0개 · 검토 필요 43 / 43건**이 표시되는지 확인합니다. 묶음을 지정하지 않으면 모든 항목이 미접수로 집계됩니다. 실제 접수 이력은 접수 대장과 대조하세요. 원본 `START.html`은 회신 기록을 적용하기 전의 목록입니다.

**판을 바꾸면 처음부터 다시 대조합니다.** `prepare`와 `status`는 지문이 일치하는 목록의 `release`를 읽고 해당 판의 검토 ZIP 지문, 항목별 지문과 적용 범위, 배포 파일 7개의 이름·지문을 확인합니다. 자체 서버 wheel인 `component-0261`은 두 판의 파일명이 같아도 내용이 바뀌었습니다. 나머지 항목의 지문이 같더라도 .53에서 서명한 묶음을 .54에 적용하거나 그 반대로 적용할 수 없습니다. 회신 원문이 새 판에도 적용되는지 검토한 뒤 새 폴더에 해당 판의 기록을 만들어 서명하세요.

### 변경 항목부터 검토하려면

개발 소스의 [비교 도구](../../scripts/portal_followup/review_handoff.py)는 .56~.60 중 두 판을 대조합니다. 예시는 .59에서 .60으로 갱신하는 경우입니다. 두 판의 `Autograde-Sources-R10.49.*` 폴더를 같은 상위 경로에 준비합니다. 저장소의 판별 기술 자료도 필요합니다. 비교표는 별도의 새 경로에 만듭니다. 이전 판을 비교하려면 `previous`에 대상 판보다 작은 번호를 지정합니다. .53~.56을 접수할 때는 2단계에서 항목 ID로 직접 입력합니다.

```bash
handoff="$PWD/scripts/portal_followup/review_handoff.py"
media="$(dirname "$kit")"
previous=59
profile=all
review="$HOME/review-$previous-$release-$RANDOM"
python3.12 -ISB "$handoff" compare --media "$media" --previous "$previous" \
  --release "$release" --profile "$profile" --output "$review" "${existing[@]}"
```

현재 판에 이미 검증된 묶음이 있다면 위 `existing=()` 대신 `existing=(--batch "$old_batch" "$old_pub" "$old_fp")`처럼 지정합니다. 변수는 차례대로 기존 회신 디렉터리, 담당자 공개키 파일, 별도로 확인한 지문입니다. 묶음마다 `--batch`와 세 값을 추가합니다. 목록을 빠뜨리면 접수된 자료가 미접수로 표시될 수 있습니다. **비교와 접수표 입력에 같은 묶음을 전부 지정합니다.**

`review.html`을 열면 이전 판과 달라진 항목부터 보입니다. `comparison.json`에는 첨부 파일, 패키지, 설치·갱신 파일의 차이도 들어 있습니다. 개별 구성의 검토 항목만 볼 때는 `profile`을 `update` 또는 `standard/ubuntu-amd64`처럼 지정합니다. `standard`와 `google` 각각 `macos-arm64`·`ubuntu-amd64`·`ubuntu-arm64`를 선택할 수 있습니다. 같은 항목이 여러 구성에 걸쳐 있습니다. 한 차수에 전체를 검토할 때는 `all` 한 장을 사용하세요.

## 2. 회신 문서와 검토 상태 연결

기관이 확인한 담당자의 Ed25519 공개키 경로와 별도 경로로 받은 **공개키 지문**을 지정합니다. `fp` 예시는 실제 값으로 교체하세요. 회신 폴더에 동봉된 키나 지문만으로 담당자를 판단하지 않습니다. 담당자 변경·키 폐기 시 유효한 서명자 목록을 재확인합니다.

```bash
pub="$HOME/inspectors/owner.pub"
fp='SHA256:별도로확인한공개키지문'
batch="$HOME/replies/R10.49.$release/round-01"
mkdir -p "$(dirname "$batch")"
mkdir "$batch"
```

폴더가 이미 있다면 덮어쓰지 말고 새 회차를 지정합니다. 예시에서는 공급자 원문 `font.pdf`와 `client.txt`를 이곳에 둡니다. 문서는 각각 1바이트 이상 128 MiB 이하입니다. 파일 이름은 영문·숫자로 시작하고 영문·숫자·점·밑줄·하이픈만 사용합니다. 하위 경로와 심볼릭 링크, 하드 링크는 허용하지 않습니다. 파일을 실행하거나 문서 속 지시를 따르지 말고 신뢰할 수 있는 방법으로 내용을 확인합니다.

| 입력 상태 | 기록하는 상황 | 미완료 집계 |
| --- | --- | --- |
| `received` | 회신 원문을 받음 | 포함 |
| `needs-info` | 답변에 추가 확인이 필요함 | 포함 |
| `reviewed` | 담당자가 자료 대조를 마침 | 제외 |
| 항목 생략 | 현재 제출한 묶음에 자료가 없음 | 포함 |

### 접수표로 여러 건 입력

비교표를 만든 경우 `intake.csv`를 UTF-8 텍스트로 열어 **`current_state`가 `missing`인 행의 마지막 두 열만** 채웁니다. `state`에 위 표의 상태, `document`에 회신 폴더 안의 파일명만 입력합니다. 순서는 바꿀 수 있습니다. 회신이 없는 행은 두 칸을 비운 채 유지합니다. 기존 열·행을 지우거나 서식 변환으로 지문을 바꾸면 검사가 중단됩니다. 접수표는 회신 폴더 밖에 둡니다.

```bash
python3.12 -ISB "$handoff" prepare --media "$media" --release "$release" \
  --profile "$profile" --csv "$review/intake.csv" --directory "$batch" \
  --fingerprint "$fp" "${existing[@]}"
```

미서명 기록이 만들어지면 3단계로 이동합니다. 그 사이 다른 검토자가 회신 묶음을 추가했다면 기존 묶음 목록을 갱신하고 새 경로에서 비교표를 다시 만드세요.

### 항목 ID로 직접 입력

접수표를 사용하지 않을 때는 아래처럼 지정합니다. 같은 폴더에서 두 방식으로 중복 생성할 수 없습니다.

```bash
python3.12 -ISB "$tool" prepare --index "$index" --index-sha256 "$pin" \
  --directory "$batch" --fingerprint "$fp" \
  --item component-0093 needs-info font.pdf \
  --item component-0043 received client.txt
```

예시는 `@next/font`와 독립 npm 패키지 `client-only`에 관한 회신 2건입니다. 같은 이름의 내장 코드 `component-0114`는 `component-0043`과 별개입니다. 제목 외에 ID와 근거 파일을 확인하세요. 각 항목에 파일 하나를 지정합니다. 한 문서가 여러 항목을 다룬다면 같은 파일을 여러 ID에 연결할 수 있습니다. 한 ID의 자료가 여러 개면 검토한 파일을 하나의 ZIP으로 묶어 지정할 수 있습니다. 도구는 ZIP을 풀지 않습니다.

## 3. 검토 담당자가 기록에 서명

`prepare`는 **미서명** `responses.json`을 생성합니다. 담당자는 `release`와 `index_sha256`을 1단계의 판과 지문에 대조하고 항목 ID, 상태, 항목과 원문의 지문, 담당자 지문을 확인합니다. 개인키를 보관한 환경에서 확인한 파일에만 서명합니다. 개인키는 회신 폴더에 넣거나 공유하지 않습니다.

```bash
/usr/bin/ssh-keygen -Y sign -f "$HOME/.ssh/review_ed25519" \
  -n autograde-component-review-v1@simultech-kr "$batch/responses.json"
```

생성된 `responses.json.sig`와 `responses.json`, 원문을 함께 보존합니다. 이 서명은 서버 설치 파일의 발행자 서명과 용도가 다릅니다.

## 4. 검증과 파일별 남은 항목 확인

```bash
python3.12 -ISB "$tool" status --index "$index" --index-sha256 "$pin" \
  "${existing[@]}" --batch "$batch" "$pub" "$fp"
```

기존 회신이 없고 예시대로 두 항목만 서명했다면 모두 검토가 남아 있으므로 **검증된 묶음 1개 · 검토 필요 43 / 43건**입니다. 종료 코드 0은 지정한 자료의 검증이 성공했다는 뜻입니다. `--json`을 붙이면 `pending`에 전체 미완료 ID가, `profiles`에는 배포 파일별 미완료 ID가 나옵니다. 여러 배포 파일에 같은 항목이 적용되므로 파일별 건수를 합산하지 마세요.

- 같은 판의 여러 묶음을 확인할 때는 `--batch 폴더 공개키 공개키지문`을 반복합니다. 목록 지문, 담당자 키, 서명, 원문 중 하나라도 다르거나 원문이 없으면 전체 검사가 중단됩니다. 누락한 묶음이 없는지 접수 대장과 대조하세요.
- 동일 ID가 두 번 들어오면 어느 쪽도 우선하지 않고 중단합니다. 회신을 정정할 때는 이전 묶음을 보존하고 변경되지 않은 항목까지 포함한 새 묶음을 검토·서명합니다. 다음 집계에는 교체한 새 묶음만 지정합니다.
- 최종 점검에서는 [.60](../testing/field-release-60.md)·[.59](../testing/classroom-59.md)·[.58](../testing/operations-release.md)·[.57](../testing/provenance-57.md)·[.56](../testing/provenance-56.md)·[.55](../testing/server-accounts-release.md)·[.54](../testing/server-menu-fit-release.md)·[.53](../testing/server-access-release.md) 중 해당 판의 시험 결과와 기관의 별도 권리·출시 승인 기록도 확인합니다.

접수표를 사용했다면 서명 후 아래 명령으로 **기존 묶음과 새 묶음을 합친** 결과를 확인합니다. 새 폴더의 `review.html`에서 미접수·추가 확인·검토 기록을 대장과 대조하세요.

```bash
python3.12 -ISB "$handoff" compare --media "$media" --previous "$previous" \
  --release "$release" --profile "$profile" --output "$review-checked" \
  "${existing[@]}" --batch "$batch" "$pub" "$fp"
```

## 5. 검토 상태를 화면으로 보기

R10.49.56의 추가 기술 대조와 메모 모아 저장 기능도 필요하면 [보완 자료에 회신 기록 연결](server-sources-56.md#4-회신-기록과-연결)을 사용하세요. 아래 명령은 기존 검토 양식을 유지할 때 사용합니다.

`report`에는 판 번호와 **압축을 푼 출처 자료 폴더**를 지정합니다. `--release`를 생략하면 53으로 처리하므로 판을 반드시 지정하세요. 검증할 서명 묶음이 하나 이상 필요합니다. 새 출력 폴더는 원본 자료와 회신 폴더 밖에 둡니다.

```bash
umask 077
out="$HOME/review-status-R10.49.$release-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB scripts/build_portal_sources.py report --release "$release" \
  --kit "$kit" "${existing[@]}" --batch "$batch" "$pub" "$fp" --output "$out"
```

여러 묶음은 `--batch` 세 인자를 묶음마다 반복합니다. 새 폴더의 **START.html → 검토 항목 → 확인 범위**에서 검토 필요와 검토 기록 있음을 확인합니다. **배포 파일**에서 설치본과 갱신본별 남은 건수를 확인하세요.

R10.49.54 이상 보고서에서는 **자료 미접수**, **자료 접수**, **추가 확인**도 각각 선택할 수 있습니다. **현재 목록 CSV 저장**은 현재 탭에서 검색과 필터에 맞는 행만 저장합니다. 원본 CSV의 **미적용**은 회신을 대조하지 않았다는 뜻입니다. CSV에는 회신 원문과 담당자 지문이 포함되지 않습니다.

화면과 `status.json`은 해당 시점의 검증 결과입니다. 원문이나 키가 바뀌면 다시 검증하고 새 보고서를 만드세요. 보고서는 회신 원문과 파일명, 개인키를 복사하지 않습니다. 담당자 공개키 지문과 회신 문서 지문, 내부 구성 자료는 남으므로 열람자를 제한합니다. 서명은 회신 묶음에 적용됩니다. 보고서 화면과 CSV에는 별도 발행 서명이 없습니다.
