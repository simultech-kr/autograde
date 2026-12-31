# Windows·WSL2·Linux IDE 개발판의 Python 실습 사전 검사

후속 [WSL2용 편집기 검증](windows-seat-0540.md)에서 기관 설정 대조, 내장 Python과 Ubuntu X11 교대를 시험했습니다. Windows 네이티브와 실제 WSLg 인수는 별도입니다.

Ubuntu 0.5.40은 후속 [설치판 인수 시험](ubuntu-seat-0540.md)에서 실제 편집기와 설치형 표준판 서버를 함께 구동했습니다. 아래 표는 그 전의 파일 점검 범위입니다.

Apple Silicon 실습실은 [Mac 0.5.40 설치판 점검](../operations/mac-seat-0540.md)을 사용합니다. [Mac 시험 결과](mac-seat-0540.md)는 Windows와 Linux 설치본에 적용되지 않습니다.

2026년 12월 28일 · 내장 확장 0.5.40 · **개발 검증 완료, 실물 좌석 인수 전**

## 어떤 버전을 선택하나요?

| 환경 | 사용할 버전과 확인 방법 |
| --- | --- |
| 기존 IDE 0.5.38 | 기존 설치본과 같은 확장 버전의 점검판을 사용합니다. [기존 좌석 인수 절차](windows-classroom-acceptance.md)에 기재된 ZIP은 이 조합용입니다. |
| VS Code 0.5.39 | [접수 확인용 독립 VSIX](ide-receipt-86.md)입니다. IDE 내장 실습의 허용 목록에서 제외합니다. |
| 새 IDE 개발판 0.5.40 | 같은 소스에서 만든 Windows 또는 WSL2 설치본의 `windows-check` 폴더를 사용합니다. Ubuntu 네이티브는 해당 소스의 `check-ubuntu-classroom.mjs`를 사용합니다. |

**실습실 PC에 새 설치본을 배포한 상태는 아닙니다.** 이번 작업에서 이전 설치본과 VSIX는 변경하지 않았습니다. 기관에 납품하기 전에 OS별 전체 빌드와 실물 시험이 필요합니다.

## 빌드 담당자

이전에는 내장 확장 버전에 VSIX 시험판 0.5.39가 들어가 IDE용 Python 실행 파일의 지문을 찾을 수 없었습니다. 이제 개발 소스의 확장 manifest와 lock 파일을 0.5.40으로 맞추고 IDE 허용 목록에 이 번호만 추가했습니다. 실행기, 편집기와 점검기가 같은 manifest를 읽습니다. 이전 0.5.39 시험용 VSIX를 재현할 때는 보관한 당시 소스를 사용하세요. 0.5.40 소스의 버전만 낮춰 이전 배포물로 제시하면 안 됩니다.

저장소를 별도 작업 폴더에 준비하고 [기관용 IDE 빌드](../operations/institution-ide-builds.md)에 맞는 Node.js를 사용합니다. 아래 명령은 저장소 루트에서 한 줄씩 실행합니다. 한 단계가 실패하면 다음 단계로 진행하지 않습니다. npm은 확장 폴더의 의존성을 다시 구성합니다.

```sh
npm --prefix extensions/vscode ci
npm --prefix extensions/vscode run clean
npm --prefix extensions/vscode run compile
node --test scripts/ide/check-practice-build.test.mjs scripts/ide/check-ubuntu-classroom-python.test.mjs
node --test scripts/ide/check-windows-classroom.test.mjs scripts/ide/package-windows-classroom-check.test.mjs scripts/ide/windows-field-guide.test.mjs
```

전체 빌드와 Windows 빠른 빌드 모두 [실습 파일 검사](../../scripts/ide/check-practice-build.test.mjs)를 사용합니다. 컴파일한 파일이 누락되면 검사에서 실패합니다. Windows의 줄바꿈 차이는 TypeScript가 생성한 JavaScript 두 파일에 한해 지문 계산 전에 정규화합니다. 리소스 두 개는 파일 바이트를 그대로 대조합니다.

| 파일 | 개발 Mac에서 다시 컴파일하고 대조한 SHA-256 |
| --- | --- |
| `out/localPractice.js` | `c0d2488b166175723dd614ad26052e50660a1c5c9fb25b88a1e62b7200540153` |
| `out/practiceExamples.js` | `0c84280fdb7de1cd64daedfdfdec53070524b023417aecf26bd390aec1d3762a` |
| `resources/local-practice-worker.mjs` | `ae8be2827dcbb7144dacf532bc542e451fc687be1d524be183cec5a1bb3adbc3` |
| `resources/local-python/runtime.json` | `93d9137edb6493c60e9c802198c5851764b8a1812817e45286c4574a9709dd6d` |

