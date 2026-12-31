# R10.49.53 기관 시험 결과

[설치·점검과 복귀](../operations/server-53.md) · [역할별 첫 수업 안내](../guide/first-class.html) · [통합 판정](assets/access53/acceptance.json) · [검사 프로그램](../../tests/isolated/check_access_release.py) · [기록 지문](assets/access53/SHA256SUMS)

2026년 12월 27일에 합성 계정과 모의 수업을 사용했다. **신규 설치 4건과 갱신·복귀 4건이 통과했다.** 실제 고객 환경의 인수와 재배포 승인은 진행하지 않았다. 기종별 설치본에 포함된 서버와 별도로 만든 프로그램 갱신 ZIP을 대조했다.

## 포털에서 확인한 동작

발행 파일에 대한 [추가 출처 검토 결과](server-sources.md)와, 발행 이후 소스의 [짧은 화면·긴 수업명 수정 전후 비교](portal-menu-fit.html)는 아래 설치 시험과 구분한다.

- [비교 화면](portal-section-menu.html#access)에서 권한을 확인하는 중에도 상단 분반 영역과 수업 메뉴의 자리를 유지한다. 권한 확인이 끝나기 전에는 이전 사용자 링크와 분반 정보를 표시하지 않는다. 과제나 제출을 선택해도 동일 권한·분반에서 메뉴 위치가 유지된다.
- Apple Silicon Mac의 Chrome에서 설치 및 갱신한 두 판을 각각 확인했다. 320·375·768·1100·1101·1366px에서 회차별 6개 화면과 36개 배치를 확인했다. 제출·채점 현황과 실습 교실에서는 지연 후 성공 및 403 응답을 회차별 24번 확인했다. 총 **96번의 전환에서 제목과 본문 시작점의 최대 이동량은 0px**였다. 403은 재현을 위해 응답을 모의했다. [표준판 신규 설치 기록](assets/access53/mac-new/standard.json) · [Google 연동판 갱신 기록](assets/access53/mac-update/google.json)
- [첫 수업 안내 시험](assets/access53/handbook/report.json)은 오프라인 Chrome에서 역할 3종, 너비 6종, 두 테마로 수행했다. 역할을 바꿔도 상단 메뉴 좌표는 같았다. 16종의 부적합한 주소를 거부하고 이전 주소를 제거했다. 외부 요청이나 저장된 주소는 없었다. 저장한 HTML에는 선택한 역할과 수동으로 여는 링크만 있고 스크립트가 없다. 적용한 예시 주소에서 역할별 안내와 인쇄 미리보기는 각 A4 한 쪽이었다. [교수자 화면](assets/access53/handbook/teacher.png) · [학생 휴대폰 화면](assets/access53/handbook/student.png)
- [설치 파일 선택](assets/access53/picker/report.json), [6종의 설정 화면](assets/access53/ui/report.json), [갱신·복귀 안내](assets/access53/update-ui/guide.json)도 설치 대상과 파일 지문, 조건 변경 후 선택 초기화, 안내 명령의 복사와 실패 동작을 각 화면에서 확인했다.

## 실행 환경과 경계

| 환경 | 작업 | 표준판 | Google 연동판 |
| --- | --- | --- | --- |
| Apple Silicon Mac | 외부 ZIP 해제, 신규 설치, 수업, 같은 경로의 새 설치에 복원 | [187.2초](assets/access53/mac-new/standard.json) | [164.2초](assets/access53/mac-new/google.json) |
| Apple Silicon Mac | .52 → .53 → .52, 중단과 CSS 누락 복구 | [163.9초](assets/access53/mac-update/standard.json) | [205.8초](assets/access53/mac-update/google.json) |
| Ubuntu 24.04.5 ARM64 VM | 신규 설치, 수업, 새 설치에 복원 | [304.4초](assets/access53/ubuntu-new/standard.json) | [273.4초](assets/access53/ubuntu-new/google.json) |
| Ubuntu 24.04.5 ARM64 VM | .52 → .53 → .52, 수업 및 기록 확인 | [165.1초](assets/access53/ubuntu-update/standard.json) | [179.6초](assets/access53/ubuntu-update/google.json) |

시간은 전체 모의 절차의 단일 관측값이다. [신규 VM](assets/access53/ubuntu-new/vm.txt)과 [갱신 VM](assets/access53/ubuntu-update/vm.txt)에서는 HTTPS와 API로 확인했고 브라우저·강제 중단 시험은 Mac에서 수행했다. 외부 접속 점검에는 시험용 단기 인증서 경고가 있었으며 기관 외부에서의 실제 접근은 검증하지 않았다.

별도로 Ubuntu 24.04 [AMD64](assets/access53/compact-linux/amd64.json)와 [ARM64](assets/access53/compact-linux/arm64.json) 컨테이너에서 두 판 모두 설치, Next.js 빌드, 네이티브 모듈 로드와 메뉴 CSS 검사를 통과했다. 빈 이미지에 OS 패키지를 준비할 때만 APT 통신을 허용했다. 실제 설치는 네트워크 없이 표준판 13,811개, Google 연동판 14,179개 파일을 확인했다. AMD64는 8건의 전체 수업 실행 집계에서 제외했다. Windows용 IDE와 실제 Google 로그인·Classroom 권한은 이번 포털 시험 범위에 포함하지 않았다.

## 수업 자료와 복구

1. 로그인과 MFA, 수강 등록, 수령, 60점과 100점 답안의 공식 접수, 자료와 개인 성적표를 확인했다. 복원·갱신 후 한 번 더 제출해 **이번 60점 / 이전 최고 100점**을 확인했다. 접수 3개의 제출 원문, CSV·ZIP, 비공개 자료, 임시 코드와 이력도 대조했다.
2. 새 설치에서는 같은 판의 원본을 사용해 교체·복원했다. 잘못된 백업 지문과 확인값, 같은 대상에 대한 두 번째 복원을 거부했다. 갱신에서는 새 제출 이후 낡은 백업의 사용을 거부하고 별도 백업을 거쳐 프로그램만 복귀했다. 스키마는 28로 유지됐다. Mac 표준판은 .52 의존성 캐시, Google 연동판은 .53 캐시를 사용했다.
3. [운영 점검](assets/access53/operator/report.json)에서 API 프록시 경로가 잘못된 경우 내부 8/8, HTTPS 7/8로 나왔다. CSS가 빠지면 내부 8/8, HTTPS 6/8이었다. 복구 후 두 범위 모두 8/8이었다.
4. 별도의 [표준판 실서버 전환 시험](assets/access53/operator-switch/standard.json)에서 원본 입력 설정과 해당 판의 운영 도구·내부 ZIP으로 .53 갱신 후와 .52 복귀 후 각각 내부 8개, HTTPS 8개가 정상이다. .53 도구에 .52 ZIP을 주면 `integrity`로 중단했다. 설치 시 생성된 `deployment.json`을 입력한 첫 시도는 `configuration`으로 거부돼 원본 `classroom.json`을 사용하도록 시험을 수정했다.

## 구성 명세와 인계

- [소스 재현](assets/access53/reproduced.json)에서 설치에 쓰이는 현재 파일 430개를 비교했다. .52에서 바뀐 화면 파일 3개와 추가한 테스트 1개를 확인했다. 두 판의 서버 압축 파일이 각각 재생성 결과와 일치했다. 두 판을 합쳐 내부 문서 링크 65개도 확인했다. Python wheel은 동일하므로 판별에는 웹 파일을 포함한 설치 명세 지문이 필요하다.
- [통합 설치본 6종](assets/access53/delivery-checked.json), [내부 ZIP 목록](assets/compact53/SHA256SUMS), [갱신 ZIP과 서버 원본](assets/access53/acceptance.json)의 파일 지문을 대조했다. [수령 도구 구성](assets/access53/intake-final/check/reproduced.json)과 [서명 검사 화면](assets/access53/intake-final/check/browser53/report.json), [Mac CLI](assets/access53/intake-final/check/cli53.json), Ubuntu [AMD64](assets/access53/intake-final/check/ubuntu/amd64.json)와 [ARM64](assets/access53/intake-final/check/ubuntu/arm64.json)도 확인했다. 임시 시험 키로 원본·변조·판 불일치를 구분했다. 발행사의 실제 서명을 발급하지 않았다.
- [재구성 도구](../../scripts/portal_compact/reassemble.py)는 지문이 일치한 .52 내부 ZIP에서 의존성만 읽고 갱신 ZIP에서 해당 판의 서버를 읽는다. 원래의 ZIP 구성을 복원해 .53 전체 파일의 SHA-256을 대조한다. Mac에서 여섯 종, Ubuntu 두 아키텍처에서 해당 기종 표준판이 일치했다. 출력 폴더 재사용은 거부한다. 설치 프로그램이나 수업 DB는 실행·변경하지 않는다. [대조 결과](assets/access53/intake-final/check/review.json)
- `Autograde-Review-R10.49.53.zip` SHA-256은 `8e88df6be88b74eab7978f33bb6553d88d46c2c6a6c36e3b42e63f3bbcd2329c`다. [구성 자료](assets/access53/sbom-check.json)에 포함된 7개 명세는 [CycloneDX 1.6 형식 검사](assets/access53/schema.json)를 통과했다. [검토 화면](assets/access53/review-ui/summary.json)이 잘못된 기록 9종을 거부했다.
- **출시 전 남은 조건**은 고지 원문 6건, 버전 8건, 소스·적용 범위 24건, ARM64 추가 대조 5건의 검토와 독립된 발행자 지문 전달·실서명, 고객 장비와 계정의 인수 시험이다. 구성 명세는 부분 집계 상태다. 이 자료를 외부 재배포 승인으로 사용할 수 없다.

## 다시 검사하기

저장소 루트에서 Python 3.12를 사용한다. `../output`이 원본 배포 폴더이며 포털 재현에는 두 판의 Compact 세트, 이전 고지 자료와 동일한 빌드 환경이 필요하다. 설치본 ZIP과 서명키는 저장소에 넣지 않는다. 출력에는 새 디렉터리와 파일을 지정한다.

```bash
media="$(cd ../output && pwd)"
receipts="$PWD/docs/testing/assets/access53"
work="$(mktemp -d)"
python3.12 -ISB tests/isolated/check_access_release.py \
  --server "$media/Autograde-Server-R10.49.53" \
  --update "$media/Autograde-Portal-Update-R10.49.53" \
  --evidence "$receipts" --output "$work/acceptance.json"
cmp "$work/acceptance.json" "$receipts/acceptance.json"
python3.12 -ISB scripts/build_portal_intake.py prepare --release 53 --check \
  --media "$media" --output "$media/Autograde-Intake-R10.49.53"
python3.12 -ISB scripts/build_portal_components.py --release 53 --check \
  --media "$media" --output "$media/Autograde-Review-R10.49.53"
python3.12 -ISB tests/isolated/reproduce_menu_release.py --release 53 --checkout \
  --previous "$media/Autograde-Compact-R10.49.52" --kits "$media/Autograde-Compact-R10.49.53"
```

위의 집계 검사는 기존 실행 결과와 원본 지문을 대조한다. 실제 서버를 새로 띄우려면 아래 시험을 하나씩 실행한다. [신규 설치 시험](../../tests/isolated/check_setup_first_class.py), [갱신·복귀 시험](../../tests/isolated/check_operations_switch.py), [운영 점검](../../tests/isolated/check_live_operator.py)은 설치에 필요한 도구, 로컬 채점 이미지와 전용 포트를 사용한다. Chrome과 Playwright는 별도로 설치한 시험 환경의 Python에서 사용한다.

```bash
python3.12 -IB tests/isolated/check_portal_handbook.py --output "$work/guide"
python3.12 -IB tests/isolated/check_operations_switch.py --release 53 --edition standard \
  --media "$media" --update "$media/Autograde-Portal-Update-R10.49.53/Autograde-Portal-Update-R10.49.53.zip" \
  --sha256 6bbfbab22bc9372856997e8a7dfb5d37ab9ed4912fad5d236b3fd3c4be1526e7 \
  --operator-status > "$work/operator-switch.json"
```

[관련 회귀 시험 목록](assets/access53/tests.txt)과 [회귀 검사 결과](assets/access53/regression.json)에는 해당 범위만 집계했다. 전체 저장소나 외부 기관 환경의 검사 결과로 확대하지 않는다.
