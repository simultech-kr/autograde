# R10.49.59 · Ubuntu x86-64에서 확인한 범위

[수업용 설치 절차](../operations/classroom-59.md) · [시험 결과 지문](assets/ubuntu-x86-59/SHA256SUMS) · [개발 중간 파일 정리](../operations/build-storage.md)

Apple Silicon Mac에서 Linux AMD64 에뮬레이션과 합성 수업으로 확인했다. 이 시험은 R10.49.59의 설치와 복원을 다룬다. 기관 장비의 성능 측정과 상용 배포 승인은 별도로 진행한다.

| 시험 | 확인 결과 | 범위 |
| --- | --- | --- |
| [표준판과 Google 연동판 오프라인 설치](assets/ubuntu-x86-59/offline.json) | Ubuntu 24.04, Python 3.12.3, Node.js 26.15.1. 각각 13,822개와 14,190개 파일, npm 패키지 66개, Next.js 빌드와 각 판의 점수 갱신 72건 통과 | 최초 운영체제 패키지 준비 단계에서만 APT 사용. 설치와 검사는 네트워크를 끈 컨테이너에서 진행. 상시 서비스 기동은 별도 시험 |
| [채점·백업과 복원](assets/ubuntu-x86-59/grading.json) | 두 학생의 제출 3건을 백업하고 복원 후 재제출 2건 확인. 두 번째 학생의 최신 점수는 100점에서 60점으로 변경되고 이전 최고점은 100점으로 유지 | Mac에서 서버 실행, Linux AMD64에서 채점. 두 판의 공통 채점기와 서버 패키지 대조. 임시 이미지 태그 삭제 확인 |
| [신규 설치 입력](assets/ubuntu-x86-59/install-inputs.json) | 61개 입력 대조 | 게스트 실행 전 점검 |
| [Ubuntu 가상 장비 신규 설치와 복원](assets/ubuntu-x86-59/install/verified.json) | [표준판](assets/ubuntu-x86-59/install/standard.json)과 [Google 연동판](assets/ubuntu-x86-59/install/google.json)에서 새로 설치한 뒤 같은 경로에 복원했다. MFA, 제출 소스 3건과 성적표를 대조했다. 60 → 100 → 60점으로 재제출 후 CSV와 ZIP에서 최신 60점과 최고 100점을 확인했다. | 외부 접속 점검은 경고 상태였다. 가상 장비 내부의 HTTPS 요청으로 시험했다. 브라우저·실계정·버전 갱신과 복귀는 이 시험에서 제외했다. |
| [갱신과 복귀 입력](assets/ubuntu-x86-59/update-inputs.json) | 65개 입력 대조 | .58 → .59 → .58 절차의 입력 점검 |

교수자 세션 만료와 철회 후 401, 잘못된 CSRF 요청에 403, 운영 화면의 관리자 200과 일반 교수자 403을 확인했다. 백업 복원 뒤 MFA 설정이 유지되고 이전 세션은 거부됐다. Google 실계정 인증과 기관의 실제 Ubuntu PC에서 설치·업데이트·복귀는 별도 확인이 필요하다.

## 재검사 절차

가상 장비가 정상 종료되고 두 판의 결과가 예상값과 일치한 뒤 입력 TAR 414,658,560바이트가 자동으로 삭제됐다. 남은 기록으로 검증을 다시 실행한 다음 시험 전용 빌드 이미지 두 개를 정리했다. 재검증에 필요한 로그와 4MiB 결과 디스크는 시험 PC에 보관했다.

저장소 루트에서 Python 3.12, Linux AMD64 실행이 가능한 Mac의 로컬 Docker와 containerd 이미지 저장소를 준비한다. `PY`는 채점기 시험 의존성을 설치한 가상환경의 Python, `OUT`은 해당 버전의 Server·Classroom 및 이전판 배포 자료 상위 폴더, `NODE`는 Linux x64 Node.js 26.15.1 원본 tar.gz의 절대 경로다. 입력 검사만 하려면 아래 반복문만 실행한다.

```sh
set -eu
umask 077
vm=tests/isolated/classroom_vm
d="$(mktemp -d "$PWD/build/ubuntu59-review.XXXXXXXX")"
for mode in install update; do
  "$PY" -ISB "$vm/account_x86.py" "$mode" --release 59 --media "$OUT" --check-inputs
done
"$PY" -ISB tests/isolated/check_compact_ubuntu.py \
  --kits "$OUT/Autograde-Server-R10.49.59" --architecture amd64 \
  --node "$NODE" --output "$d/offline.json"
"$PY" -IB "$vm/amd64_grading56.py" --release 59 --media "$OUT" --output "$d/grading.json"
(cd docs/testing/assets/ubuntu-x86-59 && shasum -a 256 -c SHA256SUMS)
```

가상 장비 전체 시험에서는 별도 전용 폴더에 `practice/prepare.py amd64`로 준비한 뒤 `account_x86.py`의 설치 또는 갱신 명령과 같은 판의 `--verify`를 차례로 실행한다. 검증에 실패하면 입력 TAR와 로그를 보존한다. 같은 빌더를 쓰는 작업이 모두 끝난 뒤 `x86_host.py clean --work`에 그 빌더 폴더만 넘긴다.
