# Ubuntu 24.04용 IDE 0.5.40 설치와 실제 수업 시험

현재 시험판은 [Ubuntu 0.5.41 검증](ubuntu-seat-0541.md)을 참조하세요. 이 문서는 이전 전달본의 기록입니다.

2026년 12월 28일 · [실습실 설치 안내](../operations/ubuntu-seat-0540.md) · [시작 화면](../guide/ubuntu-seat-0540.html) · [서버 설치판](installed-rubrics.md) · [증빙 지문](assets/seat100/SHA256SUMS)

**Apple Silicon 한 대에서 Ubuntu 24.04.5 x86-64를 에뮬레이션했습니다.** 학생은 격리된 Ubuntu 컨테이너의 실제 Code-OSS 창을 사용했고, 같은 Mac에 설치한 표준판 포털과 Linux ARM64 채점 작업자 2개를 연결했습니다. 학생과 교수자 모두 합성 계정입니다. 기관 내부 평가판으로만 사용하세요.

## 학생이 본 결과

| 순서 | 학생 | 이번 제출 | 이전 최고점 | 확인한 내용 |
| --- | --- | ---: | ---: | --- |
| 1 | A | [60점](assets/seat100/score-1.png) | 없음 | 수령 후 내려받은 시작 파일과 배포 원본 일치 |
| 2 | A | [100점](assets/seat100/score-2.png) | 60점 | 공개 예제 3번의 입력 31에 결과 500 |
| 3 | A | [60점](assets/seat100/score-3.png) | 100점 | 이번 점수가 낮아져도 이전 최고점 유지 |
| 4 | B | [100점](assets/seat100/score-4.png) | 없음 | 같은 좌석에서 새 수령 코드를 요구하고 A의 점수와 파일은 보이지 않음 |
| 5 | A | [100점](assets/seat100/score-5.png) | 100점 | 서버 교체 설치 후 미제출 작업본을 복원해 그대로 제출 |

[실행 기록](assets/seat100/portal.json) · [확장과 설치판 시험](assets/seat100/classroom.json) · [정상 종료와 강제 종료](assets/seat100/rotation.json)

1. 두 합성 학생을 등록하고 수강 허용 명단과 대조했습니다. 교수자의 분반 권한, MFA 등록과 과제 게시를 거친 뒤 매번 학생 포털 API에서 새 코드를 발급했습니다. 코드는 실제 IDE 학습 홈에서 사용했습니다.
2. 공식 제출 5건의 서로 다른 접수번호와 이번 점수, 이전 최고점을 IDE와 학생 포털 API에서 대조했습니다. 교수자 대시보드가 조회하는 데이터에서 학생별 제출 건수와 최신 점수도 확인했습니다. 캡처에는 점수 영역만 포함했습니다.
3. A가 마지막 공식 제출과 다른 코드를 편집하고 편집기 저장 단축키를 누르지 않은 채 서버 저장을 요청했습니다. 버전과 지문을 받은 뒤 시험 실행기가 직접 띄운 해당 창의 프로세스만 중단했습니다. B가 같은 계정의 빈 작업 공간과 초기 파일로 시작했습니다.
4. 4건의 제출이 있는 서버를 중지하고 백업했습니다. 같은 장비의 같은 절대 경로에 서버를 새로 설치하고 작업 저장 이력을 대조한 뒤 복원했습니다. A가 새로 수령해 복원한 별도 폴더의 코드가 강제 종료 직전의 파일과 일치했습니다. 초기 파일도 그대로였습니다. 세 번 모두 종료 후 좌석 경로가 비었습니다.
5. 별도 교대 시험에서 Bash 종료, 중복 실행 차단, 이전 세션의 작업 권한 거부, 내보낸 파일 보존을 확인했습니다. 초기 시험에서는 터미널 종료 확인이 지연됐습니다. 단일 터미널에서 검사와 종료를 연속 실행하고 해당 셸 프로세스 종료와 화면 닫힘을 모두 확인하도록 수정했습니다.

## 점검 범위와 예외

