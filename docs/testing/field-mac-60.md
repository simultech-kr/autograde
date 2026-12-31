# R10.49.60 기관 설치판 검수 · Apple Silicon Mac

**표준판과 Google판 모두 새 설치·백업 복원 및 .59 → .60 → .59 갱신·복귀 시험을 통과했습니다.** 두 경로에서 한 학생이 같은 Python 실습에 세 번 제출했습니다. 학생 화면에서 최신 점수 60점과 이전 최고점 100점을 확인했습니다. 교수자가 집계 기준을 최신 점수 또는 최고점으로 선택해서 받은 CSV와 ZIP도 각각 대조했습니다. 프로그램 복귀 후에도 세 번째 제출 원본을 조회했습니다.

## 결과와 확인 범위

| 시험 | 표준판 | Google판 | 확인한 내용 |
|---|---|---|---|
| .60 신규 설치와 복원 | [통과 · 259.6초](assets/field-mac60/mac-install/standard.json) | [통과 · 265.0초](assets/field-mac60/mac-install/google.json) | 두 번 제출한 뒤 같은 경로에 새로 설치하고 검증된 백업을 복원했습니다. 종전 IDE 세션은 거부됐고 복원 후 다시 제출했습니다. |
| .59 → .60 갱신과 .59 복귀 | [통과 · 296.3초](assets/field-mac60/mac-update/standard.json) | [통과 · 298.0초](assets/field-mac60/mac-update/google.json) | .59의 두 제출을 유지하고 .60에서 세 번째 답안을 제출했습니다. 프로그램만 .59로 되돌린 뒤 MFA, 초안, 자료, 원본 코드와 성적을 다시 대조했습니다. |

시간은 시험기가 측정한 시나리오별 경과 시간입니다. 관리자 세션 만료·갱신을 확인하는 대기와 브라우저 시험도 포함됩니다. [종합 결과](assets/field-mac60/acceptance.json)에는 위 네 기록과 배포 ZIP 9개의 SHA-256이 있습니다.

- **점수와 제출 이력**을 구분했습니다. 갱신 직후에는 최신 점수가 100점이고 이전 최고점이 60점입니다. 세 번째 제출 후에는 최신 60점, 이전 최고 100점입니다. .59로 복귀해도 학생 포털의 과제별 점수 새로고침이 동작했습니다.
- **교수자 계정**의 표시 이름과 역할을 대조했습니다. .60의 교수자 API와 수업 화면에 `담당 교수 · 담당 교수자`가 표시됐습니다. 복귀 후에는 .59의 계정명 표시와 메뉴가 돌아왔습니다. 담당 교수자의 서버 운영 상태 조회는 HTTP 403, 익명 및 로그아웃한 세션은 401, 관리자는 200을 반환했습니다.
- **운영 화면**에서 검증된 새 백업 직후 세 번째 제출 전까지 접수·채점·공개 증가가 각각 0건인지 확인했습니다. ‘비교할 수 없음’은 통과로 인정하지 않습니다. 화면 자동 조회가 관리자 세션을 연장하지 않는지도 확인했습니다.
- **장애 복구**는 경로 교체 도중 중단, Next.js 스타일 파일 누락 상황을 재현했습니다. 오래된 백업, 잘못된 지문, 잘못된 복원 확인값과 .60 운영 도구에 연결한 .59 설치 묶음은 거부됐습니다.
- **공용 좌석**에서는 Chrome 탭 복귀 지연, 연결 중단과 복구, 로그아웃, 같은 계정으로 다시 로그인했을 때 이전 세션의 화면 차단을 확인했습니다. 운영 화면과 학생 점수 화면은 1366·1100·768·375·320 CSS px 폭으로 점검했습니다.

이 검수는 한 대의 Apple Silicon Mac에서 합성 수업, 로컬 Nginx HTTPS와 Docker 채점기를 사용했습니다. Google판은 로컬 클라이언트 설정을 확인했습니다. Google 실계정 인증과 외부 Classroom 통신, 교내망 접속, 다수의 실습실 좌석은 검수 범위에서 제외했습니다. Ubuntu 네 설치 파일은 이 절차에서 지문만 확인했습니다. 실제 기관의 배포 승인, 서명 및 재배포 권한은 [상용 출시 기준](../operations/commercial-readiness.md)에 따라 별도로 확인해야 합니다.

## 이미 작성한 기록과 원본 대조

