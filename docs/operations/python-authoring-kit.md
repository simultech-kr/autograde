# 교수자가 직접 출제하는 Python 실습 · 10.49.4

**교수자 전용 PC**에서 `Autograde-Python-Authoring-10.49.4-Instructor-Only.zip`을 풀고 Chrome으로 최상위 **START.html**을 여세요. 정답과 비공개 채점 항목이 포함되어 있습니다. 화면 공유를 멈추고 진행하세요. 이 묶음은 오프라인 평가용으로 Mac 앱과 서버 설치 파일은 별도입니다.

## 첫 5분

1. **과제 편집기 열기**를 누릅니다. 새 탭에서 ‘부호가 있는 두 정수의 합’의 과제명과 문제 설명 첫 줄을 ‘실습 01 · 정수 덧셈’으로 바꿉니다. 설명의 제목 표시 `# `는 유지합니다.
2. **2 정답·오답**에서 두 코드가 음수 결과를 다루는 방식을 비교합니다. **3 채점 기준**에서 기본 덧셈 70점, 부호 확인 30점, 예시 오답 예상 점수 70점을 입력합니다. **모의 채점 열기 → 세 코드 실행**으로 정답 100점, 예시 오답 70점, 시작 코드 0점을 확인합니다.
3. **학생용 문제 미리보기**에서 하나의 공개 예제와 시작 코드를 확인합니다. 확인란을 선택하고 **교수자용 ZIP 받기 → 파일 확인**으로 방금 받은 파일을 대조합니다. **학생용 연습 ZIP 받기**로 연습 파일을 따로 받습니다.
4. 학생에게는 이름이 `Autograde-Student-`로 시작하는 ZIP만 전달합니다. 파일을 풀고 `Autograde-Python-Lab.html`에서 공개 예제를 실행해 봅니다. 브라우저 연습만으로 성적이 반영되지는 않습니다.

이어서 작업하려면 편집기에서 **작업본 저장**으로 암호화한 파일을 보관하세요. 완료된 과제는 **ZIP 열기**에서 교수자용 ZIP을 선택해 수정할 수 있습니다. 안내 화면의 체크 표시는 진행 순서 확인용이며 새로 열면 사라집니다.

## 수업에 가져오기

- [Mac 모의 수업](python-mac-1049-4.md)에서는 **새 과제 출제 → 이전 과제 가져오기**, 기관 포털에서는 시험 분반의 **과제 관리 → 이전 과제 가져오기**를 엽니다. 편집기에서 받은 `Autograde-Instructor-Python.zip`을 압축 상태로 선택하세요. ‘학기 수업 보관’이나 지정된 문제를 이용하는 ‘직접 해 보기’ 점검과 구분하세요.
- **저장 전 확인 → 비공개 초안으로 가져오기**를 누른 뒤 분반, 시작·마감 시각, 결과 공개 방식을 확인합니다. 정답·오답을 검토해 서버에서 검증하고 시험 분반에만 공개합니다. **브라우저 실습 설정**에서 연습 ZIP 공유와 웹 제출 성적 반영을 모두 확인합니다.
- 자전거 문제는 편집기의 **ZIP 열기**에서 `instructor-only/Autograde-Instructor-Bicycle.zip`을 선택합니다. 이 파일에는 60점 예시 오답이 있습니다. 편집기에 기본으로 탑재된 자전거 예제와 오답 코드가 다릅니다.

## 검증과 재생성

점검한 교수자용 ZIP은 14,665,239바이트이며 SHA-256은 `5d917d5a818e5ef63d214fb6fed3c6d2259f08fb651ad1e414f5f79996166411`입니다. 오프라인 Chrome에서 두 테마와 320·375·768·1366px 너비, 내보낸 연습 파일의 공개 범위, 채점기 코드를 확인했습니다. 기관 시험판 R10.49.3-u1 표준판의 서버 패키지와 임시 SQLite로 덧셈 과제를 비공개로 가져와 로컬 Docker에서 100점과 70점을 확인했습니다. 실제 학생에게는 공개하지 않았습니다.

빌드 담당자는 저장소 루트에서 아래와 같이 실행합니다. `INSTRUCTOR`는 검토된 Mac 10.49.2의 `instructor-only` 원본 폴더, `WORKSHOP`은 R10.49.3-n1 체험 ZIP, `IMAGE`는 준비된 로컬 채점 이미지의 다이제스트 포함 이름입니다. 검사에는 Playwright, Chrome, 실행 중인 Docker가 필요합니다.

```sh
set -eu
out="$(mktemp -d)"
archive="$out/Autograde-Python-Authoring-10.49.4-Instructor-Only.zip"
python3.12 -ISB scripts/build_professor_authoring_kit.py \
  --instructor "$INSTRUCTOR" --workshop "$WORKSHOP" --output "$archive"
PYTHONPATH=src python3.12 -B tests/isolated/check_professor_authoring_kit.py \
  --archive "$archive" --instructor "$INSTRUCTOR" --workshop "$WORKSHOP" \
  --image "$IMAGE" --evidence "$out/evidence"
```

위 검사는 현재 저장소의 서버 코드로 진행합니다. 기관 시험판을 대조할 때는 `PYTHONPATH`에 검증한 서버 wheel을 압축 해제한 경로를 사용하세요. `--image`를 생략하면 오프라인 체험만 검사합니다.
