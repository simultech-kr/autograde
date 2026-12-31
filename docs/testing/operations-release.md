# R10.49.58 포털과 기관 설치본 검수

[역할별 화면 비교](assets/operations58/tour/operations.html) · [설치와 복귀 절차](../operations/classroom-58.md) · [시연 ZIP 정보](assets/operations58/walkthrough.json) · [재현 명령](assets/operations58/tests.txt)

**내부 평가에 사용할 수 있습니다.** 시험에는 합성 수업과 계정만 사용했습니다. 실제 학교 서버는 변경하지 않았습니다. 개발 중인 작업 트리에서 만든 평가판이며 발행자 서명과 외부 제공 승인은 없습니다. [구성 요소 43건](../operations/server-sources-58.md)은 기술 자료까지 대조했고, 재배포 권한 검토가 남았습니다.

## 역할별 확인 사항

| 사용자 | 화면을 바꿔도 유지되는 내용 | 확인한 방법 |
| --- | --- | --- |
| 교수자 | 상단의 분반 선택, 이동, 계정 메뉴와 왼쪽 분반 업무 순서 | [과제 관리와 제출·채점 현황 전환](assets/operations58/tour/operations.html#faculty). 선택한 업무만 강조됩니다. 좁은 화면에서 수업 메뉴를 열어 같은 업무로 이동합니다. |
| 학생 | 상단 내 수업·수강 선택·내 계정·정보 활용 설정과 분반별 과제·자료·점수 탭 | [과제와 점수 화면](assets/operations58/tour/operations.html#student). 최신 점수가 이전 최고점보다 높을 때와 낮을 때를 나누어 제출 이력과 대조했습니다. |
| 관리자 | 채점 현황·수업 준비·서버와 백업·실습실 기기의 이동 순서, 입력 중인 검색어와 키보드 초점 | [지연과 완료](assets/operations58/tour/operations.html#operations). 자동 확인 중에 경고 우선순위가 바뀌어도 선택한 작업이 유지됩니다. |
| 작은 화면 사용자 | 메뉴별 이동 위치와 마감 일시·수령 버튼의 읽기 순서 | [320·375px 화면](assets/operations58/tour/operations.html#small). 긴 목록의 마지막 과제까지 확인했습니다. |

[개발 소스의 화면 시험](operations-live.md)은 관리자 34개 배치와 학생 64개 배치를 포함합니다. 실제 [Mac 설치본](operations-mac-58.md)에서는 화면 폭 320·375·768·1100·1366px와 어두운 테마·강제 색상을 포함해 [관리자 20개, 학생 60개 배치](assets/ops-mac58/acceptance.json)를 확인했습니다. 관리자 상태 조회는 관리자 200, 분반 교수자 403, 비로그인·로그아웃 뒤 401을 반환했습니다. 자동 조회는 유휴 만료를 연장하지 않았고 서버 설정을 변경하지 않았습니다.

## 설치판별 시험 범위

| 환경 | 실행 내용 | 판단할 때 주의할 점 |
| --- | --- | --- |
| [Apple Silicon Mac](operations-mac-58.md) | 로컬 Nginx HTTPS와 Next.js, Python API, Chrome, Docker 작업자를 연결한 신규 설치·복원 및 .57에서 갱신·복귀 | 60 → 100 → 60점 이력, 자료, 비공개 초안과 인증 설정을 대조합니다. |
| [Ubuntu 24.04 ARM64 가상 장비](operations-linux-58.md) | [두 설치판의 백업 복원](assets/ops-linux58/install/verified.json), [갱신과 프로그램 복귀](assets/ops-linux58/update/verified.json), 모의 학생의 실제 HTTP 제출 | 가상 장비 안에서 처리한 요청입니다. 물리 좌석의 브라우저 시험은 별도입니다. |
| [Ubuntu x86-64 에뮬레이션](assets/ops-linux58/amd64/grading.json) | [두 판 설치 파일](assets/ops-linux58/compact/amd64.json), 채점 5회와 복원 | 실제 x86-64 장비에서의 설치·갱신·부하와 다릅니다. |
| [채점기 통합판과 좌석 도구](classroom-58.md) | [통합판 검증](assets/classroom58/release.json)에서 Mac 표준·Google 두 설치판의 설치, 복원, 재제출과 사용 포트 정리를 확인했습니다. | 서버 전용 ZIP, 채점기 통합 ZIP과 학생 IDE의 검토 범위를 구분합니다. |

### 동시 제출

[Ubuntu ARM64 대기열과 시간 비교](assets/ops-linux58/index.html)에서 두 판의 [20명](assets/ops-linux58/capacity/verified.json)과 [40명](assets/ops-linux58/capacity40/verified.json) 결과를 볼 수 있습니다. 각 조건에서 합성 학생이 동시에 첫 제출과 재제출을 진행했습니다. **공식 제출 240건 전부 공개**, 동일 요청을 재전송한 48건은 기존 접수로 처리했습니다. 작업자 4개를 사용했고 HTTP 429 응답과 혼잡 재시도는 없었습니다. 네 조건 모두 점수가 오른 학생과 내린 학생의 이전 최고점, 복원한 코드, 최신·최고 기준 CSV와 ZIP을 대조했습니다.

| 설치판과 인원 | 구분 | 요청 → 접수 p95 | 접수 → 점수 공개 p95 | 요청 → 점수 확인 p95 | 확인 최장 |
| --- | --- | ---: | ---: | ---: | ---: |
| [표준 20명](assets/ops-linux58/capacity/standard.json) | 첫 제출 | 1.545초 | 28.145초 | 30.587초 | 30.712초 |
| [표준 20명](assets/ops-linux58/capacity/standard.json) | 재제출 | 1.735초 | 27.068초 | 28.771초 | 29.865초 |
| [Google 연동 20명](assets/ops-linux58/capacity/google.json) | 첫 제출 | 1.295초 | 24.811초 | 26.335초 | 26.561초 |
| [Google 연동 20명](assets/ops-linux58/capacity/google.json) | 재제출 | 1.513초 | 24.255초 | 26.558초 | 26.710초 |
| [표준 40명](assets/ops-linux58/capacity40/standard.json) | 첫 제출 | 3.371초 | 53.823초 | 57.422초 | 58.615초 |
| [표준 40명](assets/ops-linux58/capacity40/standard.json) | 재제출 | 2.927초 | 57.038초 | 59.979초 | 61.160초 |
| [Google 연동 40명](assets/ops-linux58/capacity40/google.json) | 첫 제출 | 3.067초 | 60.646초 | 78.120초 | 78.393초 |
| [Google 연동 40명](assets/ops-linux58/capacity40/google.json) | 재제출 | 2.807초 | 57.043초 | 59.845초 | 61.113초 |

p95는 해당 묶음의 95%가 그 시간 이내에 처리된 값입니다. 세 구간의 시작점과 종료점이 다르므로 수치를 더하거나 빼서 한 학생의 대기 시간을 구할 수 없습니다. 마지막 열은 요청부터 포털에서 점수를 읽을 때까지 걸린 최장 시간입니다.

**40명 수업에서 주의할 점**은 제출을 접수한 시각과 학생이 점수를 보는 시각에 차이가 난다는 점입니다. 작업자 배정을 기다린 시간의 p95는 최대 54.887초였습니다. [포털 조회 규칙](../../web/src/features/student/scoreboard.ts)에 따라 접수 후 60초가 지나면 자동 조회 간격이 15초로 늘어납니다. 40명 Google 연동판의 첫 제출에서는 점수 확인까지 최장 78.393초가 걸렸습니다. 학생은 접수번호가 있다면 다시 제출할 필요 없이 **상태 새로고침**으로 확인할 수 있습니다. 관리자는 **채점 현황**에서 대기와 진행, 공개 대기를 구분합니다.

합성 계정으로 포털 HTTP 요청과 결과 조회를 재현했습니다. 학교망 왕복 시간, 외부 Google 인증이나 실제 학생 기기의 화면 렌더링은 포함하지 않았습니다. [이전 .57의 Mac 측정](capacity-57.md)은 장비와 운영체제가 달라 속도 비교 기준으로 사용할 수 없습니다.

## 제작 환경에서 검사

Python 3.12가 있는 macOS 또는 Ubuntu에서 저장소 루트를 기준으로 실행합니다. 아래 검사는 발행 사이트로 전송하거나 서버를 설치하지 않습니다.

```bash
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/check_institution_release.py --media "$media" --release 58
```

- 기본 검사는 시작 화면과 11개 폴더의 경로 및 내용, 시연 화면, 서버 설치본 6개·갱신 ZIP 1개, 자체 wheel과 동봉 소스, 기술 자료 43건을 확인합니다. 다른 판의 파일을 섞거나 이름을 바꾸면 실패합니다. 검사 단계가 나오면 해당 판의 원본과 함께 대조합니다.
- 같은 명령 끝에 `--compare-source`를 추가하면 현재 Git 작업 트리의 배포 대상 437개를 두 설치판과 대조합니다. 설치용으로 생성한 README는 생성 결과를 기준으로 검사합니다. 개발 환경에만 있는 모듈이 빠져도 알 수 있도록 wheel 안에서 정적으로 확인할 수 있는 자체 모듈 참조를 검사합니다. 실행 시 문자열로 결정하는 모듈이나 외부 의존성의 동작은 실제 설치 시험도 필요합니다.
- `--rebuild`를 추가하면 제작 원본과 이전 판의 검토 자료를 사용해 임시 폴더에 서버·갱신·안내·수령·검토 묶음을 다시 구성합니다. 원본 제작 자료가 있어야 하며, 갱신 ZIP만으로 이전 의존성까지 만들 수는 없습니다. 다섯 폴더의 이름과 바이트를 대조한 뒤 임시 사본을 정리합니다.
- [`--internal-copy`를 사용한 사본 검사](../operations/classroom-58.md#전산-담당자가-이번-판만-옮기기)에서는 한글과 공백이 있는 별도 경로에 2,384개 파일을 복사하고 시작 화면과 경로 검사를 다시 수행했습니다. 결과는 원본과 같았습니다. [다른 사본에 적용한 오류 시험](assets/operations58/isolated-copy.json)에서는 비교 화면의 누락, 일부 삭제와 다른 페이지로 교체를 모두 거부했습니다.

[실측 결과](assets/operations58/verified.json)에서 `checkout_compared=true`, `python_modules=245`, `core_folders_reproduced=5`를 확인했습니다. 245개는 서버 패키지의 최상위 Python 모듈입니다. 실습 예제와 정적 파일을 포함한 wheel 내용은 279개입니다. 최초 결함은 운영 화면의 두 모듈이 배포 목록에 없던 문제였습니다. 두 모듈을 포함하고 지연 로딩 경로가 누락되는 빌드를 거부하도록 수정했습니다.

## 설치 없이 확인한 화면

- [평가판 시작](assets/operations58/start/report.json)은 너비 13종, 밝은·어두운 테마, 메뉴 3개를 조합한 78개 화면입니다. 키보드로 27개 목적지를 열고 뒤로 가기와 다운로드를 확인했습니다. 외부 요청과 메뉴 위치 변경은 0건입니다.
- [시연 ZIP](assets/operations58/preview/report.json)과 [저장소 안의 시연](assets/operations58/preview/linked.json)은 4개 메뉴와 51개 화면입니다. 과거 판의 합성 화면은 해당 단계에 버전을 표시했습니다. 같은 이미지를 저장소에 다시 복사하지 않습니다.
- [Mac 내장 WebKit](assets/ops-mac58/webkit.json)에서도 시연 4개 페이지와 4개 너비, 두 테마를 조합한 32개 구성을 확인했습니다. 첫 화면 복귀를 포함한 상단 메뉴 이동 32회와 역할별 탭 선택 64회에서 수평 넘침과 메뉴 좌표 변화는 모두 0px였습니다. Safari 앱과 실제 휴대폰은 시험 대상에 포함하지 않았습니다.
- [안내문 저장](assets/operations58/handbook/report.json)은 3개 역할과 2개 로그인 방식에 대해 96개 화면, 내보내기 24건과 잘못된 주소 거부 30건을 확인했습니다. [갱신 안내와 교수자 인계서](assets/operations58/update-ui/guide.json)는 7개 너비, 두 테마와 JavaScript 사용 여부, 복사 허용·거부와 한 장 인쇄를 확인했습니다.
- [원본과 공급자 기록](assets/provenance58/source-audit.json) 782건을 대조했습니다. [기술 검토 화면](assets/provenance58/screen/report.json)에서 필터와 상세 보기, 내보내기, 로컬 링크를 확인했습니다. 검토 자료 원본에 포함된 승인 회신은 0건입니다.

## 외부 제공 전 남은 확인

승인 커밋으로 다시 빌드하고 서명 및 재배포 검토를 마쳐야 합니다. 학교 프록시, 실제 Google 인증과 Classroom 권한, 물리 x86-64 장비, [실제 두 좌석 교대](faculty-turnover.md), 별도 장비 복원과 기관별 과제 부하를 확인해야 합니다. 이번 서버 시험은 Windows·Mac·Linux IDE 설치나 GS 인증을 완료했다는 근거로 사용하지 않습니다.
