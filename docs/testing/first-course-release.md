# 첫 분반 검토판의 제작과 인수 시험

**`6e6e9655ee88` · 기관 평가용 · 표준판과 Google 연동판**

[전산 담당자·교수자 안내](../operations/first-course-release.md) · [검토판 기록](assets/seat122/candidate.json) · [동일 빌드 대조](assets/seat122/build-review.json) · [원본 목록](assets/seat122/media.sha256)

## 판정과 범위

| 시험 | 확인한 내용 |
| --- | --- |
| 두 번의 독립 빌드 | 검토한 설치 입력 460개와 빌드 자료 18개를 격리된 임시 Git 저장소에 복원했습니다. 두 결과의 소스 번들, 설치 ZIP과 기록 등 11개 파일이 바이트 단위로 일치했습니다. [도구와 지문](assets/seat122/build-review.json) |
| [설치 안내 화면](assets/seat122/installer-screen.json) | 새 수업·교체 안내와 로그인 판 선택을 5개 너비, 밝은·어두운 테마에서 총 40회 확인했습니다. 네트워크와 JavaScript 없이 파일명과 지문, 준비 명령이 일치했습니다. 두 ZIP 모두 실제 준비와 기존 경로 보호를 검사했습니다. [화면](assets/seat122/start.png) |
| [표준판](assets/seat122/standard.json) · [Google 연동판](assets/seat122/google.json) | 각 ZIP의 Python 휠에서 296개 파일을 읽어 포장한 원본과 대조했습니다. 실제 패키지의 파일과 Next.js 빌드, 임시 Nginx HTTPS, ASGI 포털, Chrome, 로컬 Docker 채점기로 아래 수업을 각각 진행했습니다. |
| [소스·권한 회귀시험](assets/seat122/regression.json) · [정리 추가 시험](assets/seat122/cleanup-tests.json) | 641건과 정리 수정 후 120건을 실행했습니다. 두 실행에는 동일 시험이 일부 포함됩니다. |

두 설치판의 수업 시험은 Mac의 격리된 로컬 환경에서 **포털 학번 계정**으로 진행했습니다. 실행 환경의 Python 의존성과 로컬 이미지, npm 캐시는 미리 준비했습니다. 실제 학교 서버, Ubuntu 오프라인 설치, Google 로그인·Classroom, 다른 장비로의 백업 복원, 재부팅 후 자동 기동, IDE 제출 경로 및 실제 배포자 서명은 이번 시험에 포함되지 않습니다.

## 실제 브라우저에서 수행한 수업

1. 수업과 학생이 없는 데이터베이스에서 첫 관리자가 인증 앱을 등록하고 첫 교과목·분반을 만듭니다.
2. 수업 개요에서 교수자를 만듭니다. [미배정 안내](assets/seat122/standard/pending-375.png)와 [분반·계정 사전 선택](assets/seat122/standard/grant-1366.png)을 확인합니다. 관리자 재인증 후 [배정 완료](assets/seat122/standard/assigned-1366.png)를 새로고침해 확인합니다. 담당 교수자가 별도 브라우저에서 실제로 로그인합니다.
3. 교수자가 CSV 명단을 등록하고 수업을 연 뒤 학생 초대 링크를 확인합니다.
4. 명단에 없던 학생을 추가합니다. 발급 후 수강 상태가 바뀐 경우를 재현해 기존 세션과 활성화 코드를 다시 확인합니다.
5. 모의 학생이 가입하고 분반을 선택해 계정을 활성화합니다. 이용 동의를 선택하고 수강 상태를 확인합니다.
6. 교수자가 수강 현황에서 학생을 확인하고 Python 과제를 검증·공개합니다. 웹 실습 설정까지 점검합니다.
7. 학생의 공식 제출 2건에서 [첫 점수 60점과 수정 힌트](assets/seat122/standard/hint-375.png), [최신 100점과 이전 최고 60점](assets/seat122/standard/result-1366.png)을 확인합니다. 교수자 화면에서는 공식 제출 학생 한 명과 최신 점수를 확인합니다.

## 기록만 대조

개발 저장소 루트에서 실행합니다. 별도 보관된 실제 검토판이 필요합니다. 이 명령은 ZIP을 실행하거나 설치하지 않습니다.

```sh
package="$(cd ../output/Autograde-Portal-Review-6e6e9655ee88 && pwd -P)"
records="$PWD/docs/testing/assets/seat122"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
(cd "$package" && shasum -a 256 -c "$records/media.sha256")
python3.12 -ISB scripts/build_portal_candidate.py verify \
  --candidate "$package/candidate" \
  --candidate-sha256 b8195aba4da626554aef8e7316d50bca63fb9bfb884c03a2b0a1e4dc6aafc4d8
```

