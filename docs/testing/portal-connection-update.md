# 학생 연결 관리 갱신과 복귀 시험

[진단판의 검증 범위와 기록 대조](assisted-update.md) · 아래 결과는 앞서 시험한 기존 갱신 도구의 기록입니다.

[전산 담당자 안내](../operations/portal-connection-update.md) · [표준판](assets/seat170/standard.json) · [Google 연동판](assets/seat170/google.json) · [안내서 검사](assets/seat170/guide.json) · [회귀 검사](assets/seat170/regression.json)

**Apple Silicon Mac에서 두 판의 갱신·복귀 통과**. Python 기관 설치본 `7b9bba1fb0d4`에 합성 수업을 만들고, 같은 판 `6927bcf50145`로 갱신한 뒤 두 학생의 재제출을 받았습니다. 직전 프로그램으로 복귀한 다음 갱신 후의 제출물, 점수, 접근 권한을 다시 확인했습니다. 두 판을 순서대로 시험했고 각 판에서 기존 프로그램, 갱신판, 복귀한 프로그램을 HTTPS로 기동했습니다.

## 관찰 결과

| 검사 | 결과 |
| --- | --- |
| 프로그램과 원본 | 설치 목록 480개에서 485개로 변경됐습니다. 두 판 모두 추가 5개, 내용 변경 58개, 삭제 0개입니다. Python wheel과 소스를 대조했습니다. 다른 판, 바뀐 파일, 잘못된 전환 방향을 거부했습니다. |
| 첫 기동 | 첫 관리자 등록 직전 `recover-upgrade`를 실행해 미완료 작업이 없을 때 서비스 잠금 파일이 만들어지지 않는지 확인했습니다. `setup-status`의 `create` 상태를 유지하고 실제 계정을 등록했습니다. |
| 실행 중 계획 | 관리자 MFA와 교수자 권한을 등록하고 수업을 개설했습니다. 서버가 실행 중일 때 계획을 조회한 뒤 서버가 계속 실행 중이고 변경이 없다는 응답을 확인했습니다. |
| 정지 중 갱신과 복귀 | 두 방향 모두 오래된 백업을 거부하고 최신 백업을 두 번 대조했습니다. 각 전환 직전과 직후, 복귀 수업 종료 후 새 백업으로 복원 연습을 마쳤습니다. 복원 연습은 실제 수업 DB를 덮어쓰지 않았습니다. |
| 수업과 설정 | 갱신 전후 44개, 복귀 전후 47개 파일의 지문이 일치했습니다. 수업 데이터, 설정, Nginx, DB가 포함되며 SQLite 공유 메모리는 제외했습니다. 개인별 자료 2개와 공통 자료 0개를 구분했습니다. 시험지는 0개여서 실제 시험지 내용은 별도 확인 대상입니다. |
| 재제출 | 학생 A는 100점에서 60점으로, 학생 B는 60점에서 100점으로 변경됐습니다. 복귀 후에도 각각 최신 60·100점과 이전 최고 100·60점이었습니다. 최종 백업에 네 제출이 모두 남았습니다. |
| 코드와 성적 | 판별로 본인 답안 다운로드 12건을 원본과 대조했고 다른 학생의 답안 조회 8건을 거부했습니다. 개인별 PDF와 성적의 노출 범위, 동의 철회, 보고서 2개 버전과 최초 제출 연결, 학기 정산의 최신·최고점 내보내기를 확인했습니다. |
| IDE 연결 해제 | 갱신판의 학생이 로그인 1개, 승인 대기 1개, 미사용 수령 코드 1개를 확인해 해제했습니다. 해제 직후와 복귀 후에 결과 조회 401, 토큰 갱신 401, 승인된 기기 연결 400, 미사용 코드 수령 403을 확인했습니다. 웹 세션은 연결 해제 직후 유효했고 직전 웹 로그인은 서버 재기동 후 거부됐습니다. |
| Google 연동판 | 갱신된 설치 환경에서 모의 제공자로 두 인증 완료 순서, 학생과 교수자 연결 분리, Classroom 조회 종료와 이전 응답 거부를 확인했습니다. |
| 중단 복구 | 새 전환에 대해 갱신과 복귀 중 13개 시점에서 합성 시험의 하위 프로세스를 종료하고 기록을 다시 읽었습니다. 변경 확정 전은 직전 프로그램, 확정 후는 변경된 프로그램을 확인했습니다. 실제 전원 차단은 시험하지 않았습니다. |