저장소 루트에서 시작합니다. 상위 폴더의 `output`에 원본 디렉터리 세 개를 준비합니다.

- `Autograde-Server-R10.49.59`의 표준판과 Google판 Mac ZIP 두 개
- `Autograde-Server-R10.49.60`의 ZIP 여섯 개, `START.html`, `SHA256SUMS`
- `Autograde-Portal-Update-R10.49.60`의 갱신 ZIP 한 개

아래 검증은 서버를 실행하지 않습니다. [기록 검증기](../../tests/isolated/check_mac_field_receipts.py)가 원본 지문, 실행 순서, 점수, 역할별 권한, 메뉴 배치와 복구 결과를 대조합니다. `cmp`가 출력 없이 성공해야 합니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
run="$(mktemp -d)"
run="$(cd "$run" && pwd -P)"
python3.12 -ISB tests/isolated/check_mac_field_receipts.py \
  --evidence "$PWD/docs/testing/assets/field-mac60" \
  --server "$media/Autograde-Server-R10.49.60" \
  --update "$media/Autograde-Portal-Update-R10.49.60" \
  --output "$run/verified.json"
cmp "$run/verified.json" docs/testing/assets/field-mac60/acceptance.json
```

## 실기기에서 다시 실행

검수 환경은 macOS 27.2.1 ARM64, Python 3.12.7, Playwright 1.66.0, Chrome 159.0.8154.113, Node.js 26.13.0, Nginx 1.31.10과 Docker Engine 28.5.2입니다. 일반 사용자로 실행합니다. 로컬 Docker에 아래 채점 이미지가 있어야 합니다. 원본 ZIP에 들어 있는 오프라인 패키지를 사용하므로 기존 수업 서버를 지정할 필요가 없습니다.

1. 위 절차의 `media`와 `run`을 설정한 터미널에서 프로젝트 개발 의존성과 Playwright가 설치된 Python 3.12 가상환경을 지정합니다. 새로운 시험 환경이 필요하면 별도 폴더에 만듭니다.
2. `node`, `npm`, `nginx`, `docker`, `git`과 Chrome을 준비합니다. 채점 이미지 확인 결과는 `linux/arm64`여야 합니다.
3. 루프백 TCP 18080~18082와 시험 잠금용 UDP 18082가 비어 있을 때 실행합니다. 기존 서비스와 충돌하면 다른 시험 장비를 사용합니다. 탭 전환을 검증하므로 네 조합을 순서대로 실행하고 진행 중에는 Chrome을 조작하지 않습니다.

```sh
# 이미 준비한 QA 환경이 있다면 py에 해당 Python의 절대 경로를 지정하고 이 세 줄은 건너뜁니다.
python3.12 -m venv "$run/qa"
py="$run/qa/bin/python"
"$py" -m pip install '.[dev,server]' 'playwright==1.66.0'

"$py" -IB -c 'from playwright.sync_api import sync_playwright; import cryptography'
"$py" -B -m pytest -q tests/unit/test_mac_field_release.py
docker image inspect --format '{{.Os}}/{{.Architecture}}' \
  docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6

mkdir "$run/mac-install" "$run/mac-update"
for edition in standard google; do
  for mode in install update; do
    "$py" -IB tests/isolated/check_mac_field_release.py "$mode" \
      --media "$media" --edition "$edition" --output "$run/mac-$mode/$edition.json"
  done
done
"$py" -ISB tests/isolated/check_mac_field_receipts.py \
  --evidence "$run" --server "$media/Autograde-Server-R10.49.60" \
  --update "$media/Autograde-Portal-Update-R10.49.60" --output "$run/acceptance.json"
cat "$run/acceptance.json"
```

[실기기 시험기](../../tests/isolated/check_mac_field_release.py)는 실행마다 분리된 임시 경로와 TLS 인증서를 생성합니다. 준비 점검에서는 수명이 짧은 시험용 인증서 때문에 외부 접속 항목에 경고가 발생해야 합니다. 다른 점검 항목에는 경고가 없어야 합니다. 시험이 중단되면 오류 종류와 파일명·행 번호를 확인한 뒤 실패한 조합만 새 결과 경로로 다시 실행하세요. 새 실행에서는 소요 시간과 기록 지문이 달라질 수 있습니다. 새 시험을 판정할 때는 검증기의 `ok`와 판 번호, 네 실행 기록을 확인하세요. 비밀번호, 세션 쿠키, MFA 코드는 시험 증적에 포함하지 않습니다.
