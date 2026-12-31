# R10.49.52 포털 갱신과 이전 프로그램 복귀 시험

[운영 절차](../operations/portal-menu-update.md) · [메뉴 위치 비교](portal-section-menu.html) · [신규 설치 시험](server-delivery.md) · [검증 기록 지문](assets/update52/SHA256SUMS)

2026년 12월 27일 한국 시간 기준. 초기 상태는 **모의 수업과 제출 2건을 보유한 R10.49.51**이다. 같은 판의 .52로 갱신하고 학생이 다시 제출한 뒤, 수업 DB는 유지한 채 프로그램을 .51로 되돌리는 절차를 검증했다. 포털과 채점 API는 각 시험 장비의 임시 HTTPS 주소를 사용했다.

## 결과를 확인할 위치

| 시험 환경 | 표준판 | Google 연동판 | 직접 확인한 범위 |
| --- | --- | --- | --- |
| Apple Silicon Mac, Python 3.12.7, Node.js 26.13.0 | [실행 기록](assets/update52/mac/standard.json) | [실행 기록](assets/update52/mac/google.json) | Chrome 화면, 프로세스 중단과 Next.js CSS 누락 후 복구, 채점·복귀 |
| Ubuntu 24.04.5 ARM64 VM, Python 3.12.3, Node.js 26.15.1 | [실행 기록](assets/update52/ubuntu/standard.json) | [실행 기록](assets/update52/ubuntu/google.json) | 외부망 없는 게스트에서 HTTP 응답·메뉴, 채점·복귀. [입력 지문](assets/update52/ubuntu/staged.sha256)과 [실행 요약](assets/update52/ubuntu/vm.txt) |

네 조합 모두 Nginx, Next.js, Python 서버, SQLite와 Docker 채점기를 실행했다. 각 시험에서 내부 서비스 8개와 HTTPS 8개 경로를 기동 때마다 확인했다. 운영 점검의 외부 접속 경고는 시험용 포털·API 인증서 2개의 남은 시간이 24시간 미만이기 때문이다. 다른 여섯 항목은 정상이어야 통과한다.

### 교수자·학생 화면

Mac에서 각 설치판의 [브라우저 시험](../../tests/isolated/check_installed_menu.py)은 1366, 1101, 1100, 768, 375, 320px에서 각각 6개 화면을 열었다. 어두운 테마와 강제 색상도 일부 너비에 적용했다. 한 설치판에서 확인한 36개 배치는 다음과 같다.

| 동선 | 통과 기준 |
| --- | --- |
| 수업 개요 → 과제 관리 → 제출·채점 현황 | 상단 링크와 분반 선택 위치, 왼쪽 15개 업무의 순서·버튼 경계·글자 시작점이 같다. 각 행은 44px이다. |
| 1100px 이하 수업 메뉴 | Enter로 열고 Escape로 닫으면 펼침 버튼으로 초점이 돌아온다. |
| 실습 과제 → 학습 자료 → 내 점수 | 학생 상단과 수업 탭의 좌표가 유지된다. 내 점수와 교수자 결과에서 최신 60점과 이전 최고 100점이 구분된다. |

갱신 설치 시험은 모의 분반 한 개를 사용했다. 운영·보관 분반을 오가는 경우는 [별도 분반 전환 시험](portal-navigation.md)에서 확인했다. 첫 Mac 실행에서는 재제출과 로그아웃을 마친 뒤 만료된 학생 인증을 재사용해 탭이 보이지 않았다. 시험 코드가 새로 로그인하고 인증 상태를 확인한 뒤 브라우저를 여는 방식으로 고쳤다. 서버 인증 정책과 메뉴 표시 조건은 유지했다.

### 보존과 복구

- .51에서 60점과 100점, .52에서 60점을 받은 뒤 .51로 복귀했다. 제출 원본 3건, 최신·최고점 기준의 CSV와 ZIP, 개인별 자료와 다운로드 기록, 임시 코드, 콘텐츠 커밋, 관리자와 교수자의 MFA를 대조했다.
- 전환 직전과 직후에 수업·교수자 DB와 배포 설정, Nginx 구성, Google판의 로컬 인증 설정이 같았다. SQLite 스키마는 28이다. 양방향 모두 오래된 백업을 거부하고 최신 사본을 두 번씩 대조했다.
- 수업 폴더 안의 `.autograde-platform-student.lock`은 실제 잠금과 이름만 비슷한 합성 자료다. 갱신 전, 갱신 후, 재제출 후, 프로그램 복귀 후의 백업에 동일한 경로와 바이트가 정확히 한 번씩 포함됐다. .50에서 필요했던 파일 이름에 따른 복귀 제한을 .51로 돌아가는 경우에는 적용하지 않는다. 외부 링크와 하드링크 거부는 유지했다.
- Mac에서는 프로그램 교체 중 프로세스를 종료하고 배포할 CSS를 누락시켰다. 별도의 [전환 시험](../../tests/unit/test_ops_transaction_recovery.py)은 실제 임시 DB와 파일, 대체한 빌드·서비스·백업으로 양방향 복구 중 재중단까지 다뤘다. 물리적인 전원 차단은 시험하지 않았다.

