# Ubuntu 학생용 Python 실습판 R9.4

**내부 시연용** · Ubuntu Desktop 24.04 x86-64 · IDE 0.5.34 · 내장 Python 3.12. 교수자는 [Python 수업 시연 안내](python-instructor-evaluation.md)에 따라 시험 서버에 자전거 대여료 과제를 준비한다. 학생용 ZIP에는 교수자 자료, 합성 수업의 인증 정보, 검증 기록을 넣지 않는다. 실제 학생 정보는 사용하지 않는다.

## 설치 전

- 빈 시험 계정으로 그래픽 데스크톱에 로그인한다. 여유 공간 4 GiB 이상, `unzip`, `libatomic1:amd64`, GTK, Chromium 샌드박스가 필요하다. IDE 설치기는 패키지나 OS 보안 설정을 변경하지 않는다.
- 시험 서버가 기본값과 다르면 다음 명령의 포털과 API 주소를 기관에서 허가한 값으로 바꾼다. 명령의 두 옵션은 연결 시험에만 적용된다. 학생이 사용할 실제 API 주소는 **학습 홈**에서 다시 확인한다.
- ZIP을 받은 폴더에서 별도로 전달받은 SHA-256과 아래 검사값이 일치하는지 확인하고 일반 사용자로 실행한다. 설치 파일을 덮어쓰지 않도록 매번 새 압축 해제 폴더를 쓴다.

```bash
(
  set -eu
  name=Autograde-Ubuntu-0.5.34-R9.4
  portal=https://classroom.example.edu:20010
  api=https://classroom.example.edu:20000
  printf '%s  %s\n' 9762a650215941003815beb92a8a8c4631c7f4aaf86ffa8b1eae4b79957a8719 "$name.zip" | sha256sum --check -
  dest=$(mktemp -d "$PWD/trial.XXXXXXXX")
  unzip -q "$name.zip" -d "$dest"
  cd "$dest/$name"
  printf '재점검 폴더 %s\n' "$PWD"
  sha256sum --check SHA256SUMS
  bash ./install-python-demo.sh --portal-url "$portal" --api-url "$api"
)
```

## 실습실에서의 판단

| 표시 | 다음 작업 |
| --- | --- |
| `libatomic.so.1`을 찾지 못함 | 설치기가 내부 TAR를 복사하기 전 중단된다. 관리자에게 Ubuntu `libatomic1:amd64`를 요청한다. 같은 폴더에서 다시 실행한다. |
| 내장 Node 실행 실패 | 이번 임시 설치를 취소한다. 관리자에게 라이브러리와 사용자 설치 경로의 실행 권한을 확인해 달라고 요청한다. |
| 설치 완료 후 종료 코드 2 | IDE는 유지된다. 포털, API, Python 중 실패 항목을 조치한 뒤 재점검 폴더에서 마지막 명령에 `--check-classroom`을 추가한다. |
| 주소 점검 3/3 | 기관 기본 주소도 일치해야 한다면 `--verify-settings`를 추가한다. `settings_mismatch`이면 기본 주소가 해당 기관으로 설정된 설치본을 사용한다. |

**좌석 교대 시험**은 두 합성 학생으로 한다. 첫 학생은 31을 입력해 예상 출력 500을 확인한다. 부분 답안을 제출해 60점을 확인하고 수정 후 100점과 이전 최고점 60점을 확인한다. 편집기를 종료한 뒤 같은 계정으로 다시 열어 수령 코드, 이전 학생의 코드, 자료와 로그인 정보가 보이지 않는지 확인한다. 두 번째 학생이 수령하고 과제를 진행한다. 교수자는 **학기 과제 정산**에서 해당 과제만 선택하고 전체 학생 CSV와 ZIP의 점수·원본을 대조한다.

## 검증 기록과 재생성

2026년 12월 16일 Mac 호스트의 Ubuntu 24.04.5 amd64 컨테이너 두 차례 시험에서 X11 데스크톱 새 설치, 재점검과 종료, 임시 HTTPS 점검 3/3, 잘못 연결된 API와 기본 주소 불일치 거부를 확인했다. 설치된 확장 모듈과 일회용 채점 서버를 통해 자료 수령·재사용, 로컬 연습 중 API 요청 0건, 제출 60점 → 100점, 이전 최고점 60점, 전체 CSV와 학생별 원본을 확인했다. 최소 구성 Ubuntu에서는 라이브러리 누락 안내와 설치 중단을 확인했다. 실제 실습실 PC, 기관망과 화면 클릭을 통한 좌석 교대는 현장 확인 대상으로 남는다.

`scripts/ide/check-python-linux-trial.py`에서 기존 시험 명령에 `--zip 새폴더/Autograde-Ubuntu-0.5.34-R9.4.zip`을 추가한다. 출력 상위 폴더는 미리 준비한다. 승인된 시험 환경과 검증된 설치 파일이 필요하다. 시험이 통과하면 허용한 파일 8개만 ZIP에 넣고 다시 열어 각 SHA-256을 대조한다. 기존 ZIP은 보존한다. 별도 JSON 시험 기록의 `studentZipSha256`과 최종 파일을 비교한다.

- 내부 `SHA256SUMS`의 SHA-256은 `4d3804e2283bcf024f8e51de2c24a9cfc32e566a05520510050dde7099c89c91`이다.
- IDE TAR의 SHA-256은 `2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a`로 [R9.2](python-ubuntu-trial-r92.md)와 동일하다. 설치기와 동봉 안내를 갱신했다. [배포 파일과 고지문 검토](../operations/python-license-review.md#ide-0534-통합-대조) 및 기관 배포 승인 절차가 남아 있다.
