# 학교 설치와 실습실 인수 점검 시험

2026년 12월 31일 · 기관 평가판 `3405e7cc80d5` · [학교에서 진행할 순서](../operations/school-lab.md)

## 확인한 범위

| 시험 | 확인 결과 | 해석할 때 주의할 점 |
| --- | --- | --- |
| [실행 파일과 ZIP](assets/grade207/kit.json) | 기존 `School-Intake.pyz`는 바이트 단위로 유지했습니다. `Lab.pyz`와 `Seat.pyz`, 두 안내 화면과 SHA-256 목록을 포함해 6개 파일입니다. | 학교 자료와 상태 응답 서명은 [기존 수령 도구](school-intake.md)에서 확인합니다. 이번에는 학교별 발급을 반복하지 않았습니다. |
| [Ubuntu 24.04 AMD64 연결](assets/grade207/network.json) | 표준판과 Google 연동판에서 설치 파일·패키지 대조, 내부와 HTTPS 각 8개 경로, 두 좌석 프로세스의 8개 항목이 모두 통과했습니다. | 시험용 설치 상태와 임시 인증서를 사용했습니다. 좌석 폴더는 다르고 네트워크는 동일한 컨테이너의 루프백입니다. |
| 오류와 복구 | 잘못된 요청과 신뢰할 수 없는 인증서는 거절했고 학생 포털 화면 파일이 다르면 실패로 표시했습니다. Next.js 중단 시 포털 3개 항목이 실패하고 복구 후 정상화됐습니다. | [구성 요소 시험](ubuntu-portal-components.md#시험-범위)과 같은 조건입니다. 이 환경에서는 채점 런타임이 없어 전체 서버 기동이 중단되는 것도 확인했습니다. |
| [Chrome 화면](assets/grade207/browser.json) | 2개 설치판 × 3개 기종의 합성 자료로 수령, 서버, 두 좌석, 진단, 저장을 6회 완료했습니다. 320~1366픽셀, 밝은 화면과 어두운 화면을 나눠 확인했습니다. 외부 요청은 0건입니다. | 진단 자료와 운영체제 표시는 합성값입니다. [좌석 확인 화면](assets/grade207/seats.png)의 값은 예시입니다. |
| [자동 시험](assets/grade207/tests.json) | 10개 모듈에서 256건 통과, 건너뜀 0건 | 수령·상태 확인, 서버와 좌석, 연결 경로, 운영 진단, 압축 파일 재현성과 기존 파일 보존을 포함합니다. |

**실물 인수가 남았습니다.** 연결 시험에서는 학생 로그인과 제출, 백업 복원, 실제 Google 승인 계정과 학내망을 사용하지 않았습니다. 서로 다른 실행 번호로 물리 PC가 다른지 알 수 없습니다. 화면은 진단의 판과 시각을 대조합니다. 같은 설치판을 사용하는 다른 학교와 구분하려면 담당자가 주소와 대상 장비를 확인해야 합니다. 실제 운영·재배포 승인과 [기존 Ubuntu 갱신 시험의 미완료 항목](history-x86.md#실물-amd64에서-점검할-순서)은 그대로 남습니다.

## 기록 대조

저장소에서 아래 명령으로 시작합니다. 저장소 옆 `output`에 보관된 입력 자료와 배포 ZIP을 읽습니다. Docker나 새 서버는 실행하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade207"
kit="$media/Autograde-School-Lab-3405e7cc80d5.zip"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/classroom_accept/package.py --media "$media" --output "$kit" --check
python3.12 -ISB tests/isolated/check_classroom_network207.py --media "$media" --kit "$kit" --verify "$proof/network.json"
```

`records_verified`와 `executables_match`는 참입니다. Ubuntu 시험 후 안내 화면을 수정했으므로 `same_archive`는 거짓입니다. 최종 ZIP과 시험 ZIP의 실행 파일 3개를 [정리 전 대조](assets/grade207/cleanup.json)했고, 화면 시험은 최종 ZIP으로 다시 실행했습니다. `--verify`는 보관된 결과와 검사기, 원본 파일의 일치 여부를 확인합니다.

## 화면과 도구를 변경한 경우

이전 절차에서 사용한 `media`와 `kit`을 사용합니다. 이 작업 환경의 Python 3.12 시험 환경에는 pytest와 Playwright가 설치돼 있습니다. Chrome, Node.js도 필요합니다. 화면만 바뀌었다면 이 두 검사로 확인합니다.

```bash
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_classroom_accept_ui.py --media "$media" --kit "$kit"
AUTOGRADE_ASSISTED_MEDIA="$media" AUTOGRADE_SOURCE_TEST_KITS="$media" \
  PYTHONPATH=src:tests/integration:tests/unit:. PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  "$py" -B -m pytest -q -p no:cacheprovider \
    tests/unit/test_classroom_accept_*.py tests/unit/test_inspection_cli.py \
    tests/unit/test_inspection_routes.py tests/unit/test_opening_readiness.py \
    tests/unit/test_school_intake_desk.py tests/unit/test_school_intake_package.py \
    tests/unit/test_school_ledger_gate.py tests/unit/test_school_ledger_status.py
```

시험에는 다른 명세·기종·회차, 중복 실행과 잘못된 좌석, 운영 진단 이전 기록, Python 예제 채점 누락, 5분·15분 만료를 포함합니다. 진단 원문의 식별 정보가 화면과 저장 파일에 남지 않는지 확인합니다.

변경한 판은 매체 밖의 빈 시험 폴더에서 `--output`에 새 ZIP 경로를 지정하고 `--check` 없이 만듭니다. 기존 파일을 덮어쓰지 않습니다. 새 ZIP을 `kit`으로 지정해 확인하세요. 서버와 좌석 실행 파일이 달라졌다면 기존 연결 시험 결과를 재사용할 수 없습니다. [Ubuntu 구성 요소 시험](ubuntu-portal-components.md)의 준비 조건을 확인하고 `check_classroom_network207.py`의 `--verify` 대신 `--node`에 검증된 Linux x64용 Node.js 26.15.1 원본 압축 파일의 절대 경로를 지정해 새 기록을 별도로 남깁니다.