## 검증 및 재생성

[선정 회귀 시험 641건](assets/update52/regression.txt)에 전환 시험 102건이 포함된다. 아래 명령은 저장소 루트와 Bash, Python 3.12 시험 환경, 원본 시험 매체를 전제로 한다. 전체 매체가 없는 경우 건너뛴 시험 수를 확인해야 한다.

```bash
python3.12 -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_{portal_ops_update,ops_transaction_recovery,portal_ops_guide,fast_update_recovery,portal_ux_update,portal_classroom_release,upgrade_release,upgrade_backup,portal_update,portal_ux_release,portal_lab_release,operations_readiness,backup_health,backup_tree_completeness,operations_vm_round_trip,operations_vm_replacement,menu_release,portal_menu_guide}.py \
  tests/integration/test_operations_readiness_http.py
```

[생성 기록](assets/update52/packaging.json)의 갱신 ZIP을 두 원본 서버 압축 파일에서 만들었다. [생성 도구](../../scripts/build_operations_update.py)로 macos-arm64, ubuntu-arm64, ubuntu-amd64의 Compact 설치본에서도 각각 재생성해 동일한 결과를 얻었다. 이전 .51 갱신 ZIP도 기존 지문과 일치했다. 아래 예시는 **두 계정 방식의 원본을 보관한 제작자**가 사용한다.

```bash
media="$(cd ../output && pwd -P)"
work="$(mktemp -d)"
update="$work/Autograde-Portal-Update-R10.49.52.zip"
digest=89c074ac1d3b053b6ea959ee3c7c7c5f537ed50f1c8e88e57b591cb71b964242
python3.12 -ISB scripts/build_operations_update.py --release 52 \
  --compact "$media/Autograde-Compact-R10.49.52" --target macos-arm64 --output "$update"
python3.12 -IB tests/isolated/check_operations_guide.py "$update" "$work/guide"
python3.12 -IB tests/isolated/check_portal_review.py
```

[안내서 시험](assets/update52/guide.json)은 7개 너비에서 밝은·어두운 테마와 JavaScript 켬·끔을 조합했다. 외부 요청은 없었고 복사 성공·거부를 모의 처리했다. 확인서 인쇄 결과는 한 쪽이다. [오프라인 준비](assets/update52/offline.json)에서 Mac 표준판 통합 ZIP의 캐시, 명령 14개 구문과 내부 파일 11개를 확인했다. [화면 비교 페이지 시험](assets/update52/review.txt)은 별도다.

| 화면 | 데스크톱 | 모바일 |
| --- | --- | --- |
| 갱신 준비 | [1366px](assets/update52/start-1366.png) | [375px](assets/update52/start-375.png) |
| 이전 판 복귀 | [1366px](assets/update52/return-1366.png) | [375px](assets/update52/return-375.png) |
| 교수자 확인서 | [1366px](assets/update52/handoff-1366.png) | [375px](assets/update52/handoff-375.png) |

Mac 시험에는 .51과 .52 Compact 설치본, 로컬 채점 이미지와 Docker, Nginx와 Chrome이 필요하다. 아래 명령은 별도 시험 장비에서 한 판씩 실행한다.

```bash
for edition in standard google
do
  python3.12 -IB tests/isolated/check_operations_switch.py --release 52 \
    --media "$media" --update "$update" --sha256 "$digest" \
    --edition "$edition" --interruptions || break
done
```

Ubuntu는 [VM 실행기](../../tests/isolated/classroom_vm/fast_update.py)의 `portal52-upgrade`를 사용한다. 마지막 인수는 .51의 두 Compact 원본에서 꺼낸 서버 파일을 `standard.tar.gz`와 `google.tar.gz`로 보관한 폴더다. 서버는 .51과 .52를 사용하며 오프라인 QA 의존성과 채점기는 .46 실습실 묶음에서 가져온다. Mac은 .52 설치 매체의 의존성 캐시를 썼다.

**출하 전 남은 범위**는 Ubuntu x86-64 실장비에서의 갱신과 복귀, 실제 교내망과 다른 PC, 외부 Google 인증, 저작물 재배포 검토 43건 및 발행자 서명·현장 승인이다. [출하 기준](../operations/commercial-readiness.md)을 참조한다.