- **설치**는 동봉된 로컬 설치기와 새 일반 사용자 계정으로 진행했습니다. 앱 메뉴 등록과 재점검, 임시 HTTPS 주소의 3/3 응답, 주소 불일치 거부, 잘못 연결된 API의 2/3 표시를 확인했습니다. 이 단계의 상태 응답은 시험용입니다.
- **학습 흐름**은 실제 시험 서버를 사용했습니다. Linux 설치본의 내장 확장으로 자료 1회 수신과 재사용, 구문 오류와 변수명 오류의 위치, 연습 중 서버 요청 0건, 재제출과 전체 학생 CSV·ZIP을 대조했습니다. 이 시험과 실제 편집기 창을 조작한 설치형 서버 시험은 별도입니다.
- **연결**은 외부 네트워크가 없는 학생 컨테이너에서 시험용 표준 입출력으로 학생 API만 중계했습니다. 양쪽은 임시 HTTPS 인증서를 사용합니다. 실물 좌석의 DNS, 외부 인증서, 방화벽과 네트워크 지연은 현장에서 확인해야 합니다.
- **화면 공유**는 시험 서버에서 꺼 두었습니다. IDE의 공유 요청 확인에서 `screen_share_disabled`가 반환됩니다. 이 응답은 영상 공유 요청 조회에 한해 구분합니다. [자동 시험](../../tests/isolated/installed_linux_seat.py)은 다른 4xx·5xx 오류를 통과시키지 않습니다. 교내 영상 공유와 학생 동의 화면은 별도 실습실 시험 대상입니다.
- **회귀시험**은 [Python 123건과 Node 120건](assets/seat100/tests.json)입니다. Mac에서 건너뛴 17건을 이름으로 대조해 Linux에서 모두 실행했습니다. 설치기 전용 15건은 Ubuntu 24.04.5 x86-64, 실제 C·C++ 시스템 컴파일러 2건은 Ubuntu 22.04.5 x86-64에서 통과했습니다. 이 Ubuntu 전달본의 기본 점검 언어는 Python입니다.
- **안내 화면**은 [밝은 데스크톱](assets/seat100/light.png)과 [어두운 모바일](assets/seat100/dark.png)을 포함해 가로 320~1,440픽셀의 [16개 조합](assets/seat100/guide.json)에서 가로 넘침, 오프라인 동작과 내부 이동 64건을 점검했습니다.

## 설치본과 소스 대조

| 항목 | SHA-256 |
| --- | --- |
| 전달용 ZIP | `c796d8fd838665186cf998ac85972a79b56ecfcef9ef11858c04bbd24c7bb12e` |
| 압축 해제 후 내부 SHA256SUMS 파일 | `98bfcfb0cee37ce417ca6d98fd38b38c1259b8a9b4809111d8c252c77082b2b8` |
| IDE tar.gz | `faa37c8a79a7525db48fa1535f0ecaca94f7da07dbf02733f23f8b883efc4fed` |
| 0.5.34 Linux 런타임 기준본 | `2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a` |

[컴파일 기록](assets/seat100/compiled.json) · [포함 파일과 변경 범위](assets/seat100/package.json) · [반복 제작](assets/seat100/rebuild.json) · [전달 폴더](assets/seat100/delivery.json) · [작업 공간 정리](assets/seat100/storage.json)

내장 확장 JavaScript 80개가 [Mac 시험판](mac-seat-0540.md)과 일치했습니다. Code-OSS 1.143.0, Node.js 26.13.0과 Linux 네이티브 모듈은 위 기준본에서 가져왔습니다. 실행기와 확장, Python 파일 지문과 라이선스 고지를 확인하고 CycloneDX 목록을 갱신했습니다. 동일한 기준본과 VSIX에서 두 번 만든 설치 파일 8개의 바이트가 모두 일치했습니다. VSIX 자체의 ZIP 시간은 다시 빌드할 때 달라질 수 있습니다.

## 개발팀 재현 절차

아래 제작 절차는 시험 당시의 **0.5.40 소스와 점검 도구**를 기준으로 합니다. 현재 0.5.41용 소스와 섞으면 입력 대조가 실패할 수 있습니다. 이미 만든 0.5.40을 설치할 때는 보관한 전달 ZIP과 이 문서의 지문을 사용하세요. [Mac 0.5.41 변경 사항](classroom-polling.md)은 이 전달본에 포함되지 않습니다.

