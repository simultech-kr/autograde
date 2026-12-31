# 학생 제출본 복원 시험

[학생용 안내](../operations/student-sources.md) · [검사 결과](assets/history92/portal.json) · [Chrome 기록](assets/history92/next.json) · [검사 파일 지문](assets/history92/SHA256SUMS)

**개발판과 합성 수업에서 확인했습니다.** 운영 자료나 실계정을 사용하지 않았습니다. 수정 중인 소스의 지문을 남겼습니다. 기준 커밋만으로 이 변경을 재현할 수는 없습니다. 배포한 .62와 .63 설치 파일에는 이 변경을 넣지 않았습니다.

## 학생이 실제로 받는 파일

102개 과제, 202건의 공식 접수가 있는 수업에서 최근 목록을 벗어난 마감 과제를 엽니다. 이 과제의 101건은 접수 시각이 같습니다. 최신 60점과 이전 최고점 100점을 구분하고 6페이지의 최초 제출을 찾습니다. 여기서 **제출 코드 ZIP**을 열고 취소하면 요청이 발생하지 않습니다. 다시 열고 **ZIP 저장**을 누르면 요청 한 번으로 버전 1의 접수번호가 붙은 파일을 받습니다.

| Next.js 화면 | 1366px 밝은 테마 | 375px 어두운 테마 |
| --- | --- | --- |
| 학기 초 과제 찾기 | [과제 목록](assets/history92/assignments-1366.png) | [과제 목록](assets/history92/assignments-375.png) |
| 첫 제출과 평가 내용 | [제출 이력](assets/history92/history-1366.png) | [제출 이력](assets/history92/history-375.png) |
| 공용 PC 안내와 저장 확인 | [버전 1 저장](assets/history92/source-1366.png) | [버전 1 저장](assets/history92/source-375.png) |

- Chrome에서 실제 다운로드를 받아 파일명과 ZIP의 SHA-256을 확인합니다. 파일은 `main.py` 한 개이고 내용은 `print(1)` 뒤에 줄바꿈 하나입니다. 목록으로 돌아가면 이전 페이지가 유지됩니다. 접수 기록이 추가되지 않습니다.
- 같은 두 화면 폭에서 기본 포털은 JavaScript를 끄고 제출 이력의 6페이지를 엽니다. HTML 양식으로 받은 ZIP의 파일명과 압축 안의 내용도 대조합니다. 위 화면 여섯 장은 Next.js에서 촬영했습니다.
- [서버 통합 시험](../../tests/integration/test_student_source.py)에서는 IDE 세션 없이 마감된 제출본 받기, 다른 학생·수업·과제·버전 요청 거절, 준비 중 권한 회수, 변조된 파일 응답 중단과 용량·동시 처리 한도를 확인합니다. [웹에서 직접 제출한 Python 답안](../../tests/unit/test_python_web_submission.py)은 한글과 줄바꿈을 포함해 바이트 단위로 대조합니다.

### 채점 대기 중인 답안

처음 전체 검사에서 1건이 실패했습니다. 기본 포털의 ZIP 요청 경로가 비공개 성적 상세 경로에 속했습니다. 학생이 본인 코드에 접근하는 경로를 성적 공개와 분리했습니다. 공개 전에는 해당 성적 상세 주소가 HTML에 없고 코드 저장 양식만 있어야 합니다. [관련 24건](assets/history92/routes.json)과 전체 검사를 다시 실행했습니다.

### 좁은 화면에서 교수자 메뉴 다시 열기

두 번째 전체 검사에서 교수자 홈의 키보드 검사 중 멈췄습니다. 별도 시험에서 320 → 1366 → 375px 순서로 빠르게 바꾼 뒤 Enter를 누르자 메뉴가 닫힌 채 제목에 초점이 남는 현상을 재현했습니다. 지연된 화면 크기 변경 알림이 도착할 때마다 열림 상태를 초기화하는 코드를 수정했습니다. 수정 후에는 같은 배치에서 사용자가 고른 상태가 유지됩니다.

[재시험](assets/history92/keyboard.json)에서는 수업 메뉴와 계정 메뉴를 열고 첫 링크에 초점을 옮겼습니다. Escape를 누르면 메뉴가 닫히고 초점이 제목으로 돌아옵니다. 1366px로 넓히면 과제 메뉴가 다시 표시됩니다. 이 순서를 50회 반복했습니다. [회귀시험](../../tests/isolated/check_portal_navigation.py)에서도 키 입력 직후 두 프레임이 지난 뒤에 링크가 열려 있는지 확인합니다.

## 시험 범위와 결과

| 대상 | 확인한 결과 |
| --- | --- |
| [포털 전체 검사](assets/history92/portal.json) | Python 단위 24개와 통합 51개 모듈에서 1,645건 통과. 웹 타입 검사, 단위 583건, Next.js 새 빌드와 Chrome 10개 묶음 통과. 검사 전후 소스 지문 일치 |
| [HTTP 전송과 기존 호환성](assets/history92/transport.json) | 별도 시험 186건 통과. 일부는 포털 검사와 중복 |
| [VS Code 확장](assets/history92/code.json) | Node.js 26.13.0에서 895건 통과. [실제 HTTP 연동](assets/history92/code-http.json)에서 101건 중 최초 제출을 새 폴더에 복원하고 원본 작업 폴더가 유지되는지 확인. 102번째 접수 후와 학생 교대 후 각각 기존 목록으로 요청하면 409, 다른 학생이 원본을 요청하면 404 |
| [Visual Studio 공통 코드](assets/history92/vs-core.json) | .NET SDK 8.0.427로 428개 확인 항목 통과. 이 중 45개는 이력 처리. [Python 서버 연동](assets/history92/vs-service.json) 26건에서 동일 시각 제출 101건 중 최초 제출 복원 확인 |
| [Visual Studio 도구 창](assets/history92/vs-compile.json) | macOS에서 WPF와 패키지 소스의 컴파일 확인. 실제 Windows 실행, VSIX 패키징과 설치 시험은 남아 있음 |