회귀 검사 22개 파일에서 **957건 통과, 건너뜀 0건**입니다. 수업 시험은 실제 채점 작업자 두 개와 IDE API 클라이언트를 사용했습니다. 학교 네트워크, 실습실 PC, 실제 Google 계정, 서명 및 기관 인수는 별도 확인 대상입니다. [Ubuntu 24.04에서의 후속 시험](ubuntu-connection-update.md)은 별도로 기록했습니다. 신규 설치와 갱신용 ZIP은 [같은 원본](portal-accounts-install.md)을 사용합니다.

## 기록과 배포 파일 대조

저장소 루트에서 실행합니다. 아래 명령은 서버를 시작하지 않습니다. 이전 배포물까지 보유한 검증 장비에서 사용하세요. 전환 도구와 안내는 메모리에서 재생성해 대조합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/seat170"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
media="$(cd ../output && pwd)"
kit="$media/Autograde-Portal-Update-6927bcf50145"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_connection_update.py --check --output "$kit"
python3.12 -ISB scripts/check_portal_snapshot.py --candidate "$media/Autograde-Portal-Review-7b9bba1fb0d4/candidate"
python3.12 -ISB scripts/check_portal_accounts.py --candidate "$media/Autograde-Portal-Review-6927bcf50145/candidate"
```

전달 도구를 새로 만들 때만 `--check`를 빼고 비어 있는 상위 경로에 새 폴더 이름을 지정합니다. 기존 배포물은 교체하지 않습니다. 이전 전환 도구 `2dd0e0b5835f`의 원본 재현도 점검했습니다. 변경된 개발 파일의 지문으로 과거 시험 기록을 갱신하지 않습니다.

## 안내서만 검사

[데스크톱](assets/seat170/light-1366.png) · [어두운 테마의 휴대폰 화면](assets/seat170/dark-390.png)

Chrome에서 인터넷과 JavaScript를 끄고 폭 8종, 테마 2종, 설치판 2종을 조합했습니다. 32개 배치와 키보드 링크 17개, 인쇄 화면, Bash 명령 12개 구문, 갱신·복귀 각각의 확인란을 점검했습니다. 다시 확인할 때는 아래처럼 이미지 저장을 생략합니다.

```bash
set -eu
kit="$(cd ../output && pwd)/Autograde-Portal-Update-6927bcf50145"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_connection_guide.py \
  --guide "$kit/START.html" --tool "$kit/Autograde-Update-6927bcf50145.pyz" \
  --updater-sha256 ca828a4e6874ac09332fc53489b86949fc3b80070572671dc43339b7b5e10294
```

## 합성 수업 재시험

설치 프로그램과 전환 로직이 변경되면 지문과 전환 범위를 먼저 검토합니다. 전용 Mac에서 [신규 설치 시험](portal-accounts-install.md#새로-설치해-시험할-때)에 쓰는 채점 이미지와 Python, npm 캐시, Node.js, Nginx 환경을 준비합니다. 한 번에 한 판만 진행하도록 아래 명령을 한 번 실행합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd)"
kit="$media/Autograde-Portal-Update-6927bcf50145"
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$run"
  "$PY" -IB tests/isolated/check_connection_update.py \
    --updater "$kit/Autograde-Update-6927bcf50145.pyz" \
    --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
  test -f "$run/test/summary.json"
done
```

성공한 두 시험에서 임시 작업 파일 1,238,606,046바이트와 1,253,325,676바이트를 정리했습니다. 합계 2,491,931,722바이트는 누적 논리 크기입니다. `scratch_removed=false`와 `retained_empty_directories=4`는 Docker 공유를 위해 각 시험에서 빈 경로만 보존한 기록입니다. 두 경로 모두 남은 작업 파일이 0개였습니다. 시험 중단 시 [임시 작업 경로 확인](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)부터 진행하세요. 실제 운영자의 백업과 직전 실행 환경은 보존합니다.
