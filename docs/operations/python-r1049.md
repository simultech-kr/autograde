# Python 수업 시연 · R10.49

**2026년 12월 25일 내부 평가용.** [교수자에게 보여 줄 5분 시연](python-professor-preview.md)과 [Mac 앱 설치](python-mac-trial-install.md)를 먼저 준비한다. 모든 시험은 합성 학생으로 진행했다. 제작용 작업 트리에서 만든 시험판이며 운영 서버 갱신이나 외부 재배포 승인은 포함하지 않는다.

## 교수자와 공유할 파일

| 대상 | 열 파일 | 확인할 내용 |
| --- | --- | --- |
| 수업 담당 교수자 | `Autograde-Python-Showcase-10.49.0.zip`을 풀고 `START.html` | 41분을 입력해 요금이 다른 이유를 확인한다. 평가 항목, 수정 코드, 최신 제출과 최고점 기준, 20명 측정 결과를 확인한다. 팀 보고서 공동 편집은 화면 시안이다. |
| 이 Mac에서 진행하는 담당자 | `~/Applications/AutogradeTrial-1049-0/Autograde Python.app` | Chrome과 로컬 Docker를 준비하고 실행한다. 자전거 대여료 예제로 60점 → 100점 → 60점을 확인한다. 종료 전에 보관할 과제를 내보낸다. 이전 앱과 수업 데이터는 건드리지 않는다. |
| 성적 정산 담당 교수자만 | `Autograde-Semester-10.49.0-Instructor-Only.zip`을 풀고 `START.html` | CSV는 학번·이름·과제별 점수·총점을 담는다. 미제출자의 빈칸과 0점은 다르다. ZIP의 manifest.json에서 제출 ID, 회차, 점수와 원본 코드를 대조한다. 정답을 포함하므로 학생에게 전달하지 않는다. |

미리보기는 별도 설치가 필요 없다. Mac 전체판은 Apple Silicon과 macOS 15 이상을 대상으로 빌드했고 실제 시험은 macOS 27.2.1 한 대에서 수행했다. 설치 앱과 본 앱은 내부 검사용 서명만 적용했다. macOS가 실행을 차단하면 우회하지 않고 미리보기를 사용한다.

## 기관용 시험 서버

**두 파일 중 하나만, 기존 데이터가 없는 별도 시험 경로에서 사용한다.** 표준판과 Google 선택판은 파일명이 같다. 설치 담당자는 폴더 이름과 파일 검증값으로 구별한다. 설치본을 풀고 `Autograde-Institution-Python/START-HERE.md`의 1~6단계로 시작한다. 안내서의 구버전 갱신과 복귀 절차는 이 시험판에 적용하지 않는다.

| 폴더 | 용도 | 확인할 설정 |
| --- | --- | --- |
| `standard/` | 로컬 포털 계정, 학생 명단, 브라우저 실습과 성적 확인 | `google_client_enabled` 생략. 외부 로그인 없이 실습을 진행한다. |
| `google/` | 학생 Google 로그인이나 교수자 Classroom 연결이 필요한 기관 | 설치 전 JSON에 `"google_client_enabled": true`를 추가한다. [기관 Google 연동](google-classroom.md) 절차에 따라 설치 후 서버에만 인증 파일을 두고 `check-google`을 실행한다. 두 플러그인은 관리자가 각각 켠다. |
| `ubuntu/` | Ubuntu 24.04 x86-64 시험 서버의 Linux amd64 채점 패키지 | 사전 승인된 로컬 Docker 이미지와 태그를 확인한다. 동봉한 `GRADER.md`를 따르며 macOS용 설치에는 사용하지 않는다. |

두 판의 서버 wheel은 같다. 각 기관은 설치 경로와 DB를 분리한다. 인증서, Google 웹 클라이언트, 실제 학생 정보와 운영 비밀번호는 제공하지 않는다. 네트워크가 제한된 환경에서는 Python과 npm 의존 파일을 별도로 준비한다. Google용 서버의 의존 파일 목록은 표준판과 다르다.

## 검증한 결과

