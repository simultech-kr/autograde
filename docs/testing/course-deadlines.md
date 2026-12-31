# 분반별 과제 진행 상황과 첫 수업 검증

**판정은 내부 시험 통과입니다.** [교수자·전산 담당자 안내](../operations/course-deadlines.md) · [PC 화면](assets/seat129/overview/deadlines-1280.png) · [작은 화면](assets/seat129/overview/deadlines-375.png)

## 시험한 버전

| 대상 | 관찰한 결과 | 확인하지 않은 범위 |
| --- | --- | --- |
| 포털 검토판 `ac34029ae9c2` | [표준](assets/seat129/standard/summary.json)·[Google](assets/seat129/google/summary.json) ZIP의 각 wheel에서 서버 파일 297개를 대조했습니다. Mac에서 동봉된 Next.js 소스를 오프라인 빌드하고 로컬 HTTPS, Chrome, Docker 채점기로 각각 7단계를 통과했습니다. | 기관 설치 장비, 운영 인증서, 실계정 Google 로그인·Classroom 연동 |
| 기존 Ubuntu 설치 묶음 `43753621c90a` | [두 판의 첫 수업](assets/seat129/lesson/update.json)을 루프백만 연결된 Ubuntu 24.04 ARM64 가상 서버에서 순차 진행했습니다. 첫 관리자 MFA, 수업 개설, 학생 등록·활성화, 과제 공개, 수령·다운로드, 제출·재제출, 로그아웃과 토큰 무효화를 확인했습니다. | 새 포털의 마감 목록, 물리 x86-64 서버, 외부 학생 좌석, IDE 데스크톱 조작 |
| 새 표준판과 [IDE 수락 이력](assets/seat129/ide.json) | ZIP에서 대조한 wheel의 API로 같은 제목 두 건을 수락했습니다. 로컬에서 TypeScript를 컴파일한 뒤 실제 목록 응답을 확장에 전달했습니다. 현재 과제 열기, 전환 취소, 확인 후 새 코드 요청이 구분됩니다. 확장 단위시험 3건도 통과했습니다. | VS Code의 선택창과 확인창은 대역입니다. 실제 창 전환·로컬 파일 열기와 좌석 교대는 별도 확인이 필요합니다. |

**점수 해석**. 새 검토판에서는 첫 관리자 생성, 교수자 배정, 명단·초대·가입과 권한 재확인, Python 과제 설정·재검증을 거친 뒤 학생 웹에서 60점 → 100점을 받았습니다. 이전 최고점은 60점입니다. 기존 Ubuntu 설치판에서는 반대로 IDE용 API로 100점 → 60점을 받았습니다. 공식 제출 인원은 수락 직후 0명, 두 차례 제출 후 각각 1명입니다. 서로 다른 소스와 최신 점수 60점, 이전 최고점 100점, 최신·최고 기준의 정산 CSV를 대조했습니다. 합성 수업이며 두 시험의 점수를 합산하지 않습니다.

## 수업 개요와 분반 격리

- [Chrome 시험](assets/seat129/overview/summary.json)은 합성 과제 23개로 실제 서버가 렌더링한 HTML을 사용했습니다. 밝은·어두운 테마에서 320~1440px의 8개 폭으로 긴 제목, 중복 제목, 오류·대기 상태, 버튼 위치와 가로 넘침을 점검했습니다. 관리 5개 화면과 과제별 제출 현황 5개 경로의 Next.js 리디렉션을 확인했습니다. 외부 요청은 없었습니다.
- [회귀시험](assets/seat129/regression.json)은 50개 모듈, 중복 없는 697건입니다. 첫 목록 밖의 과제가 먼저 마감할 때, 동시 제출 중 집계, 미수강·마감·비공개 처리, 담당하지 않는 분반과 빈 배정 목록을 포함합니다. 다른 분반에 같은 학생의 제출을 1,000건 추가해도 조회 결과가 유지되며 SQLite 실행 명령 수가 기준의 2배 미만인지 검사합니다. 동시 접속자 수나 응답 시간 보장은 별도 부하 시험이 필요합니다.
- [정리 시험](assets/seat129/storage.json) 91건은 위 집계와 분리합니다. Google 연동판의 합성 실습 폴더가 일시적으로 사용 중이어서 첫 시험 기록을 보존하고, 같은 경로·소유자와 파일 지문을 다시 확인한 뒤 [후속 정리](assets/seat129/google/cleanup.json)를 기록했습니다. 각 판의 임시 작업 경로에는 Docker와 연관된 빈 폴더 2개만 남겼습니다. [VM의 임시 파일](assets/seat129/lesson/summary.json)은 논리 크기 합계 34,841,215,724바이트입니다. 희소 디스크 때문에 실제 반환된 물리 용량과 다릅니다.

