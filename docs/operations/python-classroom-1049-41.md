# Python 수업 시연과 기관 평가판 R10.49.41

**더 최근 평가판** · [공용 IP에서 임시 저장과 제출을 분리한 .42](python-shared-ip-1049-42.md)와 [.41에서 .42로 갱신하는 절차](../../scripts/shared_ip_update_guide.md)를 참고하세요. 아래는 .41의 원래 검증 기록입니다.

**교수자가 직접 코드를 고쳐 보려면** [교수자 데모의 첫 화면](python-ubuntu-field-1049-41.md)에서 **과제 만들기**를 여세요. 별도 [Ubuntu 실습실 측정과 두 좌석 점검](python-ubuntu-field-1049-41.md#실습실에서-확인할-순서)도 준비했습니다.

**실제 수업 화면만 보려면 `Python-Class.html`을 사용하세요.** Chrome으로 열면 로그인이나 인터넷 연결 없이 합성 계정으로 촬영한 여섯 장면을 넘겨 볼 수 있습니다. 실제 제출과 채점은 [준비된 Mac의 시연 앱 1.10](python-mac-faculty-110.md)이나 아래 기관 시험 서버에서 진행합니다.

ZIP과 시연 자료에는 예시 정답과 평가 내용이 포함되어 있습니다. 교수자와 전산 담당자만 보관하고 학생에게는 별도의 수강 안내 링크를 보냅니다. 시연에는 시험 분반과 합성 계정을 사용합니다.

## 시연의 핵심

1. **수업에 들어오지 못한 학생 찾기** · 교수자가 수업 개요에서 [발급 대기](evidence/python-classroom-1049-41/standard/activation-needed-1366.png)와 [입력 대기](evidence/python-classroom-1049-41/standard/activation-issued-375.png)를 구분합니다. 본인 확인과 개인 코드 전달 중에는 화면 공유를 중지하세요.
2. **작성 중인 코드 지키기** · 학생이 실습 창에서 [자동 저장 켜기](evidence/python-classroom-1049-41/standard/autosave-opt-in.png)를 선택하고 `main.py`를 고칩니다. [저장 완료](evidence/python-classroom-1049-41/standard/autosave-saved.png)와 공식 제출 횟수를 확인합니다. 두 창에서 다른 내용을 저장하면 [충돌 안내](evidence/python-classroom-1049-41/standard/autosave-conflict.png)가 나옵니다.
3. **오답을 고친 이유 설명하기** · 첫 제출의 60점과 평가 항목별 힌트를 보여 주세요. 한 줄을 고쳐 다시 제출하면 최신 100점과 이전 최고 60점이 보입니다. 교수자는 [두 버전의 코드와 통과한 항목](evidence/python-sections-live/teacher-comparison.png)을 비교합니다.

[오프라인 시연 절차](python-first-class-drafts.md)의 자전거 예제는 무료 30분입니다. 새 시험 서버에서 직접 과제를 만드는 `START.html`의 실습은 무료 25분으로 바꾼 별도 문제입니다. 두 실습의 예시 코드와 기대값을 섞지 마세요.

## 상황에 맞는 파일 고르기

| 현재 상태 | 파일과 절차 |
| --- | --- |
| 교수자에게 제품 설명 | 신규 설치 ZIP에서 `Python-Class.html` 한 파일만 꺼내서 엽니다. 이 파일로 실제 성적이 생성되지는 않습니다. |
| 준비된 Apple Silicon Mac | [앱 1.10의 분반 점검과 수업 시작](python-mac-faculty-110.md)을 따릅니다. 모의 수업 종료 시 임시 자료가 삭제됩니다. |
| 새 시험 장비 | `Autograde-Python-Setup-R10.49.41.zip`을 전용 폴더에 풀고 [시작 화면](evidence/python-classroom-1049-41/setup-1280.png)을 엽니다. [모바일 화면](evidence/python-classroom-1049-41/setup-375.png)에서도 절차를 볼 수 있습니다. |
| 기관 평가판 R10.49.40 | `Autograde-Python-Update-R10.49.41.zip`과 [갱신 절차](python-practice-update-checks.md)를 사용하세요. 표준판과 Google 연동판은 각각 같은 판으로만 갱신합니다. 중지 후 백업과 복원 연습이 선행됩니다. |
| Git으로 실행한 파일럿 서버 | 두 ZIP 모두 이 서버에 바로 적용할 수 없습니다. 기존 설치를 유지하고 별도의 새 장비에서 평가하세요. |
| Mac 앱 1.9, Ubuntu 현장 시험 자료 R10.49.40 | 기존 파일은 그대로 유지합니다. 앱 1.9에서는 수동 임시 저장을 사용합니다. |

### 전산 담당자용 신규 설치

1. 별도 경로로 전달받은 SHA-256과 ZIP을 대조합니다. Ubuntu의 `sha256sum`, macOS의 `shasum -a 256`을 사용합니다. 배포 출처를 별도로 확인하세요.
2. 빈 비공개 폴더에 ZIP을 전부 풀고 `START.html`을 엽니다. 처음에는 **표준판**을 권장합니다. Google 로그인과 Classroom을 각각 선택해 시험할 때는 Google 연동판을 고릅니다. 별도 Google 설정과 인증 정보가 필요합니다.
3. `START.html`이 있는 폴더에서 표준판은 `bash prepare.sh standard`, Google 연동판은 `bash prepare.sh google` 중 하나를 실행합니다. 이 명령은 검증 후 선택한 판의 압축만 해제합니다. 파일 검사가 실패하거나 `installation`이 이미 있으면 다른 비공개 경로에서 다시 준비하세요.
4. 명령이 출력한 `installation/Autograde-Institution-Python/START-HERE.md`부터 진행합니다. 수업용 주소와 인증서, 의존성, Docker 채점 이미지는 별도로 준비합니다. 교수자와 학생은 서로 다른 브라우저 프로필을 사용합니다.
5. 설치한 뒤 `START.html`의 **첫 수업 진행 순서**를 따라 모의 분반에서 수강 신청, 과제 검증, 오답 제출, 재제출과 성적 공개를 확인합니다. 두 설치 파일과 `recovery` 폴더는 [설치 원본 대조](python-source-1049-41.md)를 위해 보관합니다. 수업 기록과 운영 설정은 별도로 백업합니다.

| 파일 | 이번 시험의 SHA-256 |
| --- | --- |
| 신규 설치 ZIP | `1eabfec5b0dde08b0589fb272d1966b3d3a64e8707af240d6837fe09616b71ac` |
| .40 전용 갱신 ZIP | `50fc12179f7b2eb7ce0a53c88f9abcfb3184dcb12a8f3e80ed6617135bd7d9e2` |
| Python-Class.html | `294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01` |

## 검증한 범위

Apple Silicon Mac에서 Chrome, Nginx, Next.js, SQLite와 Docker 채점기를 사용했습니다. 모든 수업 데이터는 합성했습니다.

| 확인한 항목 | 결과와 근거 |
| --- | --- |
| 전달 파일 | [파일과 화면 검사](evidence/python-classroom-1049-41/handoff.json)에서 오프라인 1280·375·320px, 판 선택, 수동 복사, 안내 링크와 여섯 장면을 확인했습니다. 패키지·시연 관련 160개, 갱신 도구 관련 41개 테스트가 통과했습니다. |
| 실제 설치본 | [표준판](evidence/python-classroom-1049-41/standard/check.json)과 [Google 연동판](evidence/python-classroom-1049-41/google/check.json) 각각 설치된 Python 파일 269개와 Next.js 빌드를 대조했습니다. 본인 확인, 자동 저장 시 공식 접수 0건, 별도 정답 제출 100점을 확인했습니다. |
| 다른 분반으로 과제 복사 | [두 판의 별도 채점 시험](evidence/python-classroom-1049-41/transfer.json)에서 각각 60점 → 100점과 이전 최고점 60점을 확인했습니다. |
| 웹 제출과 피드백 | [신규 표준판 시험](evidence/python-classroom-1049-41/capacity.json)에서 모의 학생 20명과 채점 작업자 4개로 40건을 처리했습니다. 10명은 점수가 오르고 10명은 내려갔습니다. 전원의 이전 최고점, 20개 최신 코드 복원, 피드백 확인과 성적 내보내기를 검증했습니다. |
| 갱신과 복구 | [두 판의 갱신 시험](evidence/python-practice-update/upgrade.json)에서 교체 중 중단, CSS 누락, 이전 버전 복구, 변경 후 오래된 백업 복원 거절, 제출물과 임시본 보존을 확인했습니다. |
| 원본 복원 | [오프라인 재빌드](evidence/python-classroom-1049-41/rebuild.json)에서 422개 입력을 복원해 두 설치 파일을 동일한 SHA-256으로 만들었습니다. Next.js는 빌드와 구성 요소를 검사했고 생성 자산의 바이트 일치까지 검사하지 않았습니다. |

이 환경에서 첫 제출과 재제출 접수의 95백분위 시간은 각각 0.229초와 0.158초, 점수가 학생에게 보이기까지는 각각 12.260초와 12.218초였습니다. 한 Mac의 독립 HTTP 세션으로 측정했습니다. 학교망과 실제 PC 20대의 성능은 현장에서 다시 측정해야 합니다.

### 전달 파일 다시 검사하기

QA용 Python 3.12, Playwright와 Chrome이 있는 개발 장비에서 저장소 루트를 기준으로 실행합니다. 아래 검사는 최종 ZIP의 해시를 먼저 대조하고 임시 폴더에서 수행합니다.

```sh
Q="$PWD/.cache/asgi-acceptance/bin/python"
ZIP="Autograde-Python-Setup-R10.49.41.zip"
"$Q" -IB tests/isolated/check_classroom_handoff.py "../output/$ZIP"
```

검토된 원본으로 ZIP을 다시 만들려면 새 출력 폴더를 사용하세요.

```sh
WORK="$(mktemp -d "$PWD/build/kit-review.XXXXXX")"
"$Q" -IB scripts/pack_python_classroom.py \
  --server "$(cd ../output && pwd -P)/Autograde-Python-Institution-R10.49.41" \
  --output "$WORK/$ZIP"
"$Q" -IB tests/isolated/check_classroom_handoff.py "$WORK/$ZIP"
```

**현재 판정은 교수자 내부 시연 가능입니다.** 판매 전에는 변경분을 포함하는 릴리스 커밋과 태그, 배포 서명과 라이선스·고지 검토, Ubuntu 24.04 학교망과 실습실 PC 검증, 실제 기관의 백업 복원 및 운영 승인이 필요합니다. Google 옵션을 공급하려면 실제 기관 계정의 OAuth와 Classroom 권한도 별도로 확인해야 합니다.
