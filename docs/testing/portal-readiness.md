# 포털 접속 점검과 배포판 재현 시험

아래는 기존 .47 설치와 접속 점검 도구의 기록입니다. [R10.49.48 설치판 시험](portal-classroom.md)에서는 관리자 화면에서 백업 경고와 포털 404를 구분하고 복구 후 다시 점검했습니다.

[기관 담당자 사용 안내](../operations/portal-access.md) · [실습실 ZIP 지문](assets/portal-readiness/field-release.json) · [관리자 화면 예시](assets/portal-readiness/admin-light-1366.png)

## 배포 범위

- 관리자 카드는 이번 서버 소스에 포함됩니다. 기존 R10.49.47 서버 압축 파일과 갱신 ZIP은 변경하지 않았습니다. 관리자는 새 서버 코드를 적용한 뒤 서버·실습실 운영 화면에서 이 카드를 사용할 수 있습니다.
- 독립 도구는 Python 3.12가 설치된 PC에서 바로 동작합니다. R10.49.47 포털의 화면 구조와 세션 정책을 기준으로 검사합니다. 포털 첫 화면과 화면별 JavaScript의 대표 요소를 확인하며 배포물 전체의 해시를 대조하지는 않습니다.
- 전산 담당자가 운영 중인 기관에서 직접 점검할 때는 서버와 실습실 PC의 결과를 구분합니다. 어느 쪽도 실제 로그인, 수업 참여, 수령, 채점까지 입증하지 않습니다.

## 표준판 HTTPS 시험

R10.49.47 표준판 설치 ZIP의 지문을 대조하고 별도 임시 경로에 설치했습니다. 시험 CA, Nginx, Next.js 및 Python 웹·API를 함께 기동했습니다. 상태 확인 경로 네 개가 모두 HTTP 200을 반환하는 상황에서 실습실용 프로그램과 관리자 준비 상태를 대조했습니다. 관리자 카드의 채점 작업자와 백업 상태는 정상으로 고정한 합성 입력을 사용했습니다. 12개 상황의 [기계 판독 결과](assets/portal-readiness/https.json)에 기관 주소나 계정은 포함하지 않았습니다.

| 시험 | 건수 | 확인한 결과 |
| --- | ---: | --- |
| 정상 기동과 설정 복구 | 2 | 화면 6개 항목 정상, 관리자 준비 완료, 프로그램 종료 코드 0 |
| 교수자·학생 포털, 교수자 로그인, CSS의 개별 404 | 4 | 실패한 경로를 구분합니다. HTML을 읽지 못한 화면의 JS와 CSS는 확인 보류로 둡니다. |
| 학생용 JS 주소가 HTML 또는 교수자용 JS를 반환 | 2 | HTTP 200이어도 파일 형식과 화면 불일치를 각각 표시합니다. |
| 학생 로그인 쿠키 유실, 캐시 금지 설정 누락, API 포트 불일치 | 3 | 각 원인에 맞는 조치를 표시합니다. 위 장애 9건은 관리자 확인 필요, 프로그램 종료 코드 2입니다. |
| 인증서 만료까지 약 2시간 | 1 | 포털 화면 정상, 외부 연결 경고, 관리자 확인 필요, 프로그램 종료 코드 2 |

두 화면에서 중복되는 파일은 점검 한 번에 한 번만 받습니다. 연결은 설정된 호스트로 제한하고, 다른 주소로 리디렉션하거나 받은 쿠키를 다음 요청에 사용하지 않습니다. 두 HTML은 각각 512 KiB, 로그인 준비 응답은 각각 64 KiB, 화면 자산은 32개, 하나당 2 MiB, 합계 8 MiB로 제한합니다. 화면 점검 기본 제한은 총 8초입니다. 상태 경로와 채점기 점검에는 별도 시간이 소요됩니다.

## 화면과 소스 검증

| 항목 | 근거와 범위 |
| --- | --- |
| [관리자 화면](assets/portal-readiness/admin-check.json) | 모의 장애 상태를 넣은 Chrome에서 선택 카드 구성 8종, 1366·375·320px, 밝은·어두운 테마, 키보드, JavaScript 비활성, 중복·누락·상태 불일치를 확인했습니다. |
| [실습실 시작 화면](assets/portal-readiness/field-check.json) | 최종 ZIP에서 꺼낸 HTML로 같은 세 화면 폭과 테마를 확인했습니다. 잘못된 주소 62개를 거부했고 모의 클립보드의 성공과 거부, JavaScript 비활성 상태를 확인했습니다. 외부 요청은 없었습니다. Windows 명령은 생성과 인자를 검증했습니다. Windows 실기 실행은 별도입니다. |
| [원본 소스 재빌드](assets/portal-readiness/source-rebuild.json) | 두 판의 서버 아카이브와 wheel 해시가 일치하고 웹이 빌드됩니다. [기준 커밋만으로 진행하는 요청](assets/portal-readiness/source-head-refusal.json)은 차단됐습니다. [재빌드 절차](portal-source-4947.md)를 참고하세요. |

## 재현하기

저장소 루트에서 새 경로를 사용합니다. 화면 시험에는 Chrome과 Playwright가 필요합니다. 실제 서버 시험에는 R10.49.47 표준판 ZIP과 Python·npm 오프라인 캐시, Docker의 고정 채점 이미지, Git, Nginx, 지원하는 Node.js와 Python 3.12를 사용합니다. 전용 시험 장비에서 실행합니다.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
python3.12 -ISB scripts/build_public_check.py --portal-kit --output "$work/Autograde-Portal-Check.zip"
unzip -q "$work/Autograde-Portal-Check.zip" -d "$work/field"
python3.12 -IB tests/isolated/check_portal_access_start.py "$work/field/START.html" "$work/guide"
python3.12 -IB tests/isolated/check_portal_readiness_ui.py "$work/admin"
read -r -p '오프라인 캐시 실제 절대 경로  ' offline
python3.12 -IB tests/isolated/check_portal_public_access.py \
  --operator "$out/Autograde-Portal-Trial/Autograde-Portal-standard.zip" --offline "$offline"
```

실제 Google 동의와 로그인, 학교 방화벽 및 좌석별 네트워크, 외부 프록시를 강제하는 기관, 학생이 사용하는 Windows와 Linux 실기에서의 접속 여부는 별도 확인 대상입니다. 이 시험에서는 운영 서버나 실수강생 기록을 사용하지 않았습니다.