일반 계정, Python 3.12, Node.js 26.13.0, 로컬 Nginx, Playwright 및 [기관 설치판의 시험 준비](installed-rubrics.md#재현과-자동-정리)가 필요합니다. 학생용 Docker 이미지는 [X11 시험용 Dockerfile](../../scripts/ide/check-linux-workbench.Dockerfile)로 준비합니다. 사용자 네임스페이스를 허용하는 [격리 시험 전용 프로필](../../scripts/ide/check-linux-workbench-container.py)은 이 실행에서만 사용합니다. Docker 데몬이나 학교 PC의 보안 정책을 변경하지 않습니다.

아래 예제는 검증 당시의 로컬 이미지 ID를 사용합니다. 개발 장비에 준비한 입력의 경로로 바꿉니다. 한국어 글꼴이 있는 시험 이미지는 `--linux-test-font`를 생략할 수 있습니다. 시험에 사용한 Noto Sans CJK KR Regular 파일은 전달 ZIP에 포함하지 않습니다.

```sh
set -eu
umask 077
kit=/path/to/Autograde-Ubuntu-0.5.40-faa37c8a
media=/path/to/Autograde-Portal-Python-d4ee4e6a1a4d
cache=/path/to/airgap/standard
profile=/path/to/x11-qa.json
font=/path/to/NotoSansCJKkr-Regular.otf
guest='sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9'
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
pin='98bfcfb0cee37ce417ca6d98fd38b38c1259b8a9b4809111d8c252c77082b2b8'
parent=$(mktemp -d /private/tmp/agubuntu.XXXXXXXX)
printf '%s\n' "$parent"
python3.12 -IB scripts/ide/check-python-linux-trial.py \
  --kit "$kit" --sha256 "$pin" --ubuntu-image "$guest" --qa-namespace-profile "$profile" \
  --image "$image" --output "$parent/classroom.json"
for mode in normal interrupted; do
  set -- --rotation
  if [ "$mode" = interrupted ]; then set -- --rotation --interrupt-first; fi
  python3.12 -IB scripts/ide/check-linux-workbench-container.py \
    "$kit/Autograde-IDE-0.5.40-linux-x64.tar.gz" \
    --sha256 'faa37c8a79a7525db48fa1535f0ecaca94f7da07dbf02733f23f8b883efc4fed' \
    --image "$guest" --qa-namespace-profile "$profile" "$@"
done
python3.12 -IB tests/isolated/check_rubric_installation.py \
  --operator standard --archive "$media/Autograde-Portal-standard.zip" \
  --sha256 c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af \
  --offline "$cache" --image "$image" --linux-kit "$kit" --linux-sha256 "$pin" \
  --ubuntu-image "$guest" --qa-namespace-profile "$profile" --linux-test-font "$font" \
  --output "$parent/run"
python3.12 -IB scripts/ide/collect_linux_seat.py --kit "$kit" --pin "$pin" \
  --classroom "$parent/classroom.json" --gui "$parent/run/summary.json" --output "$parent/delivery"
```

새 시험판을 제작할 때는 [설치판 생성기](../../scripts/ide/package_linux_seat.py)에 `--base`로 위 기준본을, `--vsix`와 `--vsix-sha256`으로 대조한 확장과 지문을, `--output`으로 아직 없는 새 경로를 지정합니다. 기준본이나 확장 내용이 바뀌면 허용된 변경 범위와 내장 Python 지문을 새로 검토해야 합니다. 시험을 통과한 학생용 파일만 [전달 폴더 생성기](../../scripts/ide/collect_linux_seat.py)로 모읍니다.

### 남은 승인

이 시험에 실제 학생 계정, 운영 서버, 물리 장비 두 대나 Wayland를 사용하지 않았습니다. 기관 배포 전에는 실물 장비 교대, 별도 서버로의 복원, 배포 서명, 라이선스 검토와 기관 승인이 필요합니다. 기존 릴리스와 자동 업데이트 채널은 바꾸지 않았습니다.
