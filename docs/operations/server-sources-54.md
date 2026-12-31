# R10.49.54 배포 전 검토

[평가판 운영](server-54.md) · [서명한 회신 관리](source-responses.md) · [시험 기록과 실제 화면](../testing/server-sources-54.md) · [이전 판 자료](server-sources.md)

**내부 평가용입니다.** 현재 담당자의 검토가 필요한 항목은 43건입니다. 검토 자료는 개발사에서 보관합니다. 학생에게는 수업 안내만 제공하세요.

## 담당자가 할 일

1. 배포 담당자는 아래 방법으로 출처 검토 ZIP, 해제본과 설치·갱신 파일을 대조합니다. 확인한 폴더의 `START.html`을 로컬 브라우저로 여세요. 로그인과 인터넷 연결은 필요 없습니다.
2. **배포 파일**에서 설치할 판과 기종을 고릅니다. 파일명을 확인하고 **이 파일의 검토 항목 보기**를 누릅니다. 프로그램만 갱신할 때는 갱신 파일과 기관이 유지할 설치본을 모두 살펴봅니다.
3. **검토 항목 → 확인 범위**에서 담당 분야를 고릅니다. 검색어와 확인 범위는 탭별로 유지하고 배포 파일은 세 탭이 공유합니다. 전체 목록으로 돌아가려면 **초기화**를 누릅니다.
4. 항목을 열고 **검토 요청서 열기**를 누릅니다. 파일 지문과 적용 기종, 남은 질문을 확인합니다. 요청서 43개는 `worklist/`에 있습니다. 이름이 같은 항목도 설치 위치와 원본이 다르면 구분하세요. 예를 들어 `client-only`는 개별 패키지와 웹 내장 코드 두 곳에 있습니다.
5. **현재 목록 CSV 저장**으로 보이는 행만 저장합니다. 검토 항목에는 해당 파일이 쓰이는 모든 대상도 표시됩니다. 외부 패키지는 원본 지문을, 배포 파일은 원본 ZIP 이름을 기준으로 비교하세요. CSV에 담당자 지문과 회신 원본은 포함되지 않습니다. 수식으로 해석될 수 있는 셀에는 작은따옴표가 붙습니다. 지문 대조에는 원본 목록을 사용하세요.
6. 회신이 있으면 [접수와 검토 서명](source-responses.md) 절차로 별도 보고서를 만듭니다. 보고서의 **확인 범위**에서 자료 미접수, 자료 접수, 추가 확인, 검토 기록 있음을 구분해 확인합니다. 원본의 ‘미적용’은 아직 회신을 불러오지 않은 상태를 뜻합니다.

| 권장 담당 | 전체 항목 | 우선 확인할 내용 |
| --- | ---: | --- |
| 제품 책임자 | 1 | **자체 서버 변경**에서 이전 판과 현재 판의 내용 차이, 설치·복제·갱신 범위 |
| 웹 내장 코드 담당 | 19 | 상위 패키지 안에 들어간 코드의 버전과 원문, 적용 범위 |
| 웹 패키지 담당 | 10 | 개별 배포 파일과 해당 버전의 고지문 |
| Python 배포 담당 | 7 | 대상 기종의 wheel, 고지와 게시 근거 |
| 브라우저 실습 담당 | 6 | 브라우저 실행 환경에 들어간 실제 버전과 출처 |

권장 담당은 업무를 나누기 위한 분류입니다. 요청서를 여는 동작으로 이메일을 보내거나 상태를 바꾸지 않습니다. 회신 발송·접수 이력은 별도 대장에 기록합니다. 내부 보고서와 회신 원문은 담당자만 접근할 수 있는 곳에 보관하세요.

## 수령한 자료 대조

macOS 또는 Ubuntu에서 저장소 루트를 열고 Python 3.12로 검증 환경을 준비합니다. 아래 설치는 검토용 컴퓨터에서 한 번 수행합니다. 오프라인 장비에는 승인된 패키지 저장소를 이용해 미리 준비합니다.

```bash
python3.12 -m venv .venv-sources
.venv-sources/bin/python -m pip install -r scripts/portal_followup/requirements.txt
.venv-sources/bin/python -m pip check
```

예시는 같은 상위 폴더의 `output` 아래에 `Autograde-Server-R10.49.54`, `Autograde-Portal-Update-R10.49.54`, `Autograde-Sources-R10.49.54`가 있는 경우입니다. 마지막 폴더에 ZIP과 해제본이 함께 있습니다. ZIP만 받았다면 먼저 `--unpacked "$kit"`을 빼고 검사한 뒤 빈 폴더에 해제해 다시 검사합니다. 지문은 별도 신뢰 경로로 확인하세요.

```bash
umask 077
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.54"
py="$PWD/.venv-sources/bin/python"
tool="$PWD/scripts/build_portal_sources.py"
pin=0ab2638828be6d64ffeee52f3c4ea79c9bb3393da939c1c52ec61deecadd7493

"$py" -IB "$tool" audit --release 54 --media "$media" \
  --kit "$kit/Autograde-Sources-R10.49.54.zip" --sha256 "$pin" --unpacked "$kit"
```

`checked=true`, `unpacked_checked=true`, `deliveries=7`, `records=782`를 확인합니다. 회신 서명에 사용하는 `index.json` 지문은 위 ZIP 지문과 다릅니다. 판이 섞였거나 원본 파일이 다르다는 메시지가 나오면 중단하고 파일과 판을 확인하세요. 폴더에 CSV를 저장하면 해제본 검사에서 추가 파일로 탐지하므로 내보낸 파일은 다른 폴더에 둡니다.

## 개발사에서 재생성

.53 및 .54 두 판의 설치·갱신 ZIP과 `Autograde-Review-R10.49.53`, `Autograde-Review-R10.49.54` 폴더가 필요합니다. 위 Bash 창을 이어서 사용합니다. 이미 검증한 수집본이 있다면 `cache`에 실제 경로를 지정하고 `fetch`를 생략하세요. 두 판은 동일한 외부 패키지 96개를 사용합니다.

```bash
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
cache="$work/snapshots"
"$py" -IB "$tool" fetch --release 54 --media "$media" --cache "$cache" \
  --node "$(command -v node)" --sigstore "$(npm root -g)/npm/node_modules/sigstore"
```

새 원문 수집 시에만 인터넷과 Node.js, npm의 sigstore가 필요합니다. 이번 검증은 기존 수집본을 사용했습니다. [이전 판의 수집 도구 정보](server-sources.md)를 참고하세요. 기존 파일을 덮어쓰지 않도록 별도 출력 폴더를 지정합니다.

```bash
"$py" -IB "$tool" build --release 54 --media "$media" --cache "$cache" --output "$work/review"
"$py" -IB "$tool" build --release 54 --media "$media" --cache "$cache" --output "$work/review" --check
```

`--release`를 생략하면 이전 판인 .53이 선택됩니다. 재생성 결과에서 판, ZIP과 목록 지문을 [시험 기록](../testing/server-sources-54.md)과 비교합니다. 원본 파일이 바뀌면 새 판의 검토 목록과 검토 기록을 준비합니다. 기관 설치 파일에는 내부 검토 자료를 추가하지 않습니다.
