# Python 수업 서버 갱신과 교수자 확인 · R10.49.46

이미 R10.49.46을 설치했다면 [수업을 유지하며 R10.49.47 포털로 갱신](portal-update.md)으로 이동하세요. 각 전환의 백업과 도구를 구분해 보관합니다.

**.45로 이미 수업 중이면 기존 수업을 유지한 채 같은 판으로 갱신할 수 있습니다.** R10.49.45 기관 시험 설치에서 R10.49.46으로 전환하는 경로입니다. 새 설치는 [설치 안내](python-fast-setup.md), 시연만 할 때는 [5분 수업](python-fast-class.md)으로 시작하세요. Git 파일럿 서버와 사용자 수정판은 이 도구의 적용 대상이 아닙니다.

## 전산 담당자와 교수자가 하는 일

1. **전산 담당자**는 설치와 분리된 시험 환경에서 `Autograde-Python-Update-R10.49.46.zip`을 풀고 [갱신 준비 화면](evidence/python-fast-update/start-1366.png)인 `START.html`을 엽니다. SHA-256을 별도 경로로 확인하고 설치 판과 버전을 대조합니다. 원본, TLS, Nginx와 기관 인증 설정을 별도로 보존하세요.
2. **담당 교수자**는 시험 분반에서 기존 제출·점수·학생의 임시 코드와 성적 공개 범위를 기록합니다. 실습을 끝내고 접수를 닫아 큐가 비었는지 확인합니다. 수업 보관을 실행하면 학생 정보가 파기됩니다.
3. **전산 담당자**는 서비스를 중지하고 [준비와 적용](evidence/python-fast-update/preserve-320.png)을 진행합니다. `classroom.py prepare`는 새 전용 폴더에 백업과 파기 이력을 만들고 현재 설치와 복원 연습을 대조합니다. `apply`는 별도로 기록한 `plan_sha256`을 받아 같은 설치와 백업인지 검증합니다. 보호 폴더와 실행 명령은 [동봉 안내](../../scripts/fast_update/README.md)를 따르세요.
4. **전산 담당자**는 `upgraded`를 확인한 뒤 보호 폴더에서 `handoff.html` 한 파일만 복사해 교수자에게 줍니다. [교수자 확인서 예시](evidence/python-fast-update/handoff-1366.png)는 서버가 중지된 시점의 총 건수를 표시합니다. 기관 식별자, 학생 정보, 인증 정보, 서버 경로와 백업 번호는 포함하지 않습니다. PDF로 인쇄할 때는 브라우저 머리글·바닥글을 꺼야 경로가 인쇄되지 않습니다.
5. **두 사람**이 시험망에서 새로 로그인해 담당 분반, 기존 게시 내역과 코드, 모의 학생의 재제출 결과를 확인합니다. 전산 담당자는 다시 중지한 뒤 `classroom.py backup`으로 새 버전의 백업과 복원 연습을 마칩니다. 기관 담당자가 확인하기 전에는 수업 접수를 재개하지 마세요.

