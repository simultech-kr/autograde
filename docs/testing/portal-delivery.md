# Autograde 포털 평가판 설치와 검증 결과

이 문서는 R10.49.47 기록입니다. R10.49.48을 받았다면 [설치·갱신 절차](../operations/portal-classroom.md)와 [해당 판의 시험 기록](portal-classroom.md)을 확인하세요.

R10.49.46 시험 서버에서 수업 중이면 [기존 수업을 유지하며 R10.49.47로 갱신](../operations/portal-update.md)하세요. 표준판과 Google 연동판 모두 신규 설치 ZIP에 든 서버 파일을 그대로 갱신에 사용합니다.

**새 시험 서버에서 Python 수업을 검토하는 기관용입니다.** 기존 수업 서버에 덮어쓰지 마세요. ZIP에는 정답과 비공개 테스트가 들어 있습니다. 전산 담당자와 교수자만 보관하고 학생에게는 수강 링크만 전달하세요.

## 처음 설치할 때

1. 담당자가 전달한 폴더에서 `START.html`을 여세요. 학번과 비밀번호를 사용하면 **표준판**을 선택합니다. Google 로그인이 필요하거나 Classroom을 연결할 계획이면 **Google 연동판**을 선택합니다. 두 플러그인은 별도로 켤 수 있으며 기관 인증 정보는 포함하지 않습니다.
2. 선택한 ZIP을 시험 서버로 옮겨 발행자에게 별도 경로로 받은 SHA-256과 대조합니다. 일치하지 않으면 실행하지 마세요. 같은 폴더의 `SHA256SUMS`는 복사 오류 확인용입니다. [판별 파일 정보](assets/portal-delivery/release.json)에서 배포 ZIP, 내부 서버 압축 파일, Python 패키지의 지문을 각각 확인할 수 있습니다.
3. 일반 사용자로 ZIP이 있는 폴더에서 다음 명령을 실행합니다. 표준판 예시입니다. 연동판은 파일명과 폴더명의 `standard`를 모두 `google`로 바꾸세요.

```sh
shasum -a 256 Autograde-Portal-standard.zip
# 지문 확인 후 진행
python3.12 -ISB Autograde-Portal-standard.zip
python3.12 -ISB Autograde-Portal-standard.zip --prepare portal-standard
```

Ubuntu에서는 `sha256sum`으로도 지문을 확인할 수 있습니다. 첫 Python 명령은 내부 파일을 검사합니다. 두 번째 명령은 새 폴더에 설치 자료를 꺼냅니다. 이미 존재하는 경로는 그대로 두고 중단합니다. 이 단계에서는 서비스를 시작하거나 학교 네트워크 설정을 바꾸지 않습니다.

4. `portal-standard/Autograde-Institution-Python/START-HERE.md`에 따라 채점용 Linux 컨테이너 이미지, Docker, Python, Git, Node.js, 의존성, Nginx와 HTTPS 인증서를 준비하고 설치합니다. 채점 이미지와 기관 인증서는 별도로 준비해야 합니다.
5. [첫 수업 절차](../operations/first-portal-class.md)에 따라 교수자와 학생의 브라우저를 분리합니다. 모의 분반에서 첫 답안을 제출하고 피드백을 확인한 후 다시 제출합니다. 교수가 보는 최신 점수와 학생이 보는 점수, 이전 최고점, 미제출자의 CSV 빈칸을 대조합니다.

## 이 평가판에서 확인한 동작

모든 시험은 모의 계정과 합성 과제를 사용했습니다. [화면별 메뉴와 이동 경로](portal-navigation.md)에서 화면을 비교할 수 있습니다.

| 시험 | 결과 | 재검토 자료 |
| --- | --- | --- |
| 설치 안내 | Chrome 320·375·768·1366px에서 판 선택과 다운로드를 확인했습니다. 두 ZIP 모두 예상 지문과 일치하고 기존 폴더의 파일을 보존했습니다. Ubuntu·macOS·Windows WSL2 설치 계획 6개를 생성했습니다. | [준비 시험](assets/portal-delivery/preparation.json) |
| macOS Apple Silicon | 두 판에서 새 설치, 개인 관리자 MFA, 분반 생성, Next.js 활성화와 해제, 내부 8개와 HTTPS 8개 경로, 백업과 새 설치 복원을 확인했습니다. | [표준판](assets/portal-delivery/mac-standard.json) · [연동판](assets/portal-delivery/mac-google.json) |
| Ubuntu 24.04.5 ARM64 | 외부 네트워크를 끈 가상 머신에서 두 판을 설치하고 복원했습니다. 최초 60점, 재제출 100점, 복원 후 세 번째 제출 60점과 이전 최고점 100점을 확인했습니다. | [환경](assets/portal-delivery/vm.txt) · [표준판](assets/portal-delivery/ubuntu-standard.json) · [연동판](assets/portal-delivery/ubuntu-google.json) |
| Chrome 수업 흐름 | 두 판에서 교수자 분반 업무 13개와 실습 교실, 학생 탭 3개, 키보드로 본문 이동을 확인했습니다. 60점에서 100점으로 바뀌고 이전 최고점 60점과 증감 +40이 표시됐습니다. 정답 입출력은 숨겨졌고 미제출자 두 명의 CSV 점수는 비어 있었습니다. | [표준판](assets/portal-delivery/browser-standard.json) · [연동판](assets/portal-delivery/browser-google.json) |
| 장애 복구 | 표준판에서 웹 학생 20명과 IDE API 학생 1명이 제출했습니다. 결과 20건이 대기 중일 때 시험 서버를 중단했습니다. 재시작과 빈 서버 복원 후 접수 42건과 결과 42건이 일치했고, 이전 웹 세션과 다른 학생의 조회·복원 요청은 거부됐습니다. | [장애 시험](assets/portal-delivery/outage.json) |

