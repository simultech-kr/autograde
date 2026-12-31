# 시험 수업 40명 동시 제출과 마감 후 조회

2026년 12월 29일 한국 시간 · [교수자와 전산 담당자의 대응 절차](../operations/installed-submissions.md) · [시험 기록 지문](assets/seat105/SHA256SUMS)

**두 설치판에서 각각 40명이 두 번씩 제출했습니다.** 마감 약 25초 전 두 번째 접수 직후 시험 서버의 관리 프로세스를 종료했습니다. 두 판 모두 재시작 때 남은 38건이 처리됐고 마감 후 접수 80건과 채점 결과 80건을 확인했습니다. 40명의 실제 PC나 학교 네트워크의 성능은 별도로 확인해야 합니다.

## 수정한 동작

[기존 표준판](assets/seat105/baseline.json)에서 같은 접수 키로 다른 소스를 전송하면 HTTP 409가 반환됐지만 거절한 파일이 보관소에 남았습니다. 공식 제출은 1건, 점수는 60점이었습니다. 이 기록의 `passed`는 재현 시험이 끝났다는 뜻입니다. 기능 판정은 `admission_check_passed: false`입니다.

수정판은 IDE 업로드를 비공개 임시 경로에서 읽고 크기와 형식을 검사합니다. 새 접수로 인정할 때 DB 기록을 준비한 다음 파일을 게시하고 트랜잭션을 완료합니다. 중복·충돌·권한 상실·마감·한도 초과 시 임시 사본을 정리합니다. 파일 게시 중 예외가 나면 접수도 취소됩니다. 게시 직후 DB 커밋 전에 전원이 끊기는 경우에는 참조 없는 파일이 남을 수 있습니다. 기존 파일이나 다른 제출에서 참조하는 파일은 자동 삭제하지 않습니다.

## 측정 결과

| 항목 | [표준판](assets/seat105/standard.json) | [Google 선택판](assets/seat105/google.json) |
| --- | ---: | ---: |
| 포털 API / IDE API 동시 사용자 | 20 / 20명 | 20 / 20명 |
| 첫 접수 응답 95백분위 / 최대 | 0.514 / 0.654초 | 0.468 / 0.559초 |
| 첫 접수부터 점수 공개 95백분위 / 최대 | 28.488 / 29.792초 | 28.788 / 30.156초 |
| 마감 직전 접수 응답 95백분위 / 최대 | 0.333 / 0.357초 | 0.330 / 0.359초 |
| 명시적 재전송 / 중복 접수 | 8 / 0건 | 8 / 0건 |
| 관리 프로세스 종료 직후 미공개 / 재시작 때 미공개 | 40 / 38건 | 40 / 38건 |
| 마감 후 조회한 접수번호 / 백업에서 확인한 접수 | 80 / 80건 | 80 / 80건 |
| 거절한 별도 코드의 신규 보관 | 없음 | 없음 |

- Apple Silicon Mac 한 대에서 Nginx와 로컬 HTTPS, Next.js, SQLite, Linux ARM64 채점 컨테이너와 작업자 2개를 사용했습니다. 각 판을 독립적으로 설치했습니다. 동일한 교수자 계정이나 학생 데이터를 공유하지 않습니다.
- 관리자 MFA와 교수자 수업 권한, CSV 등록, 합성 학생 가입과 활성화, 동시 로그인을 거쳤습니다. IDE 쪽은 수령 코드와 시작 파일 다운로드를 포함합니다. 마감 설정 등 일부 준비 과정은 시험 도구가 서비스 함수를 호출합니다.
- 60점에서 100점, 100점에서 60점으로 바뀌는 학생을 반씩 배치했습니다. 학생별 최신 결과, 이전 최고점, 웹 이력과 각 접수 키를 대조했습니다. 교수자 학기 정산 CSV 및 ZIP에서 최신·최고 정책별로 선택된 코드와 점수를 확인했습니다. 결과 재확인은 최대 10명씩 진행했습니다.
- 종료 대상은 시험 도구가 직접 시작한 관리 프로세스입니다. 실행 중인 작업자 두 개가 처리 중인 건을 마치고 종료한 뒤 같은 경로에서 재시작했습니다. 별도의 [작업자 장애 6건](assets/seat105/worker.json)은 두 ZIP에 공통인 Python wheel로 SQLite 기록 전후의 강제 종료를 시험했습니다. 여기에는 모의 채점기를 사용했습니다.
- [회귀 검사 212건](assets/seat105/regression.json)은 독립 클라이언트로 25명 동시 제출, 콘텐츠 중복 저장 방지, 요청 충돌, 저장 실패, 세션 종료와 마감 경계 등을 다룹니다. 설치 시험 중 마감 뒤에도 다운로드 권한을 요구하던 검사 코드를 고쳤습니다. 위 표는 수정 후 처음부터 끝까지 성공한 실행만 집계했습니다.
- 외부 Google 인증과 Classroom, 실제 IDE 화면, 학교망, 동시 40명 초과, 정전, 새 장비에 백업 복원은 이 시험 범위에 없습니다. 이 기록은 기관 도입 전의 내부 평가 자료입니다.

