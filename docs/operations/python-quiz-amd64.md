# Python 실습 R10.49.45의 x86-64 채점과 복원 시험

**개발사 내부 호환성 시험입니다.** Apple Silicon Mac 한 대에서 Ubuntu와 채점기 모두 Linux x86-64 에뮬레이션을 사용했습니다. 두 환경을 분리해 학생 코드를 실행하는 컨테이너나 복원 시험용 Ubuntu에 Docker 소켓을 전달하지 않았습니다.

| 실행 위치 | 검증한 작업 |
|---|---|
| Mac의 Chrome과 기관판 Python 서버 | 교수자가 ‘70점 이상 최장 연속 통과’를 검증하고 공개합니다. 모의 학생은 수령 코드로 과제를 받아 두 번 제출합니다. 학생의 첫 결과와 두 번째 결과를 대조하고 교수자 화면에서 코드 차이, 점수 변화와 성적 CSV를 확인합니다. |
| Linux x86-64 채점 컨테이너 | 공식 배포용 CPython 3.12.14 이미지에서 교수자 정답·오답과 학생 코드를 실행합니다. 배포판의 격리 설정과 실행 경로를 유지하며 제출 두 건의 원본 기록에서 채점 이미지 지문을 확인합니다. |
| Ubuntu 24.04.5 x86-64 | 같은 판의 서버 wheel과 Linux 의존성을 로컬 파일로 설치합니다. 중지한 수업 데이터를 별도로 대조해 백업을 복원합니다. Docker가 없는 상태에서 전체 채점 서버가 실행을 거절하는지 확인합니다. 이어서 학생용 HTTP 구성 요소만 임시로 열어 새 수령 코드 발급, 이전 과제 다운로드, 점수와 힌트 조회, 다른 학생의 두 건 접근 거부, 로그아웃을 확인합니다. 수업 보관 뒤 DB와 새 백업을 검사합니다. |

[표준판·Google 연동판 결과](evidence/python-quiz-amd64/result.json)에서 각 판의 서버 설치 파일 지문과 채점 이미지 지문을 확인할 수 있습니다. 두 판 모두 첫 제출은 60점과 힌트 2개, 수정 제출은 100점, 이전 최고는 60점입니다. 교수자 화면에서 40점 상승을 확인했고 미제출 학생 2명의 점수는 비어 있습니다. 복원한 Ubuntu의 학생 API에서도 같은 기록을 확인했습니다.

## 재현 방법

Apple Silicon Mac, Python 3.12 시험 환경, uv, Chrome, Playwright와 로컬 Docker Desktop의 Linux x86-64 에뮬레이션 및 containerd 이미지 저장소를 사용합니다. 기존에 검토한 Ubuntu 이미지와 Python 실행 파일, 의존성 묶음이 필요합니다. [기관 설치 묶음](python-quiz-restore.md)과 .44 실습실 ZIP에서 가져온 채점기·의존성만 사용하며 .44 서버는 실행하지 않습니다.

- Ubuntu amd64 이미지 ID는 `sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9`입니다.
- Ubuntu용 CPython의 bin·lib tar 지문은 `ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4`입니다.
- 채점용 이미지의 매니페스트는 `sha256:4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab`입니다. 가져오기 직전에 새 임시 이름만 부여합니다. 기존 이미지 태그는 변경하지 않습니다.
- [교수자 문제 선택 화면](python-classroom-1049-44.md)의 원본인 `Autograde-Python-Workbook-R10.49.43/faculty/Autograde-Python-Teaching-Demo/workshop.html`을 사용합니다.

저장소의 루트에서 실행합니다. 아래의 두 입력 경로는 시험용 Mac의 로컬 캐시에 맞춥니다. 시험 대상 서버 디렉터리에는 표준판과 Google 연동판 압축 파일이 모두 있어야 합니다.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
read -r -p 'Ubuntu용 CPython 실행 환경 tar 절대 경로 > ' runtime
read -r -p 'macOS arm64용 Google 연동판 wheels 폴더 절대 경로 > ' wheels
proof=$(mktemp -d)
python3.12 -m pytest -q tests/unit/test_quiz_amd64.py
python3.12 -IB tests/isolated/check_quiz_amd64.py \
  --server "$out/Autograde-Python-Institution-R10.49.45/server" \
  --field "$out/Autograde-Ubuntu-Field-R10.49.44/Autograde-Ubuntu-Field-R10.49.44.zip" \
  --runtime "$runtime" --wheelhouse "$wheels" > "$proof/result.json"
cat "$proof/result.json"
```

[실행 코드](../../tests/isolated/check_quiz_amd64.py)와 [잘못된 이미지·이름 충돌 검사](../../tests/unit/test_quiz_amd64.py)를 함께 보관하세요. 이 시험은 모의 계정과 수업을 일시적으로 생성합니다. 결과 JSON에는 학생 계정과 답안을 기록하지 않습니다.

**현장 확인이 남은 범위**는 실제 x86-64 서버 한 대에서의 서버·Docker 동시 실행, 지속 부하와 다중 좌석, 기관의 Google 계정·교내망입니다. Ubuntu 복원 환경에서는 학생 서비스만 시험했으며 이 환경에서 새 제출을 채점하지 않았습니다. 에뮬레이션 결과로 실습실 수용 인원이나 응답 시간을 추정하지 마세요.
