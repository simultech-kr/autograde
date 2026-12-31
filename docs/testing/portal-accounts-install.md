# 학생 로그인과 IDE 연결이 포함된 기관 설치판 검증

[전산 담당자와 교수자 안내](../operations/portal-accounts-install.md) · [표준판](assets/seat169/standard.json) · [Google 연동판](assets/seat169/google.json) · [설치 파일](assets/seat169/candidate.json)

**검토판 `6927bcf50145`**를 Apple Silicon의 독립된 빈 경로 두 곳에 한 판씩 설치했습니다. 합성 분반, 학생 두 명, 로컬 HTTPS와 Nginx, Next.js, ASGI, 실제 격리 채점 작업자 두 개를 썼습니다. 이 번호는 설치 소스로 만든 재현용 Git 스냅샷입니다. 개발 브랜치와 별개입니다.

## 기록만 대조

저장소 루트에서 실행합니다. 이 단계에서는 설치 파일, Docker, 로그인, 가상 머신이 필요 없습니다.

```bash
set -eu
records=docs/testing/assets/seat169
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
python3.12 -ISB scripts/check_portal_accounts.py
```

`records_match=true`면 이 판에서 저장한 두 설치 시험과 안내 화면, 빌드 결과가 일치합니다. `candidate_checked=false`이면 실제 설치 파일은 대조하지 않았습니다. 소스 지문 불일치는 변경된 경로를 먼저 검토하세요. 과거 결과는 당시 소스와 함께 보관합니다.

## 전달받은 파일도 대조

설치와 재빌드 없이 두 ZIP, 시작 화면, 원본 번들, 파일 모드와 입력 지문을 검사합니다. 저장 위치가 다르면 `media`를 바꾸세요.

```bash
set -eu
media="$(cd ../output && pwd)/Autograde-Portal-Review-6927bcf50145"
python3.12 -ISB scripts/check_portal_accounts.py --candidate "$media/candidate"
```

`candidate_checked=true`와 `installed_now=false`가 함께 표시됩니다. 매체가 없거나 다른 판이면 실패합니다. 서버가 가동 중인지 판단하는 명령은 아닙니다. 현 작업본도 동일해야 한다면 `python3.12 -ISB scripts/portal_source_bundle.py --inspect | cmp - "$media/candidate/source/inputs.json"`으로 대조합니다.

## 확인한 결과

| 항목 | 결과 |
| --- | --- |
| 소스 | 설치 대상 482개와 빌드 입력 19개를 검증했습니다. 이전 판의 477개와 구분합니다. 후보 지문은 `523a7b0bf24ef63969effabb28772fc2a3ce2db4e0eb5cf1de5649638f994fa1`입니다. |
| [오프라인 안내](assets/seat169/landing.json) | Chrome에서 375·1366px, 밝고 어두운 테마, 신규·복원 선택, 표준·Google판 16가지 조합의 키보드 접근과 다운로드를 확인했습니다. 외부 요청 0건입니다. |
| [준비 명령](assets/seat169/prepare.json) | 두 ZIP에서 시작 안내를 확인했습니다. 같은 폴더로 재실행하면 중단되고 안내 파일이 보존됐습니다. |
| 설치와 수업 | 초기 관리자 미등록 상태에서 시작을 막고 중단된 등록을 재개했습니다. MFA, 교수자 권한, 성적과 개인별 PDF의 공개 전후, 교수자 메모 비공개를 확인했습니다. |
| 학생 교대 | 시험용 API 클라이언트가 코드를 수령하고 과제를 내려받았습니다. 격리 채점 결과는 처음 100점, 재제출 60점입니다. Chrome의 두 프로필로 교대하고 이전 화면에서 학번이 사라지는지 확인했습니다. 기존 IDE API 연결은 그때까지 유효했고 학생이 해제한 뒤 조회 시 401을 받았습니다. 두 학생이 다시 로그인했을 때 최신·이전 최고점과 미제출 구분이 유지됐습니다. |
| Google 연동 | 설치한 Python 환경의 모듈과 임시 SQLite를 사용했습니다. 모의 제공자로 양쪽 인증 완료 순서, 쿠키 분리, 교수자 조회 종료와 뒤늦은 응답 거부, 학생 로그인 유지를 확인했습니다. [두 탭 브라우저 시험과 실제 기관 확인 항목](google-classroom-session.md)은 별도로 관리합니다. |
| [회귀 검사](assets/seat169/regression.json) | 334건 통과, 건너뜀 0건. 첫 실행에서 확인한 Ubuntu 과거판 재현 오류 3건을 수정했습니다. 기존 시험에서만 정확한 입력 지문을 확인하고 여섯 줄의 차이를 메모리에서 되돌립니다. R10.49.55부터 .61까지 기존 지문을 대조합니다. |

표준판 684,741,509바이트와 Google판 692,127,364바이트의 임시 작업 파일을 성공 후 삭제했습니다. 각 `summary.json`에 `scratch_removed=false`와 `retained_empty_directories=4`가 함께 있습니다. 모두 파일 0개와 빈 경로 4개를 확인한 결과입니다. 사용 중인 Docker 공유 폴더는 강제로 지우지 않습니다.

## 새로 설치해 시험할 때

전용 Apple Silicon 시험 장비에 지정 채점 이미지, 로컬 wheel 및 npm 캐시, Python 3.12, Node.js, Nginx, Chrome과 Playwright가 준비되어 있어야 합니다. 다른 서버나 시험이 사용 중인 포트를 비우려고 프로세스를 중지하지 마세요. 아래 명령은 두 판을 순서대로 처리하며, 첫 오류에서 멈춥니다.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$run"
  "$PY" -IB tests/isolated/check_portal_accounts_install.py \
    --media "$(cd ../output && pwd)" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
  test -f "$run/test/summary.json"
done
```

설치나 정리에 실패하면 작업 자료를 보존합니다. [실패와 점유 확인](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)을 먼저 진행하세요. 재현용 설치 ZIP과 소스는 한 묶음만 보관합니다. 학생 계정, 수령 코드, 토큰, 원본 답안이나 로그를 결과 기록에 옮기지 마세요.

## 운영 적용 전 남은 범위

이번 검증에서 IDE는 API 클라이언트로 대체했습니다. 직전 판에서의 갱신과 복귀는 [별도 시험](portal-connection-update.md)을 마쳤습니다. 실제 PC의 작업 폴더 정리, 학교 네트워크, 기관 Google 계정과 Classroom, 새 Ubuntu판과 교체 장비의 백업 복원은 각각 별도 검증이 필요합니다. 이전 판의 시험 결과를 이 판의 출하 근거로 사용하지 않습니다.
