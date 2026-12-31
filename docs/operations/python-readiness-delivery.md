# R10.49.22-r2 교수자 시연 자료와 R10.49.22 기관 인수

다음 기관 평가판은 [R10.49.23 설치와 교수자 점검 안내](python-delivery-1049-23.md)에서 확인합니다. 아래 절차로 만든 이전 판과 파일을 섞지 마세요. R10.49.23은 같은 판의 R10.49.22 설치에서 갱신할 수 있습니다.

[교수자 5분 시연](python-first-class.md)과 [기관 서버 설치](python-readiness-1049-22.md)는 별도 절차입니다. 아래 명령은 개발팀의 검수 Mac에서 시연 자료를 재현할 때 사용합니다. 기관 설치 ZIP과 검토 ZIP에는 발행자 서명이 필요합니다. 이 문서의 검수 결과는 운영 승인을 대신하지 않습니다.

| 대상 | 전달 단위 | 사용 범위 |
|---|---|---|
| 다른 PC에서 시연할 교수자 | `Autograde-Python-Portable-R10.49.22-r2.zip` | 오프라인 Python 실행, 과제 제작, 학생용 파일 대조, 수업 개설 13단계와 자전거 수업 17장면 |
| 학생 | 출제 도구에서 검토한 `Autograde-Student-…zip` 하나 | 공개 예제 연습 및 답안 저장. 공식 제출은 수업 포털에서 진행 |
| 설치 담당자 | 같은 버전의 설치 ZIP과 검토 ZIP 한 쌍 | 발행자 확인, 기관별 설치와 구성 검토. 교수자 시연용 ZIP은 받지 않아도 됨 |

**시연본과 기존 기관판의 구분**　r2에서는 학생용 파일을 확인하고 공개 범위가 서로 다른 테스트에 동일한 입력이 들어가는 것을 차단합니다. Mac 임시 수업은 r2 표준판을 사용합니다. 기존 기관 설치판과 검토 ZIP은 그대로 보존했으며 이 변경이 들어 있지 않습니다. 기관 전달 전에는 해당 버전의 설치와 갱신, 사용 조건, 서명을 새로 확인하세요.

## 교수자용 파일의 재현과 검사

저장소 루트에서 Bash로 실행합니다. 이 Mac에 준비된 Python 3.12 및 Playwright 환경과 데스크톱 Chrome을 사용합니다. 원본은 `Autograde-Python-Demo.zip`과 R10.49.22의 수업 개설 및 수업 시연 HTML 두 개입니다. 교수자가 사용 중인 실습 폴더를 압축하지 않습니다.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
rel="$out/Autograde-Python-First-Class/operations/R10.49.22"
qa="$PWD/.cache/asgi-acceptance/bin/python"
scratch="$(mktemp -d)"
scratch="$(cd "$scratch" && pwd -P)"
name=Autograde-Python-Portable-R10.49.22-r2.zip
"$qa" -IB scripts/prepare_python_rehearsal.py --portable --materials "$out" \
  --readiness-inputs "$rel" --output "$scratch/$name"
cmp "$scratch/$name" "$out/$name"
unzip -q "$scratch/$name" -d "$scratch/수업 자료"
(cd "$scratch/수업 자료" && shasum -a 256 -c SHA256SUMS)
"$qa" -IB tests/isolated/check_python_rehearsal.py --home "$scratch/수업 자료" --evidence "$scratch/사진"
"$qa" -IB tests/isolated/check_practice_recovery.py --home "$scratch/수업 자료"
"$qa" -IB tests/isolated/check_student_delivery.py --home "$scratch/수업 자료"
"$qa" -IB tests/isolated/check_portable_authoring.py --home "$scratch/수업 자료" --evidence "$scratch/exports"
```

이동 ZIP은 16,995,871바이트이고 SHA-256은 `5538222d985bb7e422e2d55af7ec14f95a85c1fbf550fb9aecbd30ac342dde41`입니다. 공개 연습 실행과 과제 작성의 두 페이지에 연결된 구성 명세 및 고지 14건을 확인합니다. 숨긴 예제와 정답은 학생용 연습 파일에 들어가지 않아야 합니다. 수정한 과제는 재검증 전까지 내려받을 수 없습니다.

## r2 내부 시연 서버의 검수 기록

검수 Mac에서 두 판을 각각 신규 설치하고 합성 학생 20명과 채점 작업자 8명으로 시험했습니다. 설치본 두 개와 각각의 검증 JSON을 아래처럼 대조합니다. 검수 폴더를 새로 만들 때는 빈 경로를 지정하고 `--check`를 생략합니다. 원본 보고서에 있는 로컬 경로나 자유 입력 내용은 요약본에 복사하지 않습니다.

```bash
trial="$out/Autograde-Python-First-Class/operations/R10.49.22-r2"
"$qa" -ISB scripts/build_python_trial_evidence.py \
  --inputs "$PWD/build/python-professor-check/class37/results" --output "$trial" --check