서버가 자동으로 시작되지 않습니다. 실행 도중 끊겼다면 [중단 대응](../../scripts/fast_update/README.md#중단-또는-불일치)을 따릅니다. 설치 기록이 바뀌기 전에는 이전 프로그램으로 복구할 수 있습니다. 설치 전환이 확정된 후에는 자동 롤백을 지원하지 않습니다. 기존 .45 백업을 .46에 직접 덮어쓰지 마세요.

## 시험 기록

두 버전은 서버 채점 모듈 2개와 이를 담은 wheel만 달라졌습니다. 표준판과 Google 연동판을 섞거나 다른 버전을 끼워 넣는 갱신은 거부합니다. 권한과 과제, 제출 이력, 좌석, 파기 이력의 5가지 대조와 전체 백업 검사를 모두 요구합니다. 같은 최신 백업을 전환 잠금 안에서 두 번 검사한 다음 SQLite 스키마 28을 유지합니다.

| 시험 | 표준판 | Google 연동판 |
|---|---|---|
| Mac 로컬 HTTPS · 준비부터 새 백업까지 | [실행 기록](evidence/python-fast-update/mac-standard.json) | [실행 기록](evidence/python-fast-update/mac-google.json) |
| Ubuntu 24.04.5 ARM64 가상 머신 · 같은 간편 절차 | [123.0초](evidence/python-fast-update/ubuntu-standard.json) | [132.0초](evidence/python-fast-update/ubuntu-google.json) |
| Mac · 전환 중 프로세스 종료, CSS 누락과 복구 | [실행 기록](evidence/python-fast-update/interrupt-standard.json) | [실행 기록](evidence/python-fast-update/interrupt-google.json) |

[Ubuntu 실행 조건](evidence/python-fast-update/vm.txt)은 가상 CPU 8개, 메모리 8 GiB, Python 3.12.3, Node.js 26.15.1, Docker 29.1.3입니다. 네트워크와 호스트 폴더를 연결하지 않은 가상 머신에서 로컬 HTTPS를 사용했습니다. 표에 표시한 시간은 .45 신규 설치, 모의 수업 생성, 갱신, 재제출과 새 백업을 포함한 전체 시험 시간입니다. 기관 서버의 점검 소요 시간과는 차이가 있습니다.

- 기존 교수자의 MFA와 담당 분반 접근은 유지됐습니다. 담당 교수자의 전체 계정·플러그인 관리 접근은 403으로 거부됐습니다.
- 모의 학생은 저장 중이던 코드를 다시 열었습니다. 이전 두 제출의 60점·100점과 CSV를 대조하고, 같은 과제에 60점짜리 답안을 다시 제출하자 최신 점수 60점과 이전 최고점 100점이 분리됐습니다. 세 제출의 코드와 새 백업의 접수 세 건도 확인했습니다.
- 오래된 권한 정보가 들어 있는 백업, 잘못된 백업 지문, 잘못된 준비 기록 지문과 확인서 중복 생성을 거부했습니다. 이미 갱신한 서버에서 저수준 도구를 다시 실행해도 프로그램을 교체하지 않았습니다.
- [단위시험 445건](evidence/python-fast-update/units.txt), [안내 화면 검증](evidence/python-fast-update/guide.json), [교수자 확인서 검증](evidence/python-fast-update/receipt.json)을 통과했습니다. 화면 명령은 모의 실행으로 인수와 빈 입력을 검사했고 실제 서버 전환은 표의 시험에서 확인했습니다.
- [배포본 지문](evidence/python-fast-update/release.json)은 무결성 대조용입니다. 실제 교내망과 물리 장비의 학생 좌석 교대, 외부 Google 로그인·Classroom API, 정식 배포 서명과 상용 라이선스 검토는 별도 확인이 필요합니다.

## 개발자 재현

저장소의 Python 3.12 개발 환경에서 진행합니다. 시험용 장비에서만 로컬 포트 18080~18082를 비우고 Docker와 시험용 채점 이미지, Nginx, Node.js, npm, Git, 인증서 생성 도구를 준비합니다. 오프라인 캐시에 필요한 패키지가 있어야 합니다.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
base="$out/Autograde-Python-Institution-R10.49.45/server"
next="$out/Autograde-Python-Institution-R10.49.46/server"
kit=Autograde-Python-Update-R10.49.46
work=$(mktemp -d "$PWD/build/update46.XXXXXXXX")
cache="$PWD/build/python-professor-check/teach61/transfer/airgap/google"
python3.12 -ISB scripts/build_fast_update.py --server "$next" --output "$work/$kit.zip"
unzip -q "$work/$kit.zip" -d "$work/$kit"
for ed in standard google; do
  for test in guided interruptions; do
    python3.12 -IB tests/isolated/check_fast_classroom_upgrade.py \
      --before "$base" --after "$next" --offline "$cache" --maintenance "$work/$kit" \
      --edition "$ed" "--$test" > "$work/$test-$ed.json"
  done
  cp "$work/guided-$ed.json" "$work/invoke-$ed.json"
done
python3.12 -IB tests/isolated/check_fast_update_handoff.py \
  --kit "$work/$kit" --records "$work" --output "$work/receipt"
python3.12 -IB tests/isolated/check_fast_update_start.py "$work/$kit/START.html" "$work/screens"
```

백업과 이전 버전의 복원 자료는 시험 종료 후에도 별도 보호합니다. 개발 검증에서는 합성 계정만 사용하며 임시 설치는 시험 후 삭제됩니다. Apple Silicon 장비용 [Ubuntu 재현 도구](../../tests/isolated/classroom_vm/fast_update.py)의 머리말에 준비·실행 명령이 있습니다. 거기에 지정할 원본에는 .45 기관 설치판과 .46 Ubuntu 평가판이 필요합니다.
