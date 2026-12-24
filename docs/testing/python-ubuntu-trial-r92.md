# Ubuntu에서 Python 수업 시연하기 · R9.2

이전 시연판의 기록이다. 신규 시험에는 [R9.4 학생용 설치와 점검](python-ubuntu-trial-r94.md)을 사용한다.

**내부 시험 전용** · Ubuntu 24.04 Desktop x86-64, IDE 0.5.34, 내장 Python 3.12. 서명과 배포 승인이 완료되지 않았다. 별도의 시험 계정과 합성 학생만 사용한다. 이 ZIP에는 학생 IDE가 들어 있다. 교수자는 [수업 시연 안내](python-instructor-evaluation.md)를 참고해 학생 PC에서 접근 가능한 별도 HTTPS 시험 서버에 자전거 대여료 과제를 공개한다.

## 설치 및 확인

그래픽 세션의 일반 사용자로 로그인한다. 여유 공간 4 GiB 이상과 `unzip`, `libatomic1`, GTK, Chromium 샌드박스가 필요하다. ZIP 폴더에서 아래 두 주소를 **허가된 시험 서버**로 바꾸고 실행한다. 예시 주소는 실제 서비스가 아니다. ZIP의 SHA-256은 담당자에게 별도 경로로도 대조한다.

```bash
(
  set -eu
  portal=https://classroom.example.edu:20010
  api=https://classroom.example.edu:20000
  name=Autograde-Ubuntu-0.5.34-R9.2
  printf '%s  %s\n' 6444a0110ada66a64a7079aa4f36f819bbf0fe93fb1037aca1fb7df6b36c4de0 "$name.zip" | sha256sum --check -
  dest=$(mktemp -d "$PWD/ubuntu-trial.XXXXXXXX")
  unzip -q "$name.zip" -d "$dest"
  cd "$dest/$name"
  printf '재점검 폴더 %s\n' "$PWD"
  sha256sum --check SHA256SUMS
  bash ./install-python-demo.sh --portal-url "$portal" --api-url "$api"
)
```

- **3/3**은 포털 `/app/healthz`, API `/readyz` 및 `/v1/healthz`, 내장 Python 실행의 세 항목을 의미한다. 종료 코드 2가 나오면 표시된 항목을 해결하고 재점검 폴더에서 설치 명령에 `--check-classroom`을 추가해 다시 실행한다. 샌드박스가 차단되면 보안 설정을 유지하고 관리자가 확인할 때까지 중지한다.
- **임시 주소 점검**은 설치된 기본 주소를 변경하지 않는다. IDE 기본값은 `ai.cbchoi.info`의 포털 20010, API 20000이다. 시험 서버가 다르면 학생 웹을 직접 열고 IDE의 **학습 홈**에서 시험 API 주소를 확인한 후에만 수령 코드를 입력한다. 기본 주소 일치까지 요구할 때는 두 주소 옵션과 함께 `--verify-settings`를 추가한다. `settings_mismatch`가 나오면 해당 기관 주소로 구성한 설치본이 필요하다.
- 학생 두 명으로 차례로 수령한다. 첫 학생은 **공개 예제 3**에서 입력 31과 예상 출력 500을 비교한다. 부분 정답을 제출하고 수정 후 재제출해 이번 점수 100점과 이전 최고점 60점을 확인한다. IDE를 종료한 뒤 두 번째 학생에게 이전 코드, 자료, 인증 정보가 보이지 않는지 확인한다. 자세한 순서는 ZIP의 `START-HERE.md`에 있다.

## 검증 범위 · 2026-12-16

- ZIP 무결성과 압축 해제 후 설치 스크립트 실행 권한을 확인했다. 내부 `SHA256SUMS`의 SHA-256은 `fa427b232e9d1485a26e87043f658e2d373bb2806a321f7b9e2e372b47c5fcc4`다. 기존 0.5.34 IDE 압축 파일을 유지하고 설치 및 점검 파일을 갱신했다.
- Mac의 Ubuntu 24.04.5 amd64 컨테이너에서 Xvfb와 Chromium 사용자 네임스페이스를 사용했다. 모의 HTTPS 상태 점검에서 설치와 재점검, 기본 주소 불일치와 잘못 연결된 API 거부를 확인했다. 같은 실습 폴더에서 두 번 실제 편집기를 열고 종료했다. 중단된 세션을 모의한 추가 시험에서는 코드·자료·프로필·인증용 시험 파일 4개가 다음 세션 전에 지워졌다. 복구 중복 방지 기록 1개는 남았다.
- 설치한 확장 모듈과 일회용 채점 서버를 연결해 수령, 자료 다운로드와 재사용, 로컬 연습 중 API 요청 0건, 공식 제출 60점 → 100점, 이전 최고점 60점, 전체 학생 CSV와 ZIP 원본을 확인했다. 제출은 확장 모듈을 호출했다. 실물 Ubuntu 좌석과 기관망, 화면 버튼을 이용한 전 과정은 현장에서 추가로 확인한다.
