# 동시 로그인과 인증 대기 시험

2026년 12월 29일 한국 시간 · [학생·운영자 대응](../operations/login-pressure.md) · [설치판 지문](assets/seat113/release.json) · [정리 내역](assets/seat113/storage.json)

**판정** · 기관용 Python 수업 평가판 `d833beb51633`의 표준판과 Google 연동판에서 비밀번호를 검사하기 전에 인증 자리가 부족해 거절된 요청이 학번별 시도 제한을 소진하던 문제를 수정했습니다. 이전 [서버 이전 시험](relocation.md) 중 겪은 일시적인 접속 문제는 당시 응답 상태가 없어 동일 원인이라고 단정할 수 없습니다.

## 로그인 재현

Mac에서 각각의 ZIP과 내부 Python 패키지의 SHA-256을 확인한 뒤 별도 프로세스로 실행했습니다. 임시 SQLite와 무작위 비밀번호를 쓰고 ASGI 서버의 루프백 주소에만 연결합니다. 처음 5건은 인증 자리 4개를 모두 점유한 상태에서 한 계정의 올바른 비밀번호로 시도합니다. 자리를 비운 직후 같은 계정으로 다시 로그인합니다. 이어 별도 40개 계정이 각각 정상 조건과 지연 조건에서 동시에 한 번씩 로그인합니다.

| 관측 | [이전 Google 연동판](assets/seat113/pressure-original.json) | [새 표준판](assets/seat113/pressure-standard.json) | [새 Google 연동판](assets/seat113/pressure-google.json) |
| --- | ---: | ---: | ---: |
| 자리가 없어 503을 받은 요청 | 5 | 5 | 5 |
| 그중 Retry-After가 있는 응답 | 0 | 5 | 5 |
| 학번별 시도 기록에 반영된 건수 | 5 | 0 | 0 |
| 자리를 비운 직후 첫 응답 | 429 | 200 | 200 |
| 정상 조건 성공 | 40/40 | 40/40 | 40/40 |
| 비밀번호 확인당 최소 350ms 조건 성공 | 32/40 | 40/40 | 40/40 |
| 지연 조건 응답 시간 95백분위 | 2.883초 | 3.559초 | 3.612초 |

이전 판의 `passed`는 결함 재현 성공을 뜻합니다. 지연 조건은 실제 검증 함수가 350ms보다 빨리 끝나면 차이만큼 기다리게 한 합성 시험입니다. 이전 판의 8건은 빨리 거절됐습니다. 새 판은 동시 검증 4개를 유지하면서 로그인 대기 한도를 2초에서 5초로 늘려 더 많은 요청을 완료합니다. 각 판에서 한 번 측정했으므로 현장 응답 시간이나 수용 인원을 보장하지 않습니다.

새 패키지별로 성공 81건과 인증 혼잡 5건이 기록됐습니다. 별도 회귀 시험에서 오입력 제한, 제한 만료, 전체 요청 한도, 가입·재설정, HTML 로그인, ASGI 앞단에서의 거절과 통계 분류를 확인했습니다. [서버 402건](assets/seat113/regression.json)과 [학생 웹 381건](assets/seat113/web-regression.json)이 통과했고 TypeScript 검사도 통과했습니다. [운영 화면 별도 재검사 126건](assets/seat113/ops-regression.json)은 서버 시험과 겹칩니다.

## 화면과 수업 시험

