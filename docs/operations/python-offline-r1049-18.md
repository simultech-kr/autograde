# R10.49.18 · Python과 웹 의존성을 오프라인으로 준비하기

[기관 설치 안내](README.md) 1단계를 먼저 완료하세요. 아래 명령은 **같은 Bash 셸**에서 실행합니다. `server`는 기관 ZIP을 푼 경로, `received`는 그 상위 수령 폴더, `edition`은 선택한 설치판입니다. 서버에 Python 3.12와 venv, Node.js와 npm이 필요합니다. Mac에서는 Node.js 26.15.1로 확인했습니다. 이 ZIP에는 채점기, Docker, Nginx, Git과 Google 인증 파일이 들어 있지 않습니다.

## 판과 장비에 맞는 ZIP 한 개 선택

파일은 `$received/offline/` 아래에 둡니다. ZIP을 다시 압축하거나 풀어서 지정하지 마세요. 수령 폴더에서 별도로 받은 검증값과 먼저 대조합니다.

| 판 | 장비 | 파일 | Python / npm | ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| 표준판 | Apple Silicon Mac | `standard/macos-arm64.zip` | 17 / 68 | `2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792` |
| 표준판 | Ubuntu 24.04 x86-64 | `standard/ubuntu-amd64.zip` | 17 / 68 | `94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d` |
| Google 선택판 | Apple Silicon Mac | `google/macos-arm64.zip` | 25 / 68 | `0499cd2cfc02a2400d42e6fdd865e03d9470fe13f054a819c91651b7f657856a` |
| Google 선택판 | Ubuntu 24.04 x86-64 | `google/ubuntu-amd64.zip` | 25 / 68 | `039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5` |

R10.49.18에서 `semver`, `parse5`, `entities`와 `undici`의 버전이 변경됐습니다. **R10.49.17까지 사용한 의존성 ZIP과 활성 캐시를 R10.49.18에 그대로 사용할 수 없습니다.**

## 새 서버 설치 또는 기존 R10.49.17 갱신

1. 설치 전용 일반 사용자 계정으로 실행합니다. 아래 명령은 현재 장비에 맞는 파일을 선택하고 선택한 판의 `Web-Class.pyz`와 `Autograde-Institution-Python.tar.gz` 원본에 대조합니다.

```bash
umask 077
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) target=macos-arm64 ;;
  Linux-x86_64) target=ubuntu-amd64 ;;
  *) unset target; printf '지원하는 장비를 확인하세요.\n' >&2 ;;
esac
release="${server:?기관 설치 안내 1단계를 확인하세요}/${edition:?설치판을 선택하세요}"
tool="$server/prepare_offline_classroom.py"
bundle="${received:?수령 폴더를 확인하세요}/offline/$edition/${target:?장비를 확인하세요}.zip"
python3.12 -ISB "$tool" verify --release "$release" --bundle "$bundle"
```

2. 출력의 `target`이 실제 장비와 같고 `release`와 `dependency_baseline`이 모두 `R10.49.18-standard` 또는 모두 `R10.49.18-google`인지 확인하세요. 하나라도 다르거나 명령이 실패하면 다음 단계로 넘어가지 마세요. 새 전용 경로에서 설치 시험을 진행합니다.

```bash
session="$(mktemp -d "$HOME/ag-session.XXXXXXXX")"
python3.12 -ISB "$tool" activate --release "$release" --bundle "$bundle" \
  --cache "${session:?전용 경로를 만들 수 없습니다}/cache" > "$session/offline.env" &&
  cat "$session/offline.env"
```

3. 활성화가 성공하면 출력된 내용을 확인하세요. 복사한 파일이나 다른 사람이 작성한 스크립트를 불러오지 마세요. 방금 생성한 환경만 적용합니다. 아래 명령은 실행 후 원래 폴더로 돌아옵니다.

```bash
. "$session/offline.env"
(cd "$release" && python3.12 -ISB Web-Class.pyz --verify-only)
```

4. 모의 수업은 [기관 설치 안내](README.md) 2단계, 신규 설치는 3단계, 같은 서버의 R10.49.17 → R10.49.18 갱신은 4단계를 이어서 진행합니다. 캐시는 이 셸에서 시작한 명령에만 적용됩니다. 판이나 장비를 바꾸면 새 셸과 새 경로에서 다시 시작하세요. 온라인 Google 로그인·Classroom 연결은 별도로 확인해야 합니다.

### 기존 버전을 먼저 재현하는 시험

* R10.49.17이 이미 설치된 서버를 갱신할 때는 **R10.49.18 캐시 한 개**만 활성화합니다. 캐시를 재사용하더라도 백업·원본 점검을 생략하지 마세요.
* 빈 시험 장비에서 R10.49.17 설치부터 재현할 때는 두 버전의 원본과 의존성 ZIP이 모두 필요합니다. 첫 번째 셸에서 R10.49.17의 `OFFLINE.md`와 당시 도구로 이전 설치·기동을 확인합니다. 이때 사용한 캐시를 보존합니다.
* 두 번째 셸에서 R10.49.18의 설치 안내 1단계와 위 절차를 실행한 뒤 R10.49.18의 전환 계획을 확인합니다. 두 캐시의 `npm` 폴더나 환경 파일을 합치거나 덮어쓰지 마세요. 프로그램을 갱신하기 전까지 현재 서버와 데이터를 보존합니다.

## 연결된 준비 장비에서 ZIP 재생성

검증된 ZIP을 이미 받았다면 이 단계는 생략하세요. 준비 장비에서도 R10.49.18의 기관 ZIP을 풀고 1단계에서 판을 선택합니다. `target`은 설치할 서버에 맞춰 `ubuntu-amd64` 또는 `macos-arm64`로 지정하세요. 아래 예시는 Ubuntu입니다.

```bash
target=ubuntu-amd64
release="$server/${edition:?설치판을 선택하세요}"
tool="$server/prepare_offline_classroom.py"
out="$(mktemp -d "$HOME/ag-prepare.XXXXXXXX")"
mkdir -m 700 "$out/$edition"
python3.12 -ISB "$tool" prepare --release "$release" \
  --target "$target" --output "$out/$edition/$target.zip"
python3.12 -ISB "$tool" verify --release "$release" --bundle "$out/$edition/$target.zip"
```

같은 판·장비의 R10.49.17용 의존성 ZIP이 있다면 `prepare` 명령에 `--reuse "$previous"`를 추가할 수 있습니다. `previous`는 이전 의존성 ZIP 절대 경로입니다. 표준판은 당시 R10.47, Google 선택판은 R10.49.3-google 기준을 사용했습니다. 원본에서 동일한 파일만 재사용합니다. 새 웹 패키지 4개는 검증된 별도 자료나 원본 저장소에서 가져옵니다. 내려받기를 금지하려면 `--local-only`와 함께 실제 보유한 파일 경로를 `--tarballs`, `--npm-cache` 또는 `--wheelhouse`로 지정하세요. 파일이 없거나 다르면 제작이 중단됩니다.

새 ZIP의 검증값과 위 표를 대조한 후 해당 판과 장비 경로로 전달합니다. 파일 대조와 현재 장비 활성화는 검수 단계가 다릅니다. Ubuntu 실기기와 교내망 동시 사용, 실제 Google 계정 승인은 각 기관에서 별도로 검수하세요.
