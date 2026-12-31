# R10.49.54 배포 검토 자료 시험 기록

[사용 방법](../operations/server-sources-54.md) · [서명·회신 기록](../operations/source-responses.md) · [기관 평가판 시험 기록](server-menu-fit-release.md) · [시험 근거 지문](assets/sources54/SHA256SUMS)

**2026년 12월 27일 기준**으로 설치 파일과 출처 검토 자료 대조를 통과했다. 실제 공급자 회신을 적용하지 않은 원본에서 [검토 필요 43건](assets/sources54/receipts.json)이 남아 있다. 내부 검토용이며 고객 배포는 보류한다.

## 무엇을 확인했나

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Sources-R10.49.54.zip` | `0ab2638828be6d64ffeee52f3c4ea79c9bb3393da939c1c52ec61deecadd7493` |
| 출처 검토 ZIP의 `index.json` | `39dc058874743dc6f80b80aa7b31d43ca8c74f774374e0a33a6266f7a05f69d6` |
| 별도의 `Autograde-Review-R10.49.54.zip` | `a11937b9b50400ae8c839ea47562baab0c106d25739db5e507c2fb26ada17a32` |

[생성 결과](assets/sources54/built.json)의 ZIP과 같은 수집본으로 새 폴더에 생성한 ZIP이 바이트 단위로 일치했다. [재생성 검사](assets/sources54/compared.json), [독립 수령 검사](assets/sources54/audit.json), [평가판 검사](assets/sources54/trial.json)에서 설치 6종과 갱신 1종을 확인했다. 출처 파일 782개는 기존 검토 자료 614개, 배포처 기록 97개, 보완 근거 27개, 자체 서버 대조 1개, 요청서 43개다. 검토용 ZIP은 3,390,446바이트다.

- **외부 패키지 96개**가 이전 판과 같았다. 빌드 증명 39개와 게시 증명 12개를 검증했다. 별도 증명이 없는 45개는 배포처 서명 또는 공식 파일 목록으로 확인한 범위까지 기록했다. 과거 키와 일치한 npm 패키지 11개를 현재 게시자 인증으로 간주하지 않았다.
- **자체 서버**는 두 판에서 wheel 버전이 `0.1.0`으로 같았다. [파일별 대조](assets/sources54/changes.json)에서 `instructor_browser.py`, `web_tokens.css`와 산출물 목록 `RECORD`만 달랐고 277개는 동일했다. 두 빌드 모두 소스 변경 상태로 기록되어 있다. 커밋 번호만으로 빌드 원본을 확정할 수 없다.
- **권리·출처 검토**에는 출처 24건, 버전 8건, 고지·권리 6건과 ARM64 추가 5건이 있다. 자체 서버도 43건에 포함된다. 10건에 보완 근거가 있어도 미결 항목 수를 줄이지 않았다.
- **이전 판**의 [ZIP과 해제본](assets/sources54/legacy-audit.json)도 기존 지문에 일치했다. 같은 이름의 구성요소라도 이전 판의 서명 기록을 새 판에 적용할 수 없다.

## 담당자가 보는 화면

![실제 검토 자료 원본과 필터](assets/sources54/browser/overview.png)

[자체 서버의 두 판 비교](assets/sources54/browser/first-party.png) · [좁은 화면의 어두운 테마](assets/sources54/browser/detail.png) · [합성 회신의 상태 필터](assets/sources54/browser/response-filter.png)

[Chrome 오프라인 시험](assets/sources54/browser/report.json)에서 320~1440px의 15개 너비, 밝은 테마와 어두운 테마를 사용했다. 세 탭의 메뉴 좌표와 표의 열 정렬, 내보내기 버튼과 건수 표시의 겹침, 검색 복원, 키보드로 상세 화면 열기와 닫기를 확인했다. 원본과 합성 회신 보고서에서 각각 상세 화면 146개와 내부 링크 258개를 확인했다. 외부 요청과 브라우저 오류는 없었다.

원본 CSV 8개와 합성 보고서 CSV 11개에서 필터 결과, 행 순서, 상태, 빈 목록의 비활성화, 수식으로 시작하는 셀 처리와 회신 관련 민감값 제외를 검사했다. 임시 키를 사용한 보고서의 검토 기록 1건, 추가 확인 1건, 자료 접수 1건은 시험 후 폐기했다. 합성 보고서의 ‘검토 필요 42건’은 실제 진행 상황과 구분한다.

## 재검증

[시험 파일과 결과](assets/sources54/checks.json)에서 검증 환경별 범위를 확인할 수 있다. 회신·출처·원문 대조 326건과 설치·갱신·수령 도구 290건을 실행했다. 첫 설치 시험에서 출처 검증용 환경에 앱 의존성이 없어 중단한 뒤 앱 테스트 환경으로 해당 시험군 전체를 다시 실행했다. 최종 616건 통과, 실패와 건너뛴 시험은 없다.

다음 예시는 [배포 자료 대조](../operations/server-sources-54.md)에서 설정한 `media`, `kit`, `cache`, `py`를 사용한다. 출처 검증 환경에는 pytest도 준비한다. `app`은 이 저장소와 Playwright, pytest가 설치된 앱 테스트용 Python이다. 브라우저 시험에는 Chrome과 OpenSSH가 필요하다.

```bash
export PYTHONPATH="$PWD/src:$PWD"
export AUTOGRADE_SOURCE_TEST_KITS="$media" AUTOGRADE_FOLLOWUP_CACHE="$cache"
export AUTOGRADE_REGISTRY_EVIDENCE="$cache/registry"
export AUTOGRADE_SOURCES_KIT="$media/Autograde-Sources-R10.49.53"
app="$PWD/.venv/bin/python"

"$py" -B -m pytest -p no:cacheprovider -q --tb=short \
  tests/unit/test_followup_{audit,registry,dossier,arm_node,arm_wheels,npm_origins,first_party,responses,report,worklist}.py
"$app" -B -m pytest -p no:cacheprovider -q --tb=short \
  tests/unit/test_{access_release,portal_components,portal_intake,portal_intake_access,portal_intake_notices,portal_intake_ubuntu,portal_trial,fit_acceptance,fit_update,installed_fit,operations_vm_fit}.py

target="$(mktemp -d)"
"$app" -IB tests/isolated/check_portal_sources.py --release 54 --kit "$kit" --output "$target/browser"
"$app" -IB scripts/build_portal_trial.py --check "$media"
```

위 회귀 시험은 보관한 이전 판 자료도 읽는다. 현재 판만 받은 담당자는 [수령한 자료 대조](../operations/server-sources-54.md#수령한-자료-대조)를 사용한다. 이 시험에서 운영 서버나 고객 수업을 변경하지 않았다.