- [학생 포털 Chrome 시험](assets/seat113/login-web/summary.json)은 새 Next.js 프로덕션 빌드에 합성 응답을 연결했습니다. [390px 혼잡](assets/seat113/login-web/login-503-390.png)과 [1366px 제한](assets/seat113/login-web/login-429-1366.png)을 포함해 밝은 화면과 어두운 화면에서 429와 503을 각각 확인했습니다. 비밀번호를 자동 재전송한 횟수는 0회입니다. 학번과 수업 선택이 남고 비밀번호가 지워지며, 사용자가 다시 로그인하면 원래 과제로 이동합니다.
- [운영 화면 합성 시험](assets/seat113/login-ops/summary.json)은 320~1366px 7개 너비에서 집계 갱신, 스크립트가 없는 표시, 지표가 없는 서버의 숨김 처리를 점검했습니다. [모바일](assets/seat113/login-ops/logins-390.png)과 [데스크톱](assets/seat113/login-ops/logins-1366.png)에는 예시 건수가 표시됩니다.
- [표준판](assets/seat113/installed-standard.json)과 [Google 연동판](assets/seat113/installed-google.json)을 Apple Silicon Mac에 한 판씩 새로 설치했습니다. 로컬 HTTPS, Nginx, Next.js, Python, 격리 채점 작업자 2개를 사용했습니다. 판마다 웹 20명과 IDE 20명의 프로토콜을 시험 클라이언트로 실행했습니다. 접수 40건 후 재제출 40건을 추가하고 공개 대기 40건에서 시험 서버 감독 프로세스를 중단했습니다. 재시작 때 38건이 남았고 최종적으로 80건 모두 접수·공개·영수증 조회·백업 기록이 일치했습니다. 최신 점수와 최고점 내보내기도 확인했습니다.
- 동일한 [독립 빌드 입력](assets/seat113/source.json)으로 두 차례 빌드한 [파일 지문](assets/seat113/assembling.json)이 일치했습니다. [이전 입력과의 차이](assets/seat113/changes.json)는 설치·빌드 대상 기준입니다. 식별자 `d833beb5163349046a0fce4bb3294c4e4b296036`은 이력과 수업 데이터를 제외한 별도 Git 번들의 한 커밋입니다.

## 기존 기록 대조

저장소 루트에서 실행합니다. 설치판을 다시 풀지 않습니다. 설치본은 별도로 받은 신뢰할 수 있는 지문과 비교하세요.

```sh
set -eu
kit="$(cd .. && pwd)/output/Autograde-Portal-Python-d833beb51633"
(cd docs/testing/assets/seat113 && shasum -a 256 -c SHA256SUMS)
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
(cd "$kit-Source" && shasum -a 256 -c SHA256SUMS)
```

| 파일 | SHA-256 |
| --- | --- |
| Autograde-Portal-standard.zip | `4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66` |
| Autograde-Portal-google.zip | `285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02` |
| server.bundle | `bac76e318d393aeb26118ef53a1eb5f3a3104bb2ce6fe273409b94d02b56dc7e` |

## 로그인만 다시 시험하기

일반 사용자로 서버와 시험 의존성을 갖춘 Python 3.12 환경에서 실행하세요. `python`은 해당 환경의 실행 파일입니다. 같은 출력 경로를 재사용하지 않습니다. 이전 판이 없으면 마지막 명령을 생략합니다.

```sh
set -eu
kit="$(cd .. && pwd)/output/Autograde-Portal-Python-d833beb51633"
mkdir -p build
dest="$(mktemp -d "$PWD/build/login-test.XXXXXXXX")"
for edition in standard google
do
  python -IB tests/isolated/login_pressure.py \
    --candidate "$kit/Autograde-Portal-$edition.zip" --output "$dest/$edition"
done
python -IB tests/isolated/login_pressure.py \
  --baseline "$(dirname "$kit")/Autograde-Portal-Python-98d4db2c0858/Autograde-Portal-google.zip" \
  --output "$dest/previous"
```

실제 설치 시험을 다시 할 때는 [설치 시험 의존성과 명령](installed-submissions.md)을 참고해 `tests/isolated/check_installed_class.py`에 위 판별 ZIP과 해당 지문을 지정합니다. 이전 판에 고정된 갱신·이전 도구는 사용할 수 없습니다.

## 용량과 적용 범위

[자동 정리](../operations/build-storage.md) 결과에서 합산 가능한 임시 일반 파일은 2,509,213,870바이트입니다. 최초 시험 클라이언트의 세션 갱신 오류로 남은 합성 DB와 패키지 사본은 수정 후 같은 시험을 다시 통과하고 원본 대조와 사용 여부 확인을 마친 뒤 정리했습니다. Mac 파일 공유 서비스가 잡고 있던 바깥쪽 시험 폴더 3개에는 파일이 남지 않았습니다. 시험별 논리 크기의 합계이며 물리 디스크 여유 공간의 변화는 측정하지 않았습니다.

이번 검증은 학번·비밀번호 방식의 새 평가 설치에 한정합니다. [기존 수업의 갱신·복귀](login-update.md)는 별도 시험에서 다룹니다. 실제 Google 인증, 기관망의 다수 PC, 새 판의 Ubuntu 현장 시험과 교체 장비 복원은 확인하지 않았습니다. 운영 수업의 기존 자료를 덮어쓰지 마세요.
