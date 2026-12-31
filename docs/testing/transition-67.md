# 갱신한 .61 서버의 교체 설치와 자료 수령 시험

[교체 설치 안내](../operations/ide-recovery-61.md) · [갱신과 복귀](../operations/ide-update-61.md) · [검증 기록 지문](assets/transition-67/SHA256SUMS)

## 복원 가능 범위

같은 Apple Silicon Mac에서 원래 설치 폴더 전체를 격리한 다음 같은 절대 경로에 새 서버를 설치했습니다. 합성 수업만 사용했습니다. 두 판 모두 원래 기관 설정을 유지했습니다.

| 항목 | [표준판](assets/transition-67/mac-standard.json) | [Google 연동판](assets/transition-67/mac-google.json) |
| --- | --- | --- |
| 신규 설치에 쓴 파일 | .61 통합 설치본 | .60 내부 ZIP, .61 갱신 ZIP, .61 수령 도구에서 재구성 |
| 갱신 전 백업과 이전 운영 도구 | 두 항목 모두 거부 | 두 항목 모두 거부 |
| 갱신 후 백업 → 연습 → 복원 → 새 백업과 연습 | 통과 | 통과 |
| 복원 시 공식 접수·채점·공개 | 각 2건 | 각 2건 |
| IDE 코드 저장본·배포 중인 확장 | 2개·1개 | 2개·1개 |
| 학생 재제출까지 점수 순서 | 60 → 100 → 60 | 60 → 100 → 60 |
| 복원 이후 최신 점수·이전 최고점 | 60점·100점 | 60점·100점 |
| 이 장비의 전체 시험 시간 | 161.0초 | 173.2초 |

- 갱신 전 `prepare`로 만든 .60 백업과 갱신 뒤 `backup`으로 만든 .61 백업을 분리했습니다. 새 설치에는 .61 백업의 `backup_sha256`과 중지한 최신 원본 사본을 사용했습니다. 원본 전체 유실에 대비한 복구 기능은 검증하지 않았습니다.
- 잘못된 지문·잘못된 백업 ID로 복원이 거부될 때 새 서버의 데이터가 여전히 비어 있음을 확인했습니다. 복원한 서버에 두 번째 복원을 시도했을 때도 거부됐습니다.
- 복원 직후 이전 IDE 세션의 무효화와 재로그인, 관리자 MFA, 교수자와 관리자의 접근 범위, 학생별 자료, 콘텐츠 Git 버전, 성적과 제출 기록을 확인했습니다.
- [회귀시험 156건](assets/transition-67/unit.json), [수령·설치판 시험 68건](assets/transition-67/receiving.json), [출처·회신 시험 203건](assets/transition-67/review-tests.json)이 누락 없이 통과했습니다.

## 파일 수령과 재구성

[수령 도구](assets/transition-67/intake.json)의 ZIP 크기는 6,342,238바이트입니다. 이미 .60 내부 ZIP을 가진 기관에는 갱신 ZIP 21,075,446바이트와 수령 도구가 필요합니다. 운영체제·CPU·계정 방식이 같아야 합니다. 처음 설치할 때는 통합 설치본을 사용합니다.

- [실제 ZIP을 사용한 명령행 시험](assets/transition-67/cli.json)에서 7개 파일 각각의 수령·복사·재검사와 같은 크기의 파일 변경 거부를 확인했습니다. 두 계정 방식과 세 장비 조합의 내부 ZIP 6개를 차례로 재구성해 현재 발행본과 대조했습니다.
- [오프라인 Chrome 검증](assets/transition-67/receiver-ui.json)은 320·375·768·1024·1366px에서 밝은 테마와 어두운 테마로 진행했습니다. 파일명과 용량 오류, 다른 계정 방식 선택, 이전 판 서명 등 11가지 오류를 거부했습니다. [휴대폰](assets/transition-67/verify-320.png) · [PC](assets/transition-67/verify-1366.png)
- 발행자 역할에는 일회성 시험 키를 사용했습니다. 기관이 신뢰한 발행자 서명은 아직 없습니다. [기존 .60 수령 도구](assets/transition-67/intake60.json)의 재현성도 확인했습니다.

## 출처 검토

[두 판의 실제 배포 파일 14개](assets/transition-67/delta.json)와 [의존성 비교](assets/transition-67/dependencies.json)에서 기종별 외부 패키지 묶음과 잠금 파일은 일치했습니다. 자체 서버 프로그램은 22개 변경, 4개 추가였으며 삭제는 없었습니다. 이 비교 시점에는 새 판의 검토 수를 미산정으로 두었습니다. 이후 [구성 자료](assets/transition-67/review.json)를 별도로 작성하고 [출처 자료](assets/transition-67/sources.json)의 대상과 원문을 확인했습니다.

**공급자 회신 검토가 필요한 항목은 43건입니다.** [접수 현황](assets/transition-67/status.txt)은 검증된 회신 0개인 초기 상태입니다. 패키지 96개, 요청서 초안 43건과 [원문 대조 기록](assets/transition-67/audit.json)을 포함합니다. [화면 시험](assets/transition-67/sources-ui.json)은 실제 원본과 별도 합성 회신을 사용해 폭 15종에서 메뉴 유지, 필터 복원, 변경 파일 표시와 링크를 확인했습니다. [변경 내역 화면](assets/transition-67/first-party.png)

배포 자료 폴더의 `Autograde-Sources-R10.49.61/START.html`에서 **검토 항목**을 열어 자체 서버 항목 `component-0261`부터 확인합니다. [출처 검증 환경](../../scripts/portal_followup/requirements.txt)을 갖춘 PC에서 별도로 전달받은 지문과 일치하는 경우 다음 절차로 원본을 대조합니다. 요청서는 발송하지 않았습니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.61"
python3.12 -IB scripts/build_portal_sources.py audit --release 61 \
  --media "$media" --kit "$kit/Autograde-Sources-R10.49.61.zip" --unpacked "$kit" \
  --sha256 f7fada014c3ee57206bbda101064c7f587158d744dc874220e66ce3e7b40f2fc
python3.12 -ISB scripts/portal_followup/responses.py status --index "$kit/index.json" \
  --index-sha256 981c4068e963757a1ff46d094be79e73b6cbbeab74967dcc2fff4ae5a72b4ac6
```

## Mac 재현 명령

[복원 시험 환경](ide-recovery-61.md#재현-방법)과 .60 설치본, .61 갱신본을 준비합니다. 표준판은 .61 설치본도 사용합니다. Google 연동판은 이번 수령 도구만 사용해 .61 설치 파일을 재구성합니다. 실제 Google 인증이나 다른 물리 장비, Ubuntu의 실행은 시험하지 않았습니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
run="$(mktemp -d /private/tmp/ag-transition.XXXXXXXX)"
python3.12 -IB tests/isolated/check_mac_ide_recovery.py --media "$media" \
  --upgrade-first --edition standard --output "$run/standard"
python3.12 -IB tests/isolated/check_mac_ide_recovery.py --media "$media" \
  --upgrade-first --edition google --output "$run/google" \
  --receiver "$media/Autograde-Intake-R10.49.61/Autograde-Intake-R10.49.61.zip"
```

[정리 기록](assets/transition-67/storage.json)에 포함된 임시 파일은 여러 실행을 합쳐 약 5.28GiB입니다. 최종 정리 단계 전후의 실제 디스크 여유량은 약 0.89GiB 증가했습니다. 앞 단계에서 자동 정리된 파일까지 합한 누적량과 차이가 있습니다. 실제 자료, 기존 배포 원본, 개발 캐시는 일괄 삭제하지 않았습니다.
