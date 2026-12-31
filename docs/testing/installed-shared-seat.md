# 기관 설치본에서 학생 교대 확인

[전산 담당자 점검표](../operations/portal-seat-check.md) · [학생용 안내](../operations/python-student-seat.md#여러-탭을-사용하는-수업) · [파일 정리 정책](../operations/build-storage.md#학생-포털과-수업-화면의-교대-시험)

2026년 12월 29일에 [표준판](assets/seat148/standard.json)과 [Google 연동판](assets/seat148/google.json)을 각각 새로 설치해 검사했습니다. 두 판 모두 학생 A의 과제 수령·제출·재제출, 자리 교대 후 B의 점수와 자료 구분을 통과했습니다. 외부 기관의 실제 학생이나 계정은 사용하지 않았습니다.

| 확인한 항목 | 결과 |
| --- | --- |
| [검토용 설치본](assets/seat148/candidate.json) | 독립 빌드 원본 `2dd0e0b5835f`. 설치 입력 474개에 배포 파일 3개를 더한 477개 파일을 판별로 확인했습니다. 중복 준비는 거절하고 재설치는 기존 설치로 인식했습니다. |
| 교수자와 학생 | MFA 등록, 수업 생성, 권한 부여 전 접근 차단, 합성 학생 2명 가입·활성화, 과제와 보고서 등록을 확인했습니다. |
| 개인별 PDF·성적표 | 각자 받은 PDF 원본을 바이트 단위로 대조하고 각자에게 공개한 값만 표시되는지 확인했습니다. 학생 B에게 A의 제출 결과가 보이지 않았습니다. |
| 과제 수령·채점 | Chrome에서 수령한 코드를 IDE와 같은 API로 교환했습니다. 시작 파일을 확인하고 Docker 채점기에 정답과 부분 정답을 차례로 제출했습니다. 최신 60점, 이전 최고 100점으로 표시됐습니다. |
| 교대·로그아웃 | Next.js에서 로그아웃한 뒤 수업 화면 다섯 탭의 학생 본문이 비워졌습니다. 반대로 수업 탭에서 로그아웃할 때 보고서 미저장 경고를 취소하면 초안이 유지됐습니다. |
| 연결 오류 | 프록시의 HTML 403과 불완전한 JSON은 재시도 화면을 유지했습니다. 서버가 로그아웃을 처리한 후 브라우저 코드에 응답이 전달되지 않은 경우 로그인 상태를 다시 확인했습니다. 중복 요청은 없었습니다. |
| [소스에서 추가 검사](assets/seat148/chrome.json) | Chrome의 22개 확인 항목에 동일 학번 재로그인, 이전 탭 재시도, 뒤로·앞으로 이동, 탭 알림 차단, 자바스크립트 비활성 상태가 포함됩니다. |
| [회귀시험](assets/seat148/tests.txt) | 567건 통과. 과거 R10.49.48~50 Git 번들은 보관 당시의 지문·커밋·파일별 목록으로 대조했습니다. 신규 설치판은 현재 빌드의 필수 입력 검사를 유지합니다. |

## 같은 네트워크의 60석

실제 Nginx 1.31.10과 시험용 응답 서버를 사용했습니다. 같은 IP에서 TLS 연결 60개를 먼저 열고 네 종류의 요청을 순서대로 보냈습니다. 이전 요청이 실패한 좌석에도 다음 요청을 보내 각 경로의 제한을 독립적으로 확인했습니다.

| 경로 | [수정 전 429](assets/seat148/proxy-before.json) | [수정 후 429](assets/seat148/proxy-after.json) |
| --- | ---: | ---: |
| 점수 페이지 | 0 | 0 |
| 로그인 상태 조회 | 19 | 0 |
| 로그아웃 | 60 | 0 |
| 로그인 화면 복귀 | 60 | 0 |
| 총 240건 | **139** | **0** |

수정 후에는 읽기 전용 수업 화면, 로그인 상태 조회, 로그아웃이 각각 별도 요청 한도를 사용합니다. HTML과 Next.js의 로그아웃은 하나의 한도를 공유합니다. 로그인 시도 제한은 유지했습니다. 동시 채점 처리량이나 실제 캠퍼스 네트워크의 지연은 이 측정에서 다루지 않았습니다.

## 기록만 대조

저장소 루트에서 실행합니다. 시험한 판과 파일이 같으면 설치본을 새로 만들 필요가 없습니다. 마지막 두 단계는 시험 당시의 배포 폴더가 있는 장비에서만 실행합니다.

```sh
proof="$PWD/docs/testing/assets/seat148"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_portal_candidate.py verify \
  --candidate ../output/Autograde-Portal-Review-2dd0e0b5835f/candidate \
  --candidate-sha256 d39013b8ce3e8c3516ec9763e58627b0dd543c3d89723f9350e3c6f4cd1abbb4
```

## 재시험

Apple Silicon Mac의 일반 계정으로 실행합니다. 시험 장비에는 Python 3.12와 Playwright, Chrome, Node.js 26, Nginx, 오프라인 의존성, 검증한 Linux ARM64 채점 이미지가 준비돼 있어야 합니다. 다음은 개발 장비의 예입니다. 운영 서버와 분리된 장비에서만 수행하세요. `PY`는 시험 의존성이 있는 Python 경로입니다.

```sh
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
PYTHONPATH=src "$PY" -B tests/isolated/check_seat_proxy.py
mkdir -p build
run=$(mktemp -d "$PWD/build/seat-check.XXXXXXXX")
PYTHONPATH="$PWD:$PWD/src:$PWD/scripts:$PWD/tests/isolated" "$PY" -B tests/isolated/check_student_shared_seat.py --output "$run"
media=$(cd ../output && pwd)
for edition in standard google; do
  tmp=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  "$PY" -IB tests/isolated/check_installed_shared_seat.py \
    --candidate "$media/Autograde-Portal-Review-2dd0e0b5835f/candidate" \
    --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" \
    --output "$tmp/test"
  cat "$tmp/test/summary.json"
done
```

이 시험은 Mac의 로컬 HTTPS에서 설치 ZIP 두 개를 한 판씩 사용했습니다. 브라우저에는 이 시험의 인증서 공개키만 예외로 지정했습니다. 외부 Google 인증과 Classroom, 실제 학생 IDE, 원격 기관망, 기존 설치의 운영 데이터 이전, 서명 및 운영 승인은 이번 시험 범위에 포함되지 않습니다.

## 정리 결과

[정리 기록](assets/seat148/retired.json)에서 정리한 파일의 누적 논리 크기는 **4,139,870,266바이트**입니다. 여러 차례 생성하고 제거한 사본의 합이며 디스크 가용 용량의 증가분과 다릅니다. 웹 시험을 의도적으로 중단한 두 경우 모두 오류 직후에는 기존 빌드를 보존하고, 같은 입력으로 성공한 뒤 기존 사본과 새 사본이 모두 제거된 것을 확인했습니다.

설치 시험 중 Docker가 점유한 경로는 네 곳에 각각 빈 디렉터리 네 개만 남았습니다. 이 경우 `scratch_removed`가 거짓이고 `retained_empty_directories`가 4입니다. 파일이 남았거나 통과 기록이 없으면 정리 완료로 처리하지 않습니다. 이번 시험 도구를 조정하는 동안 중단된 사본도 해당 경로와 원본 지문, 재시험 성공, 파일 변경 및 점유 여부를 대조한 뒤 정리했습니다.
