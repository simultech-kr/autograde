# 수업 준비 점검의 지원 요약과 기종별 고지 검토

**2026년 12월 30일 · macOS Apple Silicon · Python 3.12 · Chrome 159 · 내부 검증**

[관리자 화면 사용법](../operations/institution-operations.md#설치판-확인과-지원-요청) · [설치판 식별](../operations/portal-desk.md#지원-요약에-판-이름-미등록이-보일-때) · [공급사 고지 검토](../operations/portal-disclosure.md) · [출하 판단](../operations/commercial-readiness.md)

## 무엇을 확인했나

| 대상 | 확인한 결과 | 근거 |
| --- | --- | --- |
| 관리자 운영 | 978건 통과. 개인 관리자 인증 후 점검 요청, 일반 교수자·읽기 전용·폐기 세션 거절, 점검 만료와 복구를 포함한다. | [시험 목록](assets/grade185/operations.json) · [HTTP 시험](../../tests/integration/test_operations_support_reasons_http.py) |
| 점검 사유 | 같은 시점의 연결 오류와 인증서 만료를 함께 표시했다. 이미지 조회와 예제 실채점, 자원 부족과 검증 실패를 구분했다. 미등록 문자열·다른 항목의 코드와 과거 성공은 배제했다. | [상태 전이와 길이 제한 시험](../../tests/unit/test_operations_reasons.py) |
| 화면과 저장 | 내부 화면 응답 지연에서 점검 중을 거쳐 JavaScript 배포 불일치로 바뀌는 경우를 재현했다. 늦은 응답은 무시하며 읽는 중인 미리보기는 명시적으로 새 결과를 반영할 때까지 유지했다. | [4개 화면 조합과 다운로드 8건](assets/grade185/handoff.json) · [복사 거절 등 기존 6개 조합](assets/grade185/preview.json) |
| 기관 시험 패키지 | 391건 통과. 시험 빌드에서 빠졌던 교수자 수업 현황판 모듈 2개를 포함하고 누락된 Python 모듈은 빌드 전에 안내한다. 임의의 로컬 파일을 자동 포함하지 않는다. | [소스 선택과 검증 결과](assets/grade185/packaging.json) |
| 시험판 서버 | 두 판의 서버 wheel을 각각 임시 폴더에 오프라인으로 설치했다. 모듈 275개의 로컬 의존성과 지원 화면 표시, 같은 wheel 지문을 확인했다. | [표준판](assets/grade185/standard.json) · [Google 연동판](assets/grade185/google.json) |
| 검토판 고지 | 원본 연결과 명세, 소스 묶음 관련 58건 통과. 6개 조합의 TXT·JSON, 보충 원문·요청서 다운로드 64건을 확인했다. 6개 가로 폭과 두 테마에서 조합별 표시를 검사했다. | [시험 목록](assets/grade185/notice-tests.json) · [72개 화면 조합](assets/grade185/notices-browser.json) · [명세와 고지 지문](assets/grade185/notices.json) |

세 자동 시험 묶음은 서로 다른 시험 모듈로 구성했다. 재실행 건수와 별도 브라우저 시험을 합산하지 않는다. 브라우저 시험은 합성 자료와 실제 화면 코드를 사용했다. 클립보드는 모의로 처리했고 저장된 파일의 UTF-8 바이트를 비교했다. 다운로드 동작은 사용자가 파일마다 버튼을 누르는 간격으로 시험했다.

## 설치 전후에 구분할 사항

- **개발 소스**에는 지원 요약 이동과 사유 표시가 있다. 이 시험의 wheel은 로컬에 설치한 뒤 임시 폴더를 정리했다. 운영 서버, 기존 설치 ZIP, 인증 정보와 학생 자료는 변경하지 않았다. 실제 학교 장비에서의 재설치나 Google 실계정 연동 시험은 포함하지 않았다.
- **설치 검토판 `e0d6c0c18db4`**에서 추출한 구성품은 그 설치 ZIP에만 적용된다. [4개 설치 원본 목록 지문](assets/grade185/manifests.json)을 대조했다. 지원 요약의 16자리 지문은 설치판을 찾을 때만 사용한다. 기존 설치판의 지원 요약에는 새 코드가 없다.
- **AMD64**는 [가상 서버의 두 번째 실패](readiness-delivery.md#amd64-설치-중단과-재시험) 이후 세 번째 가상 서버를 만들지 않았다. 개별 원인을 알 수 없는 기존 기록은 실패로 유지한다. 실물 장비에서 설치와 갱신 후, 관리자는 **수업 준비 → Python 3.12 예제 채점 포함 → 준비 상태 점검**을 실행한다. 다섯 항목의 상태와 실채점 성공을 확인한다. 이상이 있으면 재시작 전에 지원 요약을 저장하고 기관 내부용 상세 진단과 대조한다. 설치·갱신·복귀와 새 설치판의 전체 기능 검증이 남아 있다.

## 기존 결과만 확인

아래 소스 지문은 이 시험 당시의 파일을 가리킨다. [후속 점검 이력 검증](operations-history.md#기록만-다시-확인하기)에서 바뀐 화면과 서버 코드는 후속 목록과 대조한다.

저장소 루트에서 수행한다. 설치를 시작하거나 학생 데이터를 읽지 않는다. 마지막 행은 공급사 원본이 있는 장비에서만 실행한다.

```bash
set -eu
shasum -a 256 -c docs/testing/assets/grade185/source.sha256
(cd docs/testing/assets/grade185 && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/export_portal_notices.py --media ../output --check
```

## 변경 후 검증

실행할 Python에 Playwright와 Chrome이 필요하다. 첫 시험은 [관리자 점검 완료와 응답 순서](../../tests/isolated/check_support_reasons_view.py), 두 번째는 [보충 자료와 선택 기종별 원문](../../tests/isolated/check_portal_notices.py)을 검증한다.

```bash
set -eu
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_support_reasons_view.py
"$py" -IB tests/isolated/check_portal_notices.py \
  ../output/Autograde-Notice-Review-e0d6c0c18db4.html ../output docs/testing/assets/grade185/notices.json
```

서버와 패키지 입력이 바뀌면 [운영 회귀 검증](operations-support.md#새로-확인할-때)을 진행한다. 소스 선택을 바꾸었을 때는 [설치용 임시 사본과 정리 절차](../operations/build-storage.md#운영-화면과-설치판-대조)의 `packaging` 검사도 별도로 진행한다. 기존 시험에서 설치 파일 검증을 통과했어도 사용 중인 파일이 있으면 정리 완료로 처리하지 않는다.
