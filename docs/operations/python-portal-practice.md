# Python 수업 시연 · 포털에서 오답 찾기와 재제출 · R10.49.31

[교수자·학생 화면을 수업 순서대로 열기](evidence/python-portal-practice/index.html)

다음 단계에서는 [같은 0점을 받은 세 학생의 원인을 구분하고 재제출을 지도하는 과정](python-coaching-1049-32.md)을 확인할 수 있습니다. 원인별 필터와 편집기 파일 저장 단축키는 R10.49.32 서버에서 사용합니다.

실습실에서 20명이 함께 제출할 때의 대기 시간은 [Ubuntu 통합 점검과 실제 측정값](python-ubuntu-field-1049-31.md)에서 확인할 수 있습니다. 교수자용 시연 파일에 포함된 Mac 결과와 측정 환경이 다릅니다.

교수자에게 보여 줄 첫 장면은 긴 답안에서 한 글자가 다른 경우입니다. 학생이 어디를 고쳐야 하는지 찾고 다시 제출하면, 교수자도 같은 점수 변화를 확인할 수 있습니다.

[실습 화면](evidence/python-portal-practice/practice.png) · [줄바꿈 오류](evidence/python-portal-practice/newline.png) · [작은 화면](evidence/python-portal-practice/mobile.png) · [교수자 결과](evidence/python-portal-practice/teacher.png)

어두운 테마로도 [프로젝터 크기의 화면](evidence/python-portal-practice/dark-newline.png)과 [휴대폰 폭 화면](evidence/python-portal-practice/dark-mobile.png)을 확인할 수 있습니다. 캡처에 표시된 시간과 학번은 모의 수업용입니다.

## 수업 전 준비

- `Autograde-Python-Visit-R10.49.31.zip`을 모두 풀고 Chrome에서 `START.html`을 여세요. Python 실습은 오프라인에서 직접 실행하며 **채점 과정 보기**는 모의 학생의 실제 포털 화면을 보여 줍니다. 공식 제출과 점수 저장은 설치한 서버에서 진행합니다.
- 학생에게는 `student/Autograde-Python-Lab.zip`만 전달합니다. 학생 과제와 교수자 출제 편집기는 [이전 시연판](python-visit-1049-30.md)과 동일합니다. 포털 화면과 20명 동시 제출 결과를 이번 시험본에 맞췄습니다.
- 교수자용 `professor/Autograde-Instructor-Python.zip`을 시험 분반의 **과제 가져오기**에서 올리고 마감을 지정합니다. 검증이 끝나면 학생 미리보기로 공개 범위를 확인하고 공개합니다. 브라우저 실습과 웹 제출을 모두 허용합니다.
- 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다. 학생에게는 과제 링크 또는 `student/Autograde-Python-Lab.zip`만 전달합니다. 학생이 포털에서 직접 연습할 때는 별도의 ZIP을 받지 않아도 됩니다.
- 교수자와 시험 학생이 서로 다른 브라우저 프로필로 로그인합니다. 시연에 재학생 계정이나 운영 분반은 필요하지 않습니다.

## 학생이 보는 장면

1. **문자열 한 줄을 그대로 출력하기 → 브라우저에서 실습**을 엽니다. 아래 코드를 입력하고 **예제 실행**을 선택합니다. 단축키는 Ctrl+Enter 또는 ⌘+Enter입니다.

   ```python
   s = input()
   print(s[:409] + '!' + s[410:])
   ```