(cd "$trial" && shasum -a 256 -c SHA256SUMS)
```

| 판 | 제출 후 점수가 보일 때까지 p95 | 재제출 후 p95 | 최신 답안 복원 |
|---|---:|---:|---:|
| 표준 | 12.34초 | 12.58초 | 20/20 |
| Google 선택 | 9.43초 | 9.38초 | 20/20 |

각 판에서 웹 제출 40건을 확인했습니다. 수치는 한 장비에서 순차 실행한 측정값입니다. 기관의 성능 보장이나 두 판의 속도 비교에 사용하지 마세요. 외부 Google 계정 인증은 범위에서 제외했습니다.

## 준비된 Mac에서 공식 제출까지 확인

위와 같은 셸에서 진행합니다. Docker Desktop, Linux ARM64 채점 이미지, Git, Chrome, Node.js, 오프라인 의존성 및 전용 프록시가 필요합니다. 아래 경로는 검수 장비 기준입니다. 실행기는 새로운 폴더에 설치합니다. 서버에 배포하거나 기존 수업을 변경하지 않습니다.

```bash
server="$rel/Autograde-Python-Readiness-R10.49.22.zip"
review="$rel/Autograde-Python-Review-R10.49.22.zip"
inputs="$scratch/inputs"
mkdir "$inputs"
cp "$rel/교수자 수업 개설.html" "$rel/교수자 시연 17장면.html" "$inputs/"
cp "$trial/standard.tar.gz" "$inputs/"
proxy="$PWD/build/python-class-demo/test-native-nginx-1.31.10"
export PATH="$PWD/build/python-professor-check/roll17/dependencies/runtime/node/bin:$proxy/commands:$PATH"
export NEXT_TELEMETRY_DISABLED=1
lesson="$scratch/Autograde-Python-Presenter-Mac"
"$qa" -ISB scripts/build_python_acceptance.py --output "$scratch/check.pyz"
"$qa" -IB scripts/prepare_python_rehearsal.py --materials "$out" --output "$lesson" \
  --readiness-inputs "$inputs" --qa "$scratch/check.pyz" --proxy "$proxy" \
  --offline "$out/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip"
cmp "$lesson/$name" "$scratch/$name"
"$qa" -IB tests/isolated/check_python_rehearsal.py --home "$lesson" --mac --evidence "$scratch/mac"
"$qa" -IB tests/isolated/check_practice_recovery.py --home "$lesson"
"$qa" -IB tests/isolated/check_demo_role_recovery.py --home "$lesson"
"$qa" -IB tests/isolated/check_feedback_rehearsal.py --home "$lesson" --desk-review \
  --seat-cycle --evidence "$scratch/rehearsal"
"$qa" -IB tests/isolated/check_live_assignment.py --home "$lesson" --desk-setup \
  --portable "$scratch/exports" --evidence "$scratch/transfer"
"$lesson/실행 환경 점검.command"
```

검사는 위 단계에서 만든 합성 과제와 답안의 지문을 먼저 확인합니다. 임시 포털에서 교수자 파일을 검증하고 공개합니다. 학생이 저장한 `main.py`를 미리 본 뒤 공식 제출해 양쪽 화면에서 100점을 확인합니다. 기존 과제 점수와 새 과제가 구분되고 과제 회수와 종료 후 임시 자료 정리가 이뤄져야 합니다. 실제 Windows 장비에서의 시험과 교수자의 관찰 평가는 별도로 진행합니다.

로그아웃 복구 시험은 학생 A와 교수자만 각각 로그아웃시킵니다. 다시 열기 취소와 확인, 학생 점수 유지, 교수자의 이전 창에 남은 초안, 다른 학생 창의 분리 및 수업 종료 후 정리를 확인합니다. 모의 수업의 로컬 전환 창에서만 요청할 수 있습니다. 기관 포털의 실제 계정 복구 기능과는 별개입니다. 합성 관찰 기록은 교수자가 직접 실습한 결과에 포함하지 않습니다.

## 기관 검토와 인수

같은 셸에서 검증합니다. 두 설치판의 브라우저·서버 구성과 [이전과 같은 원본 자료](python-opening-evidence.md#필요한-원본)를 대조합니다. 새 버전은 반드시 `--readiness`를 사용합니다.

```bash
"$qa" -ISB scripts/build_opening_inventory.py --readiness --opening "$server" \
  --offline "$out/Autograde-Python-R10.49.18/operations/offline" \
  --evidence "$out/Autograde-Python-R10.49.17-review-v2" --output "$review" --check
