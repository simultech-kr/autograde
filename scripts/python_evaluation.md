# Autograde Python 수업 · 기관 평가판 R8.2

## 교수자에게 보여 줄 자료

`Python-Readiness.html`을 브라우저에서 열면 합성 수업에서 진행한 다섯 가지 시험의 결과가 나온다. 각 행을 펼쳐 항목을 확인한다. 인터넷에 연결할 필요가 없다. 이 문서만 별도로 전달해도 된다.

전체 ZIP에는 **교수자 전용 정답과 채점 자료**가 있다. 기관의 설치 담당자만 보관한다. 이 버전은 설치·시연을 위한 시험본이다. 실제 수업에 배포하기 전에 담당자의 승인과 현장 시험을 거친다.

## 설치 담당자가 다시 확인하는 방법

1. 별도 경로로 받은 ZIP의 SHA-256과 대조한 뒤 새 폴더에 압축을 푼다. 아래 명령은 그 폴더에서 실행한다. 내부의 `SHA256SUMS`는 개별 파일의 손상을 확인하는 용도다.
2. 전용 시험 장비의 일반 계정에서 실행한다. Ubuntu 24.04 또는 macOS에 Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 26 또는 24.15 이상인 24.x, npm, 로컬 Docker 엔진이 필요하다. Python·npm 패키지 저장소에 연결할 수 있어야 한다. 18080~18082번 포트를 비워 둔다.
3. 장비의 CPU에 맞는 승인된 Linux Python 3.12 표준 입출력 채점 이미지를 Docker에 준비한다. 이미지와 실습용 IDE는 별도로 받는다. `IMAGE`에는 담당자가 확인한 `저장소/이름@sha256:64자리검사값` 전체를 지정한다. JSON에는 다이제스트만 남는다.
4. Bash에서 아래 명령을 실행한다. 학교 서버 주소·학생 자료·인증서는 입력하지 않는다. 임시 서버에 합성 수업을 만들고 제출·채점·정산·백업까지 확인한다. 운영 시스템에 설치할 때는 별도의 승인 절차 후 설치 압축 파일 내 `START-HERE.md`를 따른다.

```bash
set -euo pipefail
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
read -r -p '승인된 Python 채점 이미지 전체 이름과 다이제스트를 입력하세요 > ' IMAGE
docker image inspect "$IMAGE" --format '{{json .RepoDigests}}'
NEW_SHA256=$(awk '$2=="Autograde-Institution-Python.tar.gz" {print $1}' SHA256SUMS)
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 "$NEW_SHA256" \
  --image "$IMAGE" --report my-trial.json
```

종료 코드 0과 `my-trial.json`의 `passed: true`를 모두 확인한다. 이 명령은 새 설치 시험 한 건을 수행한다. 재시험은 새 JSON 경로를 지정한다. 기존 기록은 덮어쓰지 않는다. 실패하면 `failed_stage`와 `guidance`에서 원인과 조치 방법을 확인한다. 실행 중 강제 종료 또는 시간 초과로 중단된 경우 시험용 서비스와 임시 인증 자료가 남을 수 있다. 일회용 시험 장비를 폐기한 뒤 새로 시작한다.

## 추가 시험

- **갱신·복귀** 시험에는 이전 R5 설치본과 검사값이 별도로 필요하다. 새 결과 파일 경로와 함께 `--previous "$OLD_KIT" --previous-sha256 "$OLD_SHA256"`을 지정한다. 설치된 실습 파일이 없으면 갱신 전에 차단하는지도 시험한다.
- **서버 교체** 시험에는 Ubuntu 장비 두 대가 필요하다. 원본에서는 `--role source --site "$HOME/trial-01" --handover "$HOME/trial-01-private"`을 추가한다. 두 폴더가 모두 없는 상태에서 시작한다. 성공 후 중지를 확인하고 전달 폴더만 암호화된 경로로 같은 계정과 경로의 두 번째 장비에 복사한다. 두 번째 장비의 설치 폴더가 없는 상태에서 `--role recover`로 바꿔 실행한다. 설치본, 점검 도구와 이미지가 동일해야 한다. 두 장비에서 각각 새 결과 파일을 지정한다.
- 전달 폴더는 0700 권한을 유지한다. 합성 계정의 MFA 비밀값과 수업 데이터가 있으므로 공유하거나 지원 문의에 첨부하지 않는다. 두 장비의 시험이 끝나면 전용 설치 폴더와 전달 폴더를 파기한다.
- 동봉한 네 JSON은 공급자가 실행한 시험의 요약이다. 원본·복원 보고서에는 공통 이관 식별자가 없다. 실제 이관 때는 담당자가 동일 백업의 송수신과 검사값을 별도로 대조하고 기록한다. 현장 사용 승인은 이 기록과 기관의 실습실 시험 결과를 함께 검토한다.