## 전달본

`Autograde-Portal-Python-575f6dc0dd68`의 [제작 결과](assets/seat105/release.json)와 `Autograde-Portal-Python-575f6dc0dd68-Source`의 [입력 기록](assets/seat105/source.json)을 함께 보관합니다. [두 번의 독립 제작](assets/seat105/build.json)에서 두 ZIP, 설치 안내, 배포 목록과 지문 목록이 일치했습니다. `575f6dc0dd68`은 지정된 설치·빌드 입력으로 만든 평가용 소스 스냅숏입니다. 원격 저장소의 커밋을 가리키지 않습니다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Portal-standard.zip` | `2b8a6d959165c07b1c8ab9201f91dcc325890f9ebc2a2fa265a91b4bd13c8a2b` |
| `Autograde-Portal-google.zip` | `ae08b7d55207986255f41b52b99a8f57080d76cfde58c21c2f49d81cf23a7cd1` |
| `server.bundle` | `3b287a085a13b3ec830f832da3d2a51d87ed077ff6f66f0e18db6fc19c612b5d` |

## 기록만 다시 확인

저장소 루트에서 실행합니다. 표준 라이브러리만 사용하며 설치 사본이나 임시 서버를 만들지 않습니다. 두 ZIP의 실제 내용, 공통 wheel, 재시작 전후의 경로 점검, 접수와 결과 수, 중단 복구 시험 기록을 대조합니다. 파일 무결성 대조는 기관 서명 검증과 구별됩니다.

```sh
set -eu
media=../output/Autograde-Portal-Python-575f6dc0dd68
records=docs/testing/assets/seat105
(cd "$media" && shasum -a 256 -c SHA256SUMS)
(cd "$media-Source" && shasum -a 256 -c SHA256SUMS)
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_worker_commit_operator.py --media "$media" --verify-records "$records"
```

## 재시험과 정리

[기존 설치 시험의 준비 사항](installed-rubrics.md)과 같은 조건에서 전용 Mac의 개발용 Python 환경을 사용합니다. Docker에 아래 이미지가 있어야 합니다. 두 판의 승인된 오프라인 캐시에 각각 `wheels`와 `npm/_cacache`가 필요합니다. 기존 서비스가 실행되는 장비에서 재현하지 마세요. 경로를 실제 위치에 맞춥니다.

```sh
set -eu
umask 077
media=../output/Autograde-Portal-Python-575f6dc0dd68
offline=/path/to/airgap
py=.cache/asgi-acceptance/bin/python
image=docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6
folder=$(mktemp -d /private/tmp/agcl.XXXXXXXX)
printf '%s\n' "$folder"
for edition in standard google
do
  case "$edition" in
    standard) pin=2b8a6d959165c07b1c8ab9201f91dcc325890f9ebc2a2fa265a91b4bd13c8a2b ;;
    google) pin=ae08b7d55207986255f41b52b99a8f57080d76cfde58c21c2f49d81cf23a7cd1 ;;
  esac
  "$py" -IB tests/isolated/check_installed_class.py --operator "$edition" \
    --archive "$media/Autograde-Portal-$edition.zip" --sha256 "$pin" \
    --image "$image" --offline "$offline/$edition" --output "$folder/$edition"
done
"$py" -IB tests/isolated/check_worker_commit_operator.py --media "$media" --output "$folder/worker"
```

성공 시 각 출력 아래 `summary.json`의 `scratch_removed`가 참이 되고 전용 작업 사본이 제거됩니다. 실패 시 다음 판으로 넘어가지 않고 진단 자료를 유지합니다. [이번 정리 기록](assets/seat105/storage.json)의 3,827,394,418바이트는 성공한 시험과 원인 해결 뒤 확인한 재현 환경, 중간 제작 사본의 논리 크기 합계입니다. 정리 당시 가상 머신에서 열려 있던 2,509,107바이트는 제외했습니다.