"$qa" -ISB scripts/build_institution_handoff.py --artifact "$server" --artifact "$review" \
  --output "$scratch/verifier"
diff -r "$scratch/verifier" "$rel/인수점검/verifier"
(cd "$rel" && shasum -a 256 -c SHA256SUMS)
(cd "$rel/인수점검/검토" && shasum -a 256 -c SHA256SUMS)
(cd "$rel/인수점검/verifier" && shasum -a 256 -c SHA256SUMS)
```

확인할 항목은 261행 중 36행입니다. 원문이 직접 연결되지 않은 6행과 독립 버전을 확인하지 못한 8행을 포함합니다. 조건은 중복될 수 있습니다. 설치 장비별 구성과 별도 채점기, IDE, 재배포 조건은 추가 확인이 필요합니다.

검증기 생성 과정에서는 서명을 만들지 않습니다. 담당자가 `인수점검/기관 인수 절차.md`를 따라 서명하고 별도 경로로 발행자 지문을 전달합니다. 임시 키로 수행한 개발팀 내부 시험 결과는 기관 수령 증명으로 쓸 수 없습니다.

## 36개 항목의 근거 확인과 인계

설치 담당자는 `인수점검/근거검토/START.html`을 열고 **설치 대상**에서 실제 설치판과 장비를 선택합니다. 한 대상당 32건입니다. 항목별로 확인할 사항과 근거를 읽고 **사실 확인** 또는 **추가 자료 필요**를 선택합니다. 확인하지 않은 행은 **검토 전**으로 남깁니다. 필요하면 메모에 근거 파일명과 요청할 자료를 적습니다.

기록은 서버로 전송되지 않고 창에도 자동 저장되지 않습니다. **JSON 저장**이나 **CSV 내보내기**로 별도 폴더에 전체 36건을 저장합니다. 같은 명세에서 생성한 원본 파일로 **기록 불러오기**를 사용하세요. 다른 버전, 중복·누락된 항목, 임의의 승인 상태는 거부됩니다. 스프레드시트에서 CSV를 다시 저장하면 형식이 바뀔 수 있어 인계용 원본은 JSON을 권장합니다.

이 부록은 기존 검토 ZIP 밖에서 별도 생성합니다. 새 폴더를 지정하며 기존 작업 기록은 덮어쓰지 않습니다. 아래 명령은 원본 ZIP 두 개와 기종별 설치 자료 4개를 포함한 개발팀 검수 환경에서 실행합니다.

```bash
desk="$scratch/review"
args=(--release-dir "$rel" --previous "$out/Autograde-Python-R10.49.17-review-v2"
      --offline "$out/Autograde-Python-R10.49.18/operations/offline" --output "$desk")
"$qa" -ISB scripts/build_readiness_evidence.py "${args[@]}"
"$qa" -ISB scripts/build_readiness_evidence.py "${args[@]}" --check
(cd "$desk" && shasum -a 256 -c SHA256SUMS)
"$qa" -IB tests/isolated/check_readiness_review.py --home "$desk"
```

예를 들어 `undici/lib/web/fetch`는 네 설치 자료에서 JavaScript 11개가 일치합니다. 비교용 패키지와 고지문은 같지만 진입점 코드가 다르므로 독립 버전을 확정하지 않습니다. 공급자 고지와 소스 대조 기록 역시 현재 패키지 및 내장 명세와 지문이 일치하는 경우에만 연결합니다. 이 부록의 메모나 확인 건수로 계약 검토, 고지 제공, 발행자 서명 또는 운영 승인을 갈음할 수 없습니다.
