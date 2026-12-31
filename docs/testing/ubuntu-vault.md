# Ubuntu 정기 백업과 원본 손실 복구 검증

[설치와 운영 방법](../operations/ubuntu-vault.md) · [백업 상태 화면](assets/seat141/screens/vault-1366.png) · [작은 화면](assets/seat141/screens/vault-375.png) · [설치 절차 예시](assets/seat141/guide-pages/guide-1366.png)

Ubuntu 24.04 Python 수업 서버 `f199b2ad85c3`에 선택형 정기 백업을 추가했습니다. 승인한 UTC 시각에 일시 중단할 수 있는 기관용입니다. [기존 복구 검토판](ubuntu-emergency-recovery.md)의 장비 교체 조건은 그대로 적용됩니다. 운영 기관의 시스템이나 네트워크를 변경하지 않았습니다.

## 실제로 진행한 수업

표준판과 Google 연동판에서 각각 원본 A와 교체 B를 서로 다른 Ubuntu ARM64 가상 서버로 준비했습니다. 실제 systemd, HTTPS, Docker, SQLite, Next.js, Python 채점기를 사용했습니다. 학생 두 명과 교수자 한 명, 인증서와 기관 설정은 시험용입니다. 네트워크는 장비별 루프백으로 제한했습니다.

| 단계 | 실제 확인한 동작 |
| --- | --- |
| 원본 수업 | 두 학생이 수락하고 한 학생의 제출을 60점으로 채점했습니다. 교수자 다중 인증과 성적표, 자료 배포·회수, 시험지와 강의 콘텐츠를 확인했습니다. |
| 연결 누락 | 백업 보관소의 마운트를 해제하고 서비스를 호출했습니다. 같은 소유권과 권한의 빈 로컬 폴더가 남아 있어도 `storage`로 실패했습니다. 포털 PID가 그대로였고 로컬 대체 파일과 대장 기록이 생기지 않았습니다. |
| 예약 실행 | 보관소를 다시 연결하고 가까운 UTC 시각으로 지정한 일일 타이머를 활성화했습니다. 시험용 대체 타이머 없이 실제 달력 시각에 한 번 실행했습니다. 활성 포털이 정지되고 새 백업과 복원 연습이 완료됐습니다. 임시 사본 정리, 포털 PID 변경, 내부·HTTPS 경로와 기존 수강생 두 명을 확인했습니다. |
| 사본 검증 | 백업, 원본 점검 기록, 파기 이력, 비상 복구 사전 기록의 네 지문을 별도 대장과 대조했습니다. 잘못된 사전 기록 지문을 거부했습니다. |
| 원본 손실 | B에 외부 보관한 네 파일과 시험용 계정 인계 정보만 전달했습니다. 원본 데이터 폴더는 보내지 않았습니다. 잘못된 보관 지문과 파기 이력, 승인 번호 생략·불일치를 거부했습니다. |
| 복원 후 수업 | 복원 결과를 기동 전에 검증했습니다. 새 서버에서 기존 60점과 공개 이력을 확인한 뒤 재제출하여 100점을 받았습니다. 두 건의 제출을 포함한 새 백업을 확인했습니다. |

[표준판](assets/seat141/servers/standard/trial/summary.json)과 [Google 연동판](assets/seat141/servers/google/trial/summary.json)의 기기 식별값, 프로그램 지문, 복구 기록을 구분해 대조합니다. 시험 중간의 `Failed to start`는 저장소를 분리한 부정 시험에서 의도한 거부입니다. 성공 시험에서 동일 메시지가 추가로 나오면 일치 판정을 하지 않습니다.

## 이번에 발견한 문제와 변경

초기 표준판 시험에서 새 백업과 `source.json`, `closure.json`을 만든 후 파일 목록 대조가 `changed`로 중단됐습니다. 마지막 쓰기 연결이 닫힌 SQLite 데이터베이스는 읽기 전용 연결을 열 때 WAL 보조 파일이 생길 수 있습니다. 백업 직후 같은 DB를 읽어 채점 대기를 재확인한 다음 원본 목록을 고정했습니다. 이후 대조 조건을 유지한 채 양쪽 판에서 예약 보관과 복원에 성공했습니다. 첫 실패에서 바뀐 개별 파일의 추적 로그까지 남기지는 않았습니다.

예약 상태 조회에서는 설치 시 정한 시각과 실제 활성화된 타이머도 비교합니다. 저장 위치가 잘못되면 로컬 설정 폴더 생성 전에 거부합니다. 저장장치, 홈과 복원 연습용 임시 공간을 점검하고, 제출 대기는 서비스 중단 전과 정지 직후 모두 확인합니다.

## 회귀시험과 화면

- [회귀시험 960건](assets/seat141/tests/summary.json)이 통과했습니다. 예외 입력, 같은 파일시스템, 실행 중인 채점, 예약 시간대, 중단된 작업과 다음 날의 추가 세대도 포함했습니다. 시험용 장치 모의 처리를 사용한 단위시험과 실제 Linux 마운트·예약 실행 시험을 구분했습니다.
- [상태 점검 화면](assets/seat141/browser/summary.json)은 합성 상태와 사본 기록을 사용했습니다. 밝은 테마와 어두운 테마에 320, 375, 768, 1024, 1366px를 적용한 두 판의 20개 조합을 검사했습니다. 잘못된 입력 56건을 거부했고 인쇄 호출은 모의 처리했습니다.
- [배포 ZIP 점검](assets/seat141/manual/summary.json)에서 17개 파일과 내부 지문 목록을 대조했습니다. 같은 너비와 테마의 10개 조합에서 상태 화면과 설치 안내, 비상 복구 안내 및 점검표 간 이동을 확인했습니다. 두 화면 모두 외부 요청은 0건입니다. Bash 블록 10개와 내부 관리자 명령 두 개는 구문을 확인했습니다. 기관 운영 서버에서 이 명령 전체를 실행하지 않았습니다.

