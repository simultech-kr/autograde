# 장비 반납 전 최종 백업으로 수업 복원하기 · R10.49.62

**판정**　표준판과 Google 연동판 모두 같은 Apple Silicon Mac에서 합성 수업을 복원하고 재제출까지 확인했습니다. 다른 장비로의 이전, Ubuntu에서 이 도구를 이용한 전체 복원, Google 실계정 인증은 아직 확인하지 않았습니다. 실제 학생 자료나 운영 서버에는 사용하지 마세요.

[담당자 절차](../operations/final-backup-62.md) · [교체 설치 준비](../operations/receipt-replacement-62.md) · [확인표 미리보기](assets/recovery78/checklist-1366-light.png) · [검증 기록 지문](assets/recovery78/SHA256SUMS)

## 원본을 언제까지 읽을 수 있나요?

| 조건 | 진행 방법 |
| --- | --- |
| 복원 시점까지 중지한 최신 자료 전체를 확보할 수 있음 | [교체 안내서 5절](../operations/receipt-replacement-62.md)에서 백업과 최신 자료를 직접 비교합니다. |
| 반납 전에 원본을 중지하고 기록을 발급할 수 있음 | [최종 백업 절차](../operations/final-backup-62.md)를 사용합니다. 쓰기를 중단한 뒤 원본과 백업을 대조해 발급한 두 파일과 별도로 관리한 최신 대장이 필요합니다. |
| 백업만 남음, 발급 뒤 변경됐거나 변경 여부를 알 수 없음 | **복원을 중단합니다.** 기록을 발급한 뒤 원본을 다시 시작했다면 백업과 기록을 새로 준비합니다. |

원본을 읽을 수 있는 동안 발급하는 `proof.json`은 백업을, `closures.json`은 수업 보관·파기 이력을 확인하는 데 사용합니다. 두 파일과 백업은 접근을 제한해 보관합니다. 독립 대장에는 해당 백업 ID와 두 지문, 중지·검토 이력을 남깁니다. 기록을 복제하거나 건수만 대조해서는 발급 이후의 제출과 권한 변경을 알 수 없습니다.

## 실제로 확인한 흐름

| 지점 | 확인 결과 |
| --- | --- |
| 설치·갱신 | .61 설치 → .62 갱신 → 제출 두 건 채점·공개 → 중지 → 최종 백업과 기록 발급 |
| 복사·대조 | 백업과 두 기록을 다른 위치에 복사했습니다. 원본 설치에 대한 읽기 권한을 차단한 상태에서 사본과 대장의 일치를 확인했습니다. |
| 복원 연습 | 같은 절대 경로에 빈 .62를 설치했습니다. 원본을 직접 비교하지 않았으므로 `latest_data_compared=false`, `access_review_required=true`를 확인했습니다. |
| 실제 복원 | 합성 확인값을 입력해 복원했습니다. 이전 IDE 세션은 거부됐고, 관리자 MFA와 교수자 접근 범위, 수강, 자료와 다운로드 이력, IDE 저장본 2건과 확장 배포 1건을 확인했습니다. |
| 학생 재제출 | 60 → 100 → 60점 이력과 **최신 60점, 이전 최고 100점**을 포털과 API에서 확인했습니다. 교체 서버의 새 백업도 다시 대조했습니다. |

- [표준판](assets/recovery78/standard.json) 181.5초, [Google 연동판](assets/recovery78/google.json) 189.8초입니다. 설치부터 사후 점검까지의 경과 시간으로 기관의 복구 소요 시간과 구분합니다. Google 설정은 로컬에서 확인했습니다.
- 각 판에서 잘못된 백업 지문, 백업 뒤 추가된 파일, 기록 경로 재사용, 잘못된 기록 지문, 파기 이력 변경, 다른 확인값, 중복 복원을 거부했습니다. 사본 검사에서는 다른 기록 지문, 다른 백업 ID, 이전 .61 백업을 각각 거부했습니다.
- [첫 표준판 시도](assets/recovery78/standard-retry.json)는 설치 전 포트 점검에서 멈췄습니다. 시험용 포트가 설치 도구와 같은 범위에서 비어 있는지 미리 확인하도록 바꾸고 처음부터 다시 통과했습니다. 기존 서비스나 네트워크 설정은 변경하지 않았습니다.
- [회귀시험](assets/recovery78/tests.json) 15개 모듈 297건을 누락·건너뛰기 없이 통과했습니다. [통합 검사 결과](assets/recovery78/institution.json)에서 서버 입력 457개와 발급 자료, 전산 담당자용 검증기, 별도 최종 백업 도구의 일치를 확인할 수 있습니다.

