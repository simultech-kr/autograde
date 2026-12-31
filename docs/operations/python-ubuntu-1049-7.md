# Ubuntu 24.04 전산 담당자용 Python 수업 점검 · R10.49.7

**준비 점검은 채점기 설치나 시험 수업을 시작하지 않습니다.** 서버와 실습실을 분리해 점검하세요. 이 도구는 Ubuntu x86-64 시험 서버에서 모의 학생 20명이 제출한 40건의 처리 결과를 확인합니다. 실제 좌석 20대, 학교망, 실계정 또는 운영 승인 여부는 별도로 확인합니다.

## 1. 두 파일을 같은 폴더에 준비하기

Ubuntu 24.04 LTS x86-64 시험 장비에서 전용 일반 사용자로 로그인합니다. 기존 운영 서버와 분리한 쓰기 가능한 빈 폴더에 아래 두 파일만 놓습니다. 기관 ZIP은 **풀지 않습니다**. 파일명은 그대로 유지합니다.

| 파일 | 별도 전달받은 원본과 대조할 SHA-256 |
| --- | --- |
| `Autograde-Ubuntu.pyz` | `deb09901a18400010dd09798a7560547a16ffc25682b5386a96da55d9f972cee` |
| `Autograde-Python-Institution-R10.49.7.zip` | `bc054b4faa02172619280ddf296106ae6ab883b4c4547841d79edd629e885424` |

이 안내서의 값만으로 발행자를 확인할 수 없습니다. 승인한 담당자에게 별도 경로로 전달받은 값과 비교하고, 일치할 때만 다음 명령을 실행하세요. 출처 확인이 어려우면 담당자에게 문의하세요.

```bash
sha256sum Autograde-Ubuntu.pyz Autograde-Python-Institution-R10.49.7.zip
```

## 2. 장비와 파일 점검하기

아래 세 줄은 같은 터미널에서 실행하세요. 표준판은 `standard`, Google 선택판은 `google`입니다. 설치판별로 별도의 시험을 실행하세요.

```bash
edition=standard
tool=Autograde-Ubuntu.pyz
python3.12 -ISB "$tool" --edition "$edition"
```

**장비 점검 통과**를 확인합니다. 임시 파일에 설치본과 점검기를 대조하고 장비·권한·포트 등을 확인합니다. 파일만 대조하려면 `--verify-only`를 추가하세요. 이 옵션은 Mac에서도 사용할 수 있습니다.

| 확인 필요 | 조치 |
| --- | --- |
| Ubuntu 또는 사용자 | 컨테이너 밖에서 시험 서버의 일반 사용자로 실행합니다. 관리자 권한으로 전환하지 않습니다. |
| Python 또는 Node.js | CPython 3.12와 venv, ensurepip, 24.15 이상 24.x 또는 26.x 정식 Node.js 및 npm을 준비합니다. |
| 실행 파일 | Git, Nginx, OpenSSL, Docker와 위 도구를 시험 폴더 바깥에 설치합니다. 터미널의 PATH에 절대 경로로 등록되어 있는지 확인합니다. |
| Docker | 로컬 Linux x86-64 엔진과 Unix 소켓 사용 권한을 확인합니다. 첫 등록에는 containerd 이미지 저장소가 필요합니다. 원격 엔진은 사용하지 않습니다. |
| 18080~18082 | 운영 서버를 끄지 마세요. 포트가 비어 있는 별도 시험 장비로 옮깁니다. |

## 3. 모의 수업 실행하기

Python과 npm 설치에 필요한 저장소에 접근할 수 있어야 합니다. 오프라인 시험은 기관 ZIP을 **별도 폴더**에 풀어 그 안의 `OFFLINE.md`와 `prepare_offline_classroom.py`로 먼저 준비합니다. 해당 안내의 `Web-Class.pyz --run` 단계는 생략합니다. 캐시를 활성화한 동일한 셸에서 두 원본이 있는 폴더로 돌아옵니다.

- **채점기가 이미 등록된 시험 장비**에서는 다음 명령으로 격리 채점부터 확인합니다.

```bash
python3.12 -ISB "$tool" --edition "$edition" --run
```

- **채점기가 없고 이 장비에 설치가 승인된 경우에만** 아래 명령으로 등록과 시험을 함께 진행합니다. 로컬 Docker의 채점 이미지는 시험 종료 후에도 남습니다. 다른 이미지와 충돌하면 기존 이미지를 삭제하지 말고 담당자에게 문의하세요.

```bash
python3.12 -ISB "$tool" --edition "$edition" --run --install-grader
```

두 명령 중 하나만 사용하세요. 시험은 임시 서버에서 실행됩니다. 기존 운영 서버의 계정과 수업 DB를 사용하지 않습니다. Google 선택판도 모의 포털 계정으로 시험합니다. Google 로그인과 Classroom 연동은 별도 검증 대상입니다.

## 4. 새 결과를 교수자에게 전달하기

터미널에 표시된 **이번 실행의** `Ubuntu-standard-…/Autograde-Web-…/` 또는 `Ubuntu-google-…/Autograde-Web-…/` 폴더를 엽니다. `classroom-20.html`에서 20명, 제출 40건, 점수 조회 40건, 첫 제출과 재제출 각각의 대기 시간을 확인합니다. 실패 시 화면에 나온 항목을 조치한 후 같은 명령을 다시 실행하세요. 이전 결과는 유지됩니다.

담당자는 이번 실행의 HTML과 JSON을 한 쌍으로 전달합니다. **기관 ZIP 안의 같은 이름 파일은 Mac에서 만든 예시**입니다. 교수자는 받은 JSON과 점검기만 새 폴더에 놓고 다음 명령으로 Ubuntu 결과의 형식·판·집계값을 다시 검사할 수 있습니다. Google 선택판은 `standard`를 `google`로 바꿉니다.

```bash
python3.12 -ISB Autograde-Ubuntu.pyz --edition standard --review classroom-20.json
```

JSON은 서명된 기록이 아닙니다. 담당자와 시험 시각·장비·장소를 따로 대조하세요. 이후 학교망에서 교수자와 모의 학생 계정으로 수령·제출·재제출·좌석 교대·정산을 직접 진행하세요. 상시 설치 및 복구에는 기관 ZIP의 `README.md`를 사용합니다.