### 한 반에서 동시에 제출했을 때

macOS 로컬 HTTPS 환경에서 채점 작업자 4개를 사용했습니다. 두 경로는 따로 시험했습니다. 경로별로 20명이 두 번씩 제출했고 10명은 점수가 올랐으며 10명은 내려갔습니다. 각 시험에서 포털 결과 40건과 이전 최고점 20건을 대조했습니다. IDE는 제출 API를 사용했습니다.

| [측정 결과](assets/portal-delivery/capacity.json) | 최초 접수 | 재제출 접수 | 최초 결과 확정 | 재제출 결과 확정 |
| --- | ---: | ---: | ---: | ---: |
| 웹 제출 · 표준판 | 0.184초 | 0.156초 | 9.571초 | 9.713초 |
| IDE 제출 API · 연동판 | 0.162초 | 0.230초 | 9.953초 | 11.923초 |

표는 요청부터 각 단계까지 측정한 시간의 95백분위입니다. 학생 웹에서 결과를 다시 조회해 확인하기까지는 최초 12.215초, 재제출 12.191초가 걸렸습니다. 실제 수업의 소요 시간은 과제, 장비와 네트워크에 따라 달라집니다.

## 재검증하는 방법

개발 저장소에서 빌드 도구와 검토한 학생용 Python ZIP을 준비합니다. 아래 명령의 `lab`은 해당 ZIP의 절대 경로입니다. 빌드 입력이 변경되면 새 지문을 기록하고 그 파일을 다시 시험합니다. 경로에 심볼릭 링크가 있는 macOS에서도 같은 폴더를 확인할 수 있도록 물리 경로를 사용합니다.

```sh
work="$(cd "$(mktemp -d)" && pwd -P)"
python3.12 -IB scripts/build_python_institution.py --trial --python-lab "$lab" --output "$work/standard.tar.gz"
python3.12 -IB scripts/build_python_institution.py --trial --with-google --python-lab "$lab" --output "$work/google.tar.gz"
shasum -a 256 "$work"/*.tar.gz
```

격리된 시험 장비에서 18080~18082 포트를 비우고 해당 아키텍처용 채점 이미지, Chrome, Nginx 및 오프라인 Python·npm 캐시를 준비합니다. `cache`는 캐시의 절대 경로, `edition`은 `standard` 또는 `google`, `pin`은 해당 서버 tar.gz에 대해 확인한 SHA-256입니다. 각 판에서 일반 사용자로 한 번씩 실행합니다.

```sh
cache="$(cd "${cache:?오프라인 캐시 경로를 지정하세요}" && pwd -P)"
python3.12 -IB tests/isolated/check_quiz_installation_restore.py --server "$work" --offline "$cache" --edition "$edition" --candidate-sha256 "$pin"
python3.12 -IB tests/isolated/check_streak_lesson.py --server "$work" --offline "$cache" --edition "$edition" --candidate-sha256 "$pin" "$work/$edition-check"
```

두 판을 통과한 뒤 `standard`와 `google`에 각각 검증한 tar.gz의 지문을 넣고 묶습니다. 마지막 다운로드 시험에는 배포 ZIP의 지문인 `standard_zip`과 `google_zip`을 사용합니다.

```sh
python3.12 -IB scripts/pack_portal_trial.py --server "$work" --standard-sha256 "$standard" --google-sha256 "$google" --output "$work/result"
shasum -a 256 "$work/result"/*.zip
python3.12 -IB tests/isolated/check_portal_trial.py "$work/result" --standard-sha256 "$standard_zip" --google-sha256 "$google_zip"
```

## 실제 도입 전에 남은 확인

[기존 발행 파일에서 소스를 복원하는 방법](portal-source-4947.md)과 [실습실 접속 점검](../operations/portal-access.md)을 확인하세요. 발행 이후 추가된 관리 화면은 기존 ZIP에 포함되지 않습니다.

- 이번 파일은 작업 중인 소스를 포함한 평가판입니다. 기준 커밋만 받아서는 같은 파일을 재현할 수 없습니다. 출시 전 변경 이력을 확정하고 서명한 배포본으로 다시 검증해야 합니다.
- Windows WSL2는 설치 계획과 실행기 시험까지 확인했습니다. 실제 학교 Windows PC와 Ubuntu x86-64 장비에서 설치, 학생 교대, 종료 후 정리, 복구를 확인해야 합니다.
- 연동판은 Google 라이브러리와 선택 설정을 검사하고 일반 계정으로 수업을 시험했습니다. Google을 사용하는 기관은 전용 시험 계정으로 동의, 수강 명단 매칭, 권한 철회와 재로그인을 확인해야 합니다.
- 학교 도메인, 외부 HTTPS, 방화벽, 지연 시간, 관리자의 독립 복원은 [기관 인수 기준](../operations/product-roadmap.md)에 따라 현장에서 확인합니다. 시험 결과만으로 실제 성적 처리를 승인하지 않습니다.