## 복원 확인표

`CHECKLIST.html`에서 복원 전 9개와 복원 후 3개 항목을 구분합니다. 체크 상태는 저장되지 않습니다. 출력물과 담당자 검토 기록을 따로 보관하세요. 확인표는 서버에 접속하거나 복원을 실행하지 않습니다.

[오프라인 Chrome 시험](assets/recovery78/checklist.json)에서 320·375·768·1024·1366px의 밝은 화면과 어두운 화면, 키보드 이동, 초기화 취소·확인, 뒤로 이동과 A4 한 장 출력을 확인했습니다. 외부 요청과 페이지 오류는 0건입니다. [좁은 화면](assets/recovery78/checklist-375-dark.png)은 브라우저에서 재현한 결과입니다.

![복원 전후 권한과 결과를 대조하는 확인표](assets/recovery78/checklist-1366-light.png)

## 개발팀의 도구 검사

[최종 백업 도구](assets/recovery78/package.json) `Autograde-Continuity-R10.49.62.zip`은 247,980바이트입니다. 압축을 풀면 두 실행 파일, 확인표, 안내서와 지문 목록이 있습니다. SHA-256은 다음과 같습니다.

```text
5aff34b1ea5181988ad0de22770a956bde4b23604434e532f26913633e0fc8f5
```

이 도구는 [관리자 자료 여섯 파일](admin-receiving-62.md)과 분리합니다. ZIP의 지문은 별도 신뢰 경로로 대조하세요. 실제 발행자 서명과 외부 배포 승인은 남아 있습니다. 아래 명령은 개발 저장소에서 제작 당시 폴더를 다시 읽습니다. 백업이나 학생 데이터는 입력하지 않습니다.

```bash
set -eu
umask 077
parent="$(cd .. && pwd -P)"
media="$parent/output"
final="$media/Autograde-Continuity-R10.49.62"
python3.12 -ISB scripts/build_receipt_continuity.py --media "$media" --output "$final" --check
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" \
  --compare-source --check-final-backup "$final" \
  --check-admin "$parent/Autograde-Admin-R10.49.62" "$parent/Autograde-Verify-R10.49.62"
```

새로 조립할 때만 첫 명령에서 `--check`를 빼고 새 출력 폴더를 지정합니다. 기존 폴더는 덮어쓰지 않습니다. 통합 검사는 발급 ZIP의 고정 지문과 내용까지 비교합니다. 이 결과로 수업 백업의 최신성을 판단할 수 없습니다.

## 시험 다시 실행하기

일반 계정에서 위 경로 설정을 사용합니다. 브라우저 시험에는 Python 3.12의 Playwright와 Chrome이 필요합니다. 전체 시험은 [Mac 교체 시험](ubuntu-receipt-62.md)에 필요한 .61 설치 원본, .62 갱신·교체 도구, 로컬 채점 이미지와 실행 환경을 준비합니다. 시험용 임시 경로를 짧게 유지하고 두 판을 순서대로 실행합니다.

```bash
run="$(mktemp -d /private/tmp/ag-c62.XXXXXXXX)"
python3.12 -IB tests/isolated/check_recovery_checklist.py \
  --media "$media" --tool "$final" --output "$run/checklist"
for edition in standard google
do
  python3.12 -IB tests/isolated/check_mac_receipt_continuity.py \
    --media "$media" --edition "$edition" --output "$run/$edition"
done
```

각 복원 시험의 `verified.json`을 다시 읽은 뒤 전용 임시 공간만 정리합니다. 성공한 `summary.json`에서 `passed`와 `scratch_removed`를 확인합니다. 중단된 시험은 진단에 필요한 파일을 보존합니다. [정리 기록](assets/recovery78/storage.json)의 4,795,055,231바이트는 두 판의 시험, 첫 시도, 회귀시험 두 차례와 중복 화면 자료에서 측정한 누적 파일 크기입니다. 물리적인 여유 공간 증가량은 측정하지 않았습니다.