`candidate/portal`은 설치 담당자용이고 `candidate/source`는 제작팀 보관용입니다. 후보판 지문은 두 폴더의 파일 목록과 각 파일의 바이트를 대조합니다. 전달할 때 한 개의 ZIP만 선택하면 해당 설치 ZIP의 지문을 별도로 검증합니다. 검토판 ID는 재현용 Git 번들의 커밋 앞 12자로, 개발 브랜치 이력과 구분합니다.

## 다시 빌드하기

macOS 또는 Ubuntu에서 Git, Python 3.12, uv 0.10.9, 검토한 setuptools 84.2.1 휠과 Python 실습 ZIP을 준비합니다. `tools`는 휠 폴더, `lab`은 이미 준비한 실습 ZIP의 실제 경로입니다. 아래 예시는 이번 빌드 환경 기준입니다.

```sh
umask 077
tools="$PWD/.cache/python-institution-build"
lab="$PWD/build/portal-release-check/lab.zip"
python3.12 -ISB scripts/portal_source_bundle.py --inspect
```

목록의 설치 파일과 제작 전용 파일을 검토합니다. 다음 지문은 이 검토판의 입력에만 해당합니다. 다른 입력의 경우 변경 사항을 검토하고 별도로 승인한 값을 사용합니다. 검사 출력을 그대로 자동 승인하지 마세요. 새 프런트엔드 파일이 빠지면 표시된 참조 경로와 Git 등록 상태를 확인하세요. 선별된 내부 시험 파일은 제작기 입력 목록에도 등록합니다.

```sh
python3.12 -ISB scripts/build_portal_candidate.py build \
  --expected-inputs-sha256 33918e08114bc7d9bd8c42b0119ece9879b29481cd0920009522fea212917270 \
  --build-tools "$tools" --python-lab "$lab" --output "$PWD/build/course-review-new"
```

생성 과정은 개발 브랜치에 커밋하지 않습니다. 검증 후 임시 Git 저장소와 중간 압축본을 정리합니다. `summary.json`에서 `passed`와 `scratch_removed`가 모두 참인지 확인합니다. 실패한 작업은 새 이름으로 다시 실행하고, 기존 작업의 `work-…`에서 실패 단계와 로그를 확인합니다. 이 기록에 포함된 별도 소스 번들에는 이전 개발 이력이나 기관 데이터가 필요하지 않습니다.

## 설치 ZIP에서 수업 다시 시험하기

`package`는 위 대조 단계에서 지정한 폴더입니다. 일반 계정에서 Python 3.12와 프로젝트의 서버·시험 의존성, Playwright, Chrome, Nginx, Node.js와 npm 오프라인 캐시, 로컬 Docker와 시험용 ARM64 Python 이미지를 준비하세요. 아래 예시는 기존 QA 가상환경 경로입니다. 확인되지 않은 ZIP을 실행하지 마세요.

```sh
qa="$PWD/.cache/asgi-acceptance/bin/python"
portal="$package/candidate/portal"
"$qa" -IB tests/isolated/check_first_release.py \
  --archive "$portal/Autograde-Portal-standard.zip" \
  --sha256 e6067c238f056b41557281ce98d9522ec616fe530d36e9e420c36c5f4bdafcf4 \
  --output "$PWD/build/first-class-standard-new"
"$qa" -IB tests/isolated/check_first_release.py \
  --archive "$portal/Autograde-Portal-google.zip" \
  --sha256 f68bb9d9bec2d9a8c65e2b8f82ea035c23add5fe9cc2a89f2feed52cc29fd667 \
  --output "$PWD/build/first-class-google-new"
```

결과는 단계별 판정, 검증한 ZIP·휠과 시험 코드의 지문, 합성 화면 다섯 장으로 제한합니다. 계정 비밀번호, 인증 앱 설정 키, 초대·활성화 링크를 배포 자료에 넣지 않습니다. 이 시험에서 두 판 모두 Docker가 이미 삭제된 실습 경로를 열고 있었습니다. [자동 정리](../operations/build-storage.md) 후 `retained_empty_directories=2`로 표시됐고, 각 시험의 작업 경로에는 빈 폴더 두 개만 남았습니다. `busy_scratch=true`이면 사용 중인 파일이 있어 정리를 보류한 상태입니다.