## 보관 범위와 제품 출시 전 확인할 일

- 두 마운트는 가상 장비에 만든 별도 메모리 파일시스템입니다. 실제 외부 저장장치의 장애·전원 차단 후 내구성, 백업망 지연, 접근 제어와 변경 불가 사본, 다음 날 반복 실행은 현장 검증이 필요합니다. 운영 시에는 독립 장비에 있고 설치 계정의 쓰기 권한과 별개로 보호되는 기록이 필요합니다.
- 가상 장비 시계와 호스트 시계는 다릅니다. 가상 장비의 다음 분에 시험할 수 있도록 UTC 시각을 정했습니다. 전산 담당자가 허용 중단 시간과 복구 시점 목표를 정하고 실제 수업 규모에서 기동·정지·백업·복원 시간을 재야 합니다.
- 학생 요청은 모의 수업에서 HTTPS로 보냈습니다. 별도 물리 좌석의 IDE와 실제 교내망, x86-64 물리 장비, 실제 Google·Classroom 로그인과 기관 서명, 사고 승인 절차는 포함하지 않았습니다.
- 백업 이후 변경 건수는 점검 당시의 관측입니다. 학생별 누락 목록이나 모든 권한·비밀번호·동의 변경을 보장하지 않습니다. 사본과 독립 대장을 대조하고 [비상 복구 절차](../operations/ubuntu-emergency-recovery.md)를 따라야 합니다. 승인 전에 운영을 재개하지 않습니다.

## 임시 파일 정리

- 처음 만든 기본 이미지를 변경하지 않고 다시 사용했습니다. 첫 실패를 수정한 뒤 양쪽 판을 새 가상 서버로 재시험했습니다. [준비 기록](assets/seat141/servers/prep/summary.json)에는 기본 이미지의 삭제와 사용 중인 준비 폴더의 보존 여부를 구분해 기록했습니다.
- 성공한 두 시험에서 원본·교체 시험 폴더의 파일 합계 61,228,293,940바이트와 준비 이미지 15,111,572,972바이트를 정리했습니다. 이 수치는 논리 파일 크기입니다. 공유 블록과 희소 파일이 포함되어 실제 확보한 용량은 다릅니다.
- [이전 작업 사본](assets/seat141/retired/summary.json)과 [초기 화면 사본](assets/seat141/ux-retired/summary.json)도 최종 파일 검증 후 정리했습니다. 원인 조사에 사용한 첫 실패 디스크는 확인 당시 가상화 프로세스에 열려 있어 정리를 보류했습니다. 조사 로그와 지문은 보존합니다. 자동 재확인 작업은 최대 24시간 동안 5분 간격으로 점유 여부를 확인하고, 파일 식별값·내용과 통과한 배포본이 그대로일 때만 해당 이미지 하나를 정리합니다. 시스템에 상시 작업을 설치하지 않습니다.

## 기록만 대조

저장소 루트의 일반 계정에서 공급사가 보관한 검증 매체를 사용합니다. 가상 서버를 다시 시작하지 않습니다.

```bash
set -eu
media=../output
records=docs/testing/assets/seat141
r=f199b2ad85c3
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$records/media.sha256"
python3.12 -ISB tests/isolated/check_vault_delivery.py --media "$media" --verify "$records"
```

## 수정 범위별 재시험

Apple Silicon 공급사 평가 환경에서 새 시험 폴더를 사용합니다. 설치판, 운영 ZIP, [이전 검토판](ubuntu-emergency-recovery.md#기록만-대조)의 복구 도구와 검증 자료가 필요합니다. 화면만 변경했다면 가상 서버 시험을 다시 실행하지 않습니다.

```bash
umask 077
work=$(mktemp -d "$PWD/build/vault-check.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
for name in "Autograde-Vault-$r.pyz" "Autograde-Ubuntu-Vault-$r.html" "Autograde-Ubuntu-Continuity-$r.zip"; do
  python3.12 -ISB scripts/build_ubuntu_vault.py --media "$media" --output "$work/$name"
done
"$py" -IB tests/isolated/check_vault_page.py --media "$media" \
  --file "$work/Autograde-Ubuntu-Vault-$r.html" --output "$work/browser" --screens "$work/screens"
"$py" -IB tests/isolated/check_vault_manual.py --media "$media" \
  --file "$work/Autograde-Ubuntu-Continuity-$r.zip" --output "$work/manual" --screens "$work/guide-pages"
qa=$(mktemp -d /private/tmp/AutogradeVault.XXXXXXXX)
"$py" -IB tests/isolated/check_vault_delivery.py --media "$media" --test-output "$qa/tests"
cat "$qa/tests/summary.json"
```

예약 실행, 보관 또는 복원 로직을 수정하면 검토한 실행 도구와 일치하는 가상 서버도 다시 확인합니다. 실행 후 정리 기록을 대조하고, 합성 증빙만 보관합니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_vault.py --media "$media" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$work/servers"
python3.12 -ISB tests/isolated/classroom_vm/check_vault.py --media "$media" --output "$work/servers" --verify
```