- **교수자와 학생**. 비공개 과제 두 버전 저장, 새 임시 수업으로 복원, 미리보기와 공개, 피드백과 재제출, 제출 코드 비교, 미제출자 찾기, 최신·최고점별 원본 다운로드를 확인했다. 화면에서 확인한 기준과 다른 CSV와 ZIP 조합은 두 경우 모두 거절했다. 320·375·768·1366px에서 오프라인 시연의 이동과 복귀를 확인했다.
- **Mac 설치**. 내부 검사용 설치 프로그램으로 두 번 설치하고 내장 바이너리 77개, 이미 설치된 폴더 보호, 손상 파일 거부, 종료 후 임시 수업 정리를 확인했다. 모의 과제의 정답은 100점, 오답은 0점이다.
- **Google 선택판**. 임시 인증 파일과 모의 응답으로 파일 권한, 콜백 주소, 학생 Google 로그인과 Classroom의 네 가지 조합을 확인했다. 실제 Google 계정의 동의 및 Classroom 명단 동기화는 기관 계정으로 다시 시험해야 한다.
- **Ubuntu**. 비특권 Ubuntu 24.04.5 x86-64 에뮬레이션에서 표준판 107건, Google 선택판 137건을 통과했다. 표준판에서는 Google 전용 2건을 제외했다. Mac 호스트와 별도 Linux amd64 채점기에서 제출·정산·백업 복원 후 재제출을 확인했다. Ubuntu 실장비와 학생 좌석에서의 검증은 남았다.

### 웹 20명 동시 제출

표준판을 Apple Silicon Mac의 임시 HTTPS 서버에 새로 설치하고 Linux arm64 Docker 채점 작업자 8개로 시험했다. 학생 20명의 연습 파일 20개, 공식 제출 40건, 결과 40건, 이전 최고점 20건, 정산 기준 두 가지와 로그아웃 20건을 확인했다. 10명은 점수가 올랐고 10명은 내려갔다. HTTP 429에 따른 자동 재시도 19회가 있었다. 최종 누락은 없었다. 이 시험에는 IDE 수령이나 실제 교내 네트워크가 포함되지 않았다.

| 제출 요청부터 걸린 시간의 95백분위 | 첫 제출 | 재제출 |
| --- | ---: | ---: |
| 제출 접수 | 0.531초 | 0.212초 |
| 결과 공개 | 9.954초 | 9.739초 |
| 학생 포털에서 점수 조회 | 12.549초 | 12.251초 |

기존 파일과 분리된 시험 장비에서만 재현한다. [시험 환경 준비](../testing/python-https-acceptance.md)를 먼저 끝내고 해당 장비의 `runner_image` 고정 참조를 `image`에 넣는다. 설치본과 검사기의 해시를 별도 경로로 받은 값과 대조한 다음 표준판 폴더에서 실행한다. 결과 파일은 새 이름을 쓴다.

```sh
python3.12 -ISB check-python-institution.pyz \
  --kit Autograde-Institution-Python.tar.gz \
  --sha256 81d8e957eb663644df0b08e16ece60b962ce4e0876478540b592239dd89bdfcf \
  --image "$image" --web-class-size 20 --workers 8 --phases \
  --report classroom-20.json
```

## 제작과 검증값

제작 시 `scripts/build_python_institution.py --trial`에 검증된 실습 ZIP과 새 출력 경로를 지정한다. Google 선택판만 `--with-google`을 추가한다. Mac 앱은 표준판과 `scripts/build_python_acceptance.py`로 만든 검사기를 사용한다. 두 파일을 `scripts/prepare_portal_trial.py`의 고정값과 대조한다. 새로 빌드해 값이 달라지면 원인을 확인하고 시험을 다시 수행한다. [Mac 내부 제작 절차](python-mac-trial-install.md#내부-제작-절차)의 이전 서버 재생성 단계는 사용하지 않는다.

| 항목 | SHA-256 |
| --- | --- |
| 표준판 | `81d8e957eb663644df0b08e16ece60b962ce4e0876478540b592239dd89bdfcf` |
| Google 선택판 | `9e3376ec36af6b33e238ff4566e6c97fe71d6e2656bc5d969c4ece352bdfcb78` |
| 공통 검사기 | `9594287c28564bc2037c66e51480b4dae64781a936342abf2f076c21274125cb` |
| Mac 설치 ZIP | `25393d30ccac014f2ddaf12b1800949f6e803bf24d3535bca02b1aed04c62da7` |
| Linux amd64 채점 패키지 | `f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60` |
| 20명 측정 JSON | `ccef7f31f26c44700d81e3fbc20a53055a29ba81be576b7dd7df2f42839c176e` |
| 오프라인 미리보기 ZIP | `702ce3f4bca65299c9a29df2a2e9844771132cd539ef09e2f8d477f2cfb5ce64` |
| 교수자 정산 예시 ZIP | `0c6c8f3933ea6ed6d28ea5868f01de7543275fe1490e4683772381138afb4e03` |

### 판매 전 남은 확인

[판매 준비 점검표](commercial-readiness.md)에 따라 실제 기관 장비·교내망·좌석 교대, 처음 쓰는 교수자의 [독립 시연 평가](../testing/python-instructor-evaluation.md), Mac 배포자 서명·공증과 다른 Mac에서의 신규 설치를 확인한다. [구성요소 원문과 버전 검토](mac-babel-addendum.md)는 버전 4건, 고지 5건이 남았다. 자동 시험 성공은 이 항목들을 승인하지 않는다.