검사 건수는 합산하지 않습니다. VS Code 검사는 Autograde IDE에도 내장하는 확장 소스와 통신 클라이언트를 사용했습니다. 실제 IDE 창을 클릭하는 시험은 별도입니다. 브라우저는 이 컴퓨터의 루프백 주소를 사용했습니다. 실서버의 인증서, 프록시와 대용량 동시 다운로드는 검증 범위 밖입니다.

## 다시 실행

저장소 루트에서 [포털 검사 준비](portal-checkout.md#한-번에-실행)를 마치세요. VS Code 검사는 Python 3.12 프로젝트 환경과 `extensions/vscode`에 설치한 npm 의존성이 필요합니다. 아래 예에서는 아직 없는 `build/check-vscode-history`를 사용합니다. 이전 결과가 남아 있으면 이름을 변경하세요.

```sh
python3.12 -ISB scripts/check_portal_checkout.py --worktree
.venv/bin/python -IB tests/isolated/check_vscode_history.py --output "$PWD/build/check-vscode-history"
```

[VS Code 연동 검사](../../tests/isolated/check_vscode_history.py)는 임시 경로에서 확장을 다시 컴파일하고 Python API와 SQLite에 연결합니다. 성공하면 `summary.json`의 `passed`와 `scratch_removed`가 모두 참입니다. [Visual Studio 시험 준비](../../extensions/visualstudio/DEVELOPMENT.md)에 따라 .NET 8 SDK를 경로에 넣고 실행합니다. 통합 시험이 건너뛰어지지 않았는지 확인하세요.

```sh
dotnet run --project extensions/visualstudio/Autograde.Checks/Autograde.Checks.csproj -- history-self
.venv/bin/python -m pytest -q tests/integration/test_visualstudio_extension.py
```

현장에서는 실제 학생 대신 시험 계정 두 개로 확인합니다. 좁은 IDE 창에서도 모든 페이지 이동 버튼과 선택 정보가 보여야 합니다. 첫 제출 복원 후 기존 폴더의 미제출 수정이 그대로인지, 새 폴더가 제출 대상으로 연결됐는지 확인합니다. 직접 승인하기 전에는 실행·채점 요청이 없어야 합니다. 학생을 바꿔 이전 목록과 진행 중인 다운로드가 사라지는지 확인합니다. 공용 PC에 직접 내보낸 사본은 별도로 정리합니다.

## 운영자가 확인할 계약

- **IDE**는 과제에 연결된 인증으로 `GET /v1/assignments/{assignment_id}/history`를 호출합니다. 첫 요청은 쿼리 없이 가능합니다. `limit`은 100건이고 `total`, `page`, `has_more`와 목록 지문 `version`이 내려옵니다. 다음 요청은 `?page=2&version=첫응답의지문` 형태입니다. 채점 진행으로 페이지 순서가 달라지지 않습니다. 접수나 소유자가 달라져 `409 history_changed`가 오면 선택을 버리고 목록을 다시 여세요. `GET /v1/submissions/{submission_id}/source`는 검증한 원본 gzip을 반환합니다.
- **학생 웹**은 로그인 세션과 같은 출처의 POST를 사용합니다. Next.js는 `/student/api/course/{course}/submissions/{sid}/source`, 기본 포털은 `/courses/{course}/submissions/{sid}/source`입니다. 양식에는 `csrf`, `assignment_id`, `code_version`만 받습니다. 서버는 로그인 학생의 수강 상태, 과제 공개 상태와 접수 원본을 확인하고 ZIP 생성 후 다시 대조합니다. 프록시는 응답의 `Content-Disposition`과 `X-Autograde-Submission`, `X-Autograde-Source`, `X-Autograde-SHA256`을 보존해야 합니다. 원본 지문과 새 ZIP 지문은 서로 다른 파일을 가리킵니다.
- **파일 크기와 서버 부하**를 제한하기 위해 ZIP은 서버에서 디스크에 풀지 않고 메모리에서 생성합니다. 프로세스마다 동시에 두 건을 준비합니다. 원본의 해제 크기 128 MiB, 항목 10,000개, ZIP 결과 25 MiB가 한도입니다. 용량 초과는 413입니다. 준비 슬롯 부족 또는 저장소 검증 실패 시 503을 반환합니다. 계속 실패하면 DB와 접수 원본의 백업 시점과 파일 상태를 함께 확인하세요.
- **자동 정리된 파일**은 [성공한 검사별 기록](assets/history92/storage.json)에서 누적 크기를 확인할 수 있습니다. 검사에 실패했거나 실행 중인 작업, 기존 설치본, 학생 자료와 내보낸 파일은 자동 정리하지 않습니다.