**오류가 나면** 확장 버전, 점검 폴더, 컴파일 결과가 같은 소스인지 먼저 확인하세요. Windows·WSL2의 `assets`는 실습 파일을 확인할 수 없을 때도 나타납니다. Ubuntu의 `python_missing`이나 `python_bundle_invalid`도 해당 패키지를 다시 확인해야 합니다. 배포본이 손상됐다면 관리자가 검증한 완전한 설치본을 새 경로에 설치하세요. 시스템 Python을 설치하거나 현장 PC에서 지문 값을 바꾸지 마세요.

## 확인한 범위

v3를 포함한 최종 실행은 [확장과 실습실 점검 1,028건](assets/rubric94/ide.json)과 [이전 VSIX 검사 22건](assets/rubric94/ide-control.json)으로 총 1,050건입니다. 아래 표는 v3를 추가하기 전의 중간 실행입니다. 두 실행의 수치를 합산하지 않습니다.

Apple Silicon Mac, Node.js 26.13.0에서 새 전용 폴더로 입력을 복사해 TypeScript를 컴파일했습니다. 검증 전후에 소스와 의존성 지문을 대조했습니다.

| 실행 대상 | 통과 | 시험 내용 |
| --- | ---: | --- |
| VS Code 확장 | 895 | 컴파일한 전체 확장 시험 |
| 개발판 파일과 Ubuntu 검사 | 5 | 4개 지문, 허용 버전, 모듈과 표준입력 21 → 42, 공개 예제 31 → 500, 표준 라이브러리 손상 거부 |
| Windows·WSL2 좌석 검사 | 33 | 가상 설치 폴더에서 파일별 삭제·변조 확인, 손상 시 Python 검사 프로세스를 호출하지 않는지 대조 |
| 독립·내장 점검판, 교대 안내 | 21 | 0.5.39와 미승인 버전 거부, 점검판 검증, 경로 이동, 모의 계정 안내 |
| WSL 실행기와 공용 세션 | 63 | 세션 준비·오류·정리 회귀검사 |
| 이전 VSIX 시험 도구의 계약 | 22 | 합성 입력과 버전 오류를 검사. 기존 제어 입력 5개의 지문도 별도 복사본에서 확인 |

총 1,039건이 통과했습니다. 처음에는 WSL 실행 안내 시험이 예전 0.5.38을 고정해 실패했습니다. 시험에서 현재 manifest를 읽도록 수정한 뒤 다시 실행했습니다. 기존 VSIX 도구의 0.5.39 고정 검증은 유지했습니다.

실제 Python 연습은 Mac에서 내장 WASI 환경을 실행했습니다. Windows의 설치 경로와 WSL2 환경, 상태 응답은 합성 자료로 검증했습니다. 실제 Windows·Ubuntu용 IDE 빌드, 기관 서명과 학교 네트워크, 정상·강제 종료 뒤 좌석 교대는 이번 결과에 포함하지 않습니다.

## 현장 인수 조건

Windows 네이티브·WSL2는 [v3 교대 및 중단 복구 시험](windows-turnover-94.md)을 사용합니다. 위 1,039건은 v3 추가 전의 검사 수입니다. v3는 미제출 작업을 서버에서 다시 여는 단계까지 확인하며 이전 v2 기록은 해당 범위의 승인에 사용할 수 없습니다.

1. 같은 커밋에서 Windows 네이티브, WSL2용 Linux, Ubuntu 네이티브 설치본을 각각 준비합니다. Windows의 WSL 실행기에는 별도 Linux 설치본이 필요합니다.
2. 일반 학생 권한으로 Windows의 `Start-Windows.cmd`, WSL2 배포판의 `bash ./Start-WSL.sh`를 각각 사용합니다. 회차를 분리하고 점검 화면의 확장 버전과 기관 주소를 대조합니다.
3. [좌석 교대 절차](windows-classroom-acceptance.md)에 따라 모의 계정 A의 60점 → 100점 → 60점 재제출과 교수자 대조, B에게 A의 로그인·코드·자료가 보이지 않는지 확인합니다. A가 새 수령 코드로 다시 로그인한 뒤 이전 저장본을 복원합니다.
4. 정상 종료와 별도로 시험용 세션을 비정상 종료한 경우도 검사합니다. 정리 대기나 이전 정보가 보이면 B로 로그인하지 않고 좌석 배정을 중지합니다. MSVC가 없는 Windows 좌석에서는 Python, MSVC가 있는 좌석에서는 C/C++까지 확인합니다. 각 환경의 버전, 결과와 실패 단계만 따로 기록합니다. 점검 도구의 사전 검사 통과만으로 기관 인수를 완료하지 않습니다.