## 기록만 대조

저장소 루트에서 실행합니다. 출력 폴더에 보존된 내부 검토본과 현재 소스, 증거가 일치하는지 확인합니다. 새 VM이나 Docker를 기동하지 않습니다. 원본 파일의 확인값은 내부 기록용이며 공급사 서명을 대체하지 않습니다.

```sh
set -eu
proof=docs/testing/assets/seat129
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c ../autograde/docs/testing/assets/seat129/media.sha256)
python3.12 -ISB scripts/build_portal_candidate.py verify \
  --candidate ../output/Autograde-Portal-Review-ac34029ae9c2/candidate \
  --candidate-sha256 9372253394e3043278fa73696fab269bb231196f9c923af7a4bd6fd56a97c2ce
python3.12 -ISB tests/isolated/check_course_release_records.py --media ../output --evidence "$proof"
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py --media ../output --verify "$proof/lesson/update.json"
```

[설치 입력과 ZIP 지문](assets/seat129/build.json)에서 선택한 판을 확인합니다. 두 포털 검토판의 설치 입력 461개 중 서버 파일 10개가 변경됐고 빌드 입력 18개는 같습니다. 기존 설치판의 기록과 전달 목록은 유지했습니다. 이전 기록의 소스 대조에서 변경된 작업 폴더 정리 코드와 시험은 이 판의 지문으로 확인하세요.

## 변경 후 재시험

Python 3.12 QA 환경과 Chrome을 준비합니다. IDE 시험은 로컬 Node.js와 `extensions/vscode`의 잠금 파일에 맞는 개발 의존성이 필요합니다. 이 예시는 검증한 표준판을 사용합니다. 출력은 새 폴더를 지정하세요.

```sh
set -eu
qa=.cache/asgi-acceptance/bin/python
run=$(mktemp -d "$PWD/build/lesson-review.XXXXXXXX")
portal=$(cd ../output/Autograde-Portal-Review-ac34029ae9c2/candidate/portal && pwd -P)
"$qa" -IB tests/isolated/check_course_deadlines.py --output "$run/overview"
"$qa" -IB tests/isolated/check_ide_notice_titles.py \
  --archive "$portal/Autograde-Portal-standard.zip" \
  --sha256 dbc3c664d693c87f0a4fe5b2e1d6f8e3f18b3b006823ec99a05117298e6945d6 --output "$run/ide"
```

실제 웹 채점 시험은 [첫 수업 시험 환경](first-course-release.md)을 준비한 뒤 같은 터미널에서 아래를 실행합니다. 오프라인 npm 캐시와 Nginx, 로컬 Docker 채점기가 필요합니다. 실패나 사용 중 표시가 있으면 다음 판을 시작하기 전에 해당 기록을 살펴보세요.

```sh
set -eu
"$qa" -IB tests/isolated/check_first_release.py --archive "$portal/Autograde-Portal-standard.zip" \
  --sha256 dbc3c664d693c87f0a4fe5b2e1d6f8e3f18b3b006823ec99a05117298e6945d6 --output "$run/standard"
"$qa" -IB tests/isolated/check_first_release.py --archive "$portal/Autograde-Portal-google.zip" \
  --sha256 73e482307fe1d50e9b67c619a33cb732a30718d8811d553739689d94a855fc34 --output "$run/google"
```

기존 `43753621c90a` 설치판의 수업 경로를 변경한 경우에만 [Ubuntu 시험 준비](ubuntu-publication-delivery.md#구현이-바뀐-경우의-재검증)를 마치고 아래를 사용합니다. 새 포털 화면만 바꿨을 때는 VM을 만들 필요가 없습니다.

```sh
python3.12 -ISB tests/isolated/classroom_vm/check_publication_lesson.py \
  --media ../output --node build/station55/node-v26.15.1-linux-arm64.tar.gz \
  --output build/check-lesson-arm64
```
