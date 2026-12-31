# Python 실습 서버 · R10.49.46 기관 설치 안내

**교수자 시연은 [R10.49.46 실습 꾸러미](python-fast-class.md)에서 시작하세요.** 교수자용 화면에서 학생에게 전달할 ZIP을 확인하고 Python을 실행할 수 있습니다. 이 설치 안내의 `START.html`에서 볼 수 있는 화면 6개는 R10.49.44와 Mac 시연판 1.13에서 촬영한 수업 예시입니다.

**서버 설치 시험은 운영 환경과 분리한 Ubuntu 24.04 장비에서 진행합니다.** 이 ZIP에는 표준판과 Google 연동판의 서버 파일, 정답과 비공개 테스트가 들어 있습니다. 전산 담당자와 교수자만 보관하세요. 신규 설치 평가용이며 기존 설치를 갱신하거나 이전 판의 백업을 이전하는 도구는 포함하지 않습니다.

## 전산 담당자

이미 R10.49.45로 운영하는 시험 설치가 있다면 별도의 [같은 판 갱신 절차](python-fast-update.md)를 사용하세요. 기존 설치에서 신규 설치 명령을 실행하지 마세요.

1. `Autograde-Python-Setup-R10.49.46.zip`을 준비합니다. [설치 파일 목록](evidence/python-fast-setup/release.json)과 별도의 신뢰 경로로 받은 ZIP의 SHA-256을 대조합니다. 배포자 서명은 아직 포함하지 않았습니다.
2. 새 비공개 폴더에 ZIP 전체를 풀고 [첫 수업 준비](evidence/python-fast-setup/setup-1366.png) 화면을 엽니다. **표준판**은 포털 계정을 사용합니다. **Google 연동판**은 별도 기관 인증 설정이 필요하며, 설치 후에도 Google 로그인과 Classroom을 각각 선택해야 합니다.
3. `START.html`이 있는 폴더에서 **선택한 판의 명령 하나만** 실행합니다. 표준판은 `bash prepare.sh standard`, Google 연동판은 `bash prepare.sh google`입니다. 두 판의 파일 지문과 배포 목록을 대조하고 선택한 판만 새 `installation` 폴더에 풉니다. 기존 `installation`은 덮어쓰지 않습니다.
4. 출력된 `installation/Autograde-Institution-Python/START-HERE.md`의 1~4단계를 따라 도메인, TLS, 채점 이미지와 의존성을 준비합니다. `prepare.sh`는 서버 설치나 실행, 학교 네트워크 변경을 수행하지 않습니다.
5. 같은 문서의 5~6단계에서 관리자 MFA와 교수자, 시험 분반을 설정합니다. 교수자와 모의 학생은 서로 다른 브라우저 프로필로 로그인합니다. **최장 연속 통과** 과제를 기준 70점으로 등록하고 검증한 뒤 공개합니다. 제출과 재제출 후 최신 100점과 이전 최고 60점, 교수자 코드 비교 화면의 40점 상승을 확인합니다.

## 수업이 끝난 뒤

`BACKUP.html`의 1~3단계에 따라 채점 종료와 서버 중지를 확인하고 백업합니다. [복원 연습](evidence/python-fast-setup/rehearsal-320.png)에서는 마지막 변경 후 보존한 최신 사본과 대조합니다. `CHECK.html`에는 복원 연습의 JSON 결과만 넣습니다. [과제 변경 불일치](evidence/python-fast-setup/assignment-stale-320-dark.png)가 표시되면 중단하고 최신 백업을 확인합니다. 파기 이력만 대조한 결과로 과제나 점수의 최신성을 판단할 수 없습니다.

복원은 동일 버전·판·기관 설치 ID·절대 경로 조건을 확인한 뒤 별도 시험 장비에서 진행하세요. 설치 원본 대조 도구는 제품 소스 425개를 복원합니다. **학생 코드와 성적은 수업 백업으로 관리**합니다. 수업 보관이나 삭제를 실행하면 해당 학생 정보가 파기됩니다.

## 시험 근거와 한계

- [설치 준비 시험](evidence/python-fast-setup/tests.txt)에서 두 번 만든 ZIP의 일치, 두 판 압축 해제와 동봉된 배포 도구의 Ubuntu 대상 `plan` 명령을 확인했습니다. 합성 프로필로 두 판 모두 `will_change=false`, Google 연동판은 `plugins_enabled=[]`였습니다. 기존 폴더, 연결된 압축 파일, 서로 바뀐 서버 파일은 거부했습니다.
- [오프라인 안내 시험](evidence/python-fast-setup/handoff.json)에서 Chrome 너비 1366·375·320px, 판 선택, 명령 복사 거절 시 대체 동작, 백업 절차, 화면 6개와 JavaScript가 꺼진 환경을 시험했습니다. [이전 버전](evidence/python-fast-setup/previous-handoff.json)의 [단위시험](evidence/python-fast-setup/previous-tests.txt)도 통과했습니다.
- [점검 결과 화면](evidence/python-fast-setup/viewer.json)에서 기존 합성 JSON 예시로 정상·수동 대조·실패 안내와 잘못된 입력 27개 거부, 결과 초기화와 인쇄 화면을 검사했습니다. 이 시험에서는 수업 데이터 이전이나 실제 서버 복원을 실행하지 않았습니다.
- [설치 원본 복구 시험](evidence/python-fast-setup/source-check.json)에서 이 ZIP의 도구로 두 판을 대조하고 공통 원본 425개를 새 임시 경로에 복원해 다시 검사했습니다. 제작용 스냅샷과 달라진 파일 및 누락은 0개입니다.
- 이 안내서의 시험은 Mac에서 실행했습니다. 실제 Ubuntu 장비의 설치·기동·성능, 실습실 좌석과 기관 Google 인증은 별도 시험 항목입니다.

## 개발자 재현

저장소 루트에서 Python 3.12, pytest, Playwright와 Chrome을 사용합니다. `out`은 검증한 기관 설치판 폴더를 보관하는 상위 경로입니다.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
src="$out/Autograde-Python-Institution-R10.49.46"
mkdir -p build
work=$(mktemp -d "$PWD/build/setup46.XXXXXXXX")
name=Autograde-Python-Setup-R10.49.46
sha=96d9f1452e0caeb653e962e4b0eec23762c69e2dc8e7ae7f29b79be753202a49
python3.12 -IB scripts/pack_fast_setup.py --server "$src" --output "$work/$name.zip"
AUTOGRADE_SOURCE_TEST_KITS="$out" python3.12 -B -m pytest -q tests/unit/test_pack_fast_setup.py
python3.12 -IB tests/isolated/check_quiz_handoff.py "$work/$name.zip" --sha256 "$sha" --screens "$work/screens"
unzip -q "$work/$name.zip" -d "$work"
python3.12 -IB tests/isolated/check_quiz_recovery_console.py --folder "$work/$name" \
  --reports docs/operations/evidence/python-quiz-restore/synthetic --output "$work/check"
(
  cd "$work/$name/recovery"
  python3.12 -ISB python_source_4946.py --server "$work/$name/server" --output "$work/replay"
  python3.12 -ISB python_source_4946.py --server "$work/$name/server" --check "$work/replay"
)
```