2. **첫 차이 1행 410열**과 예상 출력의 ‘가’, 내 출력의 ‘!’를 비교합니다. Python에서 첫 글자의 인덱스는 0이므로 410번째 글자의 인덱스는 409입니다. 작은 화면에서는 **첫 오류 보기**를 누릅니다.
3. 두 번째 줄을 `print(s, end='')`로 바꾸고 다시 실행합니다. 글자가 전부 같아도 421열에서 예상한 **줄바꿈**과 실제 **출력 끝**이 다릅니다. 이 단계까지 성적에는 변화가 없습니다.
4. 첫 번째 오답을 다시 실행하고 **제출 전 확인하기**에서 코드를 검토합니다. 확인란을 선택하고 창을 닫았다가 다시 열어 보세요. 미리보기는 유지되고 확인란은 해제됩니다. 브라우저 작성본과 불러온 파일이 다르면 미리보기의 파일이 채점 대상입니다. 확인 후 **이 코드로 공식 제출**을 선택합니다.
5. 이번 과제의 [첫 점수](evidence/python-portal-practice/result-1.png)는 0점입니다. 과제로 돌아가 두 번째 줄을 `print(s)`로 바꿉니다. 공개 예제 통과를 확인하고 재제출하면 [최신 100점과 이전 최고 0점](evidence/python-portal-practice/result-2.png)을 확인할 수 있습니다.
6. 교수자는 **제출·채점 현황**에서 같은 학생의 제출 2건과 점수를 확인합니다. 학생 화면에는 비공개 테스트의 입력이나 정답이 표시되지 않습니다.

작성 중인 코드는 현재 탭에만 남습니다. 새로고침·로그아웃 전에 필요한 파일은 개인 저장소에 저장하세요. 공용 PC에서는 내려받은 파일과 휴지통을 정리합니다.

## 기관 담당자용 설치와 갱신

전산 담당자에게는 `Autograde-Python-Update-R10.49.31.zip`을 전달하세요. [설치·갱신 안내서](python-classroom-update-1049-31.md)에 따라 기관 설치본 R10.49.30은 같은 판으로 갱신하고, Git에서 직접 실행하는 파일럿은 별도 시험 환경을 사용합니다. [갱신 시험 기록](evidence/python-portal-practice/upgrade.json)에서 ZIP별 해시와 확인 범위를 볼 수 있습니다.

운영망과 분리된 장비의 새 경로에서만 시험합니다. 압축을 풀기 전 설치 파일의 SHA-256을 아래 값과 대조하고, 일치하는 파일을 풀어 내부 `Autograde-Institution-Python/START-HERE.md`의 절차를 따르세요. 설치용 아카이브에 Docker 채점 이미지는 들어 있지 않습니다.

| 시험본 | SHA-256 |
|---|---|
| 표준판 `standard.tar.gz` | `fc5d40a22b95918383ccdfe94641c8d80806c3f77d9f9146ac29210149a12766` |
| Google 선택판 `google.tar.gz` | `942daa70257600d288cc742d84aa04450efe8d15f2ea71cc0d9ebfe483db238f` |

기존 R10.49.30의 갱신 도구로 이 파일을 적용하거나 기존 서버의 웹 디렉터리에 덮어쓰지 마세요. 이 시험본은 수정 중인 작업 트리에서 제작했으며 Git의 기본 브랜치와 다릅니다. Google 선택판도 포털 계정으로 수업을 시험할 수 있습니다. 실제 Google 승인과 기관의 외부 서비스 이용 설정은 별도로 확인해야 합니다.

## 시험 결과

실제 설치한 시험 서버에서 과제 두 개의 첫 제출과 재제출을 확인했습니다. 한 과제는 공개 예제가 통과해도 비공개 채점 항목에서 감점되어 70점을 받은 뒤 100점으로 개선됐습니다. 긴 문자열 과제는 0점에서 100점으로 바뀌었습니다. 표준판의 별도 과제에서 점수가 60 → 120 → 60점으로 바뀌었을 때 최신 60점과 이전 최고 120점이 구분됐습니다. 응답을 잃은 제출도 중복 접수되지 않았습니다.

두 판에서 각각 모의 학생 20명이 2번씩 제출했습니다. 각 판에서 40건 모두 포털 API로 조회됐고, 20명의 이전 최고점과 로그아웃을 확인했습니다. 아래 시간은 로컬 HTTPS, 채점 작업자 4개에서 측정한 95백분위입니다. 실제 강의실 장비의 속도는 다를 수 있습니다.

| 시험본 | 첫 접수 | 첫 결과 조회 | 재접수 | 재제출 결과 조회 |
|---|---:|---:|---:|---:|
| 표준판 | 0.196초 | 12.214초 | 0.202초 | 12.227초 |
| Google 선택판 | 0.191초 | 12.231초 | 0.221초 | 12.249초 |

