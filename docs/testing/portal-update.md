# 기존 기관 시험 서버에서 포털 전환 검증

기관 전산 담당자는 [갱신과 중단 복구 절차](../operations/portal-update.md)를 사용하세요. 이 문서는 개발팀이 같은 설치 파일로 회귀 시험을 반복할 때 사용합니다.

## 무엇을 검증하는가

기존 R10.49.46으로 먼저 수업을 만들고 나서 갱신합니다. [새로 설치한 포털](portal-delivery.md)과 **같은 두 서버 압축 파일**을 사용합니다. [갱신 파일의 지문](assets/portal-update/release.json)은 새 설치 파일의 지문과 구분합니다. 두 판의 프로그램, 자료, 교직원 계정과 합성 학생을 임시 환경에서만 사용합니다.

| 확인할 사항 | 판정 기준 |
| --- | --- |
| 수업과 권한 | 관리자와 담당 교수의 MFA가 유지됩니다. 담당 교수는 계정 관리와 기관 플러그인 설정에서 계속 403을 받습니다. |
| 메뉴와 배포 파일 | 교수자 수업 홈과 과제 관리의 상단 링크, 업무 15개의 순서를 대조합니다. `/app`과 `/app/student`에서 본문 이동 링크를 확인하고 HTTPS로 받은 각 화면의 JavaScript가 갱신된 설치 파일과 같은지 확인합니다. 실제 키보드·화면 폭별 비교는 [브라우저 시험](portal-navigation.md)에 있습니다. |
| 과제와 성적 | 갱신 직전 60점, 100점을 받은 모의 학생의 비공개 코드와 교수자 학기 CSV를 대조합니다. 갱신 후 재제출하면 최신 60점과 이전 최고 100점을 표시합니다. 세 제출의 코드 파일을 확인하고 새 백업의 접수 수가 3인지 봅니다. |
| 두 종류의 자료 | 교수자가 Git 강의자료를 공개하고 학생별 PDF도 배포합니다. 갱신 후 공개 이력의 커밋 식별자가 같아야 합니다. PDF는 이전 수령 기록이 유지되고 재다운로드한 바이트가 같아야 합니다. 확인서의 Git 강의자료 수는 1입니다. |
| 중단과 재시도 | 오래된 백업과 틀린 지문은 변경 전에 거부합니다. 갱신 후 재실행하면 이미 최신 상태로 판단합니다. Mac에서 파일 이동 사이 프로세스를 종료하고, 별도 시도에서 CSS를 누락시킵니다. 각각 이전 설치를 복구한 뒤 같은 백업으로 정상 전환합니다. |
| 기록 보호 | 설치 설정, 두 Nginx 설정 파일, 수업 및 교수자 DB, 연동판의 로컬 Google 설정 파일을 전환 전후에 바이트 단위로 대조합니다. 전환 확정 전후에 대상·출발 버전이나 판이 다른 복구 기록을 넣는 단위 시험도 별도로 수행합니다. |

## 표준판과 Google 연동판의 실행 기록

| 대상 | 표준판 | Google 연동판 |
| --- | --- | --- |
| Apple Silicon macOS, 중단과 CSS 장애 포함 | [실행 기록](assets/portal-update/darwin-standard.json) | [실행 기록](assets/portal-update/darwin-google.json) |
| Ubuntu 24.04 ARM64 가상 머신, 네트워크는 루프백만 사용 | [실행 기록](assets/portal-update/linux-standard.json) | [실행 기록](assets/portal-update/linux-google.json) |

[Ubuntu 부팅·시험 종료 기록](assets/portal-update/ubuntu.txt)에는 두 결과 파일의 해시가 있습니다. [준비 화면 시험](assets/portal-update/start.json)은 명령 인자와 레이아웃, 인쇄를 다룹니다. [확인서 시험](assets/portal-update/handoff.json)은 두 판의 Mac 시험 집계로 확인서를 다시 만들고 Chrome에서 외부 통신, 영구 저장, 인쇄 및 좁은 화면을 확인합니다. 교수자나 학생의 비밀번호·파일·세션은 증빙에 저장하지 않습니다.

실제 기관 네트워크, Windows에서의 서버 전환, 실제 Google 계정 동의·로그인, 실제 학생의 데이터 이전은 이 시험의 범위 밖입니다. 이 결과는 기관 운영 승인이나 배포 파일의 전자서명을 대신하지 않습니다.

## 동일한 패키지로 반복 시험

전용 시험 장비에서 저장소 루트를 기준으로 실행합니다. Python 3.12 시험 환경, 빌드용 Node.js와 npm, Git, Nginx, Docker, 고정된 Python 채점 이미지와 오프라인 의존성 캐시가 필요합니다. 경로에는 심볼릭 링크를 사용하지 않습니다. 운영 서버의 설치 폴더, 인증 키나 학번 명단은 입력받지 않습니다.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
kit="$work/Autograde-Portal-Update-R10.49.47.zip"
python3.12 -ISB scripts/build_portal_update.py --portal "$out/Autograde-Portal-Trial" --output "$kit"
python3.12 -ISB - "$kit" <<'PY'
from hashlib import sha256
from pathlib import Path
import json, sys
release = json.loads(Path("docs/testing/assets/portal-update/release.json").read_bytes())
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != release["sha256"]:
    raise SystemExit("갱신 ZIP의 지문이 다릅니다.")
PY
unzip -q "$kit" -d "$work/kit"
python3.12 -m pytest -q tests/unit/test_portal_update.py tests/unit/test_fast_update_kit.py \
    tests/unit/test_fast_update_recovery.py tests/unit/test_classroom_fast_upgrade.py
```

위의 단위 시험 중 이전 판 발행물 대조에는 기존 .45와 .46 압축 파일이 필요합니다. 누락되어 건너뛴 시험은 통과로 집계하지 않습니다. 다음 시험에서는 `wheels`와 `npm`을 포함하는 오프라인 캐시의 실제 절대 경로를 입력합니다. 두 판이 같은 로컬 포트를 사용하므로 한 장비에서는 순차로 실행합니다.

```bash
read -r -p '오프라인 캐시 폴더의 절대 경로  ' offline
for edition in standard google; do
  python3.12 -IB tests/isolated/check_fast_classroom_upgrade.py \
    --portal --guided --interruptions --edition "$edition" --offline "$offline" \
    --before "$out/Autograde-Python-Institution-R10.49.46/server" \
    --after "$work/kit/server" --maintenance "$work/kit" > "$work/invoke-$edition.json"
done
python3.12 -IB tests/isolated/check_fast_update_start.py --portal "$work/kit/START.html" "$work/start"
python3.12 -IB tests/isolated/check_fast_update_handoff.py --portal --kit "$work/kit" \
    --records "$work" --output "$work/handoff"
```

화면 시험은 Chrome과 Playwright를 사용합니다. 별도 Ubuntu 시험에서는 `tests/isolated/classroom_vm/fast_update.py portal-upgrade`에 전용 가상 머신 경로, 발행물 폴더, 갱신 ZIP과 따로 확인한 전체 SHA-256을 차례로 전달합니다. 가상 머신은 외부 연결 없이 기존 ARM64 현장 키트에서 .46과 캐시를 준비합니다. 각 판의 시험 후 컨테이너와 임시 설치가 남아 있으면 실패합니다.
