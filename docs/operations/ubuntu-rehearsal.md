# 이전 설치판 58b007f9d7f6의 Ubuntu 수업 점검

**현재 설치판 `d833beb51633`을 받았다면** [새 Ubuntu 수업 점검](ubuntu-field-check.md)으로 이동하세요. 이 문서의 구판 도구는 최신 ZIP을 거부합니다.

[설치판 선택과 수업 전 점검](installed-submissions.md) · [검사 결과와 시험 범위](../testing/ubuntu-operator.md) · [복원 절차](installed-submissions.md#교체-서버에-복원할-때)

**이미 `98d4db2c0858`을 운영 중이라면** [로그인 개선판으로 갱신하는 절차](login-update.md)와 [채점 중 동시 로그인 점검표](ubuntu-login-update.md)를 사용하세요. 이 페이지의 모의 수업 도구는 `58b007f9d7f6`용입니다.

**기관 전산 담당자는 검사 도구 폴더의 `START.html`부터 여세요.** 전달받은 판과 채점 이미지 등록 여부를 선택하면 명령이 바뀝니다. 개발 저장소와 학교 계정은 필요 없습니다. 이 도구는 **Ubuntu 24.04 LTS ARM64 전용**입니다. 일반 Intel·AMD PC에는 사용할 수 없습니다.

## 무엇을 준비하나요?

| 준비물 | 선택 기준 |
| --- | --- |
| `Autograde-Ubuntu-Check-58b007f9d7f6` | `Autograde-Check.pyz`, `START.html`, `SHA256SUMS`를 함께 보관합니다. |
| `Autograde-Portal-Python-58b007f9d7f6` | 필요한 ZIP 한 개만 받습니다. 일반 수업은 `Autograde-Portal-standard.zip`, Google 기능을 검토하는 기관은 `Autograde-Portal-google.zip`을 사용합니다. |
| 전용 시험 장비 | `uname -m` 결과가 `aarch64`인 Ubuntu에서 일반 사용자로 실행합니다. 이번 시험 환경은 가상 CPU 8개, 메모리 8GiB, 가상 디스크 16GiB였습니다. |
| 장비의 기본 도구 | Python 3.12와 venv·ensurepip, Node.js 24.15 이상인 24.x 또는 정식 26.x, npm, Git, Nginx, OpenSSL, 기본 로컬 Docker가 필요합니다. |
| 시험 권한 | Docker 기본 소켓 `/var/run/docker.sock`에 접근할 수 있어야 합니다. 처음 이미지를 등록할 때는 containerd 이미지 저장소가 필요합니다. TCP 18080~18082와 UDP 18082는 이 장비 안에서만 사용합니다. |

운영 서버와 수업 자료가 없는 장비를 사용하세요. 시험용 서버를 강제로 중단하는 과정이 포함됩니다. 학교 DNS, 방화벽과 기존 Nginx 설정은 변경하지 않습니다. 검사 도구는 오프라인 패키지를 포함합니다. 장비의 기본 도구까지 설치해 주지는 않습니다.

## 처음 한 번 실행하기

한 폴더에 검사 도구와 선택한 설치 ZIP을 둡니다. 다음 예시는 표준판입니다. Google판은 `zip` 변수와 결과 폴더를 각각 `Autograde-Portal-google.zip`과 `result-google`로 바꾸세요.

```sh
zip=Autograde-Portal-standard.zip
out=result-standard
sha256sum Autograde-Check.pyz "$zip"
```

[검사 도구와 ZIP 지문](../testing/ubuntu-operator.md#파일-확인)을 기관이 별도로 전달받은 값과 대조합니다. 다르면 실행하지 말고 원본을 다시 받으세요. 같은 폴더에 있는 체크섬으로 제작자를 인증할 수는 없습니다.

```sh
python3.12 -ISB Autograde-Check.pyz --archive "$zip" --verify-only
python3.12 -ISB Autograde-Check.pyz --archive "$zip" --check
```

`--verify-only`는 원본과 내부 파일을 읽기만 합니다. `--check`는 장비와 기존 채점 이미지를 실행 점검합니다. 이미지가 없으면 등록 안내를 출력하고 종료합니다.

**이미지 없음 안내가 나왔고 전용 장비에 등록할 때** 다음 명령을 실행하세요. 지정된 시험용 이미지는 다음 시험에도 사용할 수 있게 남습니다.

```sh
python3.12 -ISB Autograde-Check.pyz --archive "$zip" --run --install-grader --output "$out"
```

**기존 이미지 점검을 통과했을 때** 다음 명령을 실행하세요. 같은 시험을 두 번 실행할 필요는 없습니다.

```sh
python3.12 -ISB Autograde-Check.pyz --archive "$zip" --run --output "$out"
```

시험이 끝날 때까지 창을 열어 두세요. 새 임시 수업에서 교수자와 가상 학생 40명을 만들고 웹과 IDE 통신 경로로 각각 20명씩 과제를 수령합니다. 마감 직전 재제출, 채점 도중 서버 중단, 재시작, 새 설치로의 복원, 복원 후 제출까지 진행합니다.

## 통과 확인

```sh
python3.12 -ISB Autograde-Check.pyz --archive "$zip" --verify-report "$out"
```

- 결과 폴더의 `RESULT.html`을 브라우저에서 엽니다. 제출 결과 공개 80건, 원본 대조 80건, 복원 후 최신 60점·이전 최고 100점과 추가 백업 81건을 확인합니다.
- `verified.json`은 정리 전 기록입니다. `summary.json`이 있고 `scratch_removed`가 `true`여야 작업 사본까지 정리된 것입니다. 원본 ZIP, 검사 도구, 결과 폴더의 파일 세 개를 함께 보관하세요.
- 나중에는 위 대조 명령만 실행합니다. 마감 직전 처리 시간 등을 임의로 바꾼 보고서는 원래 결과와 같은 증거가 될 수 없습니다. 보고서 자체는 전자서명되지 않았습니다. 별도로 보관한 지문과 기관의 접근 권한 관리가 필요합니다.

## 문제가 생겼을 때

| 현상 | 조치 |
| --- | --- |
| 새 결과 경로가 필요함 | 기존 결과는 유지하고 `out=result-standard-02`처럼 새 이름을 지정합니다. 결과 대조에도 같은 이름을 사용합니다. |
| 포트 사용 중 | 다른 시험이 끝날 때까지 기다리거나 별도 장비로 옮깁니다. 기존 서비스를 종료하지 마세요. |
| 채점 이미지 확인 실패 | 장비 아키텍처와 Docker 엔진, 기본 소켓 권한, containerd 저장소를 확인합니다. 같은 이름의 다른 이미지를 덮어쓰지 마세요. |
| 접수·로그인 중 멈춤 | 단계, 시각, 오류 종류, 설치 ZIP 지문을 기록합니다. `HTTP 503`이 나왔다면 이미 접수됐는지 먼저 확인합니다. 같은 제출을 새 요청으로 반복하지 않습니다. |
| 결과 파일 일부만 있음 | 성공으로 처리하지 않습니다. 표시된 임시 경로와 결과 폴더를 담당자가 확인합니다. 진단 중인 사본은 다음 시험이 임의로 지우지 않습니다. |

수정판은 SQLite의 WAL 초기화와 쓰기 시작 단계에서 일시적인 잠금만 다시 시도합니다. 잠금 대기가 끝나도 접근할 수 없으면 운영 로그에서 `http_storage_busy`와 `request_id`를 찾습니다. `sqlite_stage`는 `wal` 또는 `begin`이며, `sqlite_code`에는 SQLite가 제공한 번호를 기록합니다. 제약조건 위반, 디스크 오류, 이미 시작된 트랜잭션 또는 커밋은 자동 반복하지 않습니다. 화면이나 문의에 학생 정보, 수령 코드, 비밀번호, 키, 전체 로그와 실패 폴더를 첨부하지 마세요.

## 실제 수업 전

1. 전용 시험 분반과 실제 학생용 PC 두 대로 [과제 수령부터 재제출까지](installed-submissions.md#수업-전) 확인합니다. 좌석을 바꿔 이전 학생의 코드와 인증 정보가 남지 않는지 확인합니다.
2. 교내망의 실제 주소, TLS와 권한을 점검합니다. Google 연동판은 기관이 허용한 테스트 계정으로 외부 로그인과 수업 연결을 따로 시험합니다.
3. 별도 장비에 시험 백업을 복원하고 학생별 코드와 학기 정산을 대조합니다. 이번 자동 시험은 한 장비에서 새 설치와 별도 DB까지 확인합니다.
