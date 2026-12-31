# R10.49.60 서버와 채점기 검증

**판정은 내부 평가 가능입니다.** [기관 담당자 안내](../operations/field-release-60.md)와 [역할별 첫 수업 안내](../guide/first-class-60.html)를 함께 제공합니다. 모든 수업·학생 시나리오는 합성 자료로 진행했습니다. 정식 서명, 재배포, 실수업 전환 승인은 없습니다.

## 결과를 확인하는 순서

[Ubuntu 24.04 후속 시험](ubuntu-field-60.md)에서 ARM64 가상 장비의 갱신·복귀와 40명 동시 제출, AMD64 컨테이너의 오프라인 설치를 확인했습니다. [시작 화면 점검](assets/entry60/browser.json)과 [내부 검토용 사본 대조](assets/entry60/internal-copy.json)는 이번 판의 원본 10개 폴더를 기준으로 했습니다. [보고서 마감 처리 수정](student-report-continuity.md)은 이 설치판 이후의 개발 소스에만 있습니다.

| 확인할 질문 | 근거 | 관찰 결과 |
| --- | --- | --- |
| 강의자가 수업을 바꾸거나 학생이 공용 PC에서 자리를 바꾸면 어떻게 되나? | [브라우저 화면과 결과](assets/field-portal60/index.html) · [실행 조건](field-portal-60.md) | Python 1,337건, 웹 555건과 Chrome 9개 시나리오 통과. 이전 탭이 다음 학생의 수업에 보낸 요청 0건 |
| 설치본에서도 복원과 권한 검사가 동작하나? | [설치본과 첫 수업 안내 시험](field-installed-60.md) | 표준판과 Google 연동판에서 각각 235건 통과. 이전 백업으로 최신 데이터를 덮는 작업을 거부하고 최신 사본에서 보고서 이력 대조 |
| 갱신을 취소한 뒤 학생 작업은 남나? | [Apple Silicon에서 설치·복귀](field-mac-60.md) | 두 판에서 새 설치·복원과 .59 → .60 → .59 모두 성공. 복귀 뒤 제출 원본 3개, 최신 60점·이전 최고 100점, 개인 초안과 자료 대조 |
| 같은 설치본을 다시 만들 수 있나? | [원본 지문](assets/field60/ids.json) · [변경 목록](assets/field60/delta.json) · [서버 재검사](assets/field60/summary.json) | 두 차례 만든 서버 원본이 판별로 동일. 설치 6종과 갱신 1종을 대조하고 직전 설치본에서 6종 모두 재구성 |
| 채점기를 포함하면 무엇이 바뀌나? | [통합판 목록](assets/field60/classroom/checked.json) · [정상본과 변경 사본](assets/field60/classroom/inventory.json) | 설치 ZIP 6종 모두 정상 대조. 각 사본에서 운영 도구 1바이트를 바꾸자 6종 모두 거부 |
| 설치 파일을 모두 보관해야 하나? | [한 종류만 생성한 결과](assets/field60/classroom/one-target.json) · [자료 정리 절차](../operations/build-storage.md#서버-설치판과-채점기) | Ubuntu AMD64 표준판만 다시 만들었을 때 164,590,647바이트로 전체 조립 때와 바이트 단위로 일치 |
| 실습실 PC의 접속 설정을 확인할 수 있나? | [모의 좌석 교대](assets/field60/seat/journey.json) · [점검 도구 화면](assets/field60/seat/guide-layout.json) | 로컬 모의 좌석 두 개에서 쿠키 오류를 찾아 설정을 바로잡음. 두 테마와 14개 폭의 672개 화면에서 레이블 잘림 0건 |
| 이전 자료도 여전히 일치하나? | [이전 판별 지문](assets/field60/classroom/prior.json) · [의존성 비교](assets/field60/components-compare.json) | .55~.59의 통합판과 수령 도구를 대조. .59와 .60의 여섯 의존성 ZIP은 동일 |

같은 시나리오를 다른 방식으로 재실행한 경우가 있어 표의 건수를 합산하지 않습니다. 서버 검사 명령의 [483건](assets/field60/summary.json)에는 [갱신·복귀 등 360건](assets/field60/updates.txt)이 포함됩니다. 추가로 [정리·기술 근거 등 241건](assets/field60/all.txt), [기존 도구 호환성 366건](assets/field60/compat.txt), [채점기 통합판 356건](assets/field60/carrier-check.txt)을 확인했습니다.

## 재현과 보존

[시작 화면을 추가한 뒤의 재검사](assets/entry60/server-recheck.json)에서는 10개 폴더와 통합판 검토 자료를 함께 확인하는 회귀시험을 포함해 484건이 통과했습니다. 모든 검사 후 `scratch_removed`가 참이고 재검사 폴더에 JSON 두 개만 남았습니다. 이 검사는 발행한 원본을 기준으로 실행했습니다. 현재 웹 소스와의 대조에서 학생 보고서 관련 파일 세 개가 달라, 발행본 재검사와 개발 소스의 브라우저 시험 결과를 구분합니다.

1. macOS 또는 Ubuntu의 일반 사용자로 [검사 명령](../operations/build-storage.md#서버-설치판과-채점기)을 실행합니다. `--with-history`에는 과거 내부 평가판과 pytest가 필요합니다. 건너뛴 시험이 있으면 검증을 중단합니다.
2. 개발용 원본 보관소에 해당 판의 Server, Portal-Update, Review, Intake, Guide와 직전 판의 Server, Review, Portal-Update가 있어야 합니다. 과거 빌드에 쓰인 `Autograde-Ubuntu-Field-R10.49.50`, `Autograde-Python-R10.49.18/operations/offline`, `Autograde-Portal-Evidence-R10.49.50-corrected`도 필요합니다. 채점기 대조에는 해당 판의 Seats와 `Autograde-Practice-R10.49.55`를 사용합니다.
3. `summary.json`의 `history_passed`, `reconstructed`, `grader_rebuild`, `scratch_removed`를 확인합니다. 채점기 포함판 6종을 저장 없이 조립한 결과는 실제 파일로 생성해 검증했던 원본 977,482,267바이트와 일치했습니다. 이 수치는 쓰지 않은 ZIP의 합계이며 실제 디스크 여유량 증가분과는 다릅니다.
4. 검수 자료는 저장소 루트에서 아래 명령으로 확인합니다.

```bash
(cd docs/testing/assets/field60 && shasum -a 256 -c SHA256SUMS)
(cd docs/testing/assets/provenance60 && shasum -a 256 -c SHA256SUMS)
(cd docs/testing/assets/entry60 && shasum -a 256 -c SHA256SUMS)
(cd docs/testing/assets/classroom-review60 && shasum -a 256 -c SHA256SUMS)
(cd docs/testing/assets/ubuntu-field60 && shasum -a 256 -c SHA256SUMS)
```

## 중간 파일 정리 시험

첫 검사 후 임시 빌드 폴더를 지운 다음 .59의 Mac 서버 ZIP과 .60의 갱신 ZIP을 읽어 두 판의 검사를 다시 실행했습니다. 별도 압축 파일이나 이전 테스트 환경을 복사하지 않았습니다. [다시 실행하는 절차](field-installed-60.md#재현-방법과-현장-확인)를 참고하세요.

- [macOS 검사 52건](assets/field60/cleanup-mac.txt)에는 시험 누락, 결과 기록 실패, 다른 폴더로의 교체, 외부 링크와 읽기 전용 사본 처리도 포함됩니다.
- [Linux 컨테이너 검사 35건](assets/field60/cleanup-linux.txt)은 네트워크와 호스트 파일 공유 없이 일반 사용자로 실행했습니다. macOS 검사 중 정리 기능만 별도로 재확인한 건수입니다.
- 첫 작업에서 정리 직전 측정한 사본과 시험 폴더의 합계는 약 3.61GiB였습니다. 최종 정리 직전과 직후에 측정한 볼륨 여유 공간은 약 2.31GiB 늘었습니다. 공유 블록과 같은 시간에 진행한 다른 작업 때문에 두 수치가 일치하지 않을 수 있습니다. 반복 검사 중 생성됐다가 정리된 모든 파일의 누적량은 집계하지 않았습니다.

## 판정의 한계

- 설치본은 변경사항이 포함된 개발 폴더에서 만들었습니다. 설치 대상으로 선택한 입력 440개를 검사 시작과 종료 시점에 대조했습니다. 포털 별도 시험에서는 실행 중 문서와 배포 스크립트가 바뀌어 전체 저장소 지문이 달라졌고, 포털과 지정한 시험 파일의 지문은 같았습니다.
- [수령 화면](assets/field60/classroom/browser60.json)은 오프라인에서 확인했습니다. 미서명 평가판이므로 기관의 발행자 승인이나 서명 검증이 끝난 상태가 아닙니다. [기술 검토 기록](assets/provenance60/checked.json)의 미결 43건은 외부 전달 전에 확인해야 합니다.
- Mac의 임시 인증서에서는 외부 연결 경고가 나타났습니다. 실물 Ubuntu 장비에서 이번 판 기동, 학교 DNS·TLS, 실제 Google 로그인 및 Classroom 연결, 여러 실습 좌석의 동시 접속은 별도 현장 시험이 필요합니다. [앞선 Ubuntu 시험](ubuntu-x86-59.md)은 .59 대상입니다.
