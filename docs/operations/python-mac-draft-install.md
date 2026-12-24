# Python 수업 서버 R10.41 · Apple Silicon Mac

카페 실습을 출제하거나 기관 서버를 R10.42로 갱신할 때는 [카페 실습과 기관 서버 복귀](../testing/python-institution-install.md#r1042-카페-실습과-기관-서버-복귀)를 먼저 확인하세요. 아래 파일과 검증값은 이전 버전인 R10.41용입니다.

**학교 서버를 설치하기 전**에는 [한 대의 Mac에서 수업 포털 시연](python-live-portal-mac.md)을 진행할 수 있다. 설치 없는 **교수자 시연**은 [한 파일로 바로 실습하기](python-faculty-portal.md#한-파일로-바로-실습하기)로 시작한다. R10.41에서는 저장한 `main.py`를 브라우저 실습에 불러올 수 있다. 실습 설정을 확인하고 접수 후 연결이 끊겼을 때 같은 제출의 결과를 다시 조회할 수 있다. [학기 정산 파일 대조](python-semester-check.md)도 그대로 사용할 수 있다. 모의 학생의 최신 제출과 최고점이 서로 다른 경우 점수에 맞는 제출 코드까지 확인할 수 있다. **기관 시험 설치**는 전산 담당자가 서버용 ZIP을 받아 아래 절차대로 진행한다.

| 받을 사람 | 파일 | 어디서 시작하나요? |
| --- | --- | --- |
| 교수자 | `Autograde-Python-Classroom-R10.39.zip` | 새 폴더에 풀고 Chrome으로 `START-HERE.html`을 연다. `MAKE-LESSON.html`에서 모의 채점을 하고 `Autograde-Semester-Check.html`에서 세 가지 정산 사례를 확인한다. |
| 학생 | `Autograde-Python-Lab.zip` | 공개 예제를 실행하고 `main.py`를 저장한다. 공식 제출은 수업 포털에서 과제명과 제출 방법을 확인한다. |
| 전산 담당자 | `Autograde-Portal-R10.41-macos-arm64.zip` | Apple Silicon Mac에서 파일을 검증한 뒤 `START.html`을 연다. 신규 설치와 기존 서버 갱신 중 해당 절차만 진행한다. |

교수자용 ZIP에는 정답과 비공개 테스트가 포함된다. 학생에게는 학생용 연습 ZIP만 전달한다. 포털 등록용 ZIP과 작업본, 수업 자료실 전체는 교수자 전용으로 관리한다. 시연 ZIP에서는 모의 자료를 사용한다. 실제 정산 원본 세 파일은 로그인한 교수자가 같은 분반의 정산 화면에서 받는다.

## 설치 파일 확인

`uname -m` 결과가 `arm64`인 macOS에서 진행한다. Ubuntu용 서버는 [ARM64](python-ubuntu-evaluation.md)와 [x86-64](python-ubuntu-amd64.md)의 별도 R10.35 안내를 사용한다. 초기화와 이전은 실제 수업에 연결하지 않은 시험 환경에서 먼저 검증한다.

1. 설치 ZIP을 풀기 전에 `shasum -a 256 Autograde-Portal-R10.41-macos-arm64.zip` 결과를 담당자가 별도 경로로 전달한 값과 비교한다. 일치하지 않으면 중지한다. 브라우저에서는 [R10.41 자료실의 검증 화면](python-portal-delivery.md#서버를-함께-전달할-때)을 사용한다. [R10.41 검토 ZIP](python-package-review.md)을 사용한다. 이전 Mac R10.40 검토 ZIP은 R10.41을 지원하지 않는다.
2. ZIP을 새 폴더에 풀고 `START.html`이 있는 위치에서 `shasum -a 256 -c SHA256SUMS`로 내부 파일을 확인한다. 고지 문서와 설치 기록은 `START.html`에서 연다. 아래 해시는 버전 식별과 재현 확인에 사용한다. 배포자 서명은 별도다.

```text
4d2a8add9272d49600da90908850fa94e1b7e0d648c6de60b2267d7fe0309186  Autograde-Portal-R10.41-macos-arm64.zip
b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844  Autograde-Institution-Python.tar.gz
96b7d4a219f348d84af4b232c44ec7553a88965db1ae73778d4781f6b5513a92  Autograde-Inspect.pyz
d6128afaea2e39fd27e3e312fa7871576e8a27e83483f221fac832139a6b3d96  check-python-institution.pyz
```

<details>
<summary>이전 R10.40 설치본 확인용 SHA-256</summary>

```text
cc8a24714da62797b63717b81bf4894a5a5e6de8d1b72a2adc7ff4001540e39c  Autograde-Portal-R10.40-macos-arm64.zip
de1d7cd37e43acb28ffb517458fa2f16b9617b2b275ad06172ce23340dad7e54  Autograde-Institution-Python.tar.gz
ec0a3f7c229f7e5766ad69c1b0a230a5093feca04d6ce43137622a4ff01d2404  Autograde-Inspect.pyz
71cfcb6e01d85ebbb501965d05302776b3c7d7eaed4ab2fb8893b535aae0aba8  check-python-institution.pyz
```

</details>

<details>
<summary>이전 R10.39 설치본 확인용 SHA-256</summary>

```text
493c71f4ae28c233687c18715b4860ad05f700fa406da56e7a4a31482ed79115  Autograde-Portal-R10.39-macos-arm64.zip
bf0879a828adf9ece0623f41b50c0f17f3027dedf2e1368e0a622100e033ab3a  Autograde-Institution-Python.tar.gz
599763e339849da83f14c989170c22ae1c996460aa89fddc33ecdd2994613642  Autograde-Inspect.pyz
68bb2b72fd2f83041657a2ba9706e5141deadd0113de7be39e8111a4cd053280  check-python-institution.pyz
```

</details>

<details>
<summary>이전 R10.38 설치본 확인용 SHA-256</summary>

```text
6dd5b2baeeb0869e8f1a08fd92bb9f364eae15aed3a96ac1f463a29944402865  Autograde-Portal-R10.38-macos-arm64.zip
0a1dbed2e923d268f9ef8adba9c71b2365a0b52f468279689aa6599c7bbdfd24  Autograde-Institution-Python.tar.gz
ec63265bbdddeeb6c44a741920bdc11af7ea91966fc3c73bb37c118b2071231c  Autograde-Inspect.pyz
7ca800c110a46ea562e3a7d26f1937f2378ce5a7e1c021c7c01e6d3edf227512  check-python-institution.pyz
```

</details>

## 새 서버와 기존 서버

### 처음 설치하는 경우

1. `START.html`에서 `python3`와 `python3.12`가 모두 Python 3.12를 가리키는지 확인한다. Node.js 24.15 이상 24.x 또는 26.x 정식판, Git, Nginx, Docker의 Linux ARM64 엔진과 containerd 이미지 저장소, pip와 npm의 저장소 연결을 준비한다. 학생 웹과 채점 API에 각각 사용할 HTTPS 주소와 인증서가 필요하다.
2. `START.html`이 있는 폴더에서 `python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz --verify-only`로 파일을 확인한다. `GRADER.md`에 따라 이미지를 등록하고 `--check`로 확인한 뒤 출력된 이미지 참조 전체를 프로필의 `runner_image`에 사용한다.
3. `Autograde-Institution-Python.tar.gz`를 별도 폴더에 풀고 `START-HERE.md`와 ZIP의 `INSTALL.md` 첫머리에 있는 R10.41 보충 안내를 읽는다. Mac에서는 새로 푼 `Autograde-Institution-Python/source`에서 설치 계정으로 아래 명령을 실행한다. 학교 주소, 인증서, 설치 경로, 허용할 대역과 채점 이미지를 반영하고 각 명령이 성공할 때만 다음으로 진행한다.

```bash
cp -n config/deployment/institution-macos.example.json ../classroom.local
# 여기서 ../classroom.local을 학교의 시험 환경에 맞게 편집한다.
profile="../classroom.local"
bash scripts/deploy/macos.sh plan --profile "$profile"
bash scripts/deploy/macos.sh install --profile "$profile"
bash scripts/deploy/macos.sh init-admin --profile "$profile" --username owner --name "기관 관리자"
bash scripts/deploy/macos.sh start --profile "$profile"
bash scripts/deploy/macos.sh status --profile "$profile"
```

`running`이 `true`이면 아래의 HTTPS 연결 점검으로 이동한다. 최초 관리자 생성은 한 번만 한다. 기존 설치에는 `install`이나 `init-admin`을 반복하지 않는다.

### 기존 서버를 갱신하는 경우

**R10.40에서 R10.41로 한 단계 갱신하고 필요하면 R10.40으로 복귀할 수 있다.** 표에서 현재 버전을 찾고 그 줄부터 아래로 한 단계씩 진행한다. 각 단계에서 제출물과 점수를 확인한다.

| 현재 버전 | 새로 풀 설치 ZIP | 계획의 `compatibility.reviewed_transition` |
| --- | --- | --- |
| R10.35 | `Autograde-Portal-R10.36-macos-arm64.zip` | `faculty-draft-r10.35-r10.36` |
| R10.36 | `Autograde-Portal-R10.37-macos-arm64.zip` | `portal-drain-r10.36-r10.37` |
| R10.37 | `Autograde-Portal-R10.38-macos-arm64.zip` | `faculty-studio-r10.37-r10.38` |
| R10.38 | `Autograde-Portal-R10.39-macos-arm64.zip` | `semester-check-r10.38-r10.39` |
| R10.39 | `Autograde-Portal-R10.40-macos-arm64.zip` | `receipt-recovery-r10.39-r10.40` |
| R10.40 | `Autograde-Portal-R10.41-macos-arm64.zip` | `resume-practice-r10.40-r10.41` |

중간 설치본 R10.36 ZIP의 SHA-256은 `26ad51f63166033f528e85d9fdd67fd73e034d7c643d180ce613712cd9f09a93`이다. R10.37 ZIP은 `a36cb40ecdc00e94e12ddfccded050246967c030ffbe72d4b2ef513befb6d3c6`이다. 기존 설치 경로 밖에 새 설치본을 풀고 기존 가상환경을 비활성화한다. 해당 단계의 새 `source`에서 아래 예시의 기존 설정 경로를 실제 값으로 바꾼다. 이 명령은 갱신 계획만 보여준다.

```bash
pwd -P
profile="/기존설치경로/deployment.json"
bash scripts/deploy/macos.sh upgrade-plan --profile "$profile"
```

경로를 확인할 때는 `pwd -P`로 확인한 실제 설치 위치를 사용한다. macOS 임시 경로의 별칭이나 심볼릭 링크를 통해 수동 대조하면 정상 파일도 학생 포털 버전 불일치로 표시될 수 있다.

1. ZIP의 `INSTALL.md` 첫머리에 있는 해당 버전의 보충 안내와 **명령 결과**의 `compatibility.reviewed_transition`을 대조한다. 기본 안내서 9장의 이전 전환 예시와 혼동하지 않는다. 표와 다른 값이면 중단한다.
2. 학생이 답안을 저장하고 공용 PC에서 로그아웃한 뒤 마지막 제출과 채점이 끝났는지 확인한다. [설치 안내서 9장](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)에 따라 중지, 상태 확인, 외부 백업, 해시 대조, 갱신, 재시작을 진행한다. 백업은 서버가 중지된 상태에서 설치 폴더 밖에 만든다. `upgrade`에는 방금 만든 **수업 백업**의 경로와 SHA-256을 넣는다.
3. 갱신은 서비스를 자동으로 시작하지 않는다. 설치 계정으로 다시 시작해 학생 포털과 교수자 화면에서 최근 제출물과 점수를 확인한다. 여러 단계를 거친다면 매 단계에서 이 확인을 마치고 다음으로 넘어간다.

**복귀가 필요한 경우**에는 갱신에 사용한 새 버전의 `source` 폴더에서 `bash scripts/deploy/macos.sh rollback-plan --profile "$profile"`을 실행한다. 직전 프로그램이 보관되어 있고 `rollback-available`이 나왔는지 확인한다. 실제 복귀 전에는 갱신 이후 제출까지 포함한 새 백업을 만든다.

R10.40으로 복귀하면 저장한 파일을 실습 편집기에 바로 불러오는 기능이 사라진다. 다시 배포할 때는 [실습 실행 자료와 고지](python-runtime-inventory.md)를 확인한다. R10.39로 복귀하면 제출 접수 직후 조회가 끊기는 경우 **상태 새로고침**으로 결과를 확인한다. R10.38로 복귀하면 학기 ZIP이 다시 500건으로 제한되고 새 대조 도구와 파일별 검증값은 제공되지 않는다. 과거 단계에서 R10.35로 돌아간 뒤에도 작업본을 열 수 있도록 교수자용 편집기 HTML을 개인 기기에 보관한다.

### 중지 결과 읽기

- **R10.37부터 실행 중인 포털**을 중지하면 `portal_shutdown`이 `clean`인지 확인한다. 이미 중지된 서비스는 새 종료 결과가 없다.
- **종료 응답 누락, 시간 초과 또는 비정상 종료**가 나오면 갱신을 보류한다. `status`와 `logs/portal.log`에서 `portal_drain_` 단계와 `portal_stopped` 결과를 확인한다. 마지막 접수 번호와 점수를 대조하고 대기 중인 채점이 있으면 기존 서버에서 복구를 확인한다.
- **이전 버전에서 처음 중지할 때**는 종료 확인 응답이 없다. 특히 R10.36에서 종료가 약 75초 걸렸다면 같은 점검을 한다. [이전 버전의 시험 기록](commercial-readiness.md)을 참고한다.

### HTTPS 연결과 Nginx 수동 반영

학교 DNS, 방화벽과 기존 Nginx 설정은 자동으로 변경되지 않는다. 기존 프록시가 같은 포트를 사용하면 별도 프록시를 시작하지 않는다. 담당자가 운영 설정을 백업하고 실제 활성 설정의 학생 웹 서버 블록을 새 설치본의 `source/config/nginx-autograde-portal.conf.example`과 비교한다. 다음 세 경로가 **같은 Python 포털**로 전달되어야 한다.

- `/courses/<분반 키>/instructor/semester-results/grades.csv`
- `/courses/<분반 키>/instructor/semester-results/submissions.zip`
- `/courses/<분반 키>/instructor/semester-results/check.html`

기존 다운로드 규칙에 `grades\.csv|submissions\.zip`만 있다면 `grades\.csv|submissions\.zip|check\.html`로 확장한다. 기존 과제별 ZIP 경로는 유지한다. `check.html`은 인증된 교수자용 다운로드다. 정적 파일이나 Next.js로 보내지 않는다. 예제는 `proxy_pass http://127.0.0.1:18081`로 경로와 조회 조건을 유지하고 `proxy_read_timeout 120s`를 설정한다. 실제 내부 주소, 수업 인증, 도메인, 포트, 접근 대역과 인증서를 확인한다.

설치 안내서 4단계의 **전용 Nginx가 이미 실행 중**인 경우에만 설치 폴더의 실제 절대 경로를 대입한다. 시스템 Nginx를 사용한다면 기관 담당자가 해당 서비스의 설정 파일과 명령으로 검사하고 반영한다.

```bash
root="/기존설치경로"
sudo nginx -t -p "$root/" -c "$root/config/nginx.conf" &&
  sudo nginx -p "$root/" -c "$root/config/nginx.conf" -s reload
```

반영 후 설치 계정으로 `bash scripts/deploy/macos.sh check --profile "$profile"`을 실행한다. 정산 세 파일이 받아지는지는 아래 모의 분반에서 따로 확인한다. 정산 도구만 404가 나면 실제 적용된 경로와 웹 서버의 버전을 먼저 확인한다.

## 수업을 열기 전 확인

[실습실 점검 도구](python-field.md)를 사용하면 Python을 설치하지 않고 학생 PC에서 공개 예제를 실행한 뒤 좌석별 결과를 한 화면에서 볼 수 있다. 아래의 학교망 점검과 모의 계정 시험은 별도로 진행한다.

1. 교수자 전용 기기에서 **과제 관리 → 새 과제 등록 → 오프라인에서 Python 과제 만들기**로 이동한다. **모의 채점 편집기 받기**로 `MAKE-LESSON.html`을 받아 덧셈 과제의 세 코드를 실행한다. 점수가 100·60·0점인지 확인한 뒤 제목을 바꾼다. 배점 한 칸을 비우고 **작업본 저장 → 파일 확인**을 거친 뒤 새 탭에서 복원한다.
2. 평가 요소, 힌트와 시작 코드에 정답이 없는지 읽는다. 모의 과제에서 비공개 입력 전체가 공개 설명에 들어가면 저장이 거부되고, 수정하면 다음 버전이 저장되는지 확인한다. 짧은 입력이나 일부만 복사한 답안은 수동으로 점검한다.
3. [실습 설정과 접수 확인](python-faculty-portal.md#시험-분반에서-제출-확인) 순서로 모의 학생이 공식 제출한 답안과 점수를 확인한다.
4. **학기 과제 정산**에서 최신과 공개 최고점 기준을 각각 선택하고 같은 줄에서 **점수 CSV · 제출물 ZIP · 대조 도구**를 받는다. 기준별로 다른 폴더에 두고 Chrome에서 각 `Autograde-Check-….html`을 열어 편집하지 않은 CSV와 ZIP을 선택한다. **포털에서 받은 두 원본과 일치합니다**를 확인한다. 60 → 100 → 60점이라면 최신은 세 번째 답안, 최고점은 두 번째 답안이다. 과제당 500건, 학기 전체 2,000건까지 받으며 파일 용량과 항목 수 한도가 먼저 적용될 수 있다. 한도를 초과하면 정산 화면에서 과제를 줄이거나 페이지별로 나눠 받는다.
5. 공용 좌석에서는 학생이 포털에서 로그아웃한 뒤 다음 모의 계정으로 같은 브라우저를 열어 다른 학생의 코드나 점수가 남는지 본다. 내려받은 파일은 따로 정리한다. 실습실에서는 `Autograde-Station.pyz`로 HTTPS 경로와 Chrome의 Python 실행을 확인한다.

## 60명 제출 결과를 설명할 때

R10.41 검증 폴더 최상위의 **`web-class-60.html`**을 Chrome에서 연다. [교수자 현장 실습 ZIP](python-field.md)에서는 `web-class.html`에서 이전 R10.39 결과를 연다.

Apple Silicon Mac 한 대에서 모의 학생 60명이 웹으로 실습 ZIP을 받아 첫 제출과 재제출을 진행했다. 채점 작업자 4개가 공식 제출 120건을 처리했고 같은 요청을 다시 보낸 24건은 중복으로 접수되지 않았다. 30명은 60점에서 100점으로 올랐고 30명은 100점에서 60점으로 내려갔다. 학생 60명의 이전 최고점, 최신 제출 및 공개 최고점 기준의 정산 자료, 로그아웃 결과를 확인했다.

| 구간별 P95 | 첫 제출 | 재제출 |
| --- | ---: | ---: |
| 답안 전송 → 접수 응답 | 1.025초 | 1.003초 |
| 서버 접수 → 결과 공개 | 39.006초 | 38.870초 |
| 답안 전송 → 학생 포털에서 점수 확인 | 40.486초 | 40.135초 |

각 행은 60명 중 최소 57명이 해당 구간을 완료한 시간이다. 포털 확인에는 조회 대기가 포함된다. 구간별 P95를 더하지 않는다. 이 시험은 교내망에서 실제 PC 60대의 화면을 측정한 결과와 구분한다.

이전 R10.40의 전송부터 접수 응답까지 P95는 1.209초와 0.945초, 학생 포털에서 점수 확인까지는 40.408초와 40.506초였다. 두 시험은 각각 한 차례 측정한 기록이다.

검증 담당자가 별도로 보관한 R10.41 모의 시험 원본으로 보고서를 다시 만들 수 있다. 저장소 루트에서 실행하고, Mac의 임시 폴더를 사용할 때는 `pwd -P`로 확인한 실제 경로에 새 HTML 이름을 지정한다. `verification/web-class-60.json`은 설치 ZIP에 포함되지 않는다.

```bash
dir=build/python-class-demo/python-institution-r1041
python3.12 -ISB scripts/render_faculty_capacity.py \
  --report "$dir/verification/web-class-60.json" --output "$dir/classroom-review.html"
```

## 자료실 다시 만들기

저장소 루트에서 교수자 시연 ZIP과 기관용 설치 ZIP이 있는 폴더를 지정한다. 결과 폴더는 새 경로여야 한다. 다음 명령은 서버를 설치하거나 시작하지 않는다. 검증 담당자만 자료실 전체를 보관한다.

```bash
dir=build/python-class-demo/python-institution-r1041
python3.12 -ISB scripts/build_portal_delivery.py build --server-uname arm64 \
  --instructor "build/python-class-demo/python-field-r1039/Autograde-Python-Classroom-R10.39.zip" \
  --institution "$dir/Autograde-Portal-R10.41-macos-arm64.zip" \
  --output "$dir/handoff-new"
python3.12 -ISB scripts/build_portal_delivery.py check "$dir/handoff-new" --server-uname arm64
```

서버 소스 `4612d36b6514c70dd867698aa28a63d2a00899c1`의 R10.41 설치본에서 원본 358개와 구성 항목 112개를 검사했다. 원본 3개 변경, 2개 누락과 패키지 2개 변경을 감지했고 복원 후 보고서가 일치했다. R10.41 재현에는 `scripts/build_installation_review.py`와 `scripts/build_faculty_handoff.py`에 각각 `--resume-practice`를 사용한다.

서버 소스 `46b6c568b2db397c6196e05a305d4c78fb5564a6`의 R10.40 설치본에서 원본 358개와 구성 항목 112개를 확인했다. 원본 6개 변경, 2개 누락과 패키지 2개 변경을 감지했고 복원 후 최초 보고서와 일치했다. R10.40 재현에는 아래 두 스크립트에 각각 `--receipt-recovery`를 사용한다.

서버 소스 `a13e3d6b718fdd7268ed91ca7259ed2df187c6f4`의 R10.39 설치본에서 원본 358개와 구성 항목 112개를 검사했다. 변경한 원본 9개, 빠진 파일 3개와 변경한 패키지 2개를 감지했고 복원 후 처음과 같은 보고서를 받았다. 설치 ZIP 재현 시 검증 담당자는 `scripts/build_installation_review.py --semester-check`와 `scripts/build_faculty_handoff.py --semester-check`를 사용한다. 이전 R10.38 서버의 소스는 `082e5f1459162f7d9eaae781186afb8d05383d82`이며 두 스크립트의 해당 옵션은 `--faculty-studio`다.

기관 설치본은 합성 수업을 검증한 평가판이다. 실제 발행자 서명, 구성 요소의 재배포 권한, 기관별 백업·복구 정책과 실습실 인수는 [출시 점검표](commercial-readiness.md)에서 별도로 확인한다.