[시험 결과와 화면별 해시](evidence/python-portal-practice/check.json)에는 모의 수업의 집계치만 들어 있습니다. Google 선택판은 포털 계정을 사용했습니다. 두 판 모두 신규 설치, 종료, 백업과 복구 점검을 수행했습니다.

## 개발팀의 재현 절차

검증 환경은 Apple Silicon Mac, Python 3.12, Node.js 26, Chrome, Playwright, Nginx, Docker입니다. 두 판은 같은 시간에 같은 포트를 사용할 수 없습니다. 설치 테스트는 배포와 분리된 전용 시험 장비에서 한 번에 하나씩 실행합니다. `SERVER`는 위에서 선택한 시험 설치 파일의 절대 경로, `PIN`은 별도로 확인한 해당 SHA-256입니다. `VISIT`은 교수자용 R10.49.31 ZIP의 절대 경로, `IMAGE`는 이 장비에서 승인한 Python 채점 이미지의 다이제스트 포함 참조입니다.

```sh
AUTOGRADE_TEST_PUBLIC_OUTPUT=1 python -m pytest -q -s \
  tests/isolated/test_institution_own_lesson.py \
  --rehearse-institution-install --python-editor-browser chrome \
  --candidate-archive "$SERVER" --candidate-sha256 "$PIN" \
  --python-presenter "$VISIT" \
  --python-presenter-sha256 e12e101c7f43156b381bdceb2b570f47f23dd7d873c911b24153f8f123de8105 \
  --isolated-grading-image "$IMAGE"
```

어두운 테마로 재현할 때는 같은 명령의 첫 줄에 `AUTOGRADE_TEST_DARK_REVIEW=1`도 지정합니다. 출력 칸 안에서 강조 문자가 보여야 하며, 푸터 뒤로 가려져도 실패합니다. 임의 입력에는 공개 입력과 정확히 일치할 때만 예상 출력을 표시합니다.

[설치 파일 비교 기록](evidence/python-portal-practice/source-delta.json)에서 이전 판과 달라진 웹 구현 4개와 테스트 4개의 해시를 확인할 수 있습니다. 두 시험판의 채점기와 서버 휠, 학생 실습 런타임, 각 판의 의존성은 이전 판과 같습니다.

### 배포물 재생성

저장소 루트에서 실행합니다. `SERVER_DIR`은 위 두 서버 파일이 있는 실제 경로이고 `VISIT30`은 이전 판 교수자 시연 ZIP의 경로입니다. `DEST`는 비어 있는 전용 폴더의 실제 절대 경로로 지정합니다. 새 배포물은 기존 경로를 덮어쓰지 않습니다.

```sh
UPDATE="$DEST/Autograde-Python-Update-R10.49.31.zip"
CLASS="$DEST/Autograde-Python-Classroom-R10.49.31"
python3.12 -IB scripts/build_classroom_update.py --target 31 --server "$SERVER_DIR" --output "$UPDATE"
python3.12 -IB scripts/build_practice_visit.py --previous "$VISIT30" --update "$UPDATE" --output "$CLASS"
python3.12 -IB scripts/build_practice_visit.py --previous "$VISIT30" --update "$UPDATE" --output "$CLASS" --check
AUTOGRADE_VISIT_EDITION=R10.49.31 AUTOGRADE_VISIT_DELIVERY="$CLASS" \
  python -m pytest -q tests/isolated/test_python_visit_delivery.py
```

갱신 시험은 데이터가 없는 임시 설치를 생성합니다. `PRIOR`와 `PRIOR_PIN`은 반드시 같은 판 R10.49.30의 원본 경로와 SHA-256입니다. 기존 프로그램 폴더 이동 도중 시험용 하위 프로세스 종료와 새 CSS 누락을 각각 재현하므로 운영 장비에서 실행하지 마세요.

```sh
python -m pytest -q -s tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
  --upgrade-from-archive "$PRIOR" --upgrade-from-sha256 "$PRIOR_PIN" \
  --candidate-archive "$SERVER" --candidate-sha256 "$PIN" \
  --python-editor-browser chrome --isolated-grading-image "$IMAGE"
```
