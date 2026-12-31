# Python 수업 시연 앱 설치 · 10.49.2

학생 화면의 [작성 중인 답안과 접수 확인](python-student-continuity.md)을 시연할 수 있다. 설치 없는 미리보기와 정산 예시는 같은 10.49.2의 모의 수업 기록이다. [교수자 시연 순서](python-mac-1049-2.md)를 참고한다.

교수자와 학생이 보는 두 포털을 한 대의 Mac에서 연다. 실습 코드는 로컬 Docker에서 실행한다. 수업을 마치면 임시 분반과 답안이 삭제된다. 보관할 자료는 종료 전에 내보낸다. **모의 학생으로만 시연한다.** 이 설치본은 내부 평가용이며 배포자 서명과 공증은 아직 완료되지 않았다.

이 문서는 **시연 앱 10.49.2**과 동봉한 **수업 서버 R10.49.2**를 기준으로 한다. 새 버전은 기존 설치를 덮어쓰지 않는다. 이전 앱을 종료하기 전에 보관할 과제를 ZIP으로 저장하고, 새 앱의 **학기 수업 보관**에서 불러온다.

10.49.2에서는 교수자가 점수 개선을 확인한 뒤 학생이 다시 제출해도 [재제출 다시 확인](python-live-portal-mac.md#교수자가-직접-해-보는-인수-점검)으로 정산 대상 답안을 바꿀 수 있다. 오답도 만점을 받으면 교수자가 [테스트를 추가해 구분](isolated-instructor-authoring.md#오답-예제가-만점을-받았을-때)할 수 있다. 학생은 브라우저에서 로그인 시간과 과제 마감 시간을 따로 확인한다. 시연을 시작하기 전에 Finder에서 **정보 가져오기**로 앱 버전을 확인한다.

개인 Mac에서는 [암호화 자동 백업](python-live-portal-mac.md#개인-mac에서-과제-자동-백업하기)을 선택할 수 있다. 기본은 꺼짐이다. 과제와 채점 자료만 보관하며 학생의 답안이나 성적은 학기 정산에서 따로 내려받는다.

배포 담당자는 [Mac 배포 검증 절차](python-mac-trial-signing.md)에서 내부 평가용 파일과 배포 후보를 구분하는 방법을 확인한다.

## 교수자용 Finder 설치

이번 시연은 **경량판**을 사용한다. [교수자용 통합 ZIP](python-mac-1049-2.md)을 받았다면 먼저 압축을 푼다. 경량판과 전체판은 같은 설치 위치를 사용하므로 하나만 선택한다.

담당자가 아래 준비 항목을 확인한 Mac에서는 터미널 명령 없이 설치할 수 있다. **기관 내부에서 출처와 무결성을 확인한 ZIP만 사용한다.** macOS에서 실행을 차단하면 설치를 멈추고 담당자에게 문의한다. 배포자 서명과 공증이 끝나기 전까지 외부 배포용으로 사용하지 않는다.

1. **Docker Desktop**을 열고 엔진이 실행될 때까지 기다린다. Finder에서 `Autograde-Python-Classroom-Setup-10.49.2-arm64.zip`을 더블클릭해 압축을 푼다.
2. **Autograde Python Setup**을 연다. 설치 파일과 내장 Python, Chrome, 로컬 Docker 상태를 자동으로 확인한다. 필요한 항목이 표시되면 조치 후 **다시 확인**을 누른다.
3. **기존 채점 이미지 사용**이면 **설치 시작**을 누른다. **채점 이미지 등록 필요**이면 이 Mac에 등록할 권한이 있을 때만 체크박스를 선택하고 **등록하고 설치**를 누른다. 동봉한 이미지를 사용한다. 설치에 실패하거나 앱을 지워도 등록한 이미지는 남는다.
4. **수업 시연 준비 완료**에서 정답 100점과 오답 0점, 각 5개 항목을 확인하고 **수업 시작**을 누른다. [교수자·모의 학생 시연 순서](python-live-portal-mac.md#첫-시연-순서)에 따라 예제를 제출한다.
5. 이후에는 **Autograde Python** 앱을 연다. Finder에서 `⌘⇧G`로 `~/Applications/AutogradeTrial-1049-2`을 열어 찾을 수 있다. 설치 앱으로 다시 들어가면 **설치 폴더 보기**로 기존 위치를 찾는다. 기존 폴더에 앱이 없거나 열리지 않으면 해당 폴더를 보존하고 담당자에게 문의한다.

**처음 설치할 때는 Docker가 필요하다.** 설치한 후에는 채점기 연결에 문제가 있어도 앱에서 오프라인 실습을 선택할 수 있다. 이때 공식 제출과 채점은 사용할 수 없다.

## 시연 전에 준비할 것

10.49.2의 최소 빌드 대상은 **macOS 15.0**이다. 설치 앱과 설치된 77개 네이티브 파일의 최소 버전을 확인했다. 실제 설치와 수업은 macOS 27.2.1에서 시험했다. macOS 15·26에서 시연할 때는 아래 현장 점검을 먼저 진행한다. 사용 중인 Docker Desktop의 [Mac 지원 범위](https://docs.docker.com/desktop/setup/install/mac-install/)도 따로 확인한다.

| 항목 | 확인 방법 |
| --- | --- |
| Mac | Apple 메뉴에서 **이 Mac에 관하여**를 연다. Apple Silicon과 macOS 15 이상이 대상이다. Intel Mac은 지원하지 않는다. |
| 수업 도구 | Finder 설치본에 CPython 3.12.16, Python 패키지, Node.js와 Nginx가 들어 있다. 웹 실습·채점·학기 정산에는 별도 Python이나 Git 설치가 필요 없다. |
| 브라우저·채점기 | 응용 프로그램 폴더에 Google Chrome과 Docker Desktop을 설치한다. Docker Desktop에서 이 Mac의 Linux ARM64 엔진을 실행한다. 새 채점 이미지를 로드할 때는 containerd 이미지 저장소가 필요하다. |
| 저장 공간 | 여유 공간 2 GiB 이상을 확보한다. 10.49.2의 Finder 설치 ZIP은 경량판 약 167 MiB, 전체판 약 198 MiB다. 설치와 실행에는 압축을 푼 파일 및 임시 저장 공간도 필요하다. Docker와 Chrome의 공간은 별도다. |

시연할 사용자 계정에서 진행한다. 설치 시 앱 전용 폴더에 Python과 Linux ARM64 채점 이미지 파일을 준비한다. Mac의 Python 설정이나 다른 프로젝트의 가상환경은 변경하지 않는다. 설치 후 설치 앱과 ZIP을 옮겨도 된다. **설치된 폴더의 이름이나 위치는 그대로 유지한다.** 앱 아이콘만 따로 복사할 경우 필요한 실행 파일을 찾지 못한다.

강의자료를 Git으로 버전 공개하거나 IDE 체크포인트를 저장하는 수업이라면 담당자가 별도로 Git 명령을 준비한다. 설치 단계에서 이 선택 기능은 시험하지 않는다.

### 다른 Mac에서 시연 전 확인하기

1. 실제 시연할 일반 사용자 계정에서 Docker Desktop을 연다. 설치 ZIP을 전달받은 경로도 기록한다. 설치 차단이 발생하면 담당자에게 알리고 대체용 [브라우저 연습](python-faculty-portal.md#한-파일로-바로-실습하기)을 사용한다.
2. Finder 설치에서 **정답 100점 · 오답 0점**을 확인한 뒤 설치 프로그램을 종료한다. 설치된 앱을 직접 열어 Chrome에서 교수자와 모의 학생 화면이 각각 열리는지 본다.
3. [첫 시연 순서](python-live-portal-mac.md#첫-시연-순서)를 따라 세 번 제출한다. 최신 제출을 반영하면 60점, 공개 최고점을 반영하면 100점이다. 직전 답안과 코드 비교, 두 기준의 전체 CSV와 ZIP을 확인한다.
4. **시연 종료** 후 앱을 다시 연다. 새 모의 분반에서 이전 제출 기록이 사라졌는지 확인한다. 담당자에게 macOS 버전, 설치본 버전, 성공 여부와 실패한 단계만 전달한다. 실제 학번과 답안, 사용자 계정 경로, 인증 정보는 보내지 않는다.

## 이전 설치본에서 전환하기

기존 10.48 계열 및 10.49.0과 새 10.49.2은 서로 다른 폴더에 설치된다. 이전 앱에서 필요한 과제 ZIP과 점수표를 보관한 후 **시연 종료**를 누른다. 새 앱에서 **학기 수업 보관**으로 과제를 불러온다. 이전 앱의 학생 성적과 제출 기록은 새 수업으로 넘어가지 않는다. 구버전 설치본의 검증값은 새 설치본에 사용할 수 없다.

## 담당자용 터미널 설치

다음 값은 2026년 12월 25일에 검증한 내부 평가용 파일의 SHA-256이다. 설치본과 별도로 전달받은 검증값과 대조한다. 직접 다시 빌드하거나 배포자 서명을 적용한 경우 해당 파일의 검증값을 새로 생성한다.

| 10.49.2 파일 | SHA-256 |
| --- | --- |
| 경량판 Finder 설치 ZIP | `dc4af797609e215212506bd5cde57762015ab9ebbc460322c2c45a6da7eb4452` |
| 경량판 터미널 PYZ | `367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53` |
| 전체판 Finder 설치 ZIP | `a4d009038f29ef6c546731e36a41e6585a599a788a7b9449454ef3a8a2752f49` |
| 전체판 터미널 PYZ | `fd6a0f1c02e6cf3a0e5fbd27bb6e6f06edf47806ffc0ed76184f08fb9e8fd62d` |
| 5분 체험 ZIP | `406efaa76cbc4d94a8366b6ef757ffe4a41147d40b7bceafac4897c1a1c9d5d6` |

Finder 설치를 마쳤으면 이 절차를 건너뛴다. `.pyz`를 직접 받았거나 별도 설치 경로가 필요한 경우에 사용한다. **터미널 설치 명령을 실행할 때만** 이 Mac에 별도 CPython 3.12가 필요하다. 설치된 시연 앱은 동봉한 전용 Python을 사용한다.

1. 설치 담당자가 전달한 `Autograde-Python-Classroom-10.49.2-arm64.pyz`를 새 폴더에 둔다. 그 폴더의 터미널에서 다음 두 줄을 실행한다.

   ```sh
   file=Autograde-Python-Classroom-10.49.2-arm64.pyz
   shasum -a 256 "$file"
   ```

2. **별도로 전달받은 SHA-256과 모두 일치할 때만** 다음 명령으로 내부 파일을 확인한다. 이 명령은 프로그램 코드를 실행한다. 내부 검사는 배포자의 신원을 보증하지 않는다.

   ```sh
   python3.12 -IB "$file"
   ```

3. 처음 설치할 때는 아래 명령으로 앱을 준비한다. `--install-grader`는 이 Mac의 로컬 Docker에 지정한 채점 이미지가 없을 때만 등록한다. 기존 이미지의 식별자가 다르면 작업을 중단한다. 설치할 때마다 수업 서버가 임시 폴더에 모의 답안과 채점 파일을 만들고 컨테이너에서 읽기 전용으로 연다. 정답과 오답을 각각 5개 항목으로 채점한다.

   ```sh
   python3.12 -IB "$file" --install --install-grader
   ```

   관리자가 이미 채점 이미지를 준비했다면 `--install-grader`를 생략한다. 설치 폴더는 기본적으로 `~/Applications/AutogradeTrial-1049-2`이다. 같은 이름의 폴더가 있으면 중단한다. 나란히 설치하려면 `--output "$HOME/Applications/AutogradeTrial-1049-2-extra"`를 추가한다. 상위 폴더는 있어야 하며 경로 전체에 공백, 콜론, 심볼릭 링크를 사용할 수 없다.

4. **실제 채점 확인 완료 · 정답 100점 · 오답 0점**과 **준비 완료**가 보이면 Finder에서 `⌘⇧G`를 누르고 설치 폴더를 연다. **Autograde Python.app**을 더블클릭한다. 앱만 옮기면 함께 설치된 도구를 찾을 수 없다. Dock에 등록하면 다음 시연부터 아이콘으로 시작할 수 있다.

## 교수님과 함께 확인하기

공개 예제부터 보여 줄 때는 [Python 수업용 실험판](python-live-portal-mac.md#python-수업용-실험판)을 연다. 독립 HTML 파일은 설치 없이 사용할 수 있다. 이후 아래 순서로 실제 Python 채점 과정을 확인한다.

1. [첫 시연 순서](python-live-portal-mac.md#첫-시연-순서)에 따라 모의 학생으로 자전거 요금 문제를 세 번 제출한다. 60점과 100점이 차례로 공개되면 **3차 · 60점 예시로 실습**을 누른다. 세 번째 제출임을 표시하는 주석이 자동으로 들어간다.
2. [분반 시연](python-live-portal-mac.md#분반-시연)에서 다른 모의 학생의 답안을 추가한다. 교수자 화면에서 최신 60점, 최고 100점과 각 답안 원문을 비교한다. 전체 학생 CSV와 ZIP을 내려받아 제출자 두 명의 답안과 미제출 한 명의 점수 공란을 확인한다.
3. [학기 수업 보관](python-live-portal-mac.md#학기-수업-보관)에서 교수자용 ZIP을 저장하고 앱을 종료한다. 다시 열어 새 모의 수업에서 복원하고, 비공개 초안의 검증을 마친 뒤 공개한다. 이 ZIP에는 정답과 채점 기준이 들어 있다. 학생에게는 학생 배포본만 전달한다.
4. 개인 Mac에서만 [자동 백업](python-live-portal-mac.md#개인-mac에서-과제-자동-백업하기)을 켠다. 초안의 문제 설명을 바꿔 저장하고 최신 복구본이 만들어지면 앱을 종료한다. 새 수업에서 복원한 초안이 학생에게 보이지 않는지 확인한다. 평가를 마친 뒤 복구본을 삭제한다.

## 오픈소스 고지 확인

10.49.2는 [배포 판단과 확인할 사항](python-mac-1049-2.md#시험-결과와-한계)을 확인한다. 10.49.0의 [확인 결과와 검사 절차](python-r1049.md)는 해당 버전에만 사용한다. 아래 기존 버전의 보완본은 해당 설치본에서만 사용한다.

10.49.2 앱의 목록에는 버전 14건·고지 5건이 남아 있다. [전산 담당자용 대조](python-mac-1049-2.md#전산-담당자용-대조)에서 별도 보완 자료를 열면 추가로 확인한 버전 10건과 검토가 필요한 9건을 구분할 수 있다. 이 자료로 교수자용 통합 ZIP과 그 안의 설치·체험 ZIP도 각각 대조할 수 있다.

10.48.1에는 [이전 버전의 구성 명세 보완본](#104114-구성-명세-보완본)에서 추가로 확인한 54건의 버전 근거가 포함돼 있다. 앱 메뉴에서 받는 설치 당시 목록은 19건이다. 이후 10건을 재현한 [10.48.1 구성 명세 보완본](#10481-구성-명세-보완본)에서는 9건을 검토한다. 두 목록의 파일을 서로 섞지 않는다.

1. Finder에서 설치한 **Autograde Python** 앱을 선택하고 화면 상단의 앱 메뉴에서 **오픈소스 고지 보기…**를 누른다. 수업 세션이나 로그인 정보는 필요하지 않다. 앱은 서명과 문서 해시를 확인하고 기본 브라우저에서 로컬 문서를 연다.
2. `CPython`을 검색하면 Mac 실행 환경과 Linux 채점기가 따로 보인다. 목록에서 항목을 선택한다. 화살표로 이동하거나 **원문**에서 다른 파일을 선택할 수 있다. **원문 저장**은 현재 파일을 저장한다. **목록 저장 (JSON)**은 검색 조건과 관계없이 전체 구성요소와 원문 해시를 저장한다.
3. **원문 미연결**로 개별 원문을 확인하지 못한 항목을 모아 본다. **선언만 확인**을 누르면 MIT 표기나 링크만 찾은 두 항목을 볼 수 있다. 추가 자료의 출처와 해시는 상세 화면에서 펼쳐 확인한다. **초기화**로 전체 목록으로 돌아간다. 소프트웨어 구성이나 라이선스 표기에 관한 질문이 나오면 **설치본에서 위치 확인**을 함께 펼친다.
4. 기관에서 소프트웨어 구성 명세서(SBOM)를 요청하면 **SBOM 저장**을 누른다. 검색 필터를 적용했어도 전체 명세를 내려받는다. 설치 폴더의 `notices/Autograde-Python.cdx.json`과 내용이 같다. 목록과 명세는 해당 Mac용 시연 버전을 대상으로 한다. 별도 운영 서버나 실습실 IDE에 이 명세를 사용하지 않는다.
5. **검토 목록 저장**으로 담당자가 추가 확인할 19건을 받는다. 버전 미확인 14건과 고지 원문을 추가로 확인할 5건이다. 결과가 한 건인 검색 화면에서도 전체 검토 목록이 저장된다.

### 버전 확인 근거 읽기

**모든 버전 근거**에서 원하는 분류를 선택한다. 항목을 누르고 **파일과 버전 근거 대조**를 펼치면 배포 경로와 대조한 파일 수, 해시, 출처를 확인할 수 있다.

| 분류 | 수 | 해석 |
| --- | ---: | --- |
| 원본 변환 재현 | 120 | React·React DOM·Scheduler의 일반판과 실험판 6건, 내장 웹 모듈 114건에 Next.js의 변환 규칙을 적용해 설치본과 대조했다. |
| 코드와 빌드 기록 일치 | 6 | 코드에 포함된 자체 버전 표시와 빌드 입력이 일치한다. 변환된 모듈에는 원본 패키지 URL을 붙이지 않는다. |
| 빌드 기록만 확인 | 7 | 내장 웹 모듈 5건과 오프라인 실습실의 musl·LLVM compiler-rt 두 건이다. 빌드에서 참조한 버전이나 커밋만 보인다. |
| 직접 근거 부족 | 7 | 내장 웹 모듈 6건과 Pyodide가 이식한 Stackframe이다. |

**버전 미확인**은 빌드 기록만 확인과 직접 근거 부족 두 분류를 합쳐 보여 준다. 검색창에서는 참고 버전도 찾을 수 있다. 예를 들어 `17.0.4`로 검색하면 LLVM compiler-rt의 기반 버전을 확인할 수 있다. 설치 버전 칸은 미확인으로 유지된다. Codicon은 글꼴 세 파일의 Mac·Windows 버전 문자열이 모두 1.11이어서 이 값을 글꼴 버전으로 쓴다. 패키지 버전과는 별도로 관리한다.

### 기관용 구성 명세 확인

[표준 명세](https://cyclonedx.org/docs/1.6/json/)에 따른 CycloneDX 1.6 JSON이다. **부분 목록**으로 표시한다. 소프트웨어 식별 및 공급자 검토에 사용하고, 하위 의존성 전체를 확인한 자료나 배포 승인서로 사용하지 않는다.

| 확인할 내용 | 이 버전의 기준 |
| --- | --- |
| 고지 목록과의 관계 | 고지 항목 446건 중 Debian 공통 원문 17건과 CPython 하위 고지 모음 1건을 제외한 구성요소 428건이다. 같은 이름이 여러 위치에 설치되면 각각 구분한다. |
| 고지 항목 추적 | 각 항목의 `autograde:catalog-row`가 고지 목록의 1부터 시작하는 순번이다. `metadata.properties` 안의 `autograde:catalog-sha256`으로 JSON 원본을 대조한다. |
| 버전과 출처 | 414건에 버전이 기록되고 267건에는 패키지 URL이 있다. 버전 미확인 14건은 `version`을 비워 둔다. `autograde:version-basis`와 `autograde:input-version`은 확인 방식과 빌드 참고값을 나타낸다. |
| 공급자 표시 | 암호화 패키지의 공급자 명세 41건 중 33건은 필수, 7건은 제외, 1건은 범위 미지정이다. 제외 항목은 빌드 이력 확인을 위해 남긴다. 명세의 라이선스 표기는 공급자의 선언이다. |

**내려받은 세 파일 확인**은 배포 담당자가 해당 릴리스의 소스 폴더에서 수행한다. 아래 경로를 실제 파일 위치로 바꾼다. Python 표준 라이브러리로 고지 목록과 SBOM의 SHA-256을 대조하고 동일한 릴리스에서 재생성한 SBOM과 검토 목록이 내려받은 파일과 일치하는지 확인한다. 기본 검사에 성공하면 `matched`와 `review_verified`는 참이다. 스키마 검사는 생략하므로 `schema_validated`는 거짓이다.

```sh
catalog="$HOME/Downloads/components.json"
sbom="$HOME/Downloads/Autograde-Python-10.48.1.cdx.json"
review="$HOME/Downloads/Autograde-review-10.48.1.json"
python3.12 -IB scripts/check_mac_trial_sbom.py --catalog "$catalog" --sbom "$sbom" --review "$review"
```

**표준 스키마 검사**가 필요하면 별도 검증 환경에만 도구를 준비한다. 아래 첫 단계에서 [공식 스키마 세 파일](https://github.com/CycloneDX/specification/tree/1.6/schema)과 검증 도구를 받는다. 검증기는 로컬 파일의 해시를 확인하고 네트워크 요청 없이 검사한다. 원본이 바뀌면 검증을 중단한다.

```sh
work=$(mktemp -d "$HOME/AutogradeSchema.XXXXXX")
python3.12 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install 'jsonschema[format-nongpl]==4.25.1'
for name in bom-1.6.schema.json spdx.schema.json jsf-0.82.schema.json
do
  curl -fsSL --proto '=https' --max-time 30 \
    "https://raw.githubusercontent.com/CycloneDX/specification/1.6/schema/$name" -o "$work/$name"
done
"$work/venv/bin/python" -IB scripts/check_mac_trial_sbom.py \
  --catalog "$catalog" --sbom "$sbom" --review "$review" --schemas "$work"
```

성공하면 `matched`, `review_verified`, `schema_validated`가 모두 참이다. 검토 목록은 고지 목록과 명세에서 다시 계산해 파일 전체를 대조한다. `--review`를 생략하면 검토 목록은 확인하지 않는다. 서명과 공증은 별도로 진행한다.

제작 담당자가 버전 근거를 다시 만들 때 아래 두 명령을 실행한다. 고정된 공개 원본을 인터넷에서 가져와 해시와 파일을 대조하며 가져온 코드를 실행하지 않는다. 수업용 Mac의 설치와 오프라인 검증에는 이 과정이 필요 없다.

```sh
python3.12 -IB scripts/collect_mac_trial_versions.py
python3.12 -IB scripts/mac_trial_lab_evidence.py --verify-upstream
```

웹 모듈의 파일 목록은 Next.js 16.4.6 원본에서 배포하지 않는 소스 맵 46개를 제외한 1,112개를 대조한다. 실습실은 Pyodide 0.27.7의 실행 코드 두 파일과 WebAssembly, 표준 라이브러리, 패키지 잠금 파일을 대조한다. 경로별 해시 목록은 상대 경로를 키, 파일별 SHA-256을 값으로 한 JSON을 키순으로 정렬하고 공백 없이 UTF-8로 인코딩한 뒤 SHA-256으로 계산한다.

웹 모듈 114건을 다시 대조할 때는 Node.js 26에서 고정된 컴파일러를 실행한다. `python3.12 -IB scripts/collect_mac_trial_ncc.py`로 60건, `python3.12 -IB scripts/collect_mac_trial_graph.py`로 54건을 재현한다. 아래 보완본 제작 절차는 이전 설치본 전용이다.

<a id="10470-구성-명세-보완본"></a>

<a id="10480-구성-명세-보완본"></a>

### 10.48.1 구성 명세 보완본

[기관 검토용 보고서](python-mac-classroom-runtime.md#검토-보고서-재생성)는 보완본을 전체 설치 원본과 대조해 버전 미확인 4건과 고지 검토 5건의 출처 및 조치 사항을 정리한다. 오프라인에서 `Review-10.48.1/START.html`을 연다. 기계 판독용 자료는 같은 폴더의 `evidence.json`이다.

기관 담당자는 `Autograde-Python-10.48.1-Supplement.zip`을 풀고 `START.html`을 연다. 설치 파일이나 기존 고지 목록을 교체할 필요가 없다. **버전 추가 확인**에서 10건의 파일별 대조 기록을, **버전 미확인**에서 4건을, **고지 원문 검토**에서 5건을 확인한다. 검색 중에도 **목록 저장**, **SBOM 저장**, **검토 목록 저장**은 보완본 전체를 저장한다.

| 추가로 확인한 대상 | 근거와 범위 |
| --- | --- |
| React Server DOM 4건 | npm 원본에 Next.js의 변환과 수정 사항을 적용했다. 일반·실험판의 Webpack과 Turbopack 파일 116개가 일치했다. 버전 끝의 `+next.a4cea6aec5da`는 패치 커밋이다. 원래 버전과 패치의 해시를 별도 속성으로 남겼다. |
| ci-info, debug, lru-cache, mini-css-extract-plugin, sass-loader | 다시 빌드한 파일 18개가 일치했다. ci-info는 지정된 Git 커밋의 버전이다. lru-cache는 원본으로 같은 출력을 생성했으며 직접 입력으로 지정한 이력은 미확인이다. |
| @next/font | Next.js 16.4.6의 내부 패키지에서 TypeScript 출력 47개, fontkit 번들 1개, 복사본 8개와 패키지 정보 1개가 일치했다. |

실제 설치본의 Next.js 파일 1,112개를 대조했다. 구성요소 428건 중 424건의 버전이 기록됐다. 버전 일치는 보안·재배포 승인과 별도로 판단한다. 아직 확인할 사항은 다음과 같다.

- Babel 패키지 묶음은 17개 입력을 합친 파일이다. 번들 자체의 버전과 하위 의존성은 제작자에게 확인한다.
- Pyodide가 이식한 Stackframe, musl, LLVM compiler-rt는 탑재 원본의 독립 버전과 실제 빌드 기록을 요청한다.
- client-only 두 사본과 server-only 한 사본은 해당 배포 버전의 저작권 표기와 고지 원문을 요청한다.
- fontkit 2.0.2와 unistore 3.4.1의 원문 검토에는 별도 `sources` 폴더를 참고한다. fontkit 프로젝트가 나중에 추가한 고지와 unistore가 연결한 생성기의 빈 서식이다. 해당 배포본의 확정 고지로 대체하지 않는다. `sources.json`에 원본과 확인 범위를 기록했다.

**제작 담당자**는 저장소 루트에서 새 출력 경로를 사용한다. 아래 작업은 설치본의 고지와 내장 웹 모듈만 읽는다. 수업이나 채점기를 실행하지 않는다.

```sh
installed="$HOME/Applications/AutogradeTrial-1048-1"
work=$(mktemp -d "$HOME/TrialReview.XXXXXX")
folder="$work/Autograde-Python-10.48.1-Supplement"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --output "$folder"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --zip "$folder.zip"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --verify "$folder.zip"
python3.12 -IB scripts/check_mac_trial_sbom.py --catalog "$folder/components-supplement.json" \
  --sbom "$folder/Autograde-Python-10.48.1-supplement.cdx.json" \
  --review "$folder/Autograde-review-10.48.1-supplement.json"
"$installed/.local/venv/bin/python" -IB tests/isolated/check_mac_trial_followup.py \
  --folder "$folder" --evidence "$work/browser"
```

[스키마 검사 환경](#기관용-구성-명세-확인)을 준비했다면 해당 가상환경에서 위 검증 명령에 `--schemas`와 스키마 폴더를 지정한다. 아래 원본 수집은 제작 환경에서만 실행한다. 네트워크와 Node.js 26이 필요하다. 고정한 원본에서 모듈을 재현하고 고지 검토 자료는 보완본 ZIP 밖에 둔다. 이미 자료가 있으면 수집을 생략하고 `--verify`부터 실행할 수 있다.

```sh
python3.12 -IB scripts/collect_mac_trial_rsc.py
python3.12 -IB scripts/collect_mac_trial_extra.py
python3.12 -IB scripts/collect_mac_trial_fontbuild.py
python3.12 -IB scripts/collect_mac_trial_texts.py --catalog "$installed/notices/components.json" --output "$work/sources"
python3.12 -IB scripts/collect_mac_trial_texts.py --catalog "$installed/notices/components.json" --verify "$work/sources"
python3.12 -IB tests/isolated/check_mac_supplement_integrity.py \
  --installed "$installed" --folder "$folder" --sources "$work/sources"
```

### 10.41.14 구성 명세 보완본

**기관 검토용**으로 `Autograde-Python-10.41.14-Supplement.zip`을 전달한다. 앱을 다시 설치할 필요가 없다. 압축을 풀고 **START.html**을 열면 인터넷 연결이나 수업 로그인 없이 검토할 수 있다. 설치 폴더의 고지와 명세는 바뀌지 않는다.

1. **버전 추가 확인**에서 이번에 확인한 54개 항목을 본다. 항목을 선택하고 **파일과 버전 근거 대조**를 펼쳐 파일별 SHA-256과 적용한 패치를 대조한다.
2. **버전 미확인**에서 근거가 부족한 14건을 본다. **고지 원문 검토**에는 개별 원문을 확인하지 못한 3건(`client-only` 2건, `server-only` 1건)과 선언만 확인한 2건(`unistore`, `fontkit`)이 있다.
3. **검토 목록 저장**으로 19건을 담당자에게 전달한다. 검색으로 목록을 좁혀도 저장 파일은 각 문서 전체를 담는다.

| 항목 | 앱 설치 당시 | 별도 보완본 |
| --- | ---: | ---: |
| 버전 확인 | 360 | 414 |
| 버전 미확인 | 68 | 14 |
| 고지 추가 확인 | 5 | 5 |
| 남은 검토 항목 | 73 | 19 |

고지 목록 446건에서 설명 문서 18건을 뺀 구성요소 428건을 집계했다. 보완본도 하위 의존성 일부만 포함한다. 미확인 항목은 `@next/font`, `babel-packages`, `ci-info`, `debug`, `lru-cache`, `mini-css-extract-plugin`, React Server DOM 내장 모듈 4개, `sass-loader`, `Stackframe`, `musl`, `LLVM compiler-rt`이다. 이 목록은 판매 승인이나 라이선스 검토 완료를 뜻하지 않는다.

**수신자가 설치본과 대조하기** · 프로젝트 루트에서 Python 3.12로 실행한다. 실제 설치 위치와 수신 경로에 맞게 바꾼다. 첫 명령은 압축을 풀지 않고 ZIP 자체를 대조한다. 압축 방식이 다르면 ZIP 바이트가 달라질 수 있다. 두 번째 명령으로 압축을 푼 폴더의 네 파일도 대조할 수 있다.

```sh
installed="$HOME/Applications/AutogradeTrial-1041-14"
review="$HOME/Downloads/Autograde-Python-10.41.14-Supplement"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --verify "$review.zip"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --verify "$review"
```

**새로 만들기** · 설치 폴더 밖에 새 ZIP을 만든다. 기존 파일은 덮어쓰지 않는다. 설치본의 고지 원문 529개와 웹 파일 1,112개를 확인하고 재현 기록의 파일 162개를 대조한다. 수업 DB나 학생 제출물을 읽지 않는다.

```sh
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --zip "$HOME/Desktop/Autograde-Python-10.41.14-Supplement.zip"
```

| 검증 대상 | SHA-256 |
| --- | --- |
| 기관 검토용 ZIP | `2ef0fcb4e5183573be4f03da6669b45664f5b96e9f709c7f1ce7f80bf2f631da` |
| components-supplement.json | `a458426ba424e519ac8427a45c6acc9f1f899109c61b90f6c8c8c998494da77c` |
| Autograde-Python-10.41.14-supplement.cdx.json | `457826a280e0b1ed86833a77c033c49c71c6718b89ca83bf5b4bdc1b8c836811` |
| Autograde-review-10.41.14-supplement.json | `3f0636b7b300b011750fd790536c7a554c6bdbe09c3d37b1a3d83125ddbb01b6` |

**개발자가 출처를 다시 확인하기** · Mac에서 Node.js 26, Git, curl과 HTTPS 연결을 준비하고 `python3.12 -IB scripts/collect_mac_trial_graph.py`를 실행한다. 저장소의 기록과 일치하면 `Verified modules 54`와 SHA-256 `c54435b56de6c80f511e3e4ed4626e0d177c98877a26313376362162474ca93d`가 출력된다. 고정한 컴파일러 실행 중 Node.js의 `DEP0187` 경고가 나올 수 있다. 종료 코드와 해시를 함께 확인한다.

고정된 원본으로 웹 모듈 53개를 다시 빌드했다. `hash.js/sha256`의 LICENSE는 Next.js가 따로 제공한 파일이다. `punycode`는 2.1.1 배포본으로 결과가 일치하며 코드 내부의 2.1.0 표기도 함께 보여 준다. 나머지 한 건인 Satori 0.29.0은 설치본에 포함된 타입 선언과 고지 두 파일만 확인했다. 이 근거만으로 실행 코드의 버전을 판단하지 않는다.

### 10.41.13 구성 명세 보완본

이 절은 **이전 설치본 10.41.13의 별도 보완본**을 다시 확인할 때만 사용한다.

기관 검토용 자료는 **보완본 폴더의 START.html**을 연다. **모든 버전 근거 → 이번에 확인한 버전**을 선택하면 추가로 확인한 60건이 보인다. 항목을 선택하고 **파일과 버전 근거 대조**를 펼치면 재현 기록과 개별 파일의 SHA-256을 확인할 수 있다. 검색 중에도 저장 버튼은 전체 목록을 내보낸다. 설치 폴더에 있는 최초 고지와 명세는 그대로 유지한다.

| 구분 | 설치 당시 | 보완본 |
| --- | ---: | ---: |
| 버전 확인 | 300 | 360 |
| 버전 미확인 | 128 | 68 |
| 고지 추가 확인 | 5 | 5 |
| 중복을 제외한 검토 항목 | 132 | 73 |

unistore 3.4.1은 이번에 버전을 확인했고 고지 전문은 여전히 확인해야 한다. 따라서 미확인 버전은 60건 줄었고 검토 목록은 59건 줄었다. React Server DOM 4개와 코드 표기가 다른 punycode는 버전을 확정하지 않았다. 보완본도 하위 의존성을 일부만 포함한다. 판매 승인과 서명·공증은 별도로 확인한다.

**설치본에서 만들기**는 Python 3.12 표준 라이브러리로 수행한다. 아래 설치 경로를 실제 위치로 바꾼다. 설치 폴더 밖에 새 폴더를 하나 만들 수 있어야 한다. 고정한 기존 명세와 고지 원문 529개, Next.js 웹 파일 1,112개를 읽고, 추가로 재현한 모듈 60개의 파일 174개를 대조한다. 학생 정보나 수업 DB를 열지 않는다.

```sh
installed="$HOME/Applications/AutogradeTrial-1041-13"
review_dir="$HOME/Desktop/Autograde-Python-10.41.13-Supplement"
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --output "$review_dir"
open "$review_dir/START.html"
```

**이미 받은 보완본 검증**은 위의 두 경로를 지정하고 다음 명령만 실행한다. 기존 폴더를 덮어쓰지 않는다. 앞 절의 스키마 환경이 있으면 해당 가상환경의 Python으로 실행하고 `--schemas "$work"`를 추가할 수 있다.

```sh
python3.12 -IB scripts/check_mac_trial_recheck.py --installed "$installed" --verify "$review_dir"
```

다음 네 파일 모두 설치본과 검증 도구에서 재생성한 결과와 일치해야 한다.

- `START.html`에서 고지와 구성 명세를 오프라인으로 조회한다.
- `components-supplement.json`은 원본 목록과 명세의 해시, 재현 도구와 입력 패키지, 결과 파일의 해시를 포함한다.
- `Autograde-Python-10.41.13-supplement.cdx.json`은 CycloneDX 1.6 부분 명세다.
- `Autograde-review-10.41.13-supplement.json`에는 검토가 남은 73건이 들어 있다.

**제작 담당자 재현**에만 인터넷과 Node.js 26이 필요하다. 아래 명령은 고정된 Next.js 빌드 기록과 npm 원본을 가져와 무결성을 대조한다. 임시 폴더에서 검증한 `@vercel/ncc` 0.38.4를 실행해 제한된 빌드 절차를 재현한다. 패키지 설치 훅은 실행하지 않는다. 프로세스가 끝나면 임시 폴더를 정리한다. Node 26에서 도구 내부의 `DEP0187` 경고가 나올 수 있다. 종료 코드 0과 확인 개수 60, 저장소 기록과의 일치를 확인한다.

```sh
python3.12 -IB scripts/collect_mac_trial_ncc.py
```

Chrome과 Playwright가 있는 검증 환경에서 아래 명령으로 밝은 화면과 다크 모드, 필터, 파일별 해시 표시, 내려받은 파일의 일치 여부를 점검한다. 화면 저장 경로에는 새 폴더를 지정한다.

```sh
python3.12 -IB tests/isolated/check_mac_trial_recheck.py --installed "$installed" --verify "$review_dir" --screens "$HOME/Desktop/Autograde-review-check"
```

### 배포 담당자가 확인할 항목

10.48.1의 고지 항목 446건은 설치 위치와 역할별로 센다. 같은 이름이 여러 곳에 있을 수 있다. 529개 고지 파일에는 여러 항목이 함께 가리키는 상위 패키지 문서와 저작자 목록도 포함된다. `notices/components.json`에 원문 경로와 SHA-256을 기록한다. `notices/START.html`은 원문을 내장하며 외부 서버에 자료를 요청하지 않는다.

- **개별 원문 미연결 3건**은 [client-only](https://registry.npmjs.org/client-only/0.0.1) 두 사본과 [server-only](https://registry.npmjs.org/server-only/0.0.1) 한 사본이다. npm 원본과 세 설치 위치의 파일 9개를 이름·내용별로 대조한다. 패키지 표기는 MIT다. 일치하는 파일을 찾았더라도 저작자를 추정해 다른 원문을 연결하지 않는다.
- **선언만 확인한 2건**은 unistore 3.4.1과 내장 fontkit 2.0.2다. README에 저작자와 링크 또는 MIT 표기가 있다. 고지 전문은 별도로 확인한다. [unistore의 과거 고지](https://github.com/developit/unistore/blob/78f4b04f33c134fbcf80ccb6502ef078d0b69056/LICENSE)와 [fontkit의 이후 고지](https://github.com/foliojs/fontkit/blob/d65a577ea30bfce9ce84dc8045860b2abbc1968b/LICENSE)는 다른 시점의 자료다.
- **자료의 범위**를 구분한다. [Next.js 빌드 입력](https://github.com/vercel/next.js/blob/54b876b6b161b0ecda19562eb264bec637e60d6d/pnpm-lock.yaml)과 [묶음 생성 코드](https://github.com/vercel/next.js/blob/54b876b6b161b0ecda19562eb264bec637e60d6d/packages/next/taskfile.js#L1068-L1095)를 기준으로 직접 가져오는 Babel 패키지 17개의 원문을 연결했다. string-hash는 README의 권리 포기 선언과 CC0 참조 주소를 확인한다. @next/font에는 같은 저장소의 고지를 연결했다. 하위 의존성과 cryptography 내부 항목의 적용 범위는 추가 검토 대상이다.
- **Codicon**은 [Playwright에 함께 들어 있는 글꼴](https://github.com/microsoft/playwright/tree/3c14ce782706e0a5c474a7034e5eafbd4fe0b7a4/packages/web/src/third_party/vscode) 세 사본과 동일한 파일을 확인한 뒤 그 폴더의 고지와 [VS Code의 해당 고지](https://github.com/microsoft/vscode/blob/7c310e7b31e011bda853bc0808905d0320b344f8/ThirdPartyNotices.txt#L2064-L2461)를 참고 자료로 연결했다. 고지에 적힌 버전을 설치 글꼴의 버전으로 단정하지 않는다. 별도로 설치하는 Chrome과 Docker Desktop은 이 목록에 포함하지 않는다.
- **암호화 패키지 내장** 분류에서 `cryptography-rust`를 선택한다. 8개 내부 모듈의 버전과 선언은 해당 소스 묶음의 Cargo.toml에서 확인했다. 개별 Crate 32개와 OpenSSL 4.0.3은 공급자 명세의 SHA-256으로 원본을 대조했다. Nginx의 OpenSSL 4.1.0과 구분한다. 4.0.3의 AUTHORS.md는 내용이 같은 4.1.0의 파일을 공유한다.
- **제품 배포 전** 공급자 자료와 실제 배포 버전을 대조하고 검토 기록을 남긴다. 입력 원본이나 원문 연결이 바뀌면 새 목록과 파일을 검토한 뒤 빌드의 검증값을 갱신한다. 이 목록의 `license_review_complete`와 `production_approved` 값은 모두 `false`다.

## 문제 해결과 정리

| 상황 | 다음 조치 |
| --- | --- |
| 고지 문서를 열 수 없음 | 앱과 같은 위치에 설치된 `notices` 폴더를 확인한다. 변조 또는 누락 안내가 계속되면 수업을 마친 후 검증한 원본으로 새 폴더에 다시 설치한다. |
| macOS의 실행 제한, 기관 정책 안내 | 중단하고 기관 담당자에게 승인된 설치본을 요청한다. 당일에는 [설치 없는 연습](python-faculty-portal.md#한-파일로-바로-실습하기)으로 예제 실행을 보여 줄 수 있다. |
| 원격 Docker 연결 또는 채점 이미지 누락 | Docker Desktop의 로컬 엔진과 현재 연결 설정을 확인한다. 새 터미널에서 설치 명령을 다시 실행한다. 이미지 등록이 허용된 장비만 `--install-grader`를 사용한다. |
| Docker 연결을 덮어쓰는 환경 변수 | `DOCKER_HOST`, `DOCKER_CONTEXT`, `DOCKER_CONFIG`가 지정돼 있으면 설치가 중단된다. 담당자와 필요한 로컬 엔진을 확인하고 이 변수를 설정하지 않은 터미널에서 진행한다. |
| 실제 채점 실패 | 담당자가 `getconf DARWIN_USER_TEMP_DIR`로 사용자의 기본 임시 폴더를 확인한다. 별도 임시 경로를 지정했다면 해당 경로를 확인한다. Docker Desktop에서 이 폴더를 읽을 수 있는지, 컨테이너 실행 권한과 디스크 여유가 있는지 확인한다. 홈 폴더 전체를 공유할 필요는 없다. 이미 등록된 이미지가 있으면 `--install`만으로 다시 시도할 수 있다. |
| 앱 설치 이후 Docker가 중지됨 | Docker Desktop을 실행하고 앱에서 다시 시도한다. 오프라인 실습을 선택하면 공개 예제만 연습할 수 있다. |
| 시연 포털의 마지막 창을 닫았거나 Chrome 연결이 끊김 | 앱의 남은 시간을 확인하고 **같은 수업 다시 열기**를 누른다. 5분이 지나면 임시 수업을 삭제한다. 브라우저에서만 편집한 내용은 사라질 수 있다. |
| 설치가 중단됨 | 일반적인 오류에서는 새로 만든 설치 폴더만 정리한다. 강제 종료 뒤 폴더가 남았으면 기존 폴더를 보존한 채 새 경로를 지정한다. 등록된 Docker 이미지는 유지된다. |
| 백업 확인 필요 | 교수자 연결을 다시 확인한 뒤 **학기 수업 보관 → 다시 확인**을 누른다. 저장 공간과 폴더 권한을 확인한다. 오류가 계속되면 과제별 ZIP을 받는다. |
| 복구 비밀번호 분실 | 암호를 재설정해 내용을 복원할 수 없다. 보관해 둔 학기 ZIP을 사용한다. 복구본을 보존하려면 전용 폴더와 파일을 변경하지 않는다. |
| 평가 종료 | 필요하면 종료 전에 **복구본 삭제 → 복구본 영구 삭제**를 선택한다. 외부 저장소의 사본과 학기 ZIP은 별도로 관리한다. 앱만 제거하면 이 Mac의 복구본은 남는다. 앱을 종료하고 필요한 내보내기 파일을 따로 보관한다. 설치한 전용 폴더만 Finder에서 휴지통으로 옮긴다. 다른 수업이 사용하는 Docker 이미지, Python과 Chrome은 그대로 둔다. |

## 내부 제작 절차

**아래 내용은 10.48.1 이전 판의 재현 기록이다.** 해당 버전의 소스에서만 실행한다. 10.49.0은 [기관용 입력과 새 검증 절차](python-r1049.md)를 따른다.

개발용 Apple Silicon Mac에서 저장소 루트를 사용한다. 빌드에는 Swift와 iconutil, Node.js 26 및 npm이 필요하다. `wheels`에는 Python 3.12용 wheel 14개를 둔다. 서버 의존성 12개는 KIT의 `release/server-requirements.txt`에서 가져온다. Playwright 1.66.0과 greenlet 3.5.6은 별도다.

시연 앱 10.48.1의 입력 폴더 `release`에는 R10.48.1의 `Autograde-Institution-Python.tar.gz`와 `check-python-institution.pyz`를 둔다. `carrier`에는 기존 `Autograde-Portal-R10.41-macos-arm64.zip`의 절대 경로를 지정한다. SHA-256은 `4d2a8add9272d49600da90908850fa94e1b7e0d648c6de60b2267d7fe0309186`이다. 이 ZIP에서 Linux ARM64 채점기와 고지 자료만 가져온다. 서버와 점검 도구는 새 입력 폴더에서 읽는다.

서버 파일을 직접 만들 때만 아래 명령을 쓴다. `server_src`는 아래 커밋의 변경 사항 없는 별도 저장소, `lab`은 검증한 `Autograde-Python-Lab.zip`, `tools`는 setuptools 84.2.1 wheel을 담은 폴더다. 모든 경로를 절대 경로로 설정하고 Python 3.12와 uv 0.10.9를 준비한다.

```sh
(
  set -eu
  cd "$server_src"
  test "$(git rev-parse HEAD)" = c56ceb98ef36b897864f56f532bbdd4c6a4cb79f
  test -z "$(git status --porcelain)"
  python3.12 -B scripts/build_python_institution.py \
    --python-lab "$lab" --build-tools "$tools" \
    --output "$release/Autograde-Institution-Python.tar.gz"
)
```

서버 파일의 SHA-256은 `e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30`, 점검 도구는 `873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875`이다. 다르면 제작을 중단하고 입력과 커밋을 확인한다. 다음 명령은 10.48.1 앱 소스의 저장소 루트에서 실행한다.

`python_runtime`은 [Astral의 20261215 릴리스](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)에서 받은 `cpython-3.12.16+20261215-aarch64-apple-darwin-pgo+lto-full.tar.zst`의 절대 경로다. SHA-256은 `048c169011966390a1532ff083434b22a8e2fbbf8d70d8a315f4ed1b65152ba2`이다. 제작 도구는 압축을 풀기 전에 원본을 대조하고, 사용한 파일과 권한을 다시 확인한다. 설치 폴더의 `notices/private-python/`에 원본 출처와 해시, 구성 기록과 라이선스 문서를 보관한다. 설치 과정에서 외부의 Python 패키지를 받지 않는다.

제작 담당자는 아래 명령으로 Python 원본, macOS 15용 Nginx 1.31.10, PCRE2 10.49, OpenSSL 4.1.0과 추가 고지 자료를 두 폴더에 각각 준비한다. `mac_trial_sources.py`는 고정된 GitHub 원본과 npm 패키지를 내려받고 검증한 뒤 32개 자료와 출처 목록만 저장한다. 각 명령에 `--offline`을 붙이면 네트워크 없이 폴더를 다시 검사한다. 원본 폴더를 따로 전달받았다면 다운로드 명령을 생략한다. 수업용 Mac에서는 이 절차를 진행할 필요가 없다.

```sh
mkdir -p "$HOME/AutogradeBuild"
inputs="$HOME/AutogradeBuild/arm64-sequoia"
notices="$HOME/AutogradeBuild/notices-1048-1"
python3.12 -IB scripts/mac_trial_sources.py --output "$notices"
python3.12 -IB scripts/mac_trial_sources.py --output "$notices" --offline
python3.12 -IB scripts/fetch_mac_trial_inputs.py --output "$inputs"
python3.12 -IB scripts/fetch_mac_trial_inputs.py --output "$inputs" --offline
python_runtime="$inputs/cpython-3.12.16+20261215-aarch64-apple-darwin-pgo+lto-full.tar.zst"
python3.12 -IB scripts/build_mac_trial.py \
  --release "$release" --carrier "$carrier" --wheels "$wheels" --bottles "$inputs" --notice-inputs "$notices" --python-runtime "$python_runtime" \
  --output "$PWD/Autograde-Python-Trial-10.48.1-arm64.pyz"
```

`--npm-cache`로 지정한 캐시에서 잠금 파일에 맞는 패키지를 읽는다. 기본 위치는 `~/.npm`이다. 전용 Nginx의 세 라이브러리는 빌드 중 앱 내부 상대 경로로 연결을 바꾸고 임시 서명을 다시 검증한다. 배포 파일에는 각 원본 해시와 고지문을 `notices/private-nginx/`에 넣는다. 빌드 PC에 설치한 서버 설정이나 Homebrew 라이브러리를 변경하지 않는다. 빌드가 끝나면 파일마다 새 SHA-256을 기록한다.

### Finder 설치 ZIP 제작과 검증

위에서 검토를 마친 설치본의 SHA-256을 `installer_sha`에 넣는다. 아래 제작 명령은 원본과 버전을 대조하고 AppKit 설치 앱을 컴파일한다. 내부 검사용 임시 서명을 적용하고 압축 전후에 다시 검사한다. 기존 출력 파일은 덮어쓰지 않는다. 출력된 ZIP의 SHA-256은 따로 보관해 전달 전에 대조한다.

```sh
file="$PWD/Autograde-Python-Trial-10.48.1-arm64.pyz"
setup="$PWD/Autograde-Python-Setup-10.48.1-arm64.zip"
python3.12 -IB scripts/build_mac_trial_setup.py \
  --installer "$file" --sha256 "$installer_sha" --output "$setup"
```

아래 검사는 검토한 ZIP 해시를 `setup_sha`에 넣고 진행한다. 표준 사용자 홈, 로컬 `desktop-linux` 연결, 기존 채점 이미지, Apple 개발 도구가 필요하다. 별도 임시 경로에 설치 두 번을 수행한다. 일반 사용자 설치 위치를 변경하거나 채점 이미지를 등록하지 않는다. 결과 폴더는 기존에 없는 이름으로 지정한다.

```sh
python3.12 -IB tests/isolated/check_mac_trial_setup.py \
  --setup "$setup" --sha256 "$setup_sha" --installer-sha256 "$installer_sha" \
  --evidence "$HOME/TrialSetupResults10481"
```

설치 전후 파일 변경, 경로 연결, 기존 폴더 보호, 채점 통과 여부와 두 가지 테마의 AppKit 화면을 확인한다. 두 설치를 마치면 설치 앱을 옮기고 임시 Python이 삭제됐는지 확인한다. 설치된 두 앱에서 CPython, TLS, 외부 패키지의 실제 경로를 검사한다. 설치 프로그램과 설치된 파일을 다시 검사하고 `setup.json`에 실행 호스트 버전과 각 네이티브 파일의 최소 macOS를 분리해 기록한다. 설치 버튼 시험은 검증한 소스와 임시 경로를 사용해 화면 밖에서 실행한다. 별도 Mac에서 실제 ZIP을 전달받아 Finder로 여는 과정과 기관 정책은 현장 검증 대상이다.

### 독립 실험판 제작과 점검

저장소 루트에서 새 출력 경로를 사용한다. 첫 명령은 Python 표준 라이브러리만 사용한다. 두 번째 명령은 Chrome과 Playwright가 있는 개발용 환경에서 실행한다.

```sh
python3 -IB scripts/build_trial_board.py --output "$HOME/Autograde-Python-Board.html"
python3 -IB tests/isolated/check_mac_trial_board.py \
  --board "$HOME/Autograde-Python-Board.html" --evidence "$HOME/TrialBoard10481"
```

`board.json`에서 외부 요청 0건과 출력 파일의 SHA-256을 확인한다. 설치본의 `Autograde Python.app/Contents/Resources/teaching_board.html`과 해시가 같아야 한다. 생성된 파일은 공개 예제 세 개만 담고 있다. 수업용 압축 파일, 교수자 자료나 학생별 제출물은 전달하지 않는다.

### 수업 시연 자동 점검

설치 후 [자동 점검](python-live-portal-mac.md#자동-점검)에서 `trial`은 설치 폴더, `venv`는 `$trial/.local/venv`로 설정하고 전용 도구 경로를 앞에 둔다.

```sh
trial="$HOME/Applications/AutogradeTrial-1048-1"
venv="$trial/.local/venv"
export PATH="$trial/.local/nginx/commands:$trial/.local/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
"$venv/bin/python" -IB tests/isolated/check_mac_portal_trial.py \
  --prepared "$trial" --evidence "$HOME/TrialResults10481"
```
**기관 포털로 옮기는 시험**에는 위에서 확인한 R10.48.1의 설치용 wheel을 사용한다. `qa`에는 서버 의존성과 Playwright가 설치된 별도 Python 3.12의 절대 경로를 지정한다. 임시 분반에서 실제 답안을 두 번 채점한 뒤 교수자 ZIP을 저장하고, 두 번째 분반에서 선택한 두 과제와 나머지 한 과제를 나누어 가져온다. 원본 9개와 새 일정, 중복 방지, 비공개 상태를 확인한다. 시험 결과에는 학생의 답안이나 계정이 저장되지 않는다.

```sh
check=$(mktemp -d "$HOME/TrialTransfer.XXXXXX")
wheel=Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl
tar -xOf "$release/Autograde-Institution-Python.tar.gz" "$wheel" > "$check/server.whl"
unzip -q "$check/server.whl" -d "$check/wheel"
"$qa" -IB tests/isolated/check_mac_term_handoff.py --prepared "$trial" \
  --image "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6" \
  --wheel "$check/wheel" --evidence "$check/transfer"
```


[암호화 복원과 학기 ZIP 시험](python-live-portal-mac.md#암호화-복구본과-학기-zip-시험)으로 새 수업에서 이전 과제 파일을 검증한다.

고지 메뉴 검증에는 Swift 빌드 도구가 필요하다. 아래 시험은 문서 변경·누락·링크 처리와 설치한 앱의 원본 일치 여부를 검사한다. Chrome 시험은 네트워크를 끄고 네 가지 화면 폭, 키보드 이동, 필터, 529개 파일의 내용과 저장 결과를 비교한다. 두 결과 폴더는 새 경로를 지정한다.

```sh
"$venv/bin/python" -IB tests/isolated/check_mac_trial_notice_menu.py \
  --prepared "$trial" --evidence "$HOME/TrialNoticeMenu10481"
"$venv/bin/python" -IB tests/isolated/check_mac_trial_notices.py \
  --prepared "$trial" --evidence "$HOME/TrialNotices10481"
```

### 이전 10.48.0 미리보기와 정산 예시 재현

이 두 자료는 기존 앱과 화면 캡처를 함께 보관한 경우에만 재현한다. 새 앱에서는 아래 명령 대신 `tests/isolated/check_mac_trial_faculty.py`에 `--prepared`와 `--evidence`만 지정해 교수자 흐름을 확인한다.

실습 전에 [다섯 단계 미리보기](python-live-portal-mac.md#설치-없이-흐름-먼저-보기)를 전달할 수 있다. 10.48.0에서 모의 계정으로 실행한 `check_mac_portal_trial.py`의 결과 폴더를 사용한다. 첫 명령으로 표시되는 다섯 파일을 열어 모의 학생 번호, 점수, 분반 현황과 코드 차이를 확인한다. 주소, 접수번호나 인증 정보가 보이는 화면은 사용하지 않는다. 전달할 파일은 완성된 HTML 한 개다.

```sh
trial="$HOME/Applications/AutogradeTrial-1048-0"
screens="$HOME/TrialResults10480"
python3.12 -IB scripts/build_faculty_tour.py --mac-class --screens "$screens" --fingerprint
python3.12 -IB scripts/build_faculty_tour.py --mac-class --screens "$screens" \
  --output "$PWD/Autograde-Python-Faculty-10.48.0.html"
"$venv/bin/python" -IB tests/isolated/check_mac_faculty_tour.py \
  --screens "$screens" --html "$PWD/Autograde-Python-Faculty-10.48.0.html" --evidence "$HOME/TrialTour10480"
"$venv/bin/python" -IB tests/isolated/check_mac_trial_faculty.py \
  --prepared "$trial" --tour "$PWD/Autograde-Python-Faculty-10.48.0.html" --evidence "$HOME/TrialFaculty10480"
```

시연 시각이 달라져도 그림 해시가 바뀔 수 있다. 새로 찍은 그림이라면 제작 담당자가 위 다섯 화면과 수업 내용을 확인한 뒤 미리보기 제작과 화면 검사 명령에 `--approved-sha256`과 검토한 해시를 지정한다. 마지막 명령은 두 임시 수업에서 저장한 중간·최종 기록을 미리보기에 불러온다. [교수자 실습 점검](python-live-portal-mac.md#점검-기록을-읽고-다시-시도하기)은 자동 시험과 별도로 진행한다. 실습실 학생의 화면과 운영 데이터는 사용하지 않는다.

### 교수자 전용 정산 예시 만들기

기본 시험은 임시 분반을 지우고 모의 학생의 CSV와 ZIP을 따로 보존하지 않는다. [정산 예시](python-first-class.md#교수자가-정산-예시를-직접-확인하기)를 만들 때만 아래 옵션을 사용한다. 실제 수업 파일을 입력받지 않는다. 새 모의 분반에서 같은 학생의 점수와 원본 코드, 대조 도구가 일치하고 수업 종료까지 통과한 뒤 예시를 만든다. 다시 실행하면 모의 제출 시각과 식별자가 달라진다.

```sh
trial="$HOME/Applications/AutogradeTrial-1048-0"
samples=$(mktemp -d "$HOME/TrialSemester.XXXXXXXX")
"$trial/.local/venv/bin/python" -IB tests/isolated/check_mac_portal_trial.py \
  --prepared "$trial" --evidence "$samples/class" --instructor-samples
"$trial/.local/venv/bin/python" -IB tests/isolated/check_faculty_semester_samples.py \
  --bundle "$samples/class/Autograde-Semester-10.48.0-Instructor-Only.zip" \
  --evidence "$samples/verification"
```

두 기준의 파일이 모두 통과하고 잘못 짝지은 두 조합이 모두 거절되어야 한다. 교수자에게는 결과 폴더에서 해당 ZIP 하나만 전달한다. 내부 점검 화면과 모의 수업 기록은 전달할 필요가 없다.

### 빈 채점 엔진에서 첫 설치 재현

개발자 시험 전용이다. 평소 쓰는 Docker 엔진에서 이미지를 지우지 않는다. 한 대의 Apple Silicon Mac에서 별도 Lima VM과 전용 Docker 연결을 사용한다. 새 물리 장비의 기관 정책 검증은 별도로 진행한다.

- `/private/tmp/ag…` 아래에 소유자 전용 시험 폴더를 만든다. 그 안에 시험용 홈, 공유할 임시 폴더, 공유하지 않을 임시 폴더와 VM 소켓을 각각 분리한다. VM에는 공유할 임시 폴더만 같은 절대 경로로 읽기 전용 연결한다.
- Linux ARM64 엔진은 containerd 이미지 저장소를 사용하며 이미지와 컨테이너가 없어야 한다. 시험용 홈의 Docker 설정에 해당 VM 소켓을 가리키는 명명된 연결을 선택한다. 일반 사용자 홈과 별개다.
- 아래 변수에는 준비한 절대 경로, `ag`로 시작하는 VM 이름, 별도로 검증한 설치본의 SHA-256을 넣는다. `checks`는 시험용 홈과 임시 폴더 밖의 빈 결과 폴더다. 첫 명령은 원래 사용자 홈에서 실행한다.

```sh
python3.12 -IB tests/isolated/check_mac_trial_first_install.py \
  --installer "$file" --sha256 "$digest" --vm-name "$vm" --socket "$socket" \
  --home "$testhome" --shared "$shared" --unshared "$unshared" --evidence "$checks/first"
trial="$testhome/Applications/AutogradeTrial-1048-1"
HOME="$testhome" TMPDIR="$shared" "$trial/.local/venv/bin/python" -IB \
  tests/isolated/check_mac_trial_startup.py --prepared "$trial" \
  --unshared-tmp "$unshared" --evidence "$checks/start"
```

첫 검사는 이미지 누락, 등록 후 파일 공유 거부, 공유 허용 후 재설치를 순서대로 확인한다. 두 번째 검사는 설치 뒤에도 파일 접근이 중단되면 앱이 원인과 오프라인 실습을 안내하고, 접근이 복구되면 채점 수업을 여는지 확인한다. 결과 파일은 `first-install.json`과 `startup.json`이다. 시험이 끝나면 테스트 VM을 정지하고 VM과 전용 시험 폴더만 정리한다.

상용 배포 전에 별도 Mac에서 신규 이미지 등록, macOS 배포자 서명과 공증, 기관 정책 및 구성 요소별 재배포 검토를 마치고 실제 교수자가 직접 진행한 시연 결과를 기록한다.
