# Autograde Python 수업 · 기관 평가판 R8.3

## 교수자 시연

`Python-Readiness.html`을 브라우저에서 여세요. 인터넷 연결 없이 각 행을 펼쳐 시험 항목을 확인할 수 있습니다. 교수자에게는 HTML만 전달해도 됩니다. **전체 ZIP에는 정답과 비공개 채점 자료가 있으므로 설치 담당자만 보관하세요.**

Apple Silicon Mac과 Ubuntu 24.04.5 ARM64 가상 서버에서 합성 수업으로 두 가지 시험을 각각 진행했습니다. 총 네 건이며 `mac-switch.json`과 `ubuntu-switch.json`에 운영체제별로 결과를 기록했습니다.

| 시험 | 각 환경에서 확인한 내용 |
| --- | --- |
| R8.3 신규 설치 | 교수자의 미리보기와 학생 수령 파일 일치, 60점에서 100점으로 재제출, 성적표와 제출물 대조, 포털·API 인증서 만료 예고 |
| 같은 서버에서 R8.2 → R8.3 → R8.2 | 갱신 후 제출본 3건, 복귀 후 4건, 최신 60점과 이전 최고 100점 유지, 불완전한 설치와 오래된 백업 거부 |

두 시험 모두 짧은 유효기간의 임시 인증서를 사용해 HTTPS 경로 네 곳의 만료 경고를 확인했습니다. 다른 서버로의 수업 이관, 실제 교내망과 실물 좌석 검증은 이번 네 건에 포함되지 않습니다. 이 기록만으로 운영을 승인하지 마세요.

## 파일 확인

별도로 전달받은 SHA-256과 전체 ZIP의 값을 대조한 다음 새 폴더에 압축을 푸세요. 그 폴더에서 Bash로 아래 명령을 실행하세요. 한 항목이라도 실패하면 도구를 실행하지 말고 배포 담당자에게 문의하세요.

```bash
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

## 로그인할 수 없을 때 · 실제 HTTPS 주소 점검

`Autograde-Public-Check.pyz`는 Python 3.12만 있으면 됩니다. 기관에서 승인한 학생 포털과 채점 API의 주소를 각각 입력하세요. `https://`로 시작하며 호스트 이름 또는 IP와 필요한 포트만 포함합니다. 계정, 수령 코드, 파일 경로는 입력하지 마세요.

```bash
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
python3.12 -IB Autograde-Public-Check.pyz --portal-url "$portal" --api-url "$api"
```

명령 끝에 `--json`을 붙이면 결과를 한 줄로 출력합니다. `--help`만 지정하면 접속 없이 사용법을 볼 수 있습니다. 포털의 `/app/healthz`와 `/readyz`, API의 `/readyz`와 `/v1/healthz`만 확인합니다. 서버와 네트워크 설정을 변경하지 않습니다.

- **종료 코드 0**이면 공개 경로 네 곳과 인증서 점검이 정상입니다. 학생 계정의 실제 수령·제출은 따로 시험하세요.
- **종료 코드 1**이면 두 주소의 형식과 인수를 확인하세요.
- **종료 코드 2**이면 경고 또는 오류입니다. 경로가 모두 정상이어도 인증서가 14일 이내에 만료되면 경고합니다. 만료 시각은 한국 시각으로 표시됩니다. 만료되었거나 신뢰할 수 없는 경우 인증서와 기관 신뢰 저장소를 확인하고, 갱신 후 양쪽 주소를 재점검하세요. TLS 검증을 끄지 마세요. API의 준비 상태만 성공하면 프록시의 `/v1/` 전달 대상도 확인하세요.

## 전용 시험 장비에서 설치와 갱신 재현

`Autograde-Check.pyz`는 임시 서버와 합성 수업을 만듭니다. 학교 운영 서버에서는 실행하지 마세요. 운영 주소나 실제 수업 자료도 입력하지 않습니다.

1. Ubuntu 24.04 또는 macOS의 일반 계정에 Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 26 또는 24.15 이상인 24.x, npm, 로컬 Docker를 준비하세요. Python·npm 패키지 저장소 접근이 필요합니다. 18080~18082번 포트가 사용 중이면 다른 시험 장비를 선택하세요.
2. 장비에 맞는 승인된 Linux Python 3.12 표준 입출력 채점 이미지를 미리 준비하세요. 아래에는 다이제스트를 포함한 전체 이미지 이름을 입력합니다. 채점 이미지와 IDE는 별도입니다.
3. R8.2 원본 `Autograde-Institution-Python.tar.gz`를 별도 폴더에 준비하세요. 이 ZIP에는 R8.3 설치본만 들어 있습니다. 아래 검사값은 이번 평가에 사용한 R8.2 원본의 값입니다.

```bash
(
  set -euo pipefail
  umask 077
  read -r -p 'R8.2 원본 tar.gz의 절대 경로 > ' old
  read -r -p '채점 이미지 전체 이름과 @sha256:다이제스트 > ' image
  docker image inspect "$image" --format '{{json .RepoDigests}}'
  new_sha=$(awk '$2=="Autograde-Institution-Python.tar.gz" {print $1}' SHA256SUMS)
  old_sha=f1424dea872659ab245419e5a87ee3f5216e181405bbb6082b3473e8cc927191
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz --sha256 "$new_sha" \
    --previous "$old" --previous-sha256 "$old_sha" \
    --image "$image" --report my-switch.json
)
```

새 설치만 시험하려면 R8.2 경로를 읽는 줄과 `--previous`로 시작하는 줄을 함께 빼세요. 재시험할 때는 새 결과 파일명을 지정하세요. **종료 코드 0과 결과 JSON의 `passed: true`를 모두 확인**하세요. 합성 시험 안에서는 설치된 서버의 진단 명령이 임시 인증서에 경고를 보내야 통과합니다. 실제 기관에서 발생한 만료 경고는 반드시 조치하세요.

실패하면 `failed_stage`와 `guidance`를 확인하세요. 강제 종료되거나 시간이 초과되면 임시 서비스와 인증 자료가 남을 수 있어 일회용 시험 장비를 폐기한 뒤 다시 시도하세요. 지원 문의에는 인증 정보와 전체 로그를 첨부하지 마세요.

## 승인 후 같은 기관 서버에서 갱신할 때

R8.3 설치 압축 파일을 기존 설치 폴더 밖의 새 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md` 9단계를 따르세요.

1. 새 설치본의 `source`에서 기존 `deployment.json`으로 `upgrade-plan`을 실행합니다. R8.2에서 전환할 때 `reviewed_transition`이 `public-tls-r8.2-r8.3`인지 대조하세요. R5에서 R8.3으로 직접 전환할 수 없습니다.
2. 채점 종료 후 자동 재시작과 쓰기 작업을 중단하세요. 서버의 중지 상태를 확인하고 새 수업 백업을 만드세요. 이 백업의 경로와 SHA-256으로 `upgrade`를 실행합니다.
3. 갱신 후 `start`와 `check`를 실행하고 실습실에서 공개 경로와 관리자 MFA 로그인, 합성 과제의 수령·재제출·정산을 확인하세요. 복귀가 필요하면 서버를 중지하고 **갱신 이후의 제출까지 포함한 새 백업**으로 `rollback`을 실행하세요. 설치 폴더를 삭제하거나 덮어쓰지 마세요.
