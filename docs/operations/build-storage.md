# 개발 중간 산출물 자동 정리

## 새 학교 통합 설치 시험

새 학교의 [수령 도구와 실습실 점검](service-school-lab.md)을 함께 시험하며 생성한 임시 파일을 정리했습니다. 한 번에 회수한 디스크 공간과 누적 파일 크기는 다릅니다. 아래 수치는 시험별 논리 크기입니다.

| 시험 | 정리한 파일 크기 | 남은 빈 디렉터리 |
| --- | ---: | ---: |
| [중단된 설치·제출 검사·단위시험](../testing/assets/grade230/scratch.json) | 2,070,895,915바이트 | 4 |
| [표준판 수업과 복원](../testing/assets/grade230/standard.json) | 1,584,183,235바이트 | 4 |
| [Google 연동판 수업과 복원](../testing/assets/grade230/google.json) | 1,601,167,686바이트 | 4 |
| 합계 | 5,256,246,836바이트 | 12 |

대상은 시험 전용 경로의 합성 자료입니다. 세 차례의 Docker 마운트 경로에는 파일이 없으며 빈 디렉터리는 강제로 지우지 않았습니다. [기록 대조](../testing/service-school-lab.md#기록-대조)에 필요한 설치 원본과 수령·점검 도구, 시험 결과, 이전 학교판은 유지합니다. 실제 학교의 발급 대장이나 요청·수령 원본은 정리 대상으로 삼지 않습니다.

## 학교별 수령과 구판 시연 사본

개발 Mac의 `build/python-class-demo`에서 보관 중인 배포 원본과 같은 **사본 53개, 202,266,898바이트**를 정리했습니다. [대조 목록](../testing/assets/grade229/cleanup/dry-run.jsonl) · [삭제 결과](../testing/assets/grade229/cleanup/removed.jsonl) · [사후 검증](../testing/assets/grade229/cleanup/retired.jsonl)

| 검토한 사본 | 개수 | 논리 크기 |
| --- | ---: | ---: |
| R10.34.1 시연·실습 ZIP과 R10.38 포털 검토 ZIP | 3 | 23,934,658바이트 |
| R10.31·33·34 시연 자료의 압축 해제 사본 | 46 | 95,605,036바이트 |
| R10.24 재빌드 시험의 ZIP과 HTML | 4 | 82,727,204바이트 |

원본·원본 목록, 첫 시도와 시험 결과, 배포 및 복귀에 필요한 파일과 `.check-copy-*.json`을 유지합니다. 실제 수업 폴더는 대상에 포함하지 않았습니다. 파일마다 보관 원본 및 목록의 지문, 바이트 일치 여부, 수정 시각, 소유자와 권한, 보호 표식, 링크, Git 상태, 사용 여부를 확인했습니다. [목록](../../scripts/maintenance/class_check_copies.json)에 지정된 개발 Mac 파일만 관리합니다. 보존 조건이나 경로가 달라지면 중단합니다.

```bash
python3.12 -ISB scripts/maintenance/class_check_copies.py --verify
# 구판 시험 사본이 필요한 경우 목록의 ID 한 개를 지정합니다.
# python3.12 -ISB scripts/maintenance/class_check_copies.py --case lab-1034 --restore
```

복원한 파일이 남아 있으면 전체 `--verify`가 중단됩니다. 원래 작업이 끝난 뒤 해당 ID만 `--dry-run`으로 확인해 `eligible`일 때 같은 ID에 `--apply`를 사용할 수 있습니다. 기존 파일을 덮어쓰지 않습니다.

아래 [이전 정리](#새-학교-최초-설치와-구판-작업-사본)와 합치면 기존 중복 사본 **59개, 548,316,603바이트**입니다. 별도로 [모의 인수 시험](../testing/service-school.md)에서 생성 후 제거한 임시 파일 683,235,836바이트는 포함하지 않았습니다. 논리 크기로 집계했으며 실제 디스크 여유 공간 변화는 측정하지 않았습니다.

## 새 학교 최초 설치와 구판 작업 사본

기존 R10.3·5·6·7·9·12의 개발용 `Autograde-Python-Class.zip` **6개, 346,049,705바이트**를 정리했습니다. 각 버전의 `delivery/R10.x/instructor` 원본과 배송 목록, 복원 기록을 보관합니다. [정리 전](../testing/assets/grade228/cleanup/dry-run.jsonl) · [제거 내역](../testing/assets/grade228/cleanup/removed.jsonl) · [원본 대조](../testing/assets/grade228/cleanup/retired.jsonl)

파일의 전체 지문과 42개 청크, 원본과 사본의 바이트 일치 여부, 소유자·시각·권한, Git 관리 여부와 사용 상태를 점검했습니다. 기존 Mac 작업 공간에서 아래 명령을 사용합니다. 복원이 필요한 경우 해당 판 한 건만 선택하세요. 복원 후에는 그 사본을 사용하는 동안 `--verify`가 중단됩니다.

```bash
python3.12 -ISB scripts/maintenance/teaching_kit_copies.py --verify
# 예전 작업 사본을 다시 써야 할 때만 실행
# python3.12 -ISB scripts/maintenance/teaching_kit_copies.py --case R10.3 --restore
```

`build/python-class-demo/.teaching-kit-R10.*.json`은 보존하세요. 검증한 6개 대상만 다룹니다. 수업과 제출물, 배포 원본, 갱신 및 복귀에 필요한 파일은 유지합니다.

[신규 설치 시험](../testing/direct-install.md)의 [정리 집계](../testing/assets/grade228/summary.json)는 **3,841,539,223바이트**입니다. 오프라인 패키지 생성 1,286,666,172바이트, Mac 설치 1,600,022,566바이트, Ubuntu 전달 자료 476,281,510바이트, 첫 화면을 통한 수령 478,568,975바이트입니다. 시험 중 순차 생성 후 정리한 파일의 누적 논리 크기입니다. 기존 사본 정리량과 분리해 집계했으며 실제 여유 공간 증가량은 측정하지 않았습니다.

## 학교 서버 갱신 후 실습실 점검

[실습실 점검 결과](../testing/assets/grade227/summary.json)의 논리 크기 합계 **4,014,568,492바이트**는 이번에 생성 후 정리한 임시 자료입니다. 기존 개발 파일 정리나 실제 디스크 여유 공간 증가량에 더하지 않습니다.

- 신규 설치 시험 2건에서 1,379,213,609바이트, 갱신 시험 2건에서 2,499,420,675바이트를 검증 후 정리했습니다. Docker가 사용한 빈 경로 16개는 그대로 둡니다.
- [처음 실행한 검사 사본](../testing/assets/grade227/replaced-tests.json)은 구판에 맞는 당시 배포 원본과 검증 항목 수를 확인하고 284건 모두 통과한 뒤 135,934,208바이트를 정리했습니다.
- 원본 설치·갱신·복귀 자료, 학교판 수령 도구, 최신 점검 ZIP을 보존합니다. [저장한 결과를 대조](../testing/service-lab.md#기록-대조)할 때는 서버 설치나 실제 수업을 반복할 필요가 없습니다.

## 학교판 갱신과 구버전 개발 사본

[크기 집계](../testing/assets/grade226/storage.json)의 **기존 파일 416,655,246바이트**와 **이번 시험 임시 파일 11,587,651,264바이트**를 구분합니다. 합계 12,004,306,510바이트는 논리 크기입니다. APFS 여유 공간 증가분을 측정하지 않았습니다.

| 정리한 기존 파일 | 논리 크기 | 보존한 자료 |
| --- | ---: | --- |
| 10.48.1 Mac 설치 ZIP에 들어 있는 개발용 PYZ 1개 | 210,914,434 | 설치 ZIP, 83개 항목 검증 목록, [복원 및 덮어쓰기 방지 시험](../testing/assets/grade226/faculty-restore.json), [보관 확인](../testing/assets/grade226/faculty-packed.json) |
| 0.5.34 안내 폴더에 중복된 오프라인 ZIP 4개 | 205,725,128 | 각 teacher 원본, Presenter ZIP, [항목별 지문과 복원 기록 경로](../testing/assets/grade226/guide-copies-verified.jsonl) |
| 소스와 달라진 24시간 이상 된 Python 캐시 1개 | 15,684 | 현재 작업 소스 |

Mac의 기존 개발 저장소에서 아래 명령으로 압축을 풀지 않고 대조합니다. 복원할 때는 필요한 명령 한 개만 선택합니다. 예전 폴더의 `SHA256SUMS`를 모두 검사하려면 빠진 작업 파일을 먼저 복원하세요. 기존 목록과 시험 기록은 변경하지 않았습니다.

```bash
python3.12 -ISB scripts/maintenance/faculty_setup_copy.py --verify
python3.12 -ISB scripts/maintenance/rehearsal_guide_copies.py --verify

# 10.48.1 작업 파일을 다시 써야 할 때만
# python3.12 -ISB scripts/maintenance/faculty_setup_copy.py --restore
# 0.5.34 안내 폴더 하나만 복원할 때 R3, R4, R7, R8.1 중 선택
# python3.12 -ISB scripts/maintenance/rehearsal_guide_copies.py --case R3 --restore
```

복원 기록 `build/python-class-demo/.rehearsal-guide-*.json`을 유지합니다. 원본 지문·경로·권한·사용 상태가 다르면 덮어쓰지 마세요. 사용자가 복원한 10.48.1 PYZ는 새 작성 시각으로 보호합니다.

[학교판 전환 시험](../testing/attachment-update.md#기록-대조) 4건에서 9,593,198,928바이트, 오프라인 빌드 연습에서 1,286,386,813바이트, 안내 화면 검사에서 22,430,953바이트를 정리했습니다. [빈 WAL 비교 문제](../testing/assets/grade226/wal-rehearsal.json)를 재현하고 대체 시험을 통과해 첫 합성 시험 사본 685,634,570바이트도 정리했습니다. Docker가 사용한 빈 경로 20개, 이전의 미해결 시험, 학교판과 복귀용 원본, 수업 자료와 서버 백업은 보존했습니다.

## 웹 첨부파일 전송 시험

[정리 기록](../testing/assets/grade225/storage.json)의 합계는 **6,191,914,455바이트**입니다. 시험 중 생성했다가 정리한 파일의 논리 크기이며 APFS의 실제 여유 공간 증가량은 별도로 측정하지 않았습니다.

- 종료·복원 대조를 마친 합성 수업 4건의 임시 파일 5,012,531,134바이트를 자동 정리했습니다. 이 중 최신 설치판의 두 수업만 [현행 검증 결과](../testing/attachment-delivery.md)에 포함됩니다.
- 시험 소켓 경로 오류를 바로잡고 같은 판으로 재검증한 사본 445,156,557바이트, [전송 종료 집계 오류](../testing/assets/grade225/first-panel/incident.json)를 확인하고 수정한 시험 사본 685,598,230바이트를 정리했습니다. 시험별 원인, 재검증 결과와 집계는 보존합니다.
- 새 검토판을 확인하고 이번 작업에서 만든 중간 설치판 `8f403ac3e306`, `9a549d05e727` 두 개 48,628,534바이트를 정리했습니다. 삭제 직전에 원본 지문, 경로와 소유자, 열린 파일을 확인했습니다. Docker의 공유 경로로 유지한 빈 디렉터리는 모두 20개입니다.
- `81c570880dc0`과 직전 검토판 `1f6b3a7eeeec`는 [기록 대조](../testing/attachment-delivery.md#기록-대조)에 사용합니다. 이전 학교판, 수업 자료, 원인 미확정 전송 중단 자료와 갱신·복귀용 원본은 보존합니다.

## 마감 부하와 웹 설치본 확인

[정리한 개발 파일](../testing/assets/grade224/storage.json)은 합계 **5,591,871,095바이트**입니다. APFS 여유 공간은 별도로 측정하지 않았습니다.

- [마감 부하 시험](../testing/classroom-wait.md)의 수업 4건은 종료와 복원, 원본 대조 후 5,011,743,496바이트를 자동 정리했습니다. Docker가 사용한 빈 경로 16개는 유지했습니다.
- [웹 빌드 검증](../testing/assets/grade224/web.json)을 완료하고 입력과 사용 여부를 확인한 뒤 공통 CSS가 누락됐던 첫 검사 사본 580,127,599바이트를 정리했습니다. 새 빌드가 자동 정리한 의존성은 따로 합산하지 않았습니다.
- 원인이 미확정인 [첫 ZIP 전송 중단](../testing/assets/grade224/interruption.json)의 합성 시험 자료는 별도로 보존합니다. 학생 자료, 실제 서버, 개발 서버의 웹 캐시, 기관용 설치본과 오프라인 의존성은 정리 대상에서 제외합니다.
- `1f6b3a7eeeec`는 연습 ZIP 수신 개선판입니다. 직전 검토판 `e27cbae6b282`는 [점검표 대조](../testing/classroom-wait.md#기록-대조)와 학교판 갱신·복귀에 필요합니다. 기존 설치판과 시험 도구에 새 ZIP을 덮어쓰지 마세요.

## 학교판 직접 갱신과 빌드 연습

[이번 정리 기록](../testing/assets/grade223/storage.json)의 논리 크기는 **9,592,025,198바이트**입니다. [모의 수업 4건](../testing/assets/grade223/reuse.json)의 9,591,726,182바이트와 최종 도구로 교체한 시험용 도구 2개 264,030바이트, 개발용 임시 기록 12개 34,986바이트를 합산했습니다. 별도 빌드 연습 중 자동 정리한 패키지와 측정하지 않은 공간은 더하지 않았습니다.

- 합성 수업별로 서버 종료와 갱신·복원 결과를 확인한 뒤 해당 시험의 임시 파일만 정리했습니다. Docker가 점유한 빈 경로 16개와 검증에 필요한 요약 기록은 보존했습니다. 남은 경로에 대한 일괄 삭제를 실행하지 마세요.
- 학교 수령본과 이전 검토판, 최신 설치 ZIP, 오프라인 의존성 원본, 중단된 Ubuntu 시험 자료, 수업 정보와 서버 백업을 유지합니다. 중단된 시험과 사용 중인 사본은 이번 정리 합계에서 제외했습니다.
- [갱신·빌드 증거 대조](../testing/interruptions-update.md#기록-대조) 시 설치하거나 대형 임시 폴더를 다시 만들 필요가 없습니다. 설치 담당자가 준비한 `autograde-cache`는 갱신과 복귀에 필요합니다.

[구버전 설치 작업 파일](#구버전-설치-작업-파일과-검증용-사본)과 [점검기 2판 작업](#채점-중단-점검기-2판과-합성-시험)을 합친 세 차례의 정리 합계는 **12,307,923,033바이트**입니다. 파일 크기의 합계로, APFS의 실제 여유 공간 증가는 측정하지 않았습니다.

## 채점 중단 점검기 2판과 합성 시험

[이번 정리](../testing/assets/grade222/storage.json)로 삭제한 개발용 파일의 논리 크기는 **2,064,031,171바이트**입니다. [앞서 정리한 구버전 파일](#구버전-설치-작업-파일과-검증용-사본)과 구분합니다. APFS 여유 공간 증가량은 별도로 측정하지 않았습니다.

| 대상 | 바이트 | 대조한 자료 |
| --- | ---: | --- |
| 최신 표준판·Google 연동판의 합성 수업 두 건 | 1,378,438,274 | [시험 통과와 서버 종료 후 자동 정리](../testing/assets/grade222/reuse.json) |
| 같은 표준판의 첫 시험 사본 한 건 | 685,525,670 | [첫 시험의 실패 기록과 별도 백업 대조](../testing/assets/grade222/superseded.json) |
| 점검기 중복 ZIP 및 이 작업에서 만든 임시 기록 | 67,227 | [보관 ZIP](../testing/assets/grade222/package.json)과 바이트 대조 후 작업 사본만 삭제 |

두 재현 시험은 성공 증거를 저장한 다음 시험기 자체가 정리했습니다. 첫 시험은 시험기 오류로 멈췄습니다. 해당 사본은 같은 설치판의 재시험이 통과한 뒤 별도로 처리했습니다. 최초 경로와 소유자, 설치 ZIP과 실행 파일, 합성 접수 한 건과 복구 이력, 제출·계정·수업 보관 이력의 백업 일치, 사용 중인 파일과 정리 직전 상태를 다시 확인했습니다. Docker가 잡고 있는 빈 채점 경로는 세 시험에서 각각 네 디렉터리씩 보존했습니다. 다른 실패 사본에 이 기준을 일괄 적용하지 않습니다.

- [검증 기록](../testing/operations-check.md#기록-대조), 포털 설치 ZIP 여섯 개, 점검기 구판과 2판, 시험 원본과 의존성은 유지합니다. 운영 서버의 채점 폴더·백업은 정리 대상에서 제외합니다.
- [이전 AMD64 시험](../testing/operations-check.md#이전-amd64-시험의-중단)의 실패 자료도 유지합니다. [이전 모의 수업 두 사본](#이전-모의-수업의-대기-시간이-끝났을-때)과 `build/seat100`의 설치 시험 사본 두 개는 점유 중이어서 별도 도구의 대기를 재개했습니다. 각 도구는 최대 24시간 동안 사용 종료를 기다리고 재검증합니다. 대기 중인 용량은 정리 합계에 포함하지 않습니다.

## 현재 개발 내용과 포털 설치본 비교

서버용 ZIP을 선택하거나 작업 파일을 정리하기 전에 저장소 루트에서 실행합니다. 실제 설치 경로에 접근하거나 파일을 생성·삭제하지 않습니다.

```bash
python3.12 -ISB scripts/maintenance/current_portal.py
```

- 기본 경로는 `../output`입니다. 보관 위치가 다르면 `--media`로 상위 폴더를 지정하세요. 자동 점검에는 `--json`을 추가합니다.
- **종료값 0**이면 검토판 `81c570880dc0`의 두 설치 ZIP과 내부 Python 패키지가 검토 자료와 맞고, 제작·설치 입력이 현재 개발 소스와 일치합니다. [대조 결과](../testing/assets/grade225/final/freshness.json)를 확인하세요.
- **종료값 1**이면 개발 내용이 달라졌습니다. 추가·변경·삭제 수를 보고 새 판을 검토하세요. **종료값 2**이면 대조에 필요한 원본과 지문을 확인하세요. 두 경우 모두 자동으로 삭제하거나 배포하지 않습니다.
- 이전 보호판 `7e38d1d20d87`과 학교 수령본 `3d1ca87cd4ba`는 `python3.12 -ISB scripts/maintenance/portal_freshness.py`로 따로 비교합니다. 여기서 현재 소스와 차이가 나도 기존 갱신·복귀 시험 원본을 계속 유지합니다. IDE와 실서버 설치 상태, 학교별 승인 여부는 별도로 확인합니다.

## 구버전 설치 작업 파일과 검증용 사본

2026년 12월 31일에 개발 저장소에서 **18개, 651,866,664바이트**를 정리했습니다. 겹치지 않는 파일 크기 합계입니다. APFS 복제, 열린 파일과 새 빌드 때문에 실제 여유 공간 증가량은 다를 수 있습니다.

| 정리 대상 | 개수 | 바이트 | 보존 및 확인 |
| --- | ---: | ---: | --- |
| 변경된 소스보다 오래된 Python 캐시 | 4 | 491,877 | [캐시 처리 기록](../testing/assets/grade221/bytecode.json). Git에서 제외한 캐시만 대상으로 삼았습니다. |
| 구버전 Mac 설치 작업용 PYZ | 3 | 549,344,824 | [개별 복원과 덮어쓰기 방지 시험](../testing/assets/grade221/recovery.json) 후 [설치 ZIP에서 다시 대조](../testing/assets/grade221/packed.json)했습니다. |
| 합성 수업·설치 검증용 ZIP 사본 | 11 | 102,029,963 | [사전 대조](../testing/assets/grade221/zip-preview.json)와 [원본 및 사본의 대응표](../testing/assets/grade221/zip-removed.json)를 유지합니다. |

### 설치 작업 파일 확인과 복원

먼저 `python3.12 -ISB scripts/maintenance/retired_setup_inputs.py --verify`를 실행합니다. 일반 Mac 개발 계정으로 해당 판의 설치 기록, 보관 ZIP, 내부 `Trial.pyz`와 지문을 대조합니다. `packed`면 보관 ZIP에서 읽을 수 있습니다. `present`면 독립 작업 파일도 있습니다. 복원이 필요할 때만 한 판을 지정하세요.

```bash
python3.12 -ISB scripts/maintenance/retired_setup_inputs.py --case 10.49.2 --restore
```

- `10.41.4` 전용 Python 시험판과 `10.49.2` 전체판은 각각 같은 작업 폴더의 설치 ZIP에서 복원합니다. `10.49.2` 경량판과 구분하세요. `10.49.4`는 `../output/python-classroom-mac-1049-4`의 설치 ZIP에서 읽습니다. 이전 지문 목록으로 독립 PYZ 자체를 확인하려면 먼저 복원합니다.
- 보관 원본, 서명 확인 기록과 파일 목록을 수정하지 않습니다. 복원본의 새 수정 시각은 보호합니다. 기존 파일, 실행 중인 작업, 보존 표시와 다른 바이트가 확인되면 정리를 중지합니다. 폴더 이름이나 생성일만으로 삭제하지 않습니다.
- 검증용 ZIP은 대응표의 `delivery`를 `../output/` 아래에서 찾아 `sha256`과 비교합니다. 원래 시험 경로가 필요할 때만 대응표의 `copy`가 비어 있는지 확인한 뒤 그 파일 하나를 복사하고 지문을 다시 확인합니다. 교수자 전용 자료를 학생에게 배포하지 마세요.
- `build/grade221`에는 시험 결과 요약과 확인 기록을 유지합니다. 설치판 제작과 각 회귀시험에서 성공한 임시 폴더를 자동으로 정리했습니다. 최종 화면은 [실습 운영 시험 자료](../testing/operations-interruptions.md)에 보존하고 개발 중 미리보기 6개를 정리했습니다. 이번에 만들었다가 지운 임시 파일은 위 합계에서 제외했습니다.
- 사용 중인 VM 디스크, 중단된 시험과 관련 로그, 현재 및 복귀용 설치본, IDE 빌드 재개 폴더, 원본과 내용이 다른 라이브러리, 다른 사용자가 만든 파일, 수업 DB와 학생 자료는 이 정리 범위에 들어가지 않습니다. `build/grade219/x86`은 [별도 상태 조회](../testing/operations-interruptions.md#이전-설치판의-amd64-관찰)로 확인합니다.

## 채점 중단 점검기

[보관 기록 대조](../testing/grading-check.md#기록-대조)는 포털을 실행하지 않습니다. `../output/Autograde-Grading-Check-29.zip`, 두 판의 표준·Google 설치 ZIP 4개, `docs/testing/assets/grade220`의 검증 자료와 재시험용 오프라인 환경을 보존합니다.

Mac 시험기는 첫 시도가 중단된 뒤에도 남는 채점 사본을 따로 확인합니다. 임시 시험 경로, 단일 합성 제출과 복구 이력, 원본 지문과 작업 폴더 내용, 사용 여부가 모두 맞을 때만 같은 시험 경로 안에서 옮깁니다. 종료와 성공 기록의 재확인 후 해당 시험기의 임시 파일만 정리합니다. Docker Desktop이 사용 중인 빈 경로와 작은 확인 기록은 유지합니다. 검증 실패 시 사본을 보존합니다.

이 절차는 운영 서버의 중단된 채점 사본에 적용하지 않습니다. 학교의 제출물·원본 로그·백업, 가상화 시험 실패 기록은 보존하세요.

## 보호판 Ubuntu 시험

[기록 대조](../testing/classwork-ubuntu.md#기록-대조)는 설치와 시험 디스크가 필요 없습니다. `docs/testing/assets/grade219`에 대조할 자료와 화면을 보관합니다. 구판·신판의 포털 설치본과 유지보수 ZIP, `../output/Autograde-Portal-Site-Check-7e38d1d20d87` 폴더와 ZIP, 기종별 검사기 원본을 유지하세요.

- ARM64는 `build/grade219/pair`에 기본 디스크 식별 기록, 준비 파일과 성공 기록을 남겼습니다. 두 판의 별도 복제 디스크와 기본 디스크는 종료와 검증을 마친 후 자동으로 정리됐습니다. 시험기가 집계한 임시 파일 크기는 52,126,067,140바이트입니다. 희소 파일과 복제본이 있어 실제 회수한 디스크 용량은 이 수치로 계산할 수 없습니다. [기록 재사용](../testing/assets/grade219/reuse.json)을 확인했습니다. `build/station55`의 Node.js와 기존 채점기·QA 환경은 재시험용으로 유지합니다.
- AMD64는 `build/grade219/x86`에만 기록합니다. [진행 상태](../testing/classwork-ubuntu.md#amd64-진행-상태)를 확인하세요. 실행 중인 작업, 실패 기록, `build/fresh80-amd/builder3`, `build/field82`의 Node.js와 고정 시험 이미지는 보관합니다. 성공 시 검증기가 입력 사본만 정리합니다. 다른 경로를 만들어 재시도 제한을 우회하지 않습니다.
- 점검 도구 화면만 변경된 경우 ARM64의 기록과 현장 명령으로 브라우저 시험만 반복합니다. 미리보기는 최종 화면과 지문이 같을 때 정리했습니다.

### 과거 검증용 ZIP 두 개

배포 원본의 지문 목록과 당시 모의 수업 결과를 확인했습니다. 다음 두 임시 사본만 정리하고 각 원본을 다시 대조했습니다. 두 ZIP의 논리 크기 합계는 78,951,001바이트입니다. 예전 시험 폴더가 필요할 때는 비어 있는 해당 위치에 원본을 복사한 뒤 두 파일의 SHA-256을 비교합니다.

| 정리한 중간 파일 (`build/` 기준) | 유지한 원본 |
| --- | --- |
| `python-class-demo/python-release-1027-checks/aligned/Autograde-Python-Class.zip` | `build/python-class-demo/python-student-r1027/instructor/Autograde-Python-Class.zip` |
| `python-professor-check/live492.MYHpvP/Autograde-Campus-Cafe-Instructor-Only.zip` | `../output/python-classroom-mac-1049-2/instructor-only/Autograde-Campus-Cafe-Instructor-Only.zip` |

## 과제와 보고서 보호판 갱신 시험

[기록 대조](../testing/classwork-update.md#기록-대조)는 보관 원본을 읽습니다. `../output`의 `Autograde-Portal-Review-3d1ca87cd4ba`와 `Autograde-Portal-Review-7e38d1d20d87` 두 폴더 전체, `Autograde-Portal-Maintenance-7e38d1d20d87` 폴더와 ZIP을 유지하세요. 구판과 신판은 ZIP 이름이 같아도 내용이 다릅니다. 시험 서버의 `releases`와 외부 백업은 제품 복구 자료입니다.

실제 시험을 반복할 때는 Mac용 Node.js, Nginx, QA Python 환경과 `build/python-professor-check/roll19/airgap`의 두 캐시, 고정 채점 이미지를 유지합니다. `build/grade218`의 제작 중 사본과 첫 화면, 임시 시험 파일은 최종 ZIP·화면·결과를 대조하고 정리했습니다. `docs/testing/assets/grade218`에 개인 정보가 없는 결과 요약과 최종 화면을 보관합니다.

Mac에서는 프로그램 교체 시험과 별도로 빈 경로에 새 배포본을 설치해 복원합니다. 첫 시험에서 공유 중인 채점 폴더의 이름이 달라 정리를 멈춘 사례가 있었습니다. 최종 검사기는 보관한 시험 서버의 실제 경로와 파일 식별자를 대조해 `previous`로 인식시킵니다. 시험에 통과한 뒤 사용 중인 파일이 없는지 검사하고 Mac이 계속 잡고 있는 빈 채점 경로만 남길 수 있습니다. `verified.json`만 있고 `summary.json`이 없으면 정리 완료로 기록하지 마세요. 실패한 실행의 폴더는 원인 확인 때까지 비공개로 보존합니다. 다른 시험 폴더를 함께 지우지 마세요.

## 설치 파일 고지 검토

[공급사 검토본](../testing/supplier-review.md#기록-대조)은 HTML 한 파일에 ZIP 원본을 한 번만 넣습니다. 원문 조회와 내려받기가 이 ZIP의 같은 영역을 사용합니다. 재검사에는 공급사 HTML과 지문이 필요합니다. 전체 자료를 별도로 풀어 두거나 같은 ZIP을 기종별로 보관할 필요가 없습니다.

2026년 12월 31일에 만든 `build/grade217` 전용 경로의 개발용 ZIP, 중간 화면, 최종본의 시험용 사본과 중복 검증 요약은 원본 대조 뒤 정리했습니다. `docs/testing/assets/grade217`에 최종 결과와 두 화면을 남겼습니다. 브라우저 다운로드와 시험 파일은 각각 전용 세션에서 정리했습니다.

원본에서 다시 제작하려면 이전 [학교 수령본의 구성 검토 자료](#학교-수령본의-구성-검토-자료)와 버전별 포털 원본, `build/sources53/npm-origins`, `build/provenance56/image/cache` 및 `../output/Autograde-Provenance-R10.49.60/review/prior/reference/web`의 `node/Cargo.lock.txt`, `rust/index.json`, `rust/review.json`, `rust/notices`, `rust/references`가 필요합니다. 이 자료와 발급 기록은 정리 대상에서 제외합니다.

## 포털 검토판의 중간 파일

2026년 12월 31일, [과제 보관·보고서 백업 시험](../testing/classwork-protection.md)의 임시 소스 저장소, 시험용 서버 패키지 사본, 합성 수업 DB, 브라우저 프로필과 회귀 시험 작업 폴더를 정리했습니다. 이 시험은 결과를 기록한 뒤 해당 실행에서 만든 전용 작업 경로만 정리합니다. 시험에 실패하거나 파일이 열려 있으면 보존하고 원인을 확인합니다.

보존 대상은 `Autograde-Portal-Review-7e38d1d20d87`의 후보 원본과 제작 결과, `docs/testing/assets/grade216`의 요약·화면·지문, 이전 학교 수령본입니다. 학교 수령본에는 새 검토판에 없는 설치·갱신 도구가 있습니다. [구판 검사](../testing/classwork-protection.md#기록-대조)로 같은 파일의 지문을 한 번씩만 읽고 압축 해제한 사본을 계속 두지 않습니다.

## 학교 설치 점검과 구판 Mac 작업 파일

2026년 12월 31일, 구판 Mac 시험용 중간 파일 2개와 [학교 서버 설치 점검](../testing/school-installed.md)의 임시 파일 7개를 정리했습니다. 논리 크기는 총 395,038,590바이트입니다. 실제 디스크 여유 공간 증가량은 파일 시스템의 공유 블록과 스냅샷에 따라 달라집니다.

| 대상 | 정리한 크기 | 보존한 자료 |
| --- | ---: | --- |
| [10.41.2 설치 작업 사본](../testing/assets/grade215/retired-10.41.2.json) | 196,494,008바이트 | 별도 설치 작업의 Setup ZIP, 지문 파일과 시험 결과 |
| [10.41.3 검토 사본](../testing/assets/grade215/retired-10.41.3.json) | 196,501,112바이트 | 같은 폴더의 Setup ZIP, 원래 목록과 시험 결과 |
| [학교 설치 점검 중간본](../testing/assets/grade215/cleanup.json) | 2,043,470바이트 | 최종 ZIP과 지문, 여섯 환경의 시험 결과 및 화면 예시 |

두 구판은 설치와 합성 수업의 검증 기록을 각각 대조했습니다. 설치 ZIP 안의 `Autograde Python Setup.app/Contents/Resources/Trial.pyz`와 작업 파일이 바이트 단위로 일치했습니다. [임시 폴더 복원과 덮어쓰기 방지 시험](../testing/assets/grade215/recovery.json)을 거친 후 원래 작업 파일 두 개만 정리했습니다. 당시에는 동일 설치를 두 번 점검하는 기록 규격이 없어서 [두 판에만 적용하는 도구](../../scripts/maintenance/legacy_setup_copies.py)를 사용합니다.

저장소 루트에서 아래 명령으로 [보존 ZIP 대조 결과](../testing/assets/grade215/retained.json)를 재확인합니다. `packed`가 표시되면 중간 파일이 없어도 ZIP 내부의 사본이 확인된 상태입니다.

```bash
python3.12 -ISB scripts/maintenance/legacy_setup_copies.py --verify
```

구판을 재현할 때만 `python3.12 -ISB scripts/maintenance/legacy_setup_copies.py --restore --case 10.41.2`로 한 건씩 복원합니다. 10.41.3도 같은 방법을 씁니다. 기존 경로를 덮어쓰지 않으며 복원한 파일의 시각이 달라져 다시 정리되지 않습니다. 두 판의 원본 지문 목록에서 독립 PYZ를 직접 확인하려면 먼저 해당 판을 복원해야 합니다. 정리에는 Git 추적 여부, 원래 기록의 지문과 수정 시각, 사용 여부, 보존 표식을 확인합니다. 보관 중인 ZIP이나 사용자가 만든 파일은 대상에서 제외합니다.

## 학교 수령본의 구성 검토 자료

[포털·채점기 명세 검증](../testing/school-evidence.md#보관본만-다시-확인하기)을 마치면 공급사에는 `Autograde-School-Evidence-3d1ca87cd4ba.html` 한 개와 검증 기록만 필요합니다. 여섯 종류의 ZIP은 공유하는 원문을 한 번만 넣어 HTML 안에 저장합니다. 브라우저 시험에서 받은 ZIP과 추출한 파일은 시험을 마칠 때 정리합니다.

[정리 기록](../testing/assets/grade214/cleanup.json)에서 `build/grade214`의 시험 HTML과 중간 기록, 캡처 등 15개 파일, 총 13,834,399바이트를 확인할 수 있습니다. 보관본과 대조한 뒤 점유 여부를 확인하고 정리했습니다. [환경 설정 라이브러리의 재현 기록](../testing/assets/grade214/env/rebuild.json)과 원문은 남겼습니다. 기종별 배포 파일, 이미지 라이브러리 소스 35개가 있는 `build/provenance56/image/cache`, 스키마 및 검증 환경은 재검사에 사용합니다.

## 학생별 마감판의 실습실 점검 자료

[학교 수령과 실습실 시험](../testing/deadlines-lab.md)에서 [앞선 ZIP과 최종 ZIP의 지문](../testing/assets/grade213/revision.json)을 비교했습니다. 달라진 파일은 인수 화면과 지문 목록입니다. 배포용 통합 ZIP은 최종판 한 개만 남겼습니다. 수령 전용판과 기종별 배포 원본은 검증과 재발급에 필요해 보존합니다.

[정리 기록](../testing/assets/grade213/cleanup.json)에서 Mac 표준판의 첫 수업과 최종판 재시험의 작업 파일은 각각 1,026,474,979바이트와 1,026,476,768바이트입니다. 두 번 모두 임시 계정, 설치·백업·좌석 자료가 남지 않았습니다. macOS가 점유한 빈 작업 경로 네 개씩은 유지했습니다. 안내 화면 초안과 중간 ZIP 등 준비용 파일 8개, 1,461,454바이트도 원본 또는 기록과 대조한 후 정리했습니다. 논리 파일 크기 합계와 디스크 여유 공간 증가량에는 차이가 있습니다.

간단한 변경 검증에는 먼저 [기록 대조](../testing/deadlines-lab.md#기록-대조)를 사용하세요. Ubuntu의 실행 기록과 현재 배포판은 ZIP 지문이 다르므로 실제 실행 파일이 같은지 확인합니다. 학교별 발급 대장, 기존 주문과 학생 자료에 시험용 정리 명령을 사용하지 마세요.

## 학생별 마감판 학교 수령 시험

[학생별 마감판의 학교별 발급과 수업 시험](../testing/deadlines-school.md)에서는 [여섯 종류의 오프라인 설치 파일](../testing/assets/grade212/offline-profiles.json)을 두 번씩 생성해 대조하고 임시 사본을 제거했습니다. 하나당 약 105~110 MB인 설치 파일은 주문할 때 해당 조합으로 만듭니다. 수령 도구 ZIP에는 실행 파일과 안내, 지문만 담았습니다.

[Mac 수업 시험](../testing/assets/grade212/class.json)에서 종료와 백업 확인 후 시험 작업 파일 1,026,108,748바이트를 정리했습니다. macOS가 사용 중인 작업 경로 네 개는 파일 없이 남겨 두었습니다. 첫 시도는 발급용 Python 실행 조건이 맞지 않아 중단됐습니다. 재시험 통과 후 두 시도의 원본 ZIP과 실행 도구 지문을 대조하고 소유권과 미사용 상태를 확인한 뒤 첫 시도의 합성 파일 579개, 127,988,697바이트도 정리했습니다. 모두 논리 크기이며 실제 여유 공간 증가량과는 다릅니다.

구판 발급 자료와 갱신 검증용 설치 원본, 진단 중인 가상 디스크는 정리 대상에서 제외했습니다. 학교별 작업 폴더나 발급 대장, 학생 자료에 시험용 정리 절차를 적용하지 마세요.

## 학생별 마감판 도우미와 구판 시험 캐시

2026년 12월 31일, [설치 도우미 생성](../testing/deadlines-desk.md#원본만-보관할-때)에 `--from-installers`를 추가했습니다. 설치 ZIP을 복제하지 않고 인수·진단·현장 점검 도구 세 개를 임시로 만들며, 정상 완료와 예외 처리 시 임시 폴더를 정리합니다. [기존 도우미와 동일한 ZIP인지 검증](../testing/assets/grade211/compact.json)했습니다. 이미 보관 중인 도구와 시험 입력은 건드리지 않습니다.

[구판 실습실 회귀 시험 152건과 정리 결과](../testing/assets/grade211/retired.json)를 남겼습니다. 최초 오류 17건은 학생별 마감 파일이 추가되면서 이전 시험의 설치 코드 지문과 달라져 발생했습니다. 새 입력과 당시 입력을 모두 대조하고 시험 중에만 메모리에서 이전 코드를 복원합니다. 설치본의 프로그램과 스키마는 변경하지 않습니다.

이전 `.cache/pytest-of-cbhoi/pytest-13`, `pytest-14`, `pytest-15`의 합성 자료는 24시간 이상 지났고 Git이 추적하지 않으며 사용 중인 파일이 없었습니다. 재실행한 자료와 경로·형식·크기·내용 및 내부 링크를 대조했습니다. 생성 시각이 다른 가짜 ZIP 32개는 내부 ZIP의 파일까지 대조했습니다. 정리한 파일 1,536개의 논리 크기는 431,646,579바이트입니다. 실제 디스크 여유 공간 증가량과는 다를 수 있습니다. 새 시험에서 사용한 임시 폴더와 초안 캡처 두 개도 제거했습니다. 진단용 디스크와 학교별 인수 원본은 유지합니다.

## 학생별 마감판 Ubuntu 시험과 이전 채점기 사본

2026년 12월 31일 [두 판의 중단 복구와 신규 설치 시험](../testing/deadlines-ubuntu.md#시험-기록-대조)을 마쳤습니다. [시험 결과](../testing/assets/grade210/pair/result.json)를 대조한 뒤 정리한 두 가상 서버와 준비 파일의 논리 크기는 52,125,995,406바이트입니다. [첫 시도의 진단 사본](../testing/assets/grade210/profile-retest.json) 17,437,650,465바이트는 시험 절차에서 설정 파일 경로 하나만 달라진 것을 확인하고, 올바른 경로로 재시험에 성공한 뒤 따로 정리했습니다. 희소 파일과 복제본을 포함하므로 이 합계는 실제 디스크 여유 공간 증가량과 다릅니다.

`build/grade210/pair`에는 [같은 입력으로 다시 실행](../testing/assets/grade210/reuse.json)할 때 필요한 작은 기록만 남습니다. 단순 확인에는 `--verify`를 사용하세요. 식별값이 맞지 않는 작업 폴더와 다른 시험의 실패 디스크는 자동 삭제 대상에 포함하지 않습니다.

구판 R10.49.30의 [채점기 사본 1개](../testing/assets/grade210/field-copy.json)도 정리했습니다. `build/python-professor-check/teach63/field/grader.pyz`는 이전 시험 99건과 두 판의 검증 기록이 있고, Git에서 제외된 24시간 이상 지난 작업용 사본입니다. 보관 ZIP에서 꺼내 확인한 뒤 47,340,474바이트짜리 중복 파일만 제거했습니다. 구판 시험을 다시 진행할 때는 `../output/Autograde-Ubuntu-Field-R10.49.30/Autograde-Ubuntu-Field-R10.49.30.zip`의 루트에 있는 `grader.pyz`를 빈 경로에 복원하고 위 기록의 SHA-256과 대조하세요. 원본과 `field/field-30/grader.pyz`는 유지합니다.

## 학생별 마감판 갱신 시험

2026년 12월 31일, [기존 수업 갱신과 재시작](../testing/deadlines-update.md#재설치-없이-대조하기)을 확인하고 표준판 1,241,364,993바이트와 Google 연동판 1,256,086,622바이트의 시험 파일을 자동 정리했습니다. 한 판씩 실행한 시점별 파일 크기의 합계이며 디스크 여유 공간의 증가량과는 다릅니다. 각 판의 시험 폴더에 파일 공유 서비스가 사용 중인 빈 디렉터리 4개가 남았습니다. 실행 중인 서비스를 강제로 종료하지 않습니다. 새 갱신 도구와 설치본, 요약과 지문은 보관합니다.

## 학생별 마감 검토판과 구판 시험용 사본

2026년 12월 31일, [학생별 마감 기능 시험](../testing/individual-deadlines.md) 후 설치본과 입력 지문을 확인했습니다. 새 설치본은 `../output/Autograde-Portal-Review-3d1ca87cd4ba`에 한 벌만 두고 임시 패키지와 합성 DB를 정리했습니다. 현재 사용 중인 좌석 자료, 가상 디스크와 실패한 장비 시험의 증거는 보존했습니다.

이전 Ubuntu 환경 점검을 마친 `build/python-professor-check/lab24`에서 중복 입력 3개(77,872,013바이트)를 정리했습니다. `results/vm-b`의 두 판 점검 성공, 원본과 사본의 크기와 지문, 24시간 경과, Git 제외, 소유권, 보존 표시와 열린 파일을 확인했습니다. 추가로 변경 전 Python 캐시 18개(538,340바이트)를 정리하고 같은 조건의 잔여 캐시가 없음을 확인했습니다. 디스크의 실제 여유 공간 변동은 파일 크기 합계와 다를 수 있습니다.

| 정리한 시험용 입력 | 보존 원본 · 프로젝트 루트 기준 | SHA-256 |
| --- | --- | --- |
| `standard-lab.zip`, `google-lab.zip` | `../output/Autograde-Portal-Source-R10.49.50/lab.zip` | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |
| `inputs/node.tgz` | `build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz` | `1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd` |

구판을 재시험할 때는 보존 원본의 지문을 대조한 뒤 필요한 파일만 빈 경로에 복사하세요. 구판의 운영 데이터나 설치 파일을 변경할 필요는 없습니다.

## 학교 설치와 실습실 인수 점검

[연결과 화면 시험](../testing/school-lab.md#기록-대조)을 마친 뒤 배포 ZIP과 시험 ZIP의 실행 파일 3개를 대조했습니다. 2026년 12월 31일에 중간 ZIP 3개와 확인용 화면 2개, 임시 로그 1개를 [정리](../testing/assets/grade207/cleanup.json)하고 빈 `build/grade207`을 제거했습니다. 파일 합계는 1,386,738바이트입니다. 최종 ZIP은 402,094바이트이며 재현에 필요한 원본 ZIP 두 개와 함께 유지합니다. 컨테이너와 시험 이미지는 시험 도구가 정리했습니다.

## Mac 수업 시연 앱 사본

2026년 12월 31일에 R10.15~R10.18의 `시연/Autograde Class.app` 4개를 정리했습니다. 각 앱의 파일, 권한, 서명과 모의 수업 기록을 대조하고 원본 ZIP을 한 번에 하나씩 임시 폴더에 풀어 [복원 시험](../testing/assets/grade206/restored.json)을 마쳤습니다. [정리한 파일](../testing/assets/grade206/storage.json)의 합계는 2,922,821,971바이트입니다. 정리 전후 디스크 여유량은 2,927,087,616바이트 증가했습니다. 두 값의 차이에는 파일 시스템 할당과 같은 시점에 발생한 다른 작업의 영향이 있을 수 있습니다.

[정리 도구](../../scripts/maintenance/retired_class_demos.py)는 아래 네 가지 시험 폴더에만 적용됩니다. 원본 ZIP, `SHA256SUMS`와 수업 시험 기록은 보존합니다. 현재 개발본을 빌드하거나 수업을 운영할 때는 이 사본을 복원할 필요가 없습니다.

| 판 | `build/python-class-demo/` 아래 원본 ZIP 폴더 |
| --- | --- |
| R10.15 | `mac-class-r1015/delivery` |
| R10.16 | `mac-class-r1016/delivery` |
| R10.17 | `python-semester-r1017/delivery/mac` |
| R10.18 | `python-semester-r1018/delivery/mac` |

과거 시험을 재현하는 경우 아래처럼 저장소에서 해당 판의 경로로 바꿔 실행합니다. `absent`는 시연 폴더에 앱이 없고 보관 원본을 확인했다는 뜻입니다. `eligible`이면 검증된 사본이 이미 있으므로 새로 풀지 마세요.

```bash
set -eu
python3.12 -ISB scripts/maintenance/retired_class_demos.py R10.18
```

```bash
(
set -eu
umask 077
base="$PWD/build/python-class-demo/python-semester-r1018"
app="$base/시연/Autograde Class.app"
test ! -e "$app" && test ! -L "$app" || exit 1
/usr/bin/ditto -x -k "$base/delivery/mac/Autograde-Class-Mac-arm64.zip" "$base/시연"
/usr/bin/codesign --verify --deep --strict "$app"
)
```

재현을 끝내고 앱을 닫은 다음 `python3.12 -ISB scripts/maintenance/retired_class_demos.py R10.18 --apply`로 정리합니다. 24시간 이내에 수정했거나 사용 중인 파일, Git 추적, 보호 표식, 추가 파일, 원본·시험 기록·서명 불일치가 있으면 정리를 중단합니다. [자동 시험 결과](../testing/assets/grade206/tests.json)에는 변경이나 사용 중인 앱을 유지하는 경우도 포함됩니다.

## 학교 설치 전 확인과 재실행

[Mac·Ubuntu의 표준판과 Google 연동판 수령 시험](../testing/school-intake.md#기록-대조)은 기존 ZIP과 6개 결과로 대조합니다. 기종별로 한 번에 한 개의 주문만 만들었고, 시험용 서명 키와 대장, 복원 사본, 학교 작업 폴더와 이번 시험의 Ubuntu 컨테이너 및 임시 이미지를 정리했습니다. 다른 작업의 Docker 이미지는 유지했습니다.

교체 전 안내서와 최종 안내서가 들어 있는 [빌드 중간 ZIP 두 개](../testing/assets/grade205/cleanup.json)는 도구 바이트와 안내서 차이를 확인하고 정리했습니다. 파일 크기 합계는 251,148바이트이고 정리 전후 볼륨 여유 공간 차이는 +233,472바이트입니다. 최종본은 `../output/Autograde-School-Intake-3405e7cc80d5.zip`에 있습니다. 실제 학교의 진행 기록과 공급사의 대장은 개발 자료 정리에서 제외합니다.

## 구판 교수자 검증 사본

R9.0~R9.2의 Mac용 오프라인 ZIP은 각 버전의 `build/python-class-demo/teaching-r9*/0.5.34/teacher/`에 유지합니다. 2026년 12월 31일, `verified/Autograde-Python-0.5.34/`에 따로 풀어 둔 [검증용 사본 세 개](../testing/assets/grade204/storage.json)를 정리했습니다. 원본, 배포 ZIP, 두 지문 목록과 나머지 검증 파일은 그대로 두었습니다. 정리한 파일 크기는 **154,150,290바이트**이며 첫 정리 중 관측한 디스크 여유 공간 증가량은 **153,513,984바이트**입니다.

[정리 도구](../../scripts/maintenance/teaching_checks.py)는 버전마다 지문 목록 두 개와 검증 폴더의 파일 13개, 원본과 검증 사본의 모든 바이트를 대조합니다. 세 버전 모두 사본을 복원하고 재확인 후 다시 정리했습니다. 복원 정보는 `build/python-class-demo/.teacher-check-R9.*.json`에 있습니다. 수정이나 보존 표식, Git 추적, 링크, 사용 중인 파일, 원본 변경 또는 복원 기록 없이 사라진 사본이 발견되면 멈춥니다.

이전 검증 폴더의 `SHA256SUMS`는 사본이 있을 때의 기록입니다. 전체 검증 폴더가 필요한 경우에만 아래에서 버전 하나를 선택해 복원합니다. `--restore`는 기존 파일을 덮어쓰지 않습니다.

```bash
set -eu
release=R9.0
python3.12 -ISB scripts/maintenance/teaching_checks.py "$release"
python3.12 -ISB scripts/maintenance/teaching_checks.py "$release" --restore
```

해당 버전의 검증이 끝나면 사용 중인 파일을 닫고 같은 셸에서 아래를 실행합니다. 옵션 없이 다시 확인하면 `retired`가 표시됩니다.

```bash
python3.12 -ISB scripts/maintenance/teaching_checks.py "$release" --apply
python3.12 -ISB scripts/maintenance/teaching_checks.py "$release"
```

## 발급 대장 검증

[학교별 발급 시험](../testing/dispatch-ledger.md)은 한 세트의 자료를 재사용합니다. 최종 ZIP은 `../output`에 한 개만 보관합니다. 준비한 수업 자료와 시험용 키는 임시 폴더에서 사용 후 자동으로 지웁니다. 이번 [정리 기록](../testing/assets/grade204/cleanup.json)에서 시험 종료 직전 임시 작업 파일은 320,965,377바이트였습니다. 별도로 최종본과 대조한 중간 파일 3개(106,901바이트)를 정리했습니다. 실제 학교 주문·대장·백업은 자동 정리 대상에 포함하지 않습니다.

## 학교별 수령 시험

2026년 12월 31일에 [기관별 발급·수령과 Mac 표준판 제출 시험](../testing/school-dispatch.md)을 마쳤습니다. 완성된 독립 수령 도구 ZIP과 검증 기록을 보관하고, 학교별 `shipment`는 상시 생성하지 않습니다. 시연 자료는 임시 서명으로 조합별 한 건씩 만들고 확인 후 정리합니다.

[정리 기록](../testing/assets/grade203/cleanup.json)에 따르면 Mac 표준판 시험의 작업 파일은 1,025,986,042바이트였으며, 정리 후 파일 공유가 열어 두었던 빈 경로 4개만 남았습니다. 별도로 작업 중인 수령 도구와 안내 시험의 중간 사본 7개, 183,504바이트를 최종본과 대조한 후 정리했습니다. 두 값 모두 작업 파일 기준입니다.

## 설치와 첫 수업을 연결한 시험

[설치 도우미](opening-desk.md) 최종 ZIP과 [검증 기록](../testing/opening-desk.md#기록-대조)을 보관했습니다. 2026년 12월 30일 표준판과 Google 연동판의 제출 시험, 표준판의 백업 후 정상 진단 시험은 통과 기록을 남기고 시험 서버와 모의 백업을 자동 정리했습니다. 시험 시점의 작업 파일 크기는 합계 2,780,758,021바이트입니다. 두 시험은 Mac의 파일 공유가 사용하던 빈 폴더만 4개씩 남겼습니다.

정상 경로 입력 안내를 처리하도록 시험을 고친 뒤 전체 절차를 다시 통과했습니다. [두 번째 정리](../testing/assets/grade202/cleanup.json)에서는 교체된 시험 설치 사본 923,705,885바이트와 도우미의 이전 시안·중복 사본 2,304,243바이트를 정리했습니다. 직전·직후 디스크 여유량 차이는 +979,582,976바이트입니다. 파일 크기와 디스크 여유량은 따로 비교합니다. 원본 및 시험에 필요한 설치 ZIP, 이전 인수 기록과 AMD64 중단 자료를 보존했습니다.

## 구판 실습용 IDE 사본

2026년 12월 30일에 [작업 사본 네 개](../testing/assets/grade201/storage.json)를 정리했습니다. 합계 2,413,702,032바이트(2.25GiB)입니다. 첫 정리 직전과 직후에 측정한 디스크 여유량 차이는 +1,220,608바이트입니다. 파일 시스템의 공유 블록, 스냅샷과 다른 작업이 영향을 줄 수 있어 정리한 파일 크기와 실제 확보한 용량을 구분합니다.

| 작업 키 | 내용 | 보관한 원본 위치 |
| --- | --- | --- |
| `rehearsal-r8.1` · `teaching-r90` | Mac 시연 ZIP | `build/python-class-demo/0.5.34/Autograde IDE.app.zip` |
| `seat-r8.3` | Linux 좌석 시험 TAR.GZ | `build/python-class-demo/0.5.34/linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz` |
| `teaching-r95` | Mac 재빌드 시연 ZIP | `build/python-class-demo/mac-proof-93/Autograde IDE.app.zip` |

[관리 도구](../../scripts/maintenance/workshop_staging.py)는 네 가지 키만 처리합니다. Mac의 두 원본은 같은 버전과 파일명을 써도 지문이 다릅니다. 사본별로 지정된 원본, 두 지문 목록과 나머지 시연 자료를 확인합니다. Git 관리 파일, 최근 24시간 내 변경, 링크, 사용 중이거나 보존 표시가 있는 파일은 제외합니다. [합성 검사 127건](../testing/assets/grade201/storage-tests.json)이 통과했습니다.

평소에는 보관본과 기록을 대조하는 첫 명령만 사용합니다. 예전 시험 도구가 파일 전체를 요구하면 두 번째 명령으로 한 개만 복원합니다. 해당 시험을 성공적으로 마치고 사용이 끝났을 때만 세 번째 명령을 실행합니다. 원본과 정리 기록은 유지하세요.

```bash
python3.12 -ISB scripts/maintenance/workshop_staging.py seat-r8.3
python3.12 -ISB scripts/maintenance/workshop_staging.py seat-r8.3 --restore
python3.12 -ISB scripts/maintenance/workshop_staging.py seat-r8.3 --apply
```

[4개 사본을 개별 복원해 49개 항목을 확인](../testing/assets/grade201/restored.json)한 뒤 다시 정리했습니다. 기존 R8.3 수업 안내는 [정리 전](../testing/assets/grade201/walkthrough-before.json)과 [정리 후](../testing/assets/grade201/walkthrough-after.json) 세 가지 화면 크기에서 동작했습니다. 이번 [기관 설치 도우미 2판](inspection-desk.md)의 [작업 사본 30개](../testing/assets/grade201/cleanup.json)도 배포본과 검사 기록을 대조한 뒤 정리했습니다.

## 기관 검토용 Mac IDE 작업 사본

2026년 12월 30일에 R8.6·R8.9 검토 폴더 안의 `Autograde IDE.app.zip` 두 개를 정리했습니다. [사본별 검증 기록](../testing/assets/grade200/storage.json)의 **총 논리 크기는 1,246,990,554바이트(1.16GiB)**입니다. 원본은 `build/python-class-demo/0.5.34/Autograde IDE.app.zip`에 있습니다. 중복 블록, 스냅샷과 동시 작업 때문에 논리 크기만으로 실제 여유 공간 증가량을 알 수 없습니다.

[정리 도구](../../scripts/maintenance/institution_staging.py)는 두 경로만 취급합니다. 원본 ZIP, 두 폴더의 지문 목록과 나머지 파일을 함께 확인합니다. 원본과 사본을 바이트 단위로 대조하고, Git에서 관리하거나 사용 중인 파일, 링크, 24시간 이내 변경 또는 보존 표시가 있는 경우 중단합니다. [자동 시험 78건](../testing/assets/grade200/storage-tests.json)을 통과했습니다. 실파일도 판별로 복원해서 R8.6의 12개와 R8.9의 13개 항목을 모두 원래 목록과 대조한 뒤 사본만 정리했습니다.

일반 확인에는 첫 명령만 사용하세요. 원래 목록을 직접 검사하려면 한 판만 복원하고, 해당 검사가 끝난 뒤 정리하세요. R8.9도 같은 방식으로 판 이름을 바꿉니다.

```bash
python3.12 -ISB scripts/maintenance/institution_staging.py R8.6
python3.12 -ISB scripts/maintenance/institution_staging.py R8.6 --restore
(cd build/python-class-demo/institution-r8.6/verified/0.5.34 && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/maintenance/institution_staging.py R8.6 --apply
```

이번 [Ubuntu 모의 수업](../testing/ubuntu-inventory.md)의 ARM64 기본 디스크와 두 시험 환경도 검증 후 자동 정리됐습니다. 임시 파일의 [누적 논리 크기](../testing/assets/grade200/pair/result.json)는 52,318,231,010바이트입니다. 새 설치 없이 기록을 재검증할 수 있습니다.

## 기관용 설치 구성 확인

[저장한 결과 대조](../testing/offline-disclosure.md#기록과-원본-대조)와 화면 검사에는 주문 생성이나 서버 재설치가 필요 없습니다. 설치 후 명세는 패키지 원본과 점검 기록을 이용해 메모리에서 재구성합니다. 재검사할 때 임시 패키지 사본을 누적하지 마세요. 서명 시험은 한 번에 한 주문만 임시로 생성합니다.

## 서명된 오프라인 설치 자료 시험

[검증 기록 대조](../testing/offline-order.md#기록과-도구-대조) 시 6개 설치 패키지를 다시 만들지 않습니다. 새 시험은 조합 하나를 임시 폴더에 준비하고, 시험용 주문과 준비본을 제거한 뒤 다음 조합을 시작합니다. 2026년 12월 30일 확인용 도구·목록·지문 파일 3개(64,715바이트)를 `../output/Autograde-Offline-Intake-3405e7cc80d5`에 남겼습니다. 대용량 주문 사본과 임시 서명 키는 보존하지 않습니다. 시험 후 [변경 전 Python 캐시 1개](../testing/assets/grade198/storage.json) 163,314바이트를 정리했습니다.

## 구판 Mac 시연 ZIP의 작업 사본

2026년 12월 30일, R10.19와 R10.20의 기관 검토 자료를 만들 때 복사한 ZIP 두 개를 정리했습니다. [정리 및 복원 기록](../testing/assets/grade197/retired.json)의 논리 크기 합계는 **1,376,827,122바이트(1.28GiB)**입니다. 공유 블록과 다른 작업의 영향을 받으므로 디스크 여유 공간 증가량과 다를 수 있습니다.

- [정리 도구](../../scripts/maintenance/semester_staging.py)는 두 판의 모의 수업 성공 기록, 두 지문 목록, 원본과 사본의 모든 바이트를 대조합니다. [검사 84건](../testing/assets/grade197/storage-tests.json)을 통과했습니다. 24시간 미만의 파일, 변경된 사본, Git 관리 파일, 링크, 사용 중인 경로, 보존 표시가 있는 경로는 정리하지 않습니다.
- [이전 학기 패키지 회귀시험 74건](../testing/assets/grade197/reproduction-tests.json)도 정리 후 통과했습니다. 원본 ZIP은 각각 `build/python-class-demo/python-handoff-037/trial`과 `build/python-class-demo/python-handoff-038/final-trial`에 있습니다. 교수자·학생 전달 폴더와 검토 결과는 유지했습니다. 복원한 두 폴더 모두 기존 `SHA256SUMS` 전체를 통과한 뒤 사본만 다시 정리했습니다.
- [과거 시험 재현 명령](../testing/python-release-rehearsal.md)은 정리 이력이 있으면 필요한 판을 먼저 복원합니다. 따로 복원하려면 아래 두 번째 명령을 사용하세요. 해당 재현 작업을 마친 뒤 같은 판에 한해 세 번째 명령으로 정리할 수 있습니다. R10.19도 판 이름만 바꾸면 됩니다.

```bash
python3.12 -ISB scripts/maintenance/semester_staging.py R10.20
python3.12 -ISB scripts/maintenance/semester_staging.py R10.20 --restore
python3.12 -ISB scripts/maintenance/semester_staging.py R10.20 --apply
```

## 설치 ZIP에 포함된 구판 작업 파일 정리와 복원

2026년 12월 30일에 정리한 [작업 사본 25개](../testing/assets/grade195/storage.json)는 4,158,284,475바이트(3.87GiB)입니다. 작업 구간의 볼륨 여유 공간은 약 3.89GiB 늘었습니다. 같은 볼륨에서 다른 작업도 진행하므로 두 값은 차이가 납니다.

| 보존한 원본 | 정리한 작업 사본 | 확인 방법 |
| --- | ---: | --- |
| Mac 설치 ZIP과 설치 시험 기록 | [PYZ 18개](../testing/assets/grade195/payloads.json) · 3,686,030,694바이트 | ZIP 안의 `Trial.pyz`와 사본을 직접 대조했습니다. 제거한 후 원래 목록 100개 항목을 모두 확인했습니다. |
| 표준판 오프라인 패키지 2개와 갱신 ZIP 4개 | [ZIP 6개](../testing/assets/grade195/copies.json) · 298,184,021바이트 | `../output`의 원본과 대조했습니다. `python-field-195`의 목록 14개 항목은 보관 원본 두 개를 대신 읽어 확인했습니다. |
| R10.49.54 설치 도구, 진단 스크립트와 입력 목록 | [진단용 TAR 1개](../testing/assets/grade195/station.json) · 174,069,760바이트 | 세 파일로 다시 만들어 원본과 바이트 단위로 비교했습니다. 진단 기록, 실패 로그와 결과 디스크를 보존했습니다. |

### 남겨 둔 원본 확인

개발 Mac에서 저장소 루트로 이동해 실행합니다. 원본 폴더에서 `shasum -c SHA256SUMS`를 바로 실행하면 정리한 파일이 누락으로 나옵니다. **목록을 고치지 마세요.** 아래 도구는 설치 ZIP 안의 내용을 읽어 중간 파일까지 대조합니다. `packed`는 ZIP에서 내용 확인, `present`는 풀어 둔 사본까지 확인, `check`는 개별 확인 필요를 뜻합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade195"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/retained-evidence.sha256"
(cd ../output && shasum -a 256 -c "$proof/retained-archives.sha256")
python3.12 -ISB scripts/maintenance/setup_payloads.py --verify
```

[검토한 작업 경로](../../scripts/maintenance/setup_payloads.json)만 대상입니다. [정리 도구](../../scripts/maintenance/setup_payloads.py)는 옵션 없이 실행하면 조회만 합니다. 해당 사본이 그대로 있는 개발 Mac에서만 `--apply`로 두 차례의 설치 검증과 원본 지문을 확인한 뒤 정리합니다. Git 관리 파일, 작업 중인 경로, 보존 표식, 링크, 24시간 미만의 파일이나 변경된 사본은 정리하지 않습니다. [관련 자동 시험](../testing/assets/grade195/tests.json) 234건이 통과했습니다.

### 필요한 한 건만 복원

- PYZ는 `python3.12 -ISB scripts/maintenance/setup_payloads.py --restore --case python-trial-class-r1041-6`처럼 폴더 이름으로 하나씩 복원합니다. 이미 있는 파일을 덮어쓰지 않습니다. 복원 시각을 새로 기록하므로 같은 명령으로 정리를 다시 실행해도 복원본이 남습니다. 시험용과 수업용 설치판 각각 한 건에서 복원한 파일과 원본의 일치, 기존 지문 목록 전체 통과를 확인했습니다.
- ZIP은 [대조표](../testing/assets/grade195/copies.json)의 `retained`를 `../output` 아래에서 찾고 `copy`가 비어 있을 때만 복사하세요. 권한을 `0600`으로 두고 `sha256`을 확인합니다.
- TAR은 [입력 세 개](../testing/assets/grade195/station.json)의 `members` 순서로 Python 3.12 `tarfile.USTAR_FORMAT`을 사용합니다. 파일마다 `TarInfo(이름)`의 기본값에서 `mode=0o600`과 `size`만 지정합니다. 새 위치에 만들고 [진단 당시 지문](../testing/assets/practice55/prior-54-diagnostic.json)의 `input_tar_sha256`과 대조하세요. 원래 시험을 실행하거나 가상 서버를 띄울 필요가 없습니다.

## 구판 설치 작업 사본과 진단 중간 파일

2026년 12월 30일, 작업 파일 35개의 논리 크기 합계는 **198,600,718바이트(189.40MiB)**입니다. 아래 이전 정리와 별도이며 디스크 여유 공간의 실제 증가량과는 다릅니다.

- [원본에서 다시 얻을 수 있는 사본](../testing/assets/grade193/retired.json) 27개, 198,270,334바이트를 정리했습니다. `R10.49.48·49` 설치 ZIP 6개와 서버 압축 파일 10개, `R10.49.48` 갱신 ZIP 한 개, `R10.49.55` 인수 도구 시험 폴더의 동일 사본 10개입니다. Git 제외, 24시간 경과, 소유자·링크·보존 표시·사용 여부와 검증 기록을 확인했습니다. 파일마다 보관 원본의 해당 바이트와 대조하고 일치한 것만 지웠습니다. 최초 시험 사본 중 내용이 다른 파일과 AMD64 설치 실패 기록을 보존했습니다.
- [최종 진단 도구](../testing/assets/grade193/package.json)와 [자동 시험](../testing/assets/grade193/tests.json) 확인 후 구형 시험본과 그 미리보기·모의 출력 등 [임시 파일 8개](../testing/assets/grade193/intermediate.json), 330,384바이트를 정리했습니다. [추가 정리 대상 Python 캐시](../testing/assets/grade193/bytecode.json)는 0개입니다.
- [저장된 사본 대조 명령](../testing/portal-health.md#파일과-기록-대조)은 원본 15개와 증빙 8개를 이용해 정리한 27개를 메모리에서 다시 확인합니다. 특정 사본이 다시 필요하면 `retained`의 지문을 비교하고 `entry`가 지정된 경우 ZIP의 해당 파일만 읽으세요. `copy` 위치가 비어 있는 경우에만 원래 내용으로 복사해 `bytes`와 `sha256`을 확인하세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade193"
shasum -a 256 -c "$proof/retained-evidence.sha256"
(cd ../output && shasum -a 256 -c "$proof/retained-archives.sha256")
```

## 보관본이 있는 구판 작업 사본

2026년 12월 30일, [정리한 파일과 보관본의 지문](../testing/assets/grade192/retired.json)을 대조해 `build` 아래 구판 작업 사본 8개를 제거했습니다. 논리 크기 합계는 100,617,452바이트입니다. Git 제외 여부와 단일 링크, 소유자, 보존 표시, 열려 있는 파일, 성공 기록과 원본 바이트를 확인했습니다. [기존 캐시의 추가 정리 대상](../testing/assets/grade192/bytecode.json)은 0개였습니다.

- `R10.49.49·56·59` 갱신 ZIP 3개, `R10.49.53·54` 재구성 도구 2개, `R10.49.52`의 서버 임시 압축 파일 2개와 실습 ZIP 사본 한 개입니다. [AMD64 설치 실패 증빙](../testing/history-x86.md)과 배포 원본은 정리 대상에서 제외했습니다.
- [AMD64 가상 서버 시험](../testing/history-x86.md#두-번째-시험과-현재-조치)에서 두 차례 중단돼 `build/grade192/x86`에 진단용 입력과 실패 기록 477,485,505바이트가 별도로 남았습니다. 위 구판 사본 정리량은 전체 디스크의 순증감과 다릅니다. 가상 서버는 모두 종료됐습니다.
- 복원하려면 저장소 옆 `output`에서 `retained` 파일의 `retained_sha256`을 확인합니다. `entry`가 있으면 ZIP의 해당 항목만, 없으면 파일 자체를 사용합니다. 목적지 `copy`가 비어 있는 경우에만 원래 상대 경로로 복사해 소유자 읽기·쓰기 권한으로 두고 `sha256`과 대조하세요.

저장소 루트에서 아래 명령으로 원본 8개와 성공 기록 6개를 다시 확인할 수 있습니다. 파일을 풀거나 재설치하지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade192"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/retained-evidence.sha256"
(cd ../output && shasum -a 256 -c "$proof/retained-archives.sha256")
```

## 변경 전 Python 캐시 정리

2026년 12월 30일, [자동 시험 480건](../testing/assets/grade191/tests.json)이 통과한 뒤 [기존 소스와 맞지 않는 Python 캐시](../testing/assets/grade191/bytecode.json) 628개, 32,179,159바이트를 정리했습니다. 직후 같은 기준으로 다시 검사한 결과는 0개입니다. 별도로 [교수자 도구 미리보기와 임시 캡처](../testing/assets/grade191/previews.json) 두 개, 151,297바이트를 정리하고 [최종 HTML](../guide/restore-check.html)을 남겼습니다.

개발용 Mac에서 시험을 마친 후 저장소 루트에서 실행합니다. 첫 명령은 목록의 개수와 논리 크기만 계산합니다. 두 번째는 확인을 반복하고 열려 있거나 바뀐 캐시를 건너뜁니다.

```bash
python3.12 -ISB scripts/maintenance/stale_bytecode.py
python3.12 -ISB scripts/maintenance/stale_bytecode.py --apply
```

- Git이 관리하는 `src/autograde`, `scripts`, `tests`의 Python 원본과 짝을 이루는 Git 제외 캐시만 확인합니다. 생성 후 24시간 이상 지났고 원본을 바꾸기 전의 시각이 기록된 CPython 3.11·3.12 캐시만 해당합니다. 캐시 본문을 실행하지 않습니다.
- 원본이 없거나 Git이 관리하는 캐시, 다른 이름과 연결된 파일, 해시 기반 캐시, `.keep`·`.building`이 있는 경로는 보존합니다. 삭제는 일반 사용자로 Mac에서만 실행합니다. 검사 실패 시 강제로 정리하지 마세요.
- [운영 이력판 40명 동시 수업과 복원](../testing/history-class.md)의 임시 작업 파일은 두 시험이 성공한 직후 자동 정리됐습니다. 정리 전 합계는 2,504,543,619바이트입니다. 원래 시험 경로에 남은 파일은 판별 두 개의 기록으로 합계 16,280바이트입니다. Docker 공유 경로의 빈 디렉터리 8개는 보존했습니다. [같은 명령을 다시 실행](../testing/assets/grade191/class/reuse.json)했을 때 설치 작업 없이 두 기록을 재사용했습니다. 이 수치는 이전 구판 정리량이나 실제 디스크 여유 공간 증가량에 합산하지 않습니다.

## 구판의 웹 빌드와 시험 사본 정리

2026년 12월 30일, 기존 임시 사본에서 일반 파일 16,328개와 내부 링크 337개를 정리했습니다. 일반 파일의 논리 크기는 **1,000,470,744바이트(954.12MiB)**입니다. 아래 구버전 통계와 별도로 집계했으며 이번 Ubuntu 시험에서 만들고 지운 디스크는 제외했습니다.

| 구분 | 정리한 사본 | 보존한 파일과 재현 기준 |
| --- | --- | --- |
| [Node 26 웹 시험](../testing/assets/grade190/web-retired.json) | 전용 작업 폴더의 `web/node_modules`와 `web/.next`만 정리 | 기동 성공 로그와 소스 66개 보존. 소스는 Git `a405966f6e01e544370363abb91684c25f00c6a5`의 `web/` 내용과 같습니다. 재현하려면 당시 사본 안에서 Node 26.13.0으로 `npm ci`와 `npm run build`를 실행합니다. 현재 웹의 의존성 목록과 다릅니다. |
| [공용 PC 교대 시험](../testing/assets/grade190/suite-retired.json) | `build/shared-turnover/suite-final`의 pytest 임시 파일 | [합성 수업 538건 통과](../testing/shared-turnover.md)와 `suite-final.log`를 보존했습니다. 임시 폴더에 있던 읽기 전용 디렉터리 372개만 소유자 쓰기를 허용한 뒤 정리했습니다. |
| [이전 메뉴와 설치 안내 화면](../testing/assets/grade190/previews-retired.json) | PNG 사본 51개 | 보존한 이미지와 화면 검사 기록은 `docs/testing/assets`에 있습니다. 검증 기록의 `retained` 지문을 대조하고 필요할 때만 해당 이미지 하나를 빈 `copy` 경로에 복사합니다. |

Git에서 관리하는 파일과 현재 웹, 배포 원본, 고객 자료는 정리 범위에서 제외했습니다. 실패한 시험이나 사용 중인 사본은 기존 대기 기록에 따라 관리합니다. 새 합성 시험에는 [시험 전용 임시 경로](../../scripts/maintenance/qa_run.py)를 사용합니다. 읽기 전용 수업 묶음이 포함되더라도 파일에 연결된 다른 경로의 권한을 변경하지 않습니다.

## 지금 얼마나 남았는지 확인하려면

저장소 루트에서 Mac 또는 Linux 일반 계정으로 실행하세요. 읽기 전용입니다.

```bash
python3.12 -ISB scripts/maintenance/grade_storage.py
```

- **현재 파일**은 `build/seat*`의 알려진 가상 디스크와 `build/grade번호`에서 만든 ARM64 준비·시험 파일, AMD64 호스트 전송 파일을 합산합니다. 영수증에 적힌 과거 정리 건수와 구분하세요. AMD64 컨테이너 내부 디스크, 배포용 원본, 수업 자료, 다른 빌드 경로는 이 수치에 포함되지 않습니다.
- **할당량**은 파일 시스템이 각 파일에 보고한 블록 합계입니다. 복제된 블록을 공유하는 파일과 희소 파일이 있어 실제로 확보할 수 있는 공간은 다를 수 있습니다. 대기 기록별 합계는 위와 같은 파일을 다시 분류한 값입니다.
- **대기 기록 미확인**에는 실행 중인 파일도 들어갑니다. 파일 이름이나 나이만 보고 지우지 마세요. 이전 대기 작업은 [상태부터 확인](#현재-시험용-디스크-확인)합니다. 배포 원본, 학생 파일, 백업, 공유 캐시와 실행 중인 VM은 일괄 정리하지 않습니다.

[운영 이력판의 Ubuntu ARM64 시험](../testing/history-ubuntu.md)에서는 두 가상 서버와 준비용 디스크를 검증 후 정리했습니다. [논리 크기 합계](../testing/assets/grade190/pair/result.json)는 52,125,964,818바이트입니다. `build/grade190/pair`의 작은 기록과 준비 스크립트를 남겨 동일 명령을 실행하면 [기존 결과가 재사용](../testing/assets/grade190/reuse.json)됩니다. ARM64 공통 준비 파일과 시험 파일 수는 모두 0개입니다.

[기관 설치 도우미 검증](../testing/history-desk.md#파일과-기록-대조)은 보관한 매체를 읽는 방식으로 재확인합니다. `3405e7cc80d5`의 `Intake`, `Install-Check`, `Site-Check`, `Desk` 네 도구와 ZIP을 합쳐 이번 장비에서 약 796 KiB입니다. 이들은 셋업과 재검증에 쓰는 원본입니다. 시험용 주문과 키, 임시 컨테이너 이미지, Chrome에서 열었던 ZIP 사본과 테스트 파일은 자동으로 정리했습니다. 도구 확인만 필요할 때는 서버와 VM을 실행하지 마세요.

[운영 점검 이력·보고서 검토판 `3405e7cc80d5`](../testing/operations-install.md#기록과-배포-파일-대조)은 위 점검 집계와 별도로 [Mac 임시 설치 네 건](../testing/assets/grade188/storage.json)을 정리했습니다. 정리 전 파일의 논리 크기 합은 3,874,831,550바이트입니다. 정리 후 작업 파일은 0개이고 Docker와 공유한 빈 디렉터리 16개를 남겼습니다. `../output`의 `Autograde-Portal-Review-3405e7cc80d5`와 `Autograde-Portal-Maintenance-3405e7cc80d5` 폴더, 갱신 도구 ZIP, 직전 판 원본은 갱신·복귀와 대조를 위해 보존합니다.

[구판 운영 화면·학생 화면·설치 점검표·로딩 화면 사본 16개](../testing/assets/grade188/retired.json)도 정리했습니다. 논리 크기는 1,441,484바이트입니다. 시험 보고서와 문서의 보관본을 다시 확인한 후 빌드 폴더의 사본만 지웠습니다. 복원할 때는 `retained`의 SHA-256을 확인하고 같은 행의 `copy` 경로가 비어 있을 때만 복사하세요. 이 두 정리 수치는 아래 구버전 합계와 별도입니다.

[수업 준비 점검판 `e0d6c0c18db4`](../testing/course-submission-readiness.md#기록과-배포-파일-대조)의 임시 패키지와 두 설치 시험의 작업 파일은 정리했습니다. `../output/Autograde-Portal-Review-e0d6c0c18db4`의 약 23MiB는 두 설치 ZIP, 소스와 검증에 필요한 배포 원본입니다. [갱신·복귀 확인](../testing/course-submission-readiness.md#갱신과-복귀-검증)에 쓰는 새 버전의 `Autograde-Portal-Maintenance-e0d6c0c18db4.zip`과 같은 이름의 안내 폴더도 보존합니다. `00-Autograde.html`은 이전 `abc69d6ee0b9` 인수 기록에 포함되어 있으므로 새 판은 해당 버전 폴더의 `candidate/portal/START.html`에서 확인합니다.

같은 판의 [인수와 현장 검증](../testing/readiness-delivery.md#기록과-배포-파일-대조)은 `grade180`의 기록으로 대조합니다. `Autograde-Portal-Intake-e0d6c0c18db4`와 `Autograde-Portal-Site-Check-e0d6c0c18db4`의 안내 폴더와 ZIP을 보존하세요. Ubuntu ARM64의 [임시 디스크 정리](../testing/assets/grade180/pair/result.json) 후에는 [같은 결과를 재사용](../testing/assets/grade180/arm64-reuse.json)합니다. VM 두 대와 준비 파일의 논리 크기 합계는 52,125,852,130바이트입니다. 실제 확보한 디스크 용량은 따로 측정하지 않았습니다.

**운영 이력판의 기관 설치 도우미**는 `../output/Autograde-Portal-Desk-3405e7cc80d5/START.html`입니다. `../output/00-Autograde-e0d6c0c18db4.html`은 직전 판의 공급사 화면입니다. [직전 판 한 번에 대조](../testing/portal-desk.md#기록과-배포-파일-대조)로 `Autograde-Portal-Desk-e0d6c0c18db4` 폴더와 ZIP, 설치·갱신 파일 및 좌석 안내를 확인하세요. `00-Autograde.html`은 이전판의 대조 기준으로 남깁니다. 도우미에 포함된 인수·현장 2판·중단 점검 도구의 원본 ZIP은 재조립과 검증에 필요합니다.

**공급사 검토와 보고서 현황 시험** · [기종별 명세와 고지 원문](portal-disclosure.md)의 대조와 브라우저 확인을 마치고, [이번 시험의 임시 사본](../testing/assets/grade184/storage.json)만 정리했습니다. `build/grade184`의 Next.js 빌드, npm 캐시 사본, 교체된 미리보기 등을 합쳐 논리 크기 약 556 MiB입니다. 이때 볼륨 여유 공간은 약 499 MiB 늘었습니다. 아래의 구버전 정리 합계에는 포함하지 않았습니다. `../output/Autograde-Components-e0d6c0c18db4`와 재현에 필요한 의존성 원본을 보존합니다. `build/grade180/x86`의 [두 실패 자료](../testing/readiness-delivery.md#amd64-설치-중단과-재시험)는 이 정리 범위에 포함되지 않습니다.

[설치 파일 대조](portal-disclosure.md#설치-파일-대조) 화면은 `../output/Autograde-File-Match-e0d6c0c18db4.html` 한 파일이다. `build/sources53/npm-origins/`의 `server-only.tgz`, `taskfile.js`, `pnpm-lock.yaml`은 현재 검토판의 내장 코드를 다시 확인하는 원본이므로 보존한다. `build/delivery59`의 구판 갱신 ZIP 사본 2개는 가상화 프로세스가 같은 작업 경로를 사용하고 있어 그대로 두었다.

[이전 학생 점수 화면과 교수자 결과 확인 화면의 사본 8개](../testing/assets/grade187/storage.json)만 추가로 정리했다. 논리 크기 합계는 629,871바이트다. 성공한 시험의 보관 파일과 SHA-256을 다시 확인했다. 필요하면 기록의 `retained` 파일을 같은 행의 `copy` 경로로 복원한다. 아래 정리 합계에는 산입하지 않았다.

## 구버전 시험 사본을 정리했을 때

2026년 12월 30일 세 차례에 걸쳐 구버전·중복 사본과 캐시 **17.10 GiB**를 정리했습니다. 이 수치는 지운 파일의 논리 크기 합계입니다. 구간별로 관찰한 볼륨 여유 공간 증가량은 약 **8.50 GiB**입니다. 공유 블록과 다른 작업의 영향이 있어 현재 여유 공간과는 다릅니다. 아래의 용량들은 이 합계에 포함됩니다. 실행 중이거나 사용 중인 가상 디스크의 예상 회수분은 포함하지 않습니다.

**2026년 12월 30일 추가 확인** · 원래 설치 ZIP, 재개·복원 기준본, 기존 시험의 검증 자료와 사용 중인 가상 디스크는 유지했습니다. 아래 정리는 원래 시험에 쓰인 경로에 한정했습니다. 과거 시험을 반복할 때만 원본 지문을 확인하고 비어 있는 새 경로에 필요한 사본을 복원하세요.

| 정리한 사본 | 논리 크기 | 원본과 복원 방법 |
| --- | ---: | --- |
| [Ubuntu R9.4 압축 해제본](../testing/assets/grade182/r94-retirement.json) 8개 파일 | 550,825,158 B | `build/python-class-demo/linux-proof-94`의 원본 ZIP과 두 시험 기록을 보존했습니다. [R9.4 압축 해제 절차](../testing/python-ubuntu-trial-r94.md#설치-전)로 복원합니다. |
| [현장 점검 ZIP 사본 4개와 합성 시험 파일 2개](../testing/assets/grade182/fixture-retirement.json) | 122,271,530 B | `delivery`에 적힌 `../output` 아래의 경로에 원본이 있습니다. 합성 파일 두 개는 ZIP 형식을 시험하기 위해 만든 반복 바이트입니다. `generated_by`에 적힌 시험에서 다시 생성합니다. |
| [R10.49.18과 R10.49.19 설치 중간 ZIP](../testing/assets/grade182/intermediate-retirement.json) 2개 | 229,900,887 B | `archive`의 설치 ZIP에서 `name`의 항목만 추출한 뒤 `member_sha256`과 대조합니다. 두 버전의 보관 파일과 합성 시험 기록을 재검증했습니다. 오프라인 의존성은 그대로입니다. |
| pytest의 `lastfailed`와 `stepwise` | 6,968 B | 오래된 실패·중단 지점 캐시입니다. Git에서 제외된 파일만 정리했습니다. 실제 시험 기록은 유지했습니다. |

이번 작업의 파일 논리 크기는 **861.17 MiB**입니다. 캐시를 제외한 세 구간의 볼륨 여유 공간 변화량 합계는 **+333.72 MiB**입니다. 공유 블록과 동시 작업의 영향을 받을 수 있습니다. [정리 도구 회귀시험 153건](../testing/assets/grade182/copy-tests.json)이 통과했습니다. [추가 확인 지문](../testing/assets/grade182/storage.sha256)은 `docs/testing/assets/grade182`에서 `shasum -a 256 -c storage.sha256`으로 확인합니다.

**Mac용 Python 1.1~1.4** · 2026년 12월 30일, [이전 앱 네 개의 전개본](../testing/assets/grade177/retired.json)에서 파일 31,279개, 1,659,277,555바이트(1.55GiB)를 추가로 정리했습니다. 같은 시간의 볼륨 여유 공간 증가량은 1.65GiB였습니다. 다른 작업과 파일 시스템의 영향이 포함될 수 있습니다. 이전 배포 검증에서 읽는 1.5 이후의 앱과 별도 대조 기록이 없는 무버전 앱은 보존했습니다.

- Mac 일반 계정으로 `python3.12 -ISB scripts/maintenance/retired_bicycle.py`를 실행하면 대조만 합니다. 이 장비에서 정리 후 다시 확인한 결과는 `[]`입니다. 한 번 더 적용할 필요가 없습니다.
- 기존 앱을 재현할 때는 `../output/Autograde-Python-Bicycle-Mac-1.1`처럼 해당 버전 폴더에서 `shasum -a 256 -c SHA256SUMS`로 ZIP·시험 기록·안내서를 대조합니다. 모두 일치하면 `Autograde-Python-Mac-Preview.zip`을 별도 빈 폴더에 풉니다. 기존 앱 위에 풀지 마세요.
- 동일 개발 장비에서 예전 위치에 전개본을 다시 만든 경우에만 `--apply`로 정리할 수 있습니다. 24시간 이내 변경, 원본과의 내용·권한 차이, 추가 파일, 링크, 보존 표식, 사용 중인 앱은 보존합니다. `review_required`가 표시되면 격리 경로를 확인하고 재시도 전에 변경 파일을 보존하세요.

**이전 사본 42건** · 2026년 12월 30일, 현재 검토판을 대조하고 [이전 사본 42건과 보존 위치](../testing/assets/grade176/retired-copies.json)를 기록했습니다. 사용 중인 파일, 원본 배포 ZIP, 복구 기준본, Git 작업 파일, 학생 자료와 백업은 유지했습니다. 이 개발 장비의 `../output/00-Autograde.html`은 당시 검토판 `abc69d6ee0b9`의 기준입니다. 최신 검토판은 [공급사 전달 준비](portal-desk.md#공급사-전달-준비)에서 확인하세요. 별도 설치판은 소스 트리의 개발 버전과 다를 수 있습니다.

| 정리한 항목 | 건수 | 파일 크기 합계 | 남겨 둔 자료 |
| --- | ---: | ---: | --- |
| 과거 IDE·서버 시험용 패키지 복사본 | 16 | 8,866,782,467 B | 지문이 같은 원본과 개별 복원 기록 |
| Mac IDE 0.5.23·0.5.25 압축 해제본 | 2 | 3,937,274,395 B | 각 폴더의 원본 앱 ZIP과 SHA-256 |
| 이전 Python 배포 자료의 압축 해제본 | 13 | 449,713,916 B | 같은 이름의 원본 ZIP과 확인 자료 |
| 이전 웹·Python 시험의 의존성과 IDE 컴파일 사본 | 11 | 2,543,509,087 B | 내용과 권한이 같은 별도 사본, 실험 소스와 시험 기록 |

합계 **14.71GiB**를 정리했습니다. 같은 시간에 측정한 볼륨 여유 공간은 **6.52GiB** 증가했습니다. 공유 블록과 병행 작업의 영향이 있으므로 두 수치는 일치하지 않을 수 있습니다. [별도 정리 시험 105건](../testing/assets/grade176/retirement-tests.json)을 통과했습니다.

Mac에서 다음 명령은 대조만 합니다. 새 입력, 다른 판, 낯선 위치로 대상을 자동 확대하지 않습니다. 이 장비의 정리 작업은 완료했으므로 다시 적용할 필요가 없습니다.

```bash
python3.12 -ISB scripts/maintenance/retired_mac_previews.py
python3.12 -ISB scripts/maintenance/retired_handouts.py
python3.12 -ISB scripts/maintenance/retired_trial_copies.py
```

이전 시험을 재현해야 할 때는 아래 절차를 사용합니다.

- `retired_trial_copies.py`의 `retired`는 이전 사본을 정리하고 원본을 보존한 상태입니다. 개별 ID는 위 정리 기록에서 `trial_archives`의 `key`를 확인합니다. 예를 들어 `python3.12 -ISB scripts/maintenance/retired_trial_copies.py --only rehearsal-r3 --restore`로 복원합니다. 해당 경로에서 과거 검증을 마친 뒤 같은 명령의 `--restore`를 `--apply`로 바꾸면 사본만 다시 정리합니다. 원본이나 경로가 바뀌면 중단합니다. 과거 `SHA256SUMS`에 이 파일이 포함된 경우 복원 후에 검사하세요.
- Mac 전개본은 해당 `dist` 하위 버전 폴더의 `Autograde IDE.app.zip`을 확인하고 새 폴더에 풉니다. 압축 해제한 Python 자료는 `handout_folders`의 `archive`를 확인합니다. `Setup` ZIP 5개는 상위 폴더를 포함합니다. 나머지는 ZIP과 같은 이름의 빈 폴더를 준비해서 그 안에 풉니다.
- `duplicate_trees`는 `retained`가 보존 경로이고 `folder`가 정리한 위치입니다. 옛 시험을 복원할 때만 경로가 비어 있는지 확인하고 보존본을 속성과 함께 복사합니다. 현재 운영 서버나 IDE에는 복사하지 않습니다.

`retained` 또는 `review_required`가 표시되면 사용 여부, 지문, 권한을 확인합니다. 원본 ZIP과 이전 시험 기록을 덮어쓰지 마세요.

## 성적표 기관 인수와 현장 점검 시험

먼저 [저장한 기록과 배포 파일 대조](../testing/gradebook-delivery.md#기록과-배포-파일-대조)를 실행합니다. 새 설치나 VM 없이 인수와 장애 복구 기록을 확인합니다. 재시험이 필요하면 **처음 기록해 둔 경로**를 그대로 사용하세요.

| 상황 | 자동 처리 | 작업자 확인 |
| --- | --- | --- |
| Mac 설치·갱신 점검 완료 | 임시 설치 환경을 정리하고 `verified.json`과 `summary.json`만 남깁니다. 같은 입력의 다음 실행은 두 파일을 대조합니다. | `scratch_removed`가 `true`인지 확인합니다. |
| Mac 점검이 중단됨 | 실패 표시와 작업 사본을 보존합니다. 같은 입력의 재시험이 통과하면 이전 실패본도 지문과 사용 여부를 확인하고 정리합니다. | 두 번 실패했거나 파일과 입력이 달라졌다면 새 복제를 중지합니다. 경로가 섞였는지 확인합니다. |
| 점검을 통과했지만 파일이 열려 있음 | 정리 대기 기록이 있으면 다음 실행에서 완료한 시험을 반복하지 않고 정리를 이어갑니다. | 해당 시험 파일을 사용 중인 프로그램을 확인하고 닫힌 뒤 같은 명령으로 실행합니다. |
| Ubuntu 시험 완료 | 각 판의 검증과 종료 후 시험 사본을 회수합니다. ARM64는 두 판을 모두 확인한 후 준비 디스크까지 회수합니다. | 두 판의 기록과 [재개 절차](../testing/gradebook-delivery.md#ubuntu-재시험)를 확인합니다. |

정리 표식이 없거나 사본이 바뀌면 그대로 보존합니다. 강제 전원 차단 등으로 표식 자체가 생성되지 않은 경우 자동 삭제를 기대하면 안 됩니다.

## 성적표 설치판을 다시 확인할 때

먼저 [기록과 배포 파일 대조](../testing/gradebook-install.md#기록과-배포-파일-대조)를 실행합니다. 기존 기록 네 개를 읽는 동안 설치 작업 폴더를 만들지 않습니다. 새 판의 원본·설치 ZIP·갱신 도구와 두 안내서를 포함해 약 24.6MB를 보관했습니다. [설치 시험 정리 결과](../testing/assets/grade175/cleanup.json)에서 작업 파일이 남은 경로는 없습니다.

실제 Mac 시험은 성공 기록을 저장한 뒤 그 시험이 만든 작업 파일만 자동 정리합니다. `scratch_removed=false`이면 `retained_empty_directories`를 확인하세요. Docker가 사용 중인 빈 공유 경로가 남을 수 있습니다. 검증 실패 시 진단할 사본은 남습니다. 같은 판과 시험 경로를 먼저 확인하고, 파일이 추가되거나 사용 중이면 보존하세요.

## 시험용 포털 패키지를 보관하지 않는 방법

배포본을 만들기 전에 소스와 Python 패키지만 확인하려면 [패키지 검사와 자동 정리](../testing/gradebook-recovery.md#패키지-검사와-자동-정리)를 사용하세요. 두 설치판의 대조가 끝나면 시험용 ZIP·Git 번들과 생성 사본은 자동 정리하고, 입력 지문과 결과 파일 두 개만 남깁니다. 같은 입력과 경로를 다시 사용하면 빌드가 생략됩니다. 별도 배포 경로의 설치 파일, 갱신 백업, 학생 파일은 대상에 포함하지 않습니다.

- `waiting.json`과 명확한 파일 점유가 확인되면 정리 단계만 자동 재시도합니다. 파일이 계속 열려 있거나 검사 기록이 바뀌면 보존합니다. 작업 중인 다른 프로세스를 종료하지 마세요.
- 약 24.1MB의 임시 묶음을 지운 뒤 [요약](../testing/assets/grade174/packages/summary.json)과 검증 기록은 총 1,915바이트였습니다. [이전 합성 시험의 두 검사용 압축 사본](../testing/assets/grade174/inspection-cleanup.json)도 보관 원본과 보고서를 대조하고 별도로 정리했습니다. 나머지 이전 시험 폴더는 일괄 삭제하지 않습니다.

## 인수 도구와 Ubuntu 진단판

- [기록·매체 대조](../testing/assisted-delivery.md#기록과-배포-파일-대조)는 설치 ZIP 파일을 풀거나 가상 서버를 띄우지 않습니다. 같은 인수 도구 ZIP은 다시 만들지 않습니다. 서명 시험의 임시키, 시험용 주문과 준비 사본은 시험 후 정리합니다. 기관에 전달한 주문과 실제 서명은 이 경로에 두지 마세요.
- [Ubuntu 갱신과 복구](../testing/assisted-delivery.md#ubuntu-갱신과-복구)는 한 판씩 실행합니다. ARM64에서 임시 52,125,708,863바이트, AMD64 호스트에서 실패 사본 두 개를 포함해 954,515,194바이트를 정리했습니다. 실패 기록과 입력 지문이 일치해도 성공 기록이 보존되기 전에는 지우지 않습니다. 논리 파일 크기는 실제 회수 공간과 다릅니다.

## 갱신 도구와 안내서 검사

먼저 저장소에서 `python3.12 -ISB tests/isolated/check_assisted_records.py`를 실행합니다. [배포 파일도 대조](../testing/assisted-update.md#기록과-배포-파일-대조)할 때만 `--media ../output`을 지정합니다. 원본을 읽어 소스, 매체, 두 수업과 진단 결과가 일치하는지 확인하며 설치 폴더나 가상 디스크를 만들지 않습니다. 기록과 다르면 원인을 확인하고 달라진 부분만 검사합니다.

- [오프라인 화면 검사](../testing/assisted-update.md#안내서만-검사)는 기본적으로 그림을 저장하지 않습니다. [Ubuntu 진단](../testing/assisted-update.md#도구-재생성과-ubuntu-진단-시험)은 제한된 임시 메모리 공간과 종료 시 제거되는 컨테이너를 사용합니다.
- [Mac 전환 시험](../testing/assisted-update.md#mac에서-전환을-다시-시험할-때)은 통과 기록을 확인한 뒤 판마다 합성 설치본과 시험용 백업을 정리합니다. 공유 폴더가 남으면 파일이 없는지 확인하고 강제로 지우지 마세요. 진단판 ZIP에는 운영 도구와 안내서, 지문 목록만 넣고 서버 설치 ZIP을 중복 포함하지 않습니다.

## 수업 갱신 시험의 임시 디스크

`6927bcf50145`의 [Ubuntu 갱신 기록](../testing/ubuntu-connection-update.md#기록과-배포-파일-대조)을 먼저 재사용하세요. 기록 검사는 가상 머신을 만들지 않습니다.

- 새 시험은 표준판을 검증하고 임시 사본을 지운 뒤에만 Google 연동판을 시작합니다. 두 판의 수업 기록, 지문, 부팅 식별자, 임시 사본 정리를 확인해야 공용 준비 디스크를 지웁니다. 실행 중에는 출력 경로를 바꾸거나 같은 시험을 중복 기동하지 마세요.
- ARM64에서 중단되면 [기존 실행 경로와 준비 지문](../testing/ubuntu-connection-update.md#변경-후-재시험)으로 다시 시작합니다. 완료된 판은 재실행하지 않습니다. 마지막 정리 중 중단돼 `finishing.json`이 남으면 두 판의 결과와 남은 디스크의 이름, 순서, 소유자, 링크 수, 파일 식별자, 크기, 수정 시각과 점유를 대조합니다. 일치하는 경우만 정리를 이어갑니다. 완료 기준은 `result.json`과 `--verify` 결과입니다.
- AMD64의 시험별 입력과 콘솔 파일은 성공한 판부터 정리합니다. 두 환경 모두 손상된 결과나 모르는 파일이 있으면 중지합니다. 입력과 경로가 일치하는 재시험에서만 이전 실패 사본을 정리합니다. 배포 폴더, 빌드 재개용 도구, 학생 파일, 설치 서버의 백업은 이 절차에 포함되지 않습니다.

### 과거 설치 프로그램 제작 사본

별도 시험한 두 개의 작업용 PYZ만 [설치 ZIP의 원본과 대조한 기록](../testing/assets/seat171/retired.json)이 있습니다. 원본 2개와 각 배포 목록의 파일 16개·27개를 확인했습니다. 사본 합계는 387,118,690바이트, 당시 볼륨 여유 공간 변화는 +385,646,592바이트입니다. 다른 작업도 같은 볼륨을 사용합니다.

```bash
python3.12 -ISB scripts/maintenance/verified_trial_staging.py
```

기본값은 조회입니다. `[]`이면 대상이 없습니다. 해당 두 시험 경로에 한해서만 Mac 일반 사용자로 `--apply`를 붙이면 대조 후 정리합니다. 보존 표시, 작업 중인 폴더, Git 추적, 24시간 미만의 파일, 다른 권한이나 링크, 원본 지문 불일치가 있으면 사본을 보존합니다. 새로운 폴더의 이름이나 파일 나이만으로 정리하지 않습니다.

## 포털 설치와 학생 교대 시험

**학생 연결 관리 갱신 시험** · [기록과 배포 파일 대조](../testing/portal-connection-update.md#기록과-배포-파일-대조)는 설치 사본이 필요 없습니다. Apple Silicon에서 기존 판과 신규 판을 같은 시험 안에서 번갈아 기동합니다. 표준판 정리가 끝나면 Google판을 시험합니다. 성공 후 각 시험의 설치 트리와 모의 백업까지 자동으로 지웁니다. [점유된 경로](#시험에-통과했는데-폴더가-남았을-때)는 빈 폴더인지 먼저 확인하세요. 기관 서버에 남은 직전 실행 환경과 실제 백업은 자동 삭제하지 않습니다.

**기관용 포털 두 판** · [저장된 결과와 매체](../testing/portal-accounts-install.md#기록만-대조)를 대조하면 재설치가 필요 없습니다. 새 시험은 표준판의 작업 파일이 정리된 다음 Google판을 설치합니다. 두 시험에서 약 1.38GB의 작업 파일을 정리했습니다. `retained_empty_directories`가 있다면 공유 폴더가 비었는지 확인하세요. 이전 시험용 디스크는 [현재 점유 기록](#현재-시험용-디스크-확인)과 구분해서 관리합니다.

**교수자와 학생의 Google 연결** · [기록만 확인](../testing/google-classroom-session.md#기록만-확인)한 뒤 필요한 경우에만 새 시험을 진행합니다. 전용 Mac 시험에서 합성 계정·인증 응답·수업 DB는 임시로 사용합니다. 성공 후 전체 웹 빌드와 캡처는 지우고, 지정할 때만 개인 정보가 없는 조회 상태 패널 한 장을 보관합니다.

재시도 지문을 사용하는 `stable_run.attempt`에서는 일반 오류, 명령의 오류 종료(`SystemExit`)와 Ctrl+C(`KeyboardInterrupt`)에 대해 가능한 경우 실패 표식을 남깁니다. 중단 자체는 호출자에게 전달합니다. 같은 입력과 경로로 다시 시험해 통과한 뒤에도 표식과 대조해 변경되지 않고 점유가 풀린 사본만 정리합니다. 전원 중단, 강제 종료, 표식 기록 실패로 표식이 없으면 폴더를 보존하고 조사합니다. 임의로 표식을 만들지 마세요.

**학생 웹 교대 시험** · [기록만 확인](../testing/student-seat-turnover.md#기록만-확인)한 뒤 필요한 시험만 선택하세요. 교대, IDE 연결 해제, 화면 배치의 전용 폴더를 구분합니다. 성공하면 임시 빌드가 정리됩니다. 실패했을 때는 같은 경로에서 다시 시도하세요.

**포털의 IDE 연결 해제 시험** · [기록과 화면 확인](../testing/student-ide-connection.md#기록만-확인)에는 빌드가 필요 없습니다. 소스를 바꿨다면 같은 시험의 실패 경로에서만 재시도하세요. 성공 시 일치하는 이전 실패 사본과 새 Next.js 빌드를 함께 정리합니다. 캡처는 합성 수업의 확인창 한 장만 선택해서 남길 수 있습니다.

**공용 Mac 교대와 채점 복구** · [기록 대조](../testing/mac-interruption.md#기록만-확인)를 먼저 진행합니다. 현장 점검표만 수정했다면 [화면 시험](../testing/mac-interruption.md#변경-후-시험)만 합니다. 중단된 통합 시험은 준비 표식이 있을 때 같은 경로로 재시도합니다. 앱 추출본을 따로 복사하지 마세요.

**IDE 0.5.46** · 설치 파일을 확인할 때는 [저장소의 검증 기록과 대조](../testing/installed-interruption.md#기록만-대조)하세요. ZIP을 다시 풀거나 컴파일할 필요가 없습니다. VSIX 빌드와 일반 VS Code 설치 시험은 실패한 명령의 전용 경로를 그대로 사용하면 성공한 뒤 일치하는 실패 사본을 함께 정리합니다. 최초 빌드와 지문을 지정한 재빌드는 각각의 경로를 유지하세요. 사용 중이거나 내용이 바뀐 사본은 보존합니다. Mac 전용 앱과 서버를 시험할 때는 [검증한 압축 해제 사본의 재사용 절차](../testing/installed-interruption.md#다시-시험하기)를 따르세요.

**서버와 웹 도구 통합 인수** · 평소에는 [보관 기록만 대조](../testing/first-class-web-intake.md#기록만-대조)합니다. 새 시험은 한 번에 한 판만 진행합니다. [전달용 임시 ZIP과 준비 사본](../testing/first-class-web-intake.md#용량과-보존-범위)은 다음 판으로 넘어가기 전에 지웁니다. 공급사가 발행한 원본과 기관에 전달할 파일은 보존합니다.

**Ubuntu AMD64 사전 빌드** · [서버 복원 시험](../testing/first-class-prebuilt-x86.md#작업-사본의-수명)은 기동할 때마다 설치 입력 사본을 한 번만 만듭니다. 가상 서버가 끝나면 그 사본을 바로 지웁니다. 원본·교체 서버 한 쌍의 시험과 기록 검증이 끝나면 결과 디스크와 시험용 콘솔도 정리합니다. 사용 중인 파일은 [정리만 재개](../testing/first-class-prebuilt-x86.md#정리만-재개)합니다. 기존 정리 프로세스가 있으면 기다리세요.

[Ubuntu 웹 사전 빌드 시험](../testing/first-class-prebuilt.md#공간-사용과-보존-범위)에서는 설치 ZIP·전송 자료·컨테이너를 임시로만 사용합니다. 성공 시 판별로 검증한 도구·안내·결과·지문 목록만 보존합니다. 다시 점검할 때는 [기록 대조](../testing/first-class-prebuilt.md#기록만-대조)를 먼저 사용하세요.

## 포털 화면을 반복해서 검사할 때

재시작과 복구까지 확인할 때는 [채점 중단 통합 검사](../testing/graded-interruption.md#다시-실행)를 사용하세요. 같은 명령에서 정상 제출과 40명 재제출도 점검하므로 아래 재제출 검사를 추가로 실행할 필요가 없습니다. 같은 옵션과 같은 작업 경로로 재시도하면 통과 후 표식이 일치하는 이전 실패 사본도 함께 정리합니다.

실제 Python 채점과 재제출까지 확인하려면 [재제출 검사](../testing/graded-return.md#다시-실행)를 사용하세요. 두 학생의 시험과 40명 수업 시험은 한 빌드에서 순서대로 실행할 수 있습니다. 브라우저, 시험 서버와 수업별 SQLite 데이터는 수업마다 분리해 종료 시 정리합니다.

수업 서버 상태와 실시간 제출까지 시험하려면 [기록 대조](../testing/lesson-monitor.md#기록만-대조) 후 [통합 검사](../testing/lesson-monitor.md#변경-후-다시-시험)를 한 번 실행하세요. 아래 간편 검사도 포함되어 있어 따로 빌드할 필요가 없습니다.

Mac·Linux에서 소스와 실행 중인 포털을 그대로 두고 현재 작업본을 검사하려면 아래 명령을 사용하세요. Python 3.12에 Playwright를 설치하고 Google Chrome과 웹에서 지원하는 Node.js를 준비합니다. 저장소의 `web`에서 `npm ci`를 이미 마쳤다면 의존성을 다시 설치할 필요가 없습니다.

```bash
mkdir -p build
python3.12 -IB tests/isolated/check_portal_layout.py --output build/portal-menu-01
```

1. 새 시험 폴더에서 TypeScript 검사와 Next.js 빌드를 실행합니다. 기존 `web/node_modules`는 링크로 참조합니다. 실행 중인 개발 서버의 `web/.next`에는 쓰지 않습니다.
2. 합성 계정으로 [교수자·학생의 과제 이동](../testing/assignment-navigation.md)을 포함한 11개 Chrome 검사 묶음을 실행합니다. 각 묶음의 결과와 소스가 그대로인지 확인한 뒤 통과 기록을 씁니다.
3. 사용 중인 파일이 없으면 해당 작업용 사본과 캡처를 자동으로 지웁니다. 완료 시 `verified.json`과 `summary.json` 두 개가 남습니다. 종료 코드 0과 `summary.json`의 `passed`, `scratch_removed`가 모두 참인지 확인하세요. 화면을 보관해 검토할 때는 [전체 검사](../testing/portal-checkout.md)를 사용합니다.

새로 복제한 저장소에 `../output`이 없어도 [같은 검사로 정리를 재개](../testing/assets/seat158/compact.json)할 수 있습니다. 개발판의 원본 `web` 폴더를 기준으로 작업을 식별합니다. 정리 대기 중에는 원본 폴더와 검사 스크립트를 유지하세요.

실패한 경우에는 원인을 확인한 후 **같은 출력 경로와 같은 검사 코드**로 다시 실행하세요. 수정한 포털이 통과하면 그 경로의 이전 실패 사본도 변경·점유 여부를 확인하고 정리합니다. 정리만 보류된 경우 같은 경로로 다시 실행하면 빌드를 반복하지 않습니다. 임시 파일이나 검사 코드가 달라진 경우에는 기존 자료를 남겨 두고 새 경로를 지정하세요. 정상 종료한 검사도 새로 진행하려면 다음 번호를 사용합니다.

## 현재 시험용 디스크 확인

저장소 루트의 Mac 또는 Linux 일반 계정으로 실행합니다. 관리자 권한이나 Docker 연결이 필요 없습니다.

```bash
python3.12 -ISB scripts/maintenance/qa_storage.py
```

- 위쪽의 통과·정리 완료 건수는 **기록 시점**의 상태입니다. 통과한 사본을 지운 다음에도 이전 실패 사본이 사용 중일 수 있습니다.
- 아래쪽은 **현재 파일**입니다. `build/seat*` 아래에서 알려진 `work-*`, `guest번호` 경로의 `root.img`를 찾습니다. 논리 크기와 할당량을 구분합니다. 다단계 폴더는 시험 경로 네 단계까지만 확인합니다. 디스크 본문은 읽지 않습니다.
- **이전 형식**은 과거 대기 기록과 파일 정보가 맞는 경우입니다. **대기 기록 미확인**에는 시험 중인 파일이나 이전 도구의 작업 사본도 포함될 수 있습니다. 어느 쪽도 삭제 허가를 의미하지 않습니다.
- 프로세스의 실제 점유와 회수 가능 용량은 이 숫자만으로 알 수 없습니다. 현재 대기 중인 정리 작업이 있으면 복제하지 않습니다. 공간을 확보하려고 Docker 또는 다른 서버를 강제로 중단하지 마세요.

[첫 수업판 빌드 비교](../testing/first-class-build-check.md#중단-후-재개)는 같은 폴더의 유효한 결과를 재사용합니다. 한 번에 하나의 임시 컨테이너를 실행합니다. 시험이 끝난 후 작은 결과 파일만 보존합니다. 원본 설치 ZIP, Node.js 원본, 공유 빌더와 학생 파일은 정리하지 않습니다.

### 백업 보관소 시험의 정리 대기

[이전 백업 보관소 시험](../testing/ubuntu-vault.md)의 최초 실패 사본 한 개만 해당합니다. 기존 작업이 실행 중이면 새 작업을 시작하지 마세요. 개발용 Mac에서 저장소 루트의 일반 계정으로 `python3.12 -ISB scripts/maintenance/vault_disk.py`를 실행하면 상태를 확인합니다. 다른 장비의 파일이나 원본·백업에는 적용하지 않습니다.

| 상태 | 의미 |
| --- | --- |
| `locked` | 다른 정리 작업이 같은 경로를 관리하고 있습니다. 종료 코드 3입니다. |
| `busy` | 사용 중인 사본입니다. 종료 코드 2입니다. 가상화 프로세스를 중단하지 않습니다. |
| `ready` | 대조가 끝났습니다. 조회만으로는 정리되지 않습니다. |
| `expired` | 대기 시간이 끝났습니다. 파일은 유지됩니다. 종료 코드 4입니다. |
| `removed` | 이미지가 없고 정리 기록과 조사 로그를 확인했습니다. |
| `absent` | 해당 시험 경로가 없습니다. 삭제 성공을 뜻하지 않습니다. |

기존 작업이 **종료된 뒤** 같은 경로에서 점유 해제를 다시 기다릴 때만 `python3.12 -ISB scripts/maintenance/vault_disk.py --apply --wait 86400`을 실행합니다. 24시간 동안 최대 5분 간격으로 확인합니다. 파일이 이미 유휴 상태면 즉시 검사와 정리를 진행합니다. 검증 오류(종료 코드 1), 잠금 충돌, 파일 변경, `.keep` 또는 `.building`이 있으면 정리하지 않습니다. 재검증에 성공하면 최초의 `root.img` 한 개만 지우고 `serial.log`와 `build/seat141/removed.json`을 남깁니다. 배포판과 두 통과 기록, 디스크 식별자와 SHA-256, 권한, 링크, Git 추적과 점유 여부를 확인합니다.

### 이전 모의 수업의 대기 시간이 끝났을 때

`58b007f9d7f6` [모의 수업 원본과 두 차례의 시험](../testing/ubuntu-operator.md#기록만-대조)에 한해 정리를 재개할 수 있습니다. 이번에 확인한 [대기 기록](../testing/assets/seat159/queued.json)은 당시 상태입니다. 기다리는 중에 컴퓨터를 끄거나 24시간이 지나면 해당 작업은 종료됩니다. 이미 대기 중이라면 중복 실행하지 마세요.

시험을 진행한 Mac에서 이전 작업이 종료된 후 상태를 확인합니다.

```bash
python3.12 -ISB scripts/maintenance/operator_disks.py
```

- `ready`는 해당 사본의 사용이 끝나 정리할 수 있다는 뜻입니다. `busy`는 열려 있는 사본이 있어 보존한다는 뜻이며 종료 코드는 2입니다. `absent`이면 해당 경로에 사본이 없습니다. 실제 정리 여부는 `build/seat107/retired-guest1.json` 또는 `retired-guest3.json`에서 확인합니다.
- 아래 명령은 대상 두 개를 개별 확인합니다. 현재 작업 세션에서 최대 24시간 동안 5분 간격으로 점유를 확인합니다. 정리가 끝난 사본을 새로 만들지 않습니다.

```bash
python3.12 -ISB scripts/maintenance/operator_disks.py --apply --wait 86400
```

원본 매체와 두 차례의 모의 수업을 다시 대조하고, 기존 대기 기록에 있는 `guest1`·`guest3` 각 9개 파일의 소유자, 파일 식별값, 크기, 시각, 권한과 링크 여부가 모두 일치해야 합니다. Git 추적, 추가 파일, 보존 표시, 변경된 기록, 다른 작업의 잠금과 점유 확인 실패가 있으면 중단합니다. `removed`는 해당 시험 사본만 정리됐다는 뜻입니다. 기록에는 논리 크기만 남기고 실제 회수량을 추정하지 않습니다. 이 명령은 다른 시험의 `root.img`에는 적용되지 않습니다.

## 시험에 통과했는데 폴더가 남았을 때

수령 회귀시험과 공용 좌석 웹 시험은 통과 기록을 먼저 쓴 뒤 작업용 사본만 정리합니다. Mac에서 새로 만드는 pytest 전용 경로는 `pytest.noindex`입니다. 인덱서가 계속 파일을 읽는 경우, 재개를 지원하는 시험의 대규모 사본은 점유 해제를 최대 20회 확인합니다. 일반 사본은 최대 3회 확인합니다. 열려 있는 파일이 없으면 기다리지 않습니다.

| 남은 파일 | 처리 |
| --- | --- |
| `verified.json`과 `waiting.json` | 통과한 **이번 사본**이 열려 있습니다. 점유가 풀린 후 같은 시험을 같은 `--output`으로 실행하면 결과를 재사용해 정리만 합니다. |
| `verified.json`, `summary.json`과 `pending-*.json` | 재시험은 통과했고 **이전 실패 사본** 일부가 사용 중입니다. 같은 명령으로 열려 있지 않은 사본부터 정리합니다. |
| `failed-*.json`만 있음 | 원인을 고치고 같은 경로로 시험을 다시 실행하세요. 통과하기 전에는 이전 사본을 보존합니다. |
| 성공 기록만 있고 `scratch_removed=true` | 작업 파일 정리가 끝났습니다. 기록과 캡처는 유지합니다. |

이 동작은 [Ubuntu 수령 시험](../testing/ubuntu-seat-intake.md)과 [학생 자리 교대 시험](../testing/student-shared-seat.md)에 적용됩니다. 경로, 소유권, 매체, 시험 입력, 사본의 파일 정보 또는 통과 기록이 바뀌면 중단합니다. 정리 표식이 없는 과거 폴더는 자동으로 인수하지 않습니다. 임의의 경로를 검색하는 상주 서비스는 설치하지 않습니다. [실제 정리와 보존 시험](../testing/first-start.md)에서 검증 범위를 확인할 수 있습니다.

**성공 기록을 다시 읽은 뒤 해당 시험 전용 복사본만 지웁니다.** 실행 중이거나 아직 실패 원인을 조사하는 자료, Git 작업 파일, 수업 데이터, 설치 원본과 복구 기준본은 보존합니다. 폴더 전체를 비우거나 Docker의 모든 이미지를 정리하지 않습니다.

## 첫 수업 Ubuntu 시험

**AMD64** · [원본·교체 서버 시험](../testing/first-class-x86.md#시험용-사본의-수명)에서는 판별로 검증한 뒤 시험용 디스크·입력 사본을 자동으로 정리합니다. 실패한 경우 같은 작업 폴더를 사용하세요. 검증이 끝난 파일이 열려 있으면 최대 5분간 기다리고, 계속 사용 중이면 보류 기록을 유지합니다. [정리만 재개](../testing/first-class-x86.md#정리만-재개)하면 다른 판의 시험을 시작하지 않습니다. [설치 전 진단](../testing/first-class-intake.md#복구-준비-점검기-재시험)도 완료된 기록이 있으면 그대로 대조합니다.

**전송 전 중단된 합성 시험** · AMD64 표준판에서 비어 있는 결과 디스크와 불변 입력 사본만 [자동 압축](../testing/first-class-x86.md#실패-진단과-중복-사본)합니다. 중복 사본을 정리하기 전에 파일별 바이트를 복원해 대조합니다. 원래 오류를 성공으로 처리하지 않습니다. [5회 측정 기록](../testing/assets/seat155-x86/storage.json)에서는 파일 45개를 712,559바이트의 비공개 기록과 별도 보존한 배포 원본으로 복원했습니다.

[인수 도구 확인](../testing/first-class-intake.md#기록만-대조)은 먼저 보관된 지문만 대조합니다. 보관 Git 번들 검사는 임시 저장소에서 수행하고 종료하면 정리합니다. [설치 안내와 인수 점검표 시험](../testing/first-class-intake.md#수령-안내나-점검표를-변경한-경우)은 ZIP을 한 조합씩 메모리에서 검사합니다. 별도 배포 도구 폴더에는 채점기와 설치 ZIP 사본이 들어가지 않습니다.

[기록만 대조](../testing/first-class-ubuntu.md#기록만-대조)하면 설치 ZIP과 VM이 필요 없습니다. 안내 화면은 [한 조합씩 검사](../testing/first-class-ubuntu.md#설치-안내-화면)해 통과한 ZIP을 바로 지웁니다. 4개를 한꺼번에 보관하지 않습니다. 발행자가 별도로 만든 납품 파일은 대상에 포함되지 않습니다.

[서버 교체 시험](../testing/first-class-ubuntu.md#실제-vm-재시험)은 각 판의 원본과 교체 디스크를 검증 후 지우고 두 판이 모두 끝나면 공통 준비 디스크도 정리합니다. `result.json`을 기록한 뒤에도 열려 있는 이전 실패 사본은 `pending-*.json`으로 구분합니다. `--wait 86400`은 점유 해제를 최대 하루 기다립니다. 이전 사본이나 기록이 바뀌면 지우지 않습니다. 시간이 지나 정리 작업이 끝났다면 같은 시험 경로에 `--cleanup --wait 86400`으로 재개하세요. 새 VM이나 ZIP을 만들지 않습니다.

## Ubuntu 수령 시험

[설치 자료 준비와 기록 대조](../testing/ubuntu-seat-intake.md#기록만-대조)는 이미 검토한 포털 ZIP과 CPU별 오프라인 의존성을 참조합니다. 네 주문 조합의 크기와 지문은 ZIP을 따로 저장하지 않고 계산합니다. 고객이 선택한 한 조합은 별도 서명 확인 후 발행합니다. 원본, 수령 목록과 고객 전달 폴더는 정리 대상에 포함하지 않습니다.

`check_guided_units.py`가 실패하면 원인 확인용 사본과 `failed-*.json`을 보존합니다. 같은 매체·설치판·시험 목록으로 같은 `--output`에서 재실행하세요. 통과 기록이 두 개 모두 저장되고 경로·소유자·사본의 변경과 점유 여부를 검사한 뒤에만 이번 사본과 표식이 일치한 이전 실패 사본을 지웁니다. 이전 사본이 열려 있으면 성공한 결과가 있어도 정리 완료로 표시하지 않습니다. 변경한 파일이나 별도 조사 메모는 시험 폴더 밖에 보관하세요.

[이전에 남은 합성 시험 자료 세 건](../testing/assets/seat151/retirement.json)은 후속 통과 기록과 각 XML 지문을 대조하고 파일이 변경되지 않았고 사용 중이지 않음을 확인한 후 정리했습니다. 삭제 전 `du -sk`로 계산한 세 전용 `pytest` 폴더의 합계는 2,526,668 KiB입니다. XML과 진단 로그는 보존했습니다. 디스크 여유 공간의 실제 증가량은 파일 시스템에 따라 달라집니다.

## 공용 좌석 갱신 시험

Ubuntu 24.04 x86-64는 [완료 기록 확인](../testing/ubuntu-seat-x86.md#기록만-대조)에 `--verify`를 사용합니다. 실행 시험도 같은 경로로 재실행하면 두 판의 기록을 검사하고 검증이 끝난 VM은 다시 만들지 않습니다. 두 판의 임시 파일 477,001,266바이트를 정리하고 기존 파일의 내용·식별자·수정 시각이 바뀌지 않은 것을 확인했습니다.

Ubuntu 24.04 ARM64에서는 [두 판의 기록 대조](../testing/ubuntu-seat-update.md#기록만-대조)를 먼저 실행합니다. 같은 시험 경로에 완료 기록이 있으면 원본과 종료·정리 기록을 읽어 대조하고 재부팅·재설치를 생략합니다. 기록이나 파일이 달라지면 기존 폴더를 유지한 채 중단합니다.

각 판이 끝나면 전용 복제 디스크와 입력 TAR을, 두 판 모두 종료하고 결과를 확인하면 빈 기준 이미지의 사본을 지웁니다. `disks_removed=true`와 `scratch_removed=false`가 함께 표시되면 디스크 제거가 끝났고 준비 파일 정리가 보류된 것입니다. 이때 허용되는 잔여물은 경로 기록과 빌드 스크립트 등 7개 파일뿐입니다. 디스크가 남아 있거나 그 밖의 파일이 있으면 정리 완료로 처리하지 않습니다.

[기존 검증값 대조](../testing/portal-seat-update.md#기록만-대조)와 `scripts/build_seat_update.py --check`는 기존 설치를 열거나 압축을 해제하지 않습니다. 갱신 도구는 기존 설치 ZIP을 참조합니다. 안내서를 전달할 때 같은 ZIP을 별도로 복제하지 않아도 됩니다.

설치 시험이 필요하면 한 판의 시험 결과와 임시 폴더 정리를 먼저 확인하고 다음 판을 실행합니다. 이전 판과 새 판의 실행 환경이 동시에 존재하므로 수업용 시험 백업과 새 빌드 공간도 확보하세요. 자동 정리는 합성 시험 전용으로 만든 사본에만 적용합니다. 실제 설치의 `releases`, `run`, `data`, 설치 원본과 사용자가 만든 백업은 유지합니다.

## 학생 포털과 수업 화면의 교대 시험

[두 설치판과 60석 시험 기록 대조](../testing/installed-shared-seat.md#기록만-대조)부터 진행하세요. 기록이 일치하면 문서 확인용으로 웹 빌드나 설치를 반복할 필요가 없습니다.

웹 시험 도중 오류가 발생하면 `check_student_shared_seat.py`를 **같은 입력과 같은 --output 경로**로 다시 실행할 수 있습니다. 이전 작업 폴더가 그대로 있는 상태에서 새 사본으로 시험합니다. 성공 기록 두 개를 모두 저장한 뒤 이번 시험과 동일한 입력으로 만든 실패 사본의 표식·경로·파일 상태·점유 여부를 다시 확인합니다. 대조가 끝난 사본만 지우며 각 시도의 화면 캡처는 `screens-*`에 따로 남깁니다.

이미 성공한 경로, 강제 종료로 표식이 없는 사본, 입력이 달라진 작업, 사용자가 파일을 수정한 폴더는 재사용하지 않습니다. 새 경로를 사용하세요. `scratch_removed`는 새 실행 사본의 정리 여부입니다. 이전 사본이 열려 있었다면 `trial/failed-*.json`과 해당 `work-*`가 남습니다. 설치 시험은 판별로 별도 임시 경로에서 동작하며 웹 재시험의 표식을 적용하지 않습니다.

[기존 시험 기록 대조](../testing/student-shared-seat.md#빌드-없이-기록-대조)는 새 빌드가 필요 없습니다. 실제 화면을 다시 확인할 때는 `check_student_shared_seat.py`가 설치 대상 파일을 전용 폴더에 준비하고 기존 웹 의존성을 참조합니다. 원래 작업 폴더의 `web/.next`와 의존성은 유지합니다. 시험이 끝나면 코드·화면과 통과 기록을 확인하고, 전용 사본이 사용 중이거나 바뀌지 않았는지 점검한 뒤 자동 정리합니다.

`trial/verified.json`은 시험 통과 기록입니다. 정리 완료 여부는 `trial/summary.json`의 `scratch_removed`로 확인합니다. 중단됐거나 조사 중인 폴더는 보존합니다. 개발 장비에서 정리한 중간 사본의 [크기와 범위](../testing/student-shared-seat.md#정리-범위)는 누적 논리 크기입니다.

## Mac 공용 IDE의 임시 사본과 교체 서버

[0.5.45 검토판의 파일 대조](../testing/mac-shared-close.md#기록과-파일-대조)에는 압축 해제가 필요 없습니다. 빌드 시 편집기의 디버깅용 인라인 소스 맵을 제거하고 실행 코드와 별도 승인한 세 모듈의 지문을 대조합니다. 전용 경로의 앱 사본은 새 ZIP 전체 대조와 성공 기록, 점유 해제 확인 후 정리합니다. 안내서와 점검 프로그램은 같은 ZIP 옆에 추가합니다.

두 포털 설치 시험은 순차 실행합니다. 검토판을 한 번만 풀며 미완료 시험을 재개할 때에도 전용 임시 사본을 원본과 대조합니다. 복원 시험에서 macOS 파일 공유가 교체 전후의 빈 채점 경로를 잡고 있으면 해당 경로만 남깁니다. 보존한 빈 폴더 수는 한 경로면 4개, 두 경로면 공통 루트 포함 7개입니다. 두 경로 중 하나라도 비어 있지 않거나 다른 열린 파일이 확인되면 자동 정리를 중단합니다. 이 규칙은 격리된 합성 시험 전용입니다.

## IDE 제출 경로 및 실습실 PC용 진단

[기록과 파일 대조](../testing/submission-route.md#기록과-파일-대조)에는 설치나 서버 실행이 필요하지 않습니다. PC용 ZIP은 필요한 점검 코드와 안내만 포함하며 서버 ZIP과 채점 파일을 복사하지 않습니다. 시험 중 패키징한 임시 점검 프로그램은 ZIP 생성 뒤에, 안내 화면 확인용 복사본은 브라우저 시험 종료 시에 정리합니다. VSIX 재빌드는 기존 경로에 같은 내용이 있으면 재사용합니다. 보관한 진단 ZIP을 실습실에서 풀어 둔 폴더는 기관 소유입니다.

## 교수자 저장·제출과 재실행 시험

[기록과 보관 파일 대조](../testing/teacher-submit.md#기록만-대조)는 빌드·설치 파일을 새로 만들지 않습니다. 안내서만 변경하면 브라우저 검사로 충분합니다. 확장 0.5.44의 빌드 도구는 전용 폴더에서만 컴파일하고 성공한 시험의 지문과 원본을 다시 읽은 뒤 사본을 지웁니다. 재빌드가 같은 VSIX를 만들면 기존 파일을 대조해 그대로 사용합니다.

설치 검사는 한 번에 한 판만 진행합니다. `verified.json`은 시험 통과 기록이고 `summary.json`은 정리 결과까지 포함합니다. `scratch_removed=false`인 경우 비어 있는 경로 네 개만 남은 것인지 파일이 사용 중인지 구분합니다. 실패한 검사의 파일은 원인을 확인하고 대체 시험을 통과한 뒤에만 해당 작업의 원래 경로와 소유권·점유 여부를 다시 확인해 정리합니다. [이번 정리 내역](../testing/assets/seat144/retired.json)에 대체된 서버와 중단된 설치 검사를 따로 기록했습니다.

## 접수 확인용 VSIX와 서버 두 판

[기록과 파일 대조](../testing/vscode-recovery.md#기록만-대조)는 설치 없이 가능합니다. 학생 안내 문구만 바꿨다면 `tests/isolated/check_vscode_receipt_guide.py`로 확인합니다. 실제 접수 시험은 전용 프로필에서 한 판씩 실행하고, 성공 기록과 원본 지문을 다시 읽은 뒤 해당 시험의 임시 파일을 정리합니다. Docker가 잡고 있는 빈 채점 경로는 해제될 때까지 보존합니다. 일반 VS Code에서 학생이 직접 만든 폴더는 정리 대상에 포함되지 않습니다.

## 점검 공지와 실습 편집기

[기록만 대조](../testing/maintenance-notice.md#기록만-대조)를 먼저 사용합니다. 실제 화면을 시험할 때는 `check_portal_maintenance.py`로 새 경로에 승인된 소스만 복사하고 기존 웹 의존성을 연결합니다. 원래 작업 폴더의 `.next`와 `node_modules`를 교체하지 않습니다. 서버 종료와 입력 대조가 끝나면 사용 중인 파일이 없는 전용 복사본을 자동으로 정리합니다. 실패한 작업은 원인을 확인하고 같은 검사를 통과할 때까지 보존합니다.

## Ubuntu 정기 백업 시험

[정기 백업 증빙](../testing/ubuntu-vault.md#기록만-대조)부터 대조하세요. 편집한 안내서와 점검 화면은 별도 시험 폴더에서 ZIP과 로컬 브라우저만 검증합니다. 서버 실행 도구가 바뀌면 판마다 두 가상 서버의 종료, 독립 대장, 재제출과 재백업을 확인한 뒤 임시 디스크를 정리합니다. 운영 기관의 보관 기간과 파기 승인에는 [운영 절차](ubuntu-vault.md)를 적용합니다. 도구는 네 파일과 대장을 다시 읽어 대조한 뒤 전용 로컬 작업 사본만 정리합니다.

## Ubuntu 비상 복구 시험

[저장한 증빙 검증](../testing/ubuntu-emergency-recovery.md#기록만-대조)에서는 매체 및 프로그램과 두 판의 기록을 읽어 대조합니다. 브라우저 시험은 합성 수업 기록을 재사용합니다. 원본을 잃은 경우에 대비한 설치 시험은 기존의 계획 교체와 분리합니다. 원본의 전체 데이터 폴더와 복제 디스크를 전달용 ZIP에 넣지 않습니다. 가상 장비 정리에는 아래의 교체 시험과 동일한 보호 절차를 사용합니다.

## Ubuntu 교체와 복원 시험

[복원 기록 대조](../testing/ubuntu-board-restore.md#기록만-대조)는 점검표와 두 판의 원본·교체 장비 증빙을 읽습니다. 설치본을 풀거나 가상 장비를 시작하지 않습니다. 안내 화면을 고칠 때는 기존 모의 수업 기록을 브라우저에 다시 넣습니다.

전체 시험에서는 일반판과 Google 연동판이 하나의 초기 이미지를 사용합니다. 원본 서버와 교체 서버는 서로 다른 디스크를 사용합니다. 성적·자료 대조, 재제출과 교체 후 백업 확인을 끝내고 검증 기록을 다시 읽은 뒤에만 해당 판의 작업 사본을 자동 정리합니다. 두 판 모두 통과하면 초기 디스크의 경로와 파일 정보를 재확인합니다. 점유가 남았다면 후속 정리를 보류하고 `summary.json`에 표시합니다. 실제 백업과 기관의 인수 기록에는 이 절차를 적용하지 않습니다.

## Ubuntu 수업 현황판 설치 시험

같은 판은 [보관한 지문과 시험 기록 대조](../testing/ubuntu-board.md#기록만-대조)로 확인합니다. 이때 설치 ZIP과 가상 디스크를 새로 만들지 않습니다. 네 조합의 설치 ZIP은 합쳐서 651,475,136바이트입니다. 상시 보관하지 않고 [주문한 조합](../testing/ubuntu-board.md#공급사-발행-준비)만 만들기 때문에 이 값을 삭제한 용량에 더하지 않습니다.

[x86-64 재시험](../testing/ubuntu-board.md#변경-후-재시험)은 새 전용 폴더에서 한 판씩 진행합니다. 같은 폴더로 재실행하면 검증된 결과와 정리 완료 기록이 있는 판을 건너뜁니다. 앞선 결과가 불완전하거나 다른 실행이 같은 폴더를 잠갔다면 다음 판의 임시 자료를 만들지 않습니다. 기존 실패 기록이나 수업 데이터를 지워 재개하지 마세요.

`stable_run`은 검증에 성공한 임시 사본에 한해 점유 확인과 재확인을 최대 세 차례 시도합니다. 각 시도에서 최초의 파일 목록, 식별값, 소유자, 시각과 성공 기록을 대조합니다. 변경이 있거나 점유 해제를 확인할 수 없으면 보존합니다. [먼저 검증된 두 작업의 후속 정리](../testing/assets/seat138/retirement/summary.json)에서는 점유가 풀린 후 411,320,852바이트를 별도로 정리했습니다. 당시의 최초 기록은 수정하지 않았습니다.

ARM64의 [가상 서버 작업 사본](../testing/assets/seat138/arm64/vm/summary.json)과 [기본 디스크](../testing/assets/seat138/arm64/summary.json)는 회수했습니다. 바깥 기록의 34,841,318,380바이트에 안쪽 작업량이 포함되어 한 번만 계산합니다. macOS가 점유한 작은 파일 7개(10,671바이트)는 보존했습니다. 상위 폴더에는 `busy_scratch=true`가 남습니다. 숫자는 파일의 논리 크기로, 희소 디스크와 복제본 때문에 실제 여유 공간의 변화와 다릅니다.

[x86-64 표준판](../testing/assets/seat138/amd64/standard/summary.json)과 [Google 연동판 재시험](../testing/assets/seat138/amd64/google/summary.json)에서 자동 정리한 작업 사본은 각각 225,633,948바이트와 225,654,406바이트입니다. [첫 Google 연동판 시험](../testing/assets/seat138/google-first.json)은 웹 빌드가 중단돼 225,656,064바이트를 보존했습니다. 구버전 회귀시험에서 실패한 첫 실행의 기록과 시험 데이터도 성공한 회차와 구분해 보존했습니다.

## 동시 제출 시험

[기존 설치본과 기록만 대조](../testing/board-capacity.md#기록만-대조)하면 설치와 웹 빌드를 생략합니다. [새 시험](../testing/board-capacity.md#변경-후-재시험)은 한 판씩 진행합니다. 설치 ZIP과 내부 서버 소스, 합성 반의 접수·점수와 세션 만료, 입력 불변과 화면 증거를 확인한 뒤 성공 기록을 저장합니다. 전용 작업 폴더의 점유 여부를 검사한 다음 임시 사본을 정리합니다. 실패했거나 점유된 작업이 있으면 다음 설치판으로 넘어가지 않습니다.

`f199b2ad85c3`의 [일반판](../testing/assets/seat137/standard/summary.json)은 487,758,755바이트, [Google 연동판](../testing/assets/seat137/google/summary.json)은 487,713,179바이트의 임시 일반 파일을 정리했습니다. 합계는 각 시험 종료 직전 파일 길이를 더한 값입니다. 물리 디스크 여유 공간 변화는 측정하지 않았습니다. Docker가 사용 중인 빈 디렉터리 두 개씩은 남겨 `scratch_removed=false`, `retained_empty_directories=2`로 기록했습니다. 이 경우 하위 경로에 파일이 없는지 별도로 검사합니다. [정리와 기록 검사](../testing/assets/seat137/safety/summary.json)에는 사용 중인 파일과 실패한 검증의 보존 조건이 포함됩니다.

## Mac IDE로 현황판 확인

[저장한 두 판의 실습 결과와 앱 파일 대조](../testing/mac-course-board.md#기록만-대조)는 ZIP을 풀지 않습니다. [신규 연동 시험](../testing/mac-course-board.md#개발팀이-변경-후-다시-시험할-때)은 Mac 앱을 한 번만 풀고 포털은 한 판씩 준비합니다. `shared/summary.json`에서 `extractions=1`과 `scratch_removed=true`를, 각 판에서 종료 후 실습 경로가 빈 횟수 `empty_on_exit=2`를 확인합니다. Docker가 점유한 두 경로를 보존할 때는 각 판에 파일이 남지 않았는지 별도로 확인합니다.

## 수업 현황판

[검증 기록만 대조](../testing/course-board.md#기록만-대조)하면 재설치나 웹 빌드가 필요 없습니다. 수정 후에는 [분리된 시험 명령](../testing/course-board.md#변경-후-다시-시험하기)을 사용합니다. 브라우저와 회귀시험은 통과한 실행의 작업 사본을 자동으로 지웁니다. 설치판 시험은 Nginx 등 필수 도구, Node.js 버전, 로컬 Docker와 채점 이미지를 먼저 확인해 준비가 안 된 경우 npm 설치 전에 중단합니다. macOS에서 Docker가 사용 중인 빈 디렉터리는 남깁니다. 실패한 작업은 원인을 파악하고 재검증할 때까지 보존합니다.

## 기관 수령 시험

[저장한 수령 결과 대조](../testing/guided-delivery.md#기록만-대조)는 주문 ZIP·가상 서버·시험 서명을 만들지 않습니다. 수령 안내나 설치 대조를 변경하면 [변경 범위별 명령](../testing/guided-delivery.md#새로-시험할-때)에서 필요한 검사를 고르세요. 수령 네 조합과 Ubuntu 두 판은 하나씩 실행합니다. 각 시험이 `verified.json`을 다시 읽고 파일과 점유 상태를 대조한 뒤 이번 사본을 지웁니다. `summary.json`의 `scratch_removed`가 참이어야 다음 판으로 넘어갑니다. 실패 직후의 작업 자료와 복원 기준본은 보존합니다. 시험용 서명과 키는 실패해도 폐기합니다.

## 운영 화면과 설치판 대조

[검증 결과 확인](../testing/operations-support.md#기록만-대조)만 할 때는 설치판을 만들지 않습니다. 개발 Mac에서 운영 화면을 수정했다면 다음 명령으로 운영·권한 시험과 자동 정리를 함께 실행합니다. 저장소 루트에서 Python 3.12 시험 환경을 사용합니다.

```bash
set -eu
run=$(mktemp -d "$PWD/build/operations.XXXXXXXX")
.cache/asgi-acceptance/bin/python -IB scripts/maintenance/operations_regression.py \
  --check tests --media ../output --output "$run/tests"
cat "$run/tests/summary.json"
```

- `tests`는 설치용 Git 사본을 반복해서 만드는 묶음을 제외합니다. 설치 파일 선택 방식을 수정할 때만 별도 경로에서 `--check packaging`으로 검사합니다. [지원 요약 시험](../testing/portal-support-review.md)부터 Mac에서는 대량의 임시 체크아웃을 `pytest.noindex` 하위에 만듭니다. 기존 `pytest` 또는 `pytest.noindex` 경로는 재사용하지 않습니다. 다른 경로의 인덱싱 설정은 바꾸지 않습니다.
- `inventory`는 기존 전달본의 목록과 새 판별 도구를 대조합니다. `standard`와 `google`은 각각 한 판만 임시로 빌드합니다. [실행 조건과 명령](../testing/operations-support.md#새로-확인할-때)을 확인하세요.
- 성공을 입증한 `verified.json`을 다시 읽습니다. 파일 사용이 끝나기를 기다리기 전과 후, 최종 확인 직후에 작업 경로와 소유자, 파일 목록, 수정 정보 및 검증 기록을 대조합니다. 심볼릭 링크의 대상을 따라가지 않습니다. 새로 만든 `work-*` 한 곳만 정리합니다.
- `summary.json`의 `scratch_removed`가 `true`이면 정리까지 끝났습니다. `busy_scratch`가 `true`이면 사용 중이므로 종료 코드 2와 함께 보존합니다. 시험 실패, 경로 교체, 파일 변경, 점유 확인 불가로 종료한 경우도 자료를 남깁니다. 요약 파일이 없으면 완료로 처리하지 마세요.

이 처리는 시험 명령에 포함됩니다. 로그인할 때나 주기적으로 이전 작업 폴더를 찾아 지우지 않습니다. 설치 서버와 학생 실습공간의 보존 정책은 변경하지 않습니다.

## Ubuntu 기관 설치 묶음과 서명 시험

[설치 재시도 시험](../testing/ubuntu-install-recovery.md#기록만-대조)은 저장한 결과와 원본 지문부터 확인합니다. ARM64 가상 서버를 새로 만들 때 준비 폴더를 Docker에 연결하면 macOS가 종료 후에도 파일을 열어 둘 수 있습니다. 새 경로는 준비 파일 3개와 Node 아카이브를 순서대로 표준 입력에 보내고 크기와 지문을 컨테이너에서 다시 확인합니다. 수업 시험을 마치면 검증한 입력 TAR·복제 디스크를 먼저 지우고 새로 만든 기본 디스크와 준비 폴더를 정리합니다. `vm/summary.json`과 `summary.json`의 `scratch_removed`를 모두 확인하세요. `busy_scratch`라면 점유 중인 자료를 보존합니다.

[기관 담당자의 설치 도구](ubuntu-install-recovery.md)는 임시 빌드와 진단 사본만 자동으로 정리합니다. 실제 설치가 중단되면 빌드 파일과 재시도 기록을 유지합니다. 삭제가 필요한 경우에도 운영 서버·수업 자료를 개발용 임시 폴더와 함께 처리하지 않습니다.

[설치 전 점검기](ubuntu-course-readiness.md)는 HTML 한 파일로 운반할 수 있습니다. [판별 기록](../testing/ubuntu-course-readiness.md#기록만-대조)이 같다면 x86-64 가상 서버를 부팅하지 않습니다. 새 시험은 판 하나씩 실행합니다. 시험용 TAR에 ZIP을 바로 넣고 입력 ZIP을 별도로 남기지 않습니다. 호스트 Docker 소켓을 공유하지 않으며 가상 디스크와 게스트 컨테이너는 전용 작업이 끝날 때 반납합니다. 합성 수업 기록·지문·정상 종료를 대조하고 파일 점유가 풀린 경우에만 이번 시험의 임시 폴더를 지웁니다. 실패한 호스트 쪽 자료는 다시 확인할 수 있도록 보존합니다.


`ac34029ae9c2`는 [기존 결과 대조](../testing/ubuntu-course-delivery.md#기록만-대조) 후 필요한 조합만 만듭니다. 선택 화면은 ZIP을 만들지 않습니다. 설치용 회귀시험에서 최종 정리가 보류되면 같은 실행 안에서 한 번 더 기다립니다. 결과 XML, 최초 검증 기록, 경로·장치·소유자·파일 목록과 수정 정보가 유지되고 점유가 풀린 경우에만 제거하고 `cleanup.json`을 남깁니다. 변경된 자료나 점유가 지속되는 경우 원본을 보존합니다.

[포털과 수업 검증 기록](../testing/course-deadlines.md#기록만-대조)을 먼저 확인합니다. Mac 합성 HTTPS 수업이 통과하면 열린 경로를 최대 16회 확인합니다. Docker가 이미 지운 수업 경로만 점유했다면 작업 경로와 비어 있는 `build`만 남깁니다. 다른 파일을 계속 사용 중이면 `busy_scratch`를 기록해 작업 폴더를 보존합니다. 사용 상태를 확인할 수 없는 경우에도 지우지 않습니다.

[기록만 대조](../testing/ubuntu-publication-delivery.md#기록만-대조)하면 설치 ZIP을 쓰지 않고 서명 시험 기록과 CPU별 결과를 대조합니다. [공급사 준비 명령](ubuntu-publication-delivery.md#공급사에서-시험판-준비)의 `catalog`는 네 지문만 계산합니다. `pack`과 `issue`는 선택한 CPU의 설치 묶음만 생성합니다. 담당자가 요청해 만든 전달 폴더는 자동 정리하지 않습니다.

`scripts/maintenance/publication_regression.py`는 이번 실행의 시험 XML을 읽고, 운영체제가 시험용 앱을 열었으면 닫힐 때까지 최대 16회 확인합니다. 결과가 같고 최종 사용 상태도 확인돼야 이 실행의 임시 사본을 정리합니다. 계속 열려 있으면 `busy_scratch`를 기록하고 종료 코드 2로 보존을 알립니다. 시험 실패, 기록 변경이나 파일 사용 여부 확인 오류도 보존합니다. 보존된 폴더에 새 시험을 덮어쓰지 마세요.

## 시험지·Git 자료를 포함한 서버 교체와 큰 테스트 입력

[`43753621c90a` 기록만 대조](../testing/ubuntu-publication.md#기록만-대조)하면 두 서버를 다시 설치하거나 디스크를 만들지 않습니다. 운영 안내서만 변경했다면 ZIP 내부 서비스 파일과 점검기의 지문이 이미 실행한 두 서버의 기록과 같은지 확인한 뒤 브라우저 시험을 진행합니다.

자동 시험에서 길이 1,024를 넘는 bytes 또는 문자열은 인수명·형식·길이와 SHA-256 앞 12자리로 기본 pytest 식별자를 만듭니다. 원래 입력과 명시적으로 지정한 시험 이름은 유지합니다. 긴 파일 내용을 시험 이름에 포함하면 수집·XML·오류 기록에 반복 저장됩니다. [변경 전후 용량](../testing/assets/seat127/storage.json)은 같은 1,003건의 XML 파일 크기를 비교합니다. 지문은 인증 용도가 아니며 실제 학생 자료는 시험에 사용하지 않습니다.

## 성적·개인 자료와 서버 설치판을 함께 검사할 때

[기록만 대조](../testing/ubuntu-transfer-review.md#기록만-대조)하면 설치판을 디스크에 풀지 않고 두 장비의 기록까지 확인합니다. 새 서버 코드 실행이 필요할 때만 `check_publication_release.py --output`을 사용합니다. 원본 ZIP과 내장 wheel을 대조한 후 전용 폴더에 서버 모듈만 풉니다. 양쪽 검증이 성공하고 사용 중인 파일이 없을 때 그 폴더를 정리합니다. 실패하거나 사용 중이면 검사 자료가 남습니다.

장비 이전 시험은 새 전용 디스크 한 쌍을 순차 실행합니다. 학생 기록 비교와 재제출, 두 장비 종료 후 입력과 실행 기록을 다시 대조해 전용 디스크를 정리합니다. [정리 집계](../testing/assets/seat126/storage.json)는 파일의 논리 크기입니다. 희소 디스크·복제본이 포함되어 실제 여유 공간 변화와 다릅니다.

## Ubuntu 수업을 다른 서버로 옮기는 시험

[보관한 세 파일 대조](../testing/ubuntu-transfer.md#기록만-대조)를 먼저 실행합니다. 같은 기록을 확인할 때는 Ubuntu를 설치하지 않습니다. 새 시험은 한 번에 한 쌍만 진행합니다. 전송용 합성 자료는 전용 디스크와 메모리에서만 넘기고, 두 장비가 종료된 뒤 기동·이전·점수·백업 기록과 원본을 대조합니다. 검사 결과를 다시 읽고 사용 여부를 확인한 후 두 사본과 준비 디스크를 정리합니다. 사용 중인 도우미 파일과 재현에 필요한 실패 자료는 남깁니다.

[이번 정리 내역](../testing/assets/seat125/storage.json)의 누적 파일 크기는 약 71.10 GiB입니다. 디스크 이미지의 빈 영역과 복제해 공유한 블록이 포함됩니다. 마지막 시험 도중부터 정리가 끝난 시점까지 여유 공간은 약 9.69 GiB 증가했습니다. 이는 전체 시험 시작 전과의 차이나 정리 작업만의 효과를 측정한 값이 아닙니다.

## 기관용 재부팅 점검표를 점검할 때

[저장한 증거 대조](../testing/ubuntu-reboot-check.md#기록만-대조)는 보관한 ZIP·소스·압축한 부팅 기록을 읽습니다. 가상 디스크나 웹 빌드를 만들지 않습니다. 화면만 바뀌면 기존 합성 기록을 브라우저에서 사용합니다. 파일 비교 도구는 임시 폴더 안에서만 ZIP을 조립하고 확인 후 정리합니다.

새 ARM64 시험에서는 한 번 만든 빈 디스크를 해당 실행의 비공개 작업 폴더로 옮깁니다. 별도 사본 없이 같은 디스크를 두 번 부팅합니다. 두 점검 시점, 제출 이력과 재채점, 정상 종료와 입력 지문을 확인하고 전용 파일의 소유권과 사용 여부를 검사합니다. 성공 기록을 다시 읽은 뒤 임시 디스크와 입력 파일을 자동 정리합니다. 보관한 로그와 점검 결과는 유지합니다. 다른 프로그램이 사용 중이거나 확인할 수 없으면 해당 자료를 보존합니다.

## Ubuntu 자동 시작을 검증할 때

[저장된 부팅 기록](../testing/ubuntu-boot.md#기록만-대조)과 설치판 지문부터 대조합니다. 재현이 필요하면 `--node`와 새 출력 폴더로 한 번에 한 판씩 시험합니다. 두 부팅과 재제출, 복구, 원본 대조가 모두 성공한 경우 입력 TAR와 가상 디스크를 포함한 해당 시험의 전용 폴더만 정리합니다. `summary.json`의 `scratch_removed`를 확인합니다. 열려 있거나 실패한 디스크는 보존하고 사용자 자료와 구분합니다.

## 첫 수업 검토판을 만들 때

[첫 수업 검증](../testing/first-course-release.md)은 검토한 소스 번들, 표준판과 Google 연동판 ZIP, 지문과 판정만 보존합니다. 설치판의 임시 Git 저장소와 중간 TAR는 두 ZIP이 검증된 후 정리합니다. 브라우저 시험에서는 교수자 배정과 점수 자료만 남깁니다.

macOS의 Docker가 종료한 합성 수업의 경로를 계속 열고 있으면 `retained_empty_directories=2`로 기록될 수 있습니다. 삭제된 단일 HTTPS 수업의 채점 경로만 열려 있고 `build`가 비어 있는지 다시 확인한 후 시험 전용 웹 빌드와 서버 사본을 정리합니다. 빈 상위 폴더 두 개는 유지합니다. 다른 파일이 열려 있을 때의 `busy_scratch=true`, 시험 중단, 소유권 오류는 별도 확인이 필요합니다.

## Ubuntu 설치판을 전달할 때

[오프라인 설치판](ubuntu-offline-install.md)은 `--offline-install` 전용 목록을 별도로 사용합니다. [기록 대조](../testing/ubuntu-offline-install.md#기록만-대조)에는 가상 디스크와 빌드가 필요 없습니다. 설치 도구는 실행마다 전용 임시 폴더에 패키지를 풀고 종료 시 캐시를 정리합니다. `prepare`로 만든 설정과 설치본, 운영에 필요한 Docker 이미지는 유지합니다. 강제 종료 시 남은 자료는 해당 실행의 소유권과 사용 여부를 확인하세요.

[보관 기록 대조](../testing/ubuntu-recovery.md#기록만-대조)부터 합니다. `catalog --check`는 네 조합의 ZIP을 만들 때와 같은 바이트를 순서대로 읽어 해시만 계산합니다. `issue`는 요청된 한 조합만 비공개 임시 폴더에서 조립하고 서명과 완성본을 확인한 후 새 경로로 옮깁니다. 디스크가 부족하면 확정하지 않습니다. [기관에서 수령한 사본](ubuntu-handoff.md)은 시험 자동 정리 범위에 포함하지 않습니다.

전달 시험은 한 조합씩 실행합니다. macOS가 파일을 잠시 사용하면 해제 여부를 다시 확인합니다. 계속 열려 있으면 `busy_scratch=true`와 `scratch_removed=false`를 기록하고 다음 생성을 중단합니다. 사용 여부를 확인하지 못한 경우에도 정리하지 않습니다. 열려 있는 프로그램을 강제로 종료하지 않습니다.

새 설치 시험에서 가상 디스크를 정리한 직후 기록 파일이 사용 중이면 남은 시험 기록 네 개만 다시 확인합니다. 두 판의 결과를 저장하고 재검증한 경우에만 원래 시험 폴더에서 정리합니다. 첫 `summary.json`은 그대로 유지하고 재시도 성공 시 `cleanup.json`에 `cleanup_retried=true`와 `scratch_removed=true`를 기록합니다. 예상하지 못한 파일, 다른 소유자, 바뀐 경로, 손상된 증거가 발견되면 중단합니다.

## 채점 복구 화면을 검증할 때

Python 평가판 `08ca712571a0`은 [보관한 기록과 설치 원본을 먼저 대조](../testing/recovery-progress.md#보관한-기록-대조)합니다. 이 작업은 설치본을 풀거나 임시 서버를 실행하지 않습니다.

| 확인할 부분 | 필요한 작업 |
| --- | --- |
| 화면 구성과 상태 변화 | 보관된 [PC 화면](../testing/assets/seat119/progress-1366.png)과 [휴대폰 화면](../testing/assets/seat119/progress-390.png)을 봅니다. 변경했다면 `check_recovery_portal.py`로 임시 SQLite와 브라우저만 실행합니다. |
| 설치 파일의 서버 동작 | `check_recovery_wheel.py`가 두 ZIP에 포함된 패키지의 동일성과 변경한 7개 서버 파일을 대조합니다. 공통 패키지를 한 번만 임시 폴더에 설치합니다. |
| 설치 또는 기존 판에서 갱신 | [재현 절차](../testing/recovery-progress.md#재현이-필요할-때)에 따라 표준판과 Google 연동판을 순차 시험합니다. 성공 시 해당 시험의 설치 사본과 모의 수업 DB, 임시 백업을 자동 정리합니다. |

각 시험기는 성공 기록을 `verified.json`에 저장한 후 다시 읽어 대조합니다. 시험 전용 임시 경로의 정리가 끝나야 `summary.json`에 `scratch_removed=true`가 남습니다. 오류 시에는 진행 자료를 보존하고 다음 시험에 새 경로를 사용합니다. 운영 서버의 갱신 백업과 직전 프로그램은 복귀에 필요하므로 이 임시 자료와 분리합니다.

이번 [설치·갱신 기록](../testing/recovery-progress.md#결과를-읽는-기준)의 `temporary_file_bytes`는 각 시험이 끝나기 직전의 일반 파일 크기 합계입니다. 네 번의 설치·갱신 시험을 차례로 실행하며 약 3.60GiB에 해당하는 임시 사본을 정리했습니다. 동시 최대 사용량이나 실제 디스크 여유 증가량으로 해석하지 마세요.

[마지막 정리 기록](../testing/assets/seat119/storage.json)에서 재시험으로 대체된 임시 사본과 중복 기록의 디스크 점유량은 1,956,008KiB에서 0KiB로 줄었습니다. 파일 공유 서비스 등이 열고 있는 경로는 빈 디렉터리로 남겼습니다. 같은 구간 디스크 전체 여유 공간은 약 2.19GiB 증가했으며, 다른 작업의 변화도 포함합니다.

## Ubuntu 설치판을 점검할 때

[채점 중 엔진 장애 시험](../testing/field-recovery.md)은 가상 서버 한 대에서 두 판을 차례로 확인합니다. 운영자 도구, 설치 원본, 시험 전용 파일 식별자와 시험 기록을 대조합니다. 두 판의 복구와 종료가 확인되고 열린 디스크가 없을 때만 자동으로 정리합니다. 전달용 디스크도 보관 기록으로 재구성한 내용과 일치해야 합니다. 재검증에는 저장한 작은 결과를 사용합니다.

2026년 12월 29일 [실행 기록](../testing/assets/seat118/storage.json)에서 이 시험 폴더의 디스크 사용량은 9,835,116KiB에서 192KiB로 줄었습니다. 희소 파일의 논리 크기, 한 번의 시험이 차지하는 최대 용량, 실제 여유 공간 변화는 서로 다릅니다.

[전용 채점 엔진 비교](../testing/field-engine.md#저장한-기록-재검증)는 저장된 시험별 세 파일로 다시 확인합니다. 기관에서는 같은 판·CPU의 기본 결과와 전용 결과로 [비교표](field-engine.md#이전-결과가-있을-때만-비교하기)를 생성할 수 있습니다. 전용 가상 서버 시험은 두 판의 복원과 서비스 종료, 원본과 결과 대조가 끝나면 해당 시험에서 만든 디스크와 입력 TAR를 정리합니다. 전달용 결과 디스크는 보관한 자료로 복원한 바이트가 일치할 때만 정리합니다. 파일 공유 서비스가 참조하는 상위 폴더와 준비 파일은 보존합니다.

`d833beb51633`의 [기존 기록만 대조](../testing/ubuntu-field-check.md#기록만-대조)하면 빌드와 재설치가 필요 없습니다. [기관용 검사기](ubuntu-field-check.md)는 한 번에 한 판을 시험합니다. 전용 작업 트리와 임시 설치, 오프라인 의존성, 모의 답안과 백업은 성공 기록을 확인한 뒤 정리합니다. 원본 ZIP, 검사기, 명시적으로 등록한 채점 이미지와 최종 결과 3개는 보존합니다. 결과 파일이나 지문이 다르면 기존 자료를 버리지 않고 원인을 먼저 확인하세요.

공급사 ARM64 시험에서는 두 판의 결과를 읽어 확인한 다음 가상 서버가 종료되고 원본이 그대로인 경우에만 해당 복제 디스크와 기본 디스크를 정리합니다. x86-64 빌드 시험은 임시 TAR를 한 판씩 사용하며 시험 전용 식별값이 일치하는 컨테이너와 이미지에 한해 정리합니다. 실제 수업 서버나 Docker 전체를 정리 대상으로 삼지 않습니다.

## 로그인 혼잡을 확인할 때

Ubuntu에서 채점과 로그인이 겹친 결과는 [기록만 대조](../testing/ubuntu-login-update.md#기록만-대조)할 수 있습니다. 대조할 때는 가상 서버를 시작하지 않습니다. 새 시험은 `check_ubuntu_login_update.py --edition both`로 기본 디스크 하나를 준비하고 두 판을 차례로 실행합니다. 첫 시험의 결과를 다시 읽어 확인하고 복제 디스크와 입력 TAR를 정리한 뒤에만 다음 시험을 시작합니다. 두 시험과 원본 대조를 모두 통과하면 기본 디스크도 정리합니다. `temporary_file_bytes`는 파일의 논리 크기입니다. 디스크 내부의 임시 파일이나 하위 시험의 수치를 다시 더하지 않습니다.

기존 수업에서 프로그램 갱신 후 점수가 남는지 확인하려면 [저장한 전환 기록 대조](../testing/login-update.md#기존-기록-대조)를 먼저 실행합니다. 전체 설치 시험은 새 폴더에서 판별로 순차 실행합니다. 종료 후 결과와 설치 원본을 대조하고 각 시험의 전용 서버, 의존성, 빌드와 모의 백업을 정리합니다. 실제 장비의 `releases` 폴더와 운영 백업은 복귀에 필요합니다.

먼저 [기존 기록 대조](../testing/login-pressure.md#기존-기록-대조)를 사용합니다. ZIP을 풀거나 수업 서버를 시작할 필요가 없습니다. 실제 재현이 필요하면 한 번에 한 판씩 실행합니다. 로그인만 시험할 때는 임시 폴더에 고정된 서버 패키지와 합성 계정 DB만 만들고, 검증 후 결과 기록을 다시 읽은 다음 정리합니다. 설치부터 수업을 재현할 때만 의존성과 채점 환경이 필요합니다.

완료된 시험의 `summary.json`에서 `scratch_removed`를 확인하세요. `temporary_file_bytes`는 정리한 일반 파일의 논리 크기입니다. 이전과 이후의 여유 공간 차이와 다를 수 있습니다. 실패한 시험은 원인을 확인하고 같은 조건으로 재검증할 때까지 보존합니다.

## 수업 서버 이전을 시험할 때

먼저 [기존 기록 대조](../testing/relocation.md#기존-기록-대조)를 실행하세요. 설치 원본을 읽어 확인하며 시험 디스크를 새로 만들지 않습니다. 두 장비를 시험할 때는 한 번에 한 판을 선택합니다. 원본과 대상의 결과를 함께 확인할 때까지 첫 디스크를 유지합니다. 전송 파일과 원시 디스크에는 합성 계정의 인증 정보가 있으니 공유하지 마세요.

정상 종료와 대조가 확인되면 원본 ZIP, 시험 기록, 열린 파일과 경로의 동일성을 다시 확인합니다. `check_relocation.py`는 이번 시험의 전용 디스크, 임시 입력, 복제본과 기본 이미지를 정리합니다. 마지막에 `summary.json`의 `disks_removed`와 `scratch_removed`가 참인지 확인합니다.

Mac 가상화 서비스가 작은 준비 파일을 계속 열고 있으면 디스크를 제거해도 `scratch_removed=false`, `busy_scratch=true`로 남을 수 있습니다. 남은 준비 파일의 논리 크기는 `preparation_bytes`로 확인합니다. 사용 중인 디스크가 있거나 파일 신원을 검증할 수 없으면 해당 정리를 중단합니다. 가상화 서비스를 강제 종료하지 마세요.

## 일반 VS Code와 설치형 채점 서버를 확인할 때

- 이미 시험한 0.5.42는 [기존 결과 대조](../testing/vscode-progress.md#설치-없이-확인)로 확인할 수 있습니다. 이때 앱, 설치본, 의존성을 복사하지 않습니다.
- [새 시험](../testing/vscode-progress.md#설치부터-재현)은 제출 결과를 대조하고 확장 제거와 서버 종료를 확인합니다. 성공 기록을 디스크에 기록하고 다시 읽은 뒤 이번 시험에서 만든 임시 폴더만 정리합니다.
- Mac 가상 머신이 비어 있는 채점 경로를 잡고 있으면 그 경로와 상위 폴더를 남깁니다. 결과에 `scratch_removed: false`, `retained_empty_directories: 4`가 함께 있으면 빈 폴더 4개만 남은 상태입니다. 사용 중인 파일이 더 있거나 열린 파일 목록을 확인하지 못하면 정리를 중단합니다. 최종 기록 없이 끝난 시험은 로그를 먼저 확인하세요.
- 이번 시험에서만 지우는 파일은 합성 계정의 별도 VS Code 프로필과 테스트 수업, 설치 사본입니다. 실제 학생의 VS Code 작업 폴더는 확장을 제거해도 보존됩니다.

## Mac 앱과 두 서버를 함께 확인할 때

1. [보관한 파일만 확인](../testing/mac-progress.md#설치-없이-확인)하면 앱 압축 해제, 서버 설치와 학생 세션 생성이 모두 생략됩니다.
2. 새 시험에서는 `check_mac_pair.py`로 한 번 푼 앱을 사용합니다. 두 서버 시험 전후에 서명과 코드 지문을 대조합니다. 첫 번째 설치본을 검증하고 정리한 뒤 두 번째를 시작합니다. 두 번째까지 통과해야 공유 작업 폴더를 지웁니다. 설치 원본과 점수 화면은 보존합니다.
3. `package_macos_seat.py --pair`는 두 성적 기록, 지연 안내, 작업 복원, 좌석 교대, 공유 폴더 정리 완료를 확인합니다. 학생용 ZIP 사본을 다시 읽어 검증한 후에만 전용 빌드 경로의 앱 전개본을 정리합니다. 다른 경로와 원본 ZIP은 보존합니다.
4. `cleanup_pending`이 표시되면 앱을 사용하는 프로세스나 보존 표시가 있는지 확인합니다. 전달본을 새로 만들기 전에 아래의 Mac 빌드 점검으로 원인을 확인하세요. 일부 단계만 성공했다면 상위 폴더를 일괄 삭제하지 않습니다.

[0.5.42 제작과 재시험의 정리 기록](../testing/assets/seat110/storage.json)에 집계한 중간 사본은 누적 35,386,175,286바이트입니다. 같은 내용의 사본을 다른 시점에 만든 경우 각각 집계했습니다. 복제와 압축 때문에 실제 확보된 디스크 공간은 이 수치와 다릅니다.

확인 당시 가상 머신이 열고 있던 두 임시 폴더의 합성 시험 자료 3,431,817바이트는 집계에서 제외했습니다. 이번 실행에 한해 15분마다 최대 24시간 재확인합니다. 열린 파일이 없고 소유자, 경로, 파일 식별자, 내용 지문과 크기가 그대로일 때만 정리합니다. 재확인 프로세스가 종료되거나 자료가 바뀌면 남겨 둡니다. 일반 설치 장비에서 주기적으로 실행되는 서비스는 없습니다.

## 기관용 Python 평가판을 갱신할 때

[갱신 기록 대조](../testing/progress-update.md#저장한-결과만-다시-확인)는 두 판의 이전·현재 설치 ZIP을 메모리에서 읽습니다. 갱신 도구에도 별도 서버 사본이 들어 있지 않습니다. 실제 시험은 판별로 한 번씩 진행합니다. 설치·재제출·복귀와 최종 백업이 모두 확인되면 해당 시험에서 만든 설치 사본과 임시 의존성만 정리합니다. 장비에 설치된 프로그램의 `releases` 폴더는 복귀에 필요하므로 보관합니다.

## Ubuntu 기관 시험에서 디스크 사본을 정리할 때

- 첫 단계는 [기록 대조](../testing/ubuntu-operator.md#기록만-대조)입니다. 검사 도구는 약 153MB입니다. 두 설치판에서 같은 파일을 사용하므로 ZIP마다 복제할 필요가 없습니다.
- [전산 담당자용 시험](ubuntu-rehearsal.md)은 통과한 결과를 기록하고 이번 시험의 작업 사본만 지웁니다. 결과 폴더에는 `verified.json`, `summary.json`, `RESULT.html`을 남깁니다. 등록한 채점 이미지는 재사용합니다. 이전에 실패한 실행과 기존 수업의 폴더는 검사 대상이 아닙니다.
- [개발팀용 명령](../testing/ubuntu-operator.md#개발팀에서-재현할-때)은 두 판의 보고서와 원본 지문, 가상 머신 종료, 시험 파일 소유자와 사용 여부를 대조합니다. 정상적으로 마치면 이번 실행의 복제본·입력 TAR과 시험용 기본 디스크를 정리합니다. 검증이 끝나기 전에는 전용 작업 경로를 바꾸지 마세요.
- 실패를 진단한 뒤 수정판 검증까지 끝난 경우에만 해결된 시도의 전용 사본을 정리 대상으로 검토합니다. 가상화 서비스가 파일을 열고 있으면 사용 중인 파일을 보존합니다. 같은 이름의 파일을 다시 발견하더라도 식별 정보가 달라졌다면 삭제하지 않습니다. 한 번의 시험에서 기본 디스크와 복제본을 합친 논리 용량은 실제 회수 공간보다 클 수 있습니다.

## Python 수업의 동시 제출과 재시작을 확인할 때

[교체 설치판의 복원 기록](../testing/restore-class.md#기록만-대조) 또는 [이전 설치판의 동시 제출 기록](../testing/installed-submissions.md#기록만-다시-확인)을 대조하면 설치 폴더를 만들지 않습니다. 실제 재시험은 표준판과 Google 선택판을 차례로 실행합니다. 한 판의 설치와 접수·재시작·성적 내보내기·백업 확인이 끝나면 그 판의 임시 설치와 시험 계정, 코드 사본을 자동으로 정리합니다. 실패한 경우에는 원인을 해결하고 통과한 시험 기록과 원본을 대조하기 전까지 유지합니다. 같은 작업에 쓴 경로를 다른 작업에 다시 사용하지 마세요.

## Mac 0.5.41과 두 서버를 함께 시험할 때

[서버별 재현 방법](../testing/classroom-polling.md#재현과-자동-정리)을 사용합니다. 각 시험이 성공하면 해당 실행에서 만든 임시 설치본을 자동으로 정리하고 결과와 화면을 보관합니다. 두 서버의 시험을 통과한 앱과 서버 설치판, 소스 번들을 별도 전달 폴더에 보관합니다. 전달본 지문과 원본 대조가 끝날 때까지 중간 ZIP을 유지합니다.

[정리한 파일 내역](../testing/assets/seat102/storage.json)은 제작과 재시험을 포함해 누적 20,111,079,899바이트입니다. 반복해서 만들고 지운 파일의 논리 크기 합계입니다. 실제로 늘어난 저장 공간은 측정하지 않았습니다. 사용 중인 Ubuntu 사본, 이전 Windows 작업, 컨테이너 저장소는 이 수치에 포함하지 않았습니다.

## Windows 실습실의 WSL2용 시험판을 만들 때

**0.5.41** 전달 ZIP과 시험 기록을 받았다면 [읽기 전용 검증](../testing/windows-seat-0541.md#보관한-zip과-결과만-대조)을 먼저 사용합니다. 검증기는 ZIP을 풀거나 복사하지 않습니다. [실제 편집기로 다시 시험](../testing/windows-seat-0541.md#두-서버에서-좌석-교대-재시험)할 때도 호스트에 전체 편집기를 풀지 않고 ZIP 안의 실행 파일 묶음을 격리된 시험 환경으로 직접 전송합니다. 서버를 한 번에 한 개씩 시험하고, 성공한 서버의 설치 파일과 복원 사본을 정리한 뒤 다음 시험을 시작합니다.

새로 만드는 경우 [제작과 자동 정리](../testing/windows-seat-0541.md#제작과-자동-정리)를 따릅니다. [0.5.41 검증과 정리 기록](../testing/assets/seat104/storage.json)에 집계한 파일 크기의 합계는 8,454,424,317바이트입니다. 같은 내용을 재생성한 회차가 포함됩니다. 가상 머신이 열고 있던 73,129,857바이트는 제외했습니다.

### 이전 0.5.40 기록

[한 번에 만들고 시험하는 명령](../testing/windows-seat-0540.md#재현과-자동-정리)은 기존 Ubuntu 전달 ZIP을 읽어 새 작업 폴더에 패키지를 만듭니다. 정상 종료와 강제 종료 후 각각 두 좌석을 확인하고, 완성된 ZIP 내부의 모든 파일과 전달 폴더, 원본의 지문을 대조합니다. 검증이 끝나면 이번 실행에서 만든 임시 패키지와 점검 도구 사본만 정리하고 전달용 ZIP, 설치 안내, 점검 화면, 로그와 요약을 남깁니다. 검증 중단이나 파일 변경이 있으면 작업 자료를 유지합니다.

[검증과 제작 중 정리 내역](../testing/assets/seat101/storage.json)의 합계는 4,962,988,079바이트입니다. 성공한 실행이 정리한 2,209,641,256바이트와 최종 전달본 대조 후 정리한 대용량 사본 5개가 포함됩니다. 아래 Ubuntu 회차에서 사용 중인 파일과 물리 디스크의 실제 여유량 변화는 포함하지 않았습니다.

## Ubuntu 좌석과 서버를 함께 시험할 때

**Ubuntu 0.5.41부터** [최종 ZIP으로 재시험](../testing/ubuntu-seat-0541.md#최종-zip으로-재시험)할 수 있습니다. `--linux-zip`과 외부 ZIP의 SHA-256을 지정합니다. 압축 파일 내부의 설치 파일과 권한을 검증하고 실행에 필요한 아카이브를 컨테이너에 전송합니다. 이 과정에서 호스트에 551MB의 중복 설치본을 만들지 않습니다. 기존 `--linux-kit` 방식도 압축 파일 자체는 호스트에서 마운트하지 않습니다.

[0.5.41의 정리 기록](../testing/assets/seat103/storage.json)은 빌드·재검사와 임시 서버, 전달본과 대조한 중간 설치 폴더를 포함해 누적 5,179,398,190바이트입니다. 이전 시험의 사용 중인 파일은 합계에 포함하지 않았습니다. 550,883,081바이트의 학생용 전달 폴더와 동일 빌드 재현에 필요한 5,372,576바이트의 VSIX 입력을 보존했습니다. 아래는 이전 0.5.40 시험 기록입니다.

[Ubuntu 0.5.40 재현 절차](../testing/ubuntu-seat-0540.md#개발팀-재현-절차)에서 설치형 서버 시험은 종료 후 좌석, 제출 점수, 교체 복원과 원본을 확인하고 이번 실행에 사용한 임시 설치본을 정리합니다. 전달본을 만들기 전까지는 설치기와 실습 자료를 유지합니다.

[이번 제작과 검증의 정리 기록](../testing/assets/seat100/storage.json)에는 누적 5,399,243,461바이트를 반영했습니다. macOS 가상 머신이 열고 있던 사본 두 개는 집계에서 제외했습니다. 이 사본은 파일 사용이 끝나고 최종 ZIP과의 대조를 통과할 때만 정리합니다. 파일을 추가했거나 변경한 경우 그대로 둡니다. 디스크 여유량은 별도로 확인합니다.

### 가상 머신이 Ubuntu 사본을 열고 있을 때

빌드용 Mac의 일반 계정에서 저장소 루트를 기준으로 실행합니다. [재확인 도구](../../scripts/maintenance/verified_seat_copies.py)는 검증이 끝난 Ubuntu 0.5.40의 `build/seat100/kit1`과 `build/seat100/from-zip`만 처리합니다. 다음 첫 명령은 검사 전용입니다. 두 번째 명령은 사본을 사용 중이면 최대 하루 동안 5분 간격으로 다시 확인합니다. 이미 대기 중인 실행이 있으면 추가로 실행하지 않습니다.

```sh
python3.12 -IB scripts/maintenance/verified_seat_copies.py
python3.12 -IB scripts/maintenance/verified_seat_copies.py --apply --wait-minutes 1440
```

- `waiting`은 파일이 열려 있다는 뜻입니다. 이 명령을 실행하는 동안만 재확인합니다. 가상 머신을 강제로 종료하거나 시스템에 작업을 예약하지 않습니다.
- `verified`는 검사만 통과한 상태입니다. 검증된 시험 기록, 최종 ZIP·안내·체크섬, 각 사본의 파일 8개와 권한이 일치하고 열린 파일이 없을 때만 적용합니다. `removed`의 `bytes`는 정리한 논리 파일 크기입니다.
- `retained`가 표시되면 사본을 그대로 둡니다. 사용 중이거나, 파일·경로가 달라졌거나, Git 추적 대상이거나, `build/seat100/.keep` 또는 `.building`이 있는 경우입니다. 잠금 확인에 실패해도 정리하지 않습니다. `review_required`는 정리 중 변경이 감지된 상태입니다. 표시된 격리 폴더를 직접 검토합니다. 이 두 상태가 있으면 종료 코드는 1입니다.

[보존과 재시도 시험](../../tests/unit/test_verified_seat_copies.py) · [재실행 결과](../testing/assets/seat102/cleanup.json)

## Mac 좌석과 서버를 함께 시험할 때

[Mac 0.5.40 재현 절차](../testing/mac-seat-0540.md#개발팀에서-다시-실행할-때)는 새 시험 경로를 만듭니다. 좌석 종료, 복원, 점수 대조와 원본 ZIP 확인을 통과하면 이번 실행의 임시 설치본을 정리하고 요약과 점수 화면을 남깁니다. 실패한 실행은 재현 자료를 보관합니다. 학생 전달용 폴더는 정리 대상에서 제외합니다.

[이번 제작과 시험의 정리 내역](../testing/assets/seat99/storage.json)은 누적 38,398,503,654바이트입니다. 성공한 시험용 복제본, ZIP과 대조한 앱 전개본, 수정 검증 후 지문을 대조한 중복 파일과 다시 설치 가능한 임시 의존성이 포함됩니다. 최종 전달본, 복원 안내 문제 재현용 압축본 한 부, 진단 자료와 사용 중인 데이터는 보존했습니다. 여러 번 만들고 지운 파일의 합계로, 디스크 여유량 증가분과 다릅니다.

## Python 기관 설치판을 시험할 때

[설치판별 재현 절차](../testing/installed-rubrics.md#재현과-자동-정리)에서는 첫 설치와 교체 복원, 재제출과 수업 보관을 확인한 뒤 해당 시험의 임시 설치본을 정리합니다. 새 시험을 시작할 때는 짧은 새 경로를 사용합니다. 인증 정보가 포함될 수 있는 실패 로그와 재현 자료는 비공개로 관리하세요.

[이번 제작과 검증의 정리 내역](../testing/assets/installed98/storage.json)은 총 4,903,559,875바이트입니다. 두 번의 제작 결과를 대조한 뒤 없앤 중복 사본을 포함합니다. 전달용 ZIP과 소스 번들, 시험 결과와 실패 기록은 보존했습니다. 이 수치는 실제 디스크 여유량의 증가분과 다를 수 있습니다.

## 교수자 루브릭을 격리 채점으로 시험할 때

[기관 설정과 세 언어 시험](../testing/rubric-oci.md#재현과-자동-정리)은 한 번의 실행으로 합성 수업을 순서대로 확인합니다. 검사에 통과하면 캡처 9장 중 대표 화면 3장과 기록을 남기고 이 실행에 속한 임시 파일을 정리합니다. 기존 출력 경로는 재사용하지 않습니다.

`--with-restore`로 [수업 복원 시험](../testing/rubric-restore.md#시험을-다시-실행하려면)까지 포함하면, 합성 수업의 복원 보고서를 시험에서 기록한 SHA-256과 대조하고 한 부만 결과에 추가합니다. 출력 충돌이나 지문 불일치가 있으면 진단 자료를 보존합니다. 일회용 계정과 인증서가 들어 있는 시험 서버는 종료 시 별도로 폐기합니다. 실제 서버와 보관 중인 백업에는 접근하지 않습니다.

[이번 작업 정리 기록](../testing/assets/oci96/storage.json)의 누적 합계는 754,158,724바이트입니다. 성공한 개별 실행, 일부 모듈이 실패한 실행 중 성공을 따로 입증한 8개 모듈의 사본과 최종 화면 확인 후 정리한 중간 캡처 24장이 포함됩니다. 실패한 모듈의 진단 자료와 설정 화면 시간 초과 기록 277,562바이트는 보존했습니다. 합계는 논리 크기이며 실제 디스크 여유량의 증가분을 뜻하지 않습니다.

## 장시간 시험 중에 설치 원본이 바뀌면

[Ubuntu x86-64 Google 구성](../testing/lookup-recovery-63.md#ubuntu-x86-64-google-구성)의 입력 74개와 결과가 일치해 임시 입력 TAR 319,334,400바이트를 자동 정리했습니다. [입력과 시험 기록](../testing/assets/lookup92/apply.json)은 보존했습니다. 아래 학생 제출본 복원 시험 집계와 별도입니다.

Ubuntu 가상 머신의 시험 결과를 받은 뒤 입력 목록을 새로 계산합니다. 원본이 바뀌거나 누락되면 결과가 정상이더라도 정리를 중단합니다. ARM64는 [복제 디스크와 입력 TAR](../../tests/isolated/classroom_vm/first_class.py)을, x86-64는 [입력 TAR](../../tests/isolated/classroom_vm/receipt_amd64.py)를 보존합니다. x86-64에서는 별도의 Node.js 원본도 다시 확인합니다. 대조용 TAR는 추가로 만들지 않습니다. 정상 결과와 입력이 모두 일치한 경우에도 폴더나 파일이 교체됐으면 정리하지 않습니다.

[갱신 중단·포털 검증 기록](../testing/assets/switch90/storage.json)의 누적 파일 크기는 7,905,206,763바이트입니다. 성공한 시험 11회에서 7,905,112,051바이트, 원본과 대조한 임시 파일 8개에서 94,712바이트를 정리했습니다. 마지막 임시 파일 정리 구간에만 관측된 볼륨 여유량 증가는 81,920바이트입니다. 실행 중인 VM, 이전 실패 자료, 배포 ZIP과 보존할 결과는 집계에서 제외했습니다. 시험별 조건은 [중단 복구 시험](../testing/switch-check-63.md)에서 확인하세요.

## 교수자·학생 포털 시험

[자동 검사와 교수자 검토를 함께 시험](../testing/rubric-automatic.md#재현-방법)할 때는 C·C++ 예제만 컴파일합니다. 공개 결과와 저장된 평가를 대조하고 소스와 캡처가 일치하는 경우에만 임시 사본을 정리합니다. 이번 [성공한 6회분](../testing/assets/auto95/storage.json)에서 지운 파일의 누적 크기는 350,310,493바이트입니다. 실패한 실행과 원본 기록은 보존했습니다. 실제 디스크 여유 공간의 증가는 측정하지 않았습니다.

[루브릭과 메뉴의 통합 회귀시험](../testing/rubric-workflow.md#같은-시험을-실행할-때)은 작성·판정·이력 조회가 정상이고 입력 지문과 화면 캡처가 일치할 때 이번 실행의 시험 폴더를 정리합니다. 이번 개발의 [정리 기록](../testing/assets/rubric94/storage.json)은 포털과 IDE에서 성공한 11회분 642,056,303바이트와 [재검증한 IDE 입력 사본](../testing/assets/rubric94/ide-recovered.json) 122,290,821바이트를 합쳐 764,347,124바이트입니다. 누적 파일 크기이며 실제 여유 공간 증가는 측정하지 않았습니다. 이전 실패 로그, 보존한 시험 결과와 원본 배포물은 합계에서 제외했습니다.

[동명 과제 검증](../testing/assignment-choices.md)에서는 서버 모듈 76개를 10개 묶음으로 나눴습니다. 첫 실행의 두 번째 묶음이 중단돼 해당 자료를 보존하고 별도 경로에서 전체 검사를 다시 통과했습니다. 보조 시험을 포함해 [검증 후 정리한 임시 파일](../testing/assets/labels93/storage.json)은 누적 2,385,441,557바이트입니다. 재사용한 시연용 웹 빌드는 입력 지문과 두 역할의 결과를 모두 확인한 뒤 한 번만 계산했습니다.

**서버 시험을 묶음별로 정리합니다.** [분리 전](../testing/assets/history92/portal.json)에는 전체 시험이 끝날 때 합성 파일 1,153,361,650바이트를 한꺼번에 정리했습니다. [분리 후](../testing/assets/batch92/portal.json)에는 75개 모듈을 10개 묶음으로 나눴습니다. 가장 큰 묶음은 202,358,150바이트로, 한 번에 정리한 파일의 크기가 이전보다 82.5% 줄었습니다. 단위시험 10개를 추가한 뒤 측정했습니다. 실행 중 디스크 사용량의 최고치와 실제 여유 공간 변화는 측정하지 않았습니다. [묶음별 정리 근거와 크기](../testing/assets/batch92/storage.json) · [결과 화면 검사](../testing/assets/batch92/review.json)

[제출본 복원 검사 27회](../testing/assets/history92/storage.json)에서 성공 기록을 읽고 각 시험의 임시 폴더가 정리된 것을 확인했습니다. 정리한 파일 크기의 합은 3,409,720,620바이트입니다. 재시험을 포함한 누적 수치입니다. 실제 디스크 여유 공간의 증감은 측정하지 않았습니다. 중단·실패 자료와 별도로 진행한 가상 머신 시험은 제외했습니다.

[학기 기록 검사와 표준판 재시험](../testing/assets/records91/storage.json)에서 자동 정리한 파일 크기의 합은 2,792,163,000바이트입니다. 포털 개발 시험 18회에 사용한 임시 파일과 Ubuntu x86-64 표준판 재시험의 입력 파일 318,269,440바이트를 합했습니다. 실제 여유 공간 변화는 측정하지 않았습니다. 이전 중단 자료, 시험 기록, 원본 배포 파일과 별도로 실행하는 Google 구성 시험은 제외했습니다.

[전체 포털 검사](../testing/portal-checkout.md#시험-데이터가-남는-경우)는 서버 시험을 최대 8개 모듈씩 실행합니다. 각 묶음의 소스와 시험 수, 실행 결과를 확인하면 해당 합성 수업의 임시 파일만 지웁니다. 다음 묶음이나 브라우저 검사가 중단되더라도 이전 묶음의 정리 기록은 남습니다. 검사 결과의 `index.html`에서 누적 파일 크기와 가장 큰 묶음의 크기를 구분해 확인할 수 있습니다.

[포털 정리 기록](../testing/assets/lookup89-portal/storage.json)에 따르면 전체 검사 두 번과 정리 조건 시험에서 1,962,464,596바이트를 자동 정리했습니다. 아래 검증기 작업과 최종 검증 후 중복 사본 5,482,066바이트까지 합친 누적 파일 크기는 4,575,571,715바이트입니다. 중복 사본을 정리한 구간에서 측정한 디스크 여유 공간 증가량은 5,656,576바이트입니다. 가상 머신 시험과 기존 실패 자료는 집계에서 제외했습니다.

## 배포 파일을 열기 전

[.63 기관 담당자용 검증기](admin-receiving-63.md)는 ZIP을 제자리에 두고 읽습니다. 브라우저는 한 번에 8MiB씩 처리하며 검사를 위해 전체 ZIP이나 설치 폴더를 복제하지 않습니다. 개발팀의 [브라우저 시험](../testing/admin-receiving-63.md)은 서로 다른 Compact ZIP 여섯 개를 한 개씩 준비합니다. 검증기의 지문을 다시 확인하고 해당 사본을 정리한 뒤 다음 조합을 시작합니다.

검증기를 최종 폴더에서 다시 시험한 작업까지 합쳐 [누적 2,607,625,053바이트](../testing/assets/lookup89-repeat/storage.json)의 임시 사본을 정리했습니다. 반복해서 만든 파일의 크기를 합한 값입니다. 동시에 필요한 공간과 실제 여유 공간 변화는 이와 다릅니다.

## 기관 서버 .63 교체와 최종 백업 시험

[인수 전 검사](../testing/lookup-recovery-63.md#인수-전-zip-네-개-검사)는 기존 ZIP 네 개를 한 번에 최대 1MiB씩 읽습니다. 압축 해제와 설치용 사본이 필요 없습니다. 설치본을 재구성하는 개발 시험은 여섯 조합을 하나씩 검증하고 전용 사본을 정리합니다. Mac 시험 두 종류는 지원하지 않는 Node.js를 감지하면 준비 파일을 풀기 전에 중단합니다.

[정리 기록](../testing/assets/lookup88/storage.json)에 집계한 누적 파일 크기는 47,309,725,101바이트입니다. 성공한 시험의 임시 파일 47,008,645,583바이트와 최종 도구를 다시 대조한 뒤 정리한 중복본 및 재시험이 끝난 초기 준비 사본 301,079,518바이트의 합입니다. Ubuntu ARM64 가상 디스크 복제본과 기본 디스크를 정리한 구간의 여유 공간은 각각 4,554,416,128바이트와 6,644,183,040바이트 증가했습니다. 마지막 중복본 정리 구간의 증가량은 303,632,384바이트입니다. 모든 구간의 실측치를 합산한 값은 제공하지 않습니다. 진행 중인 x86-64 시험, 기준 이미지와 보관 원본은 이 집계에 포함하지 않았습니다.

### 개발팀에서 같은 시험을 반복할 때

Mac·Linux에서 Python 3.12 일반 사용자 시험 환경과 원본 보관소가 있는 경우 사용합니다. 보관소에 .62 표준 Ubuntu x86-64 통합 설치 ZIP, .62·.63 갱신 및 교체 ZIP, .63 최종 백업 ZIP과 각 시험에 필요한 이전 판 원본이 있어야 합니다. 운영 서버에는 시험용 파일을 복사할 필요가 없습니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
run="$(mktemp -d "$PWD/build/lookup-check.XXXXXX")"
py="$PWD/.cache/asgi-acceptance/bin/python"
"$py" -IB scripts/maintenance/lookup_regression.py --media "$media" --output "$run/results"
"$py" -IB scripts/maintenance/lookup_regression.py --media "$media" --output "$run/results" --verify
```

첫 명령은 다섯 묶음을 순서대로 실행합니다. 매번 선택한 여섯 원본 ZIP과 단위 시험 파일을 대조한 뒤, 해당 묶음의 임시 사본만 지우고 다음 묶음을 시작합니다. 오류가 나면 새 실행을 멈추고 실패한 묶음의 `tests.log`와 앞선 성공 기록을 남깁니다. 기존 결과 경로에 새 시험을 덮어쓸 수 없습니다.

두 번째 명령은 원본과 기존 `verified.json`·`summary.json`을 대조합니다. 이미 완료된 시험의 기록만 점검할 때는 `run`을 기존 경로로 지정하고 `--verify`가 붙은 명령만 실행하세요. 새 임시 사본이 생기지 않습니다. 이 검사는 당시 기록의 일관성을 확인합니다. 제품 코드를 변경했다면 새 회귀시험이 필요합니다.

[같은 460건 재실행](../testing/assets/lookup88-batch/repeat.json)에서 정리한 임시 파일의 합계는 199,235,158바이트입니다. 각 묶음의 정리 직전 파일 크기 중 가장 큰 값은 141,343,530바이트였습니다. 최종 결과 폴더에는 기록 두 개 10,797바이트가 남았습니다. [실패·변조·경로 보호 11건](../testing/assets/lookup88-batch/retention.json)의 합성 자료 26,799바이트도 정리했습니다. 이 재시험은 위 47,309,725,101바이트 집계 이후에 실행했습니다.

## 기관 서버 .63 갱신 시험

[갱신과 복귀](../testing/lookup-update-63.md) 시험은 매번 짧은 새 경로를 지정합니다. Mac 시험기가 제어 소켓 경로와 필수 도구를 먼저 확인하므로 기본 준비 오류가 있으면 설치 사본을 풀지 않습니다. 표준판의 대조와 자동 정리가 끝난 뒤 Google 연동판을 시작합니다.

[이번 정리 내역](../testing/assets/server87/storage.json)에서 성공 직후 정리한 파일은 3,947,410,455바이트입니다. 두 판의 재시험과 최종 ZIP의 재조립을 확인한 뒤 초기 준비가 중단된 복제본, 중간 압축본, 임시 로그 등을 1,057,736,109바이트 더 정리했습니다. 누적 5,005,146,564바이트이며 마지막 정리 구간에서 측정된 디스크 여유 공간은 1,066,704,896바이트 증가했습니다. 가상화 서비스가 열어 둔 Mac 시험 결과 두 쌍 47,712바이트와 검증 자료, 배포 원본은 유지했습니다.

## VS Code 제출 복구 시험

[0.5.39 접수 조회와 서버 복원 시험](../testing/ide-receipt-86.md)에서 성공 후 정리한 파일은 총 **582,395,110바이트**입니다. 이 중 582,384,014바이트는 각 검사 직후 자동 정리했고 11,096바이트는 재실행 성공과 증빙 이관을 확인하고 정리했습니다. [이번 정리 기록](../testing/assets/ide-receipt86/storage.json)의 여유 공간 두 값은 마지막 11,096바이트 정리 구간만 측정했습니다. 최초 시험과 호환 시험에 쓰는 파일을 구분해 보관합니다.

[시험 절차](../testing/ide-receipt-85.md)에 있는 확장 빌드는 전용 사본에서 실행합니다. 시험한 JS와 실제 패키지가 일치하고 성공 증빙을 저장·재확인한 뒤 임시 의존성, 컴파일 결과와 패키지 사본을 지웁니다. 기본값은 증빙만 보관합니다. `--keep-vsix`를 지정하면 지문을 확인한 VSIX 한 개도 남습니다. Mac 창 시험은 검증한 설치 파일을 읽고 별도 프로필과 합성 수업만 생성합니다. 검사 완료 후 임시 프로필도 같은 방식으로 정리합니다.

[정리 기록](../testing/assets/ide-receipt85/storage.json)에서 확인한 일반 파일은 누적 **474,379,036바이트**입니다. 단계별 성공 후 자동 정리한 417,728,626바이트와 재시험으로 문제가 해소된 뒤 지문·소유자·대상과 사용 여부를 대조하고 정리한 56,650,410바이트를 합산했습니다. 마지막 구간의 볼륨 여유는 439,805,050,880바이트에서 439,880,744,960바이트로 바뀌었습니다. 이 값에는 다른 작업의 영향도 포함됩니다. 최종 내부 시험용 VSIX 5,365,019바이트와 검증 기록을 보관합니다.

## 새 검사에 적용하는 자동 정리 · R10.49.62

기존 [개발용 실습실 검사 명령](../testing/ubuntu-station-62.md#회귀시험과-자동-정리)으로 실행합니다. **일곱 묶음이 각자 끝날 때마다** 모든 시험이 실행됐는지, 검사 중 원본이 변경되지 않았는지 확인합니다. 성공 기록을 저장한 뒤 다시 읽고 해당 작업이 만든 전용 사본만 정리합니다. 일정 시간이 지났다고 작업 경로를 비우는 예약 작업은 없습니다.

`--media`에 전용 엔진 배포 폴더가 있으면 [구성 파일과 명령 도구, 안내서 전체](engine-62.md)를 원본과 대조합니다. 점검 도중 폴더가 새로 생기거나 사라져도 현재 시험 자료를 보존합니다. 묶음별 `free_bytes_before_cleanup`과 `free_bytes_after_cleanup`은 정리 전후 볼륨 여유의 관측값입니다. 통계 조회 실패는 `null`로 표시하며 다른 작업 때문에 정리 후 여유가 줄어들 수도 있습니다. [채점 대기열 도구](queue-62.md)도 원본과 지문을 대조합니다. 시험 중 추가·교체·삭제되거나 링크로 바뀌면 해당 묶음의 작업 자료를 보존합니다.

### 최근 실습실 회귀시험

**통합 회귀시험 1,367건 통과, 임시 사본 3,322,006,167바이트 정리.** [최종 기록](../testing/assets/queue84/regression.json)에서 Python 1,253건과 Windows 관련 Node.js 검사 114건을 확인할 수 있습니다. 마지막에는 `verified.json`과 `summary.json`만 남았습니다.

| 묶음 | 통과 | 정리 직전 일반 파일의 논리 크기 | 그 구간의 볼륨 여유 변화 |
| --- | ---: | ---: | ---: |
| 설치 | 112 | 692,023,824 B | +0.709 GB |
| 동시 제출 | 41 | 1,010,476,286 B | +1.017 GB |
| 채점 작업자 | 102 | 915,800,982 B | +0.939 GB |
| 이전 버전 | 249 | 303,963,935 B | +0.304 GB |
| 운영 도구와 정리 예외 | 280 | 27,985,144 B | +0.032 GB |
| 전용 채점 엔진 | 222 | 275,610,934 B | +0.276 GB |
| 접수 추적·복구 | 247 | 96,116,039 B | +0.096 GB |

가장 큰 묶음은 1,010,476,286바이트였습니다. 묶음별 수치를 더한 값과 전체 값의 차이는 상위 기록과 Node.js 로그입니다. 별도 [두 번의 채점 장애 시험](../testing/queue-62.md)과 개발용 재시험은 [정리 내역](../testing/assets/queue84/storage.json)에 따로 기록했습니다. 여기서 표시한 건수는 최종 회차만 셉니다.

### 이전 6개 묶음으로 실행한 기록

**1,120건 통과, 임시 사본 3,225,888,105바이트 정리.** [최종 기록](../testing/assets/grader83/regression.json)에서 Python 1,006건과 Windows 관련 Node.js 검사 114건을 확인할 수 있습니다. Windows 실물 좌석 검증은 별도입니다. 마지막에는 `verified.json`과 `summary.json`만 남았습니다.

| 묶음 | 통과 | 정리 직전 일반 파일의 논리 크기 | 그 구간의 볼륨 여유 변화 |
| --- | ---: | ---: | ---: |
| 설치 | 112 | 692,023,824 B | +0.693 GB |
| 동시 제출 | 41 | 1,010,476,285 B | +1.018 GB |
| 채점 작업자 | 102 | 915,800,990 B | +0.939 GB |
| 이전 버전 | 249 | 303,963,935 B | +0.305 GB |
| 운영 도구와 정리 예외 | 280 | 27,983,757 B | −0.102 GB |
| 전용 채점 엔진 | 222 | 275,610,935 B | +0.276 GB |

논리 합계에는 하위 묶음의 검사 기록과 Node.js 로그도 들어갑니다. 한 묶음의 정리 직전 최대치는 약 1.01 GB였습니다. 시험 도중의 전체 디스크 사용량은 별도로 측정해야 합니다. 다른 가상 머신이 동시에 준비되던 구간에는 파일을 정리한 뒤에도 디스크 여유가 줄었습니다.

전용 엔진을 검증할 때 관리자 권한이 필요한 작업은 별도 가상 머신 안에서만 수행했습니다. [서비스 시험](../testing/assets/engine-unit83-arm/storage.json)과 [40명 제출 시험](../testing/assets/engine83-arm/storage.json)에서 임시 디스크와 불필요한 복제본을 정리했습니다. 초기 중단 시험은 대조 결과에서 제외했습니다. 원인 해결과 재시험 이후 최초 실패 지문·기록·시험 입력을 확인하고 동일하게 생성 가능한 대형 가상 디스크만 정리했습니다.

[임시 파일 합산 기록](../testing/assets/grader83/storage.json)에는 개발 도구 검증과 예비 배포 폴더 3,531,502,147바이트, 서비스 시험 22,281,729,931바이트, 40명 비교 69,929,634,615바이트, [포털 재시작](../testing/assets/engine-portal83-arm/storage.json) 17,586,213,839바이트를 포함합니다. 누적 **113,329,080,532바이트**는 여러 회차에 걸쳐 만들어졌다 사라진 파일 크기입니다. 40명 시험의 가상 디스크 정리 구간에 관찰한 여유 변화 합은 +21,233,229,824바이트였고, 전체 작업의 물리 회수량은 측정하지 않았습니다. 설치 원본, 재현 자료와 이전 판의 보존본은 지우지 않았습니다.

### 이전 5개 묶음으로 실행한 기록

| 묶음 | 시험 건수 | 정리 직전 파일 크기 |
| --- | ---: | ---: |
| 설치 | 112 | 692,023,820 B |
| 동시 제출 | 41 | 1,010,476,281 B |
| 채점 작업자 | 102 | 915,800,958 B |
| 이전 버전 | 249 | 303,963,931 B |
| 운영 도구와 정리 예외 | 274 | 27,733,473 B |

[검증 기록](../testing/assets/field82/batches03.json)에서 Python 778건과 Node.js 114건이 통과했습니다. 전부 통과한 뒤 최상위 결과 폴더에는 `verified.json`과 `summary.json`만 남습니다. 앞선 검사 기록, Node.js 로그와 묶음별 요약을 포함해 정리한 일반 파일은 2,950,026,271바이트입니다. [동시 제출과 작업자를 함께 실행한 시험](../testing/assets/field82/batches01.json)에서는 두 검사 종료 직전에 약 1.93GB가 있었습니다. 두 묶음으로 나눈 뒤 큰 쪽은 약 1.01GB였습니다. 이 값은 실행 도중의 최대 사용량이나 실제 회수한 공간을 뜻하지 않습니다.

**중간에 실패했다면** 최상위 `summary.json`이 발급되지 않습니다. 앞선 묶음은 다시 풀지 않고 그 요약을 남깁니다. 중단된 묶음은 임시 사본과 로그를 그대로 보존합니다. 다음 검사에는 별도의 새 폴더를 지정합니다. [원본 변경·뒤 묶음 실패·기존 폴더 재사용 시험](../../tests/unit/test_lab_regression62.py)과 [회귀시험 실행 코드](../../scripts/maintenance/lab_regression62.py)를 확인할 수 있습니다.

### 이전 진단과 회귀시험의 정리 내역

아래 다섯 작업에서 정리한 일반 파일의 누적 논리 크기는 **133,808,582,301바이트**입니다. 대용량 가상 디스크의 빈 구간과 여러 번 생성한 임시 복사본을 포함합니다. 같은 용량의 물리 공간을 확보했다는 뜻은 아닙니다. 아래의 여유 공간 값은 가상 디스크 정리 구간별로만 관찰했습니다. 동시에 실행한 다른 시험의 영향이 있어 합산하지 않습니다.

| 대상 | 누적 파일 크기 | VM 정리 시 관찰한 여유 공간 증가 |
| --- | ---: | ---: |
| [Mac 회귀시험·화면 검증 및 재검증](../testing/assets/field82/storage.json) | 11,202,980,650 B | 전체 구간 측정 안 함 |
| [ARM64 모의 수업 종료 진단](../testing/assets/diagnose82-arm/storage.json) | 34,838,970,592 B | 복제본 3.13GB, 준비 디스크 6.64GB |
| [종료 진단 수정 후 재시험](../testing/assets/diagnose82-arm-v2/storage.json) | 34,764,947,424 B | 복제본 3.13GB, 준비 디스크 6.64GB |
| [채점 컨테이너 생성·종료·삭제 측정](../testing/assets/lifecycle82-arm/storage.json) | 52,789,148,170 B | 해당 작업의 VM 정리 구간에서 10.66GB |
| [x86-64 표준판 6차 설치·복원 시험](../testing/assets/fresh82-amd/storage.json) | 212,535,465 B | 측정 안 함 |

[웹 종료 진단](../testing/web-diagnosis-62.md)과 [채점 컨테이너 측정](../testing/ubuntu-station-62.md#채점-컨테이너-시작과-삭제)은 원본 도구, 원시 시험 결과, 검사기 지문을 보관합니다. 중단된 계측의 입력 TAR 173,834,240바이트, 오류 자료와 원시 보고 디스크도 보존했습니다. 사후 검증을 분리한 새 측정이 통과하고 모든 자료가 다시 일치한 뒤, 더 이상 재개에 쓰지 않는 시험 전용 가상 디스크만 정리했습니다. 최초 단위 시험의 설정 오류는 수정하고 재검증한 뒤 합성 입력 사본을 정리하고 원래 로그와 XML을 남겼습니다.

## 앞선 서버 점검과 실습실 검증 · R10.49.62

정리한 일반 파일의 누적 크기는 120,909,284,808바이트입니다. 이번 검사 과정에서 자동 정리한 파일이 116,773,835,707바이트, 과거 시험의 검증된 사본이 4,135,449,101바이트입니다. 반복 실행하면서 같은 자료를 다시 만든 경우가 포함됩니다.

| 구간 | 정리한 파일의 논리 크기 | 해당 구간의 여유 공간 변화 |
| --- | ---: | ---: |
| [Mac 서버 설치·복원과 회귀시험](../testing/assets/server81/storage.json) | 11,769,432,042 B | 별도 측정하지 않음 |
| [ARM64 저장 위치 비교](../testing/assets/storage81-arm/storage.json) | 70,082,290,936 B | 가상 머신 정리 시 +20,484,501,504 B |
| [Ubuntu ARM64 서버 점검](../testing/assets/readiness81-arm/storage.json) | 34,884,088,744 B | 가상 머신 정리 시 +11,134,836,736 B |
| [Ubuntu x86-64 5차 검사기 단위 시험](../testing/assets/fresh81-amd/storage.json) | 38,023,985 B | 별도 측정하지 않음 |
| [과거 Mac 수업 시연용 앱 사본 5개](../testing/assets/server81/classroom-trials.json) | 3,808,762,676 B | +3,299,717,120 B |
| [이전 합성 시험의 캐시와 임시 ZIP](../testing/assets/server81/storage.json) | 326,686,425 B | +1,877,336,064 B |

여유 공간 변화는 파일별로 회수한 용량을 뜻하지 않습니다. 가상 디스크의 빈 구간과 복제본의 공유 공간, 동시 실행한 다른 시험의 영향이 있으므로 합산하지 않습니다. 서버 시험 JSON의 `server_test_run_total_bytes`는 표의 첫 행입니다. 같은 JSON의 `total_regular_file_bytes`에는 마지막 두 행도 포함됩니다.

- [Ubuntu ARM64 연속 점검](../testing/readiness-62.md#ubuntu-arm64-가상-머신에서-재현)은 두 설치판의 복원과 재제출, [저장 위치 비교](../testing/ubuntu-station-62.md#채점-컨테이너-저장-위치-비교)는 4회 모두 재검사한 후 전용 디스크를 정리했습니다. 중단된 계측의 원인, 진단 자료와 원본 보고 디스크는 남겨 두었습니다.
- R10.19~R10.23에서는 각각 모의 수업 성공 기록의 ZIP 지문, 서명, 앱 내 43개 항목과 변경·사용 여부를 대조했습니다. [원본 ZIP으로 시연 재현](../testing/python-release-rehearsal.md)이 가능하며 관련 시험 56건을 재확인했습니다.
- 합성 웹 시험 3곳의 Webpack 캐시 29개와 대용량 ZIP 처리 시험이 만든 파일 하나만 정리했습니다. 합성 ZIP을 다시 만드는 시험 등 56건을 통과했습니다. 두 시험 묶음에는 공통 항목이 있어 건수를 합산하지 않습니다. 기존 시연과 시험 폴더는 반복 삭제 대상으로 등록하지 않았습니다.

[실습실 도구 회귀시험과 자동 정리](../testing/ubuntu-station-62.md#회귀시험과-자동-정리)는 `--check-lab --lab-regression`으로 실행합니다. 최신 검사는 설치·동시 제출·작업자·이전 버전·운영·임시 채점 엔진·접수 추적의 일곱 묶음으로 나누며, 앞선 [일괄 검사 기록](../testing/assets/server81/storage.json)은 비교용입니다.

[Ubuntu 현장 점검](../testing/ubuntu-station-62.md)은 통합 설치 ZIP 안에 있는 채점기를 사용합니다. 점검 프로그램에 같은 채점기를 다시 넣지 않습니다. 모의 수업과 동시 제출은 결과와 설치 원본·도구 지문을 대조한 뒤 해당 시험에 만든 임시 폴더만 정리합니다. 결과 폴더 4개 파일과 최초 등록한 채점 이미지는 보존합니다. [시간 비교](classroom-timing-62.md)는 기존 결과만 읽으므로 설치 파일이나 새 가상 디스크가 필요 없습니다.

[.62 신규 설치 시험](../testing/classroom-62.md)은 선택한 장비와 로그인 방식 한 개만 ZIP으로 남깁니다. 여섯 조합을 비교할 때는 `--catalog`로 메모리에서 순서대로 만들고 파일명·크기·지문만 기록합니다. [보관량 비교](../testing/assets/fresh79/storage.json)에서 기본 ZIP은 164,690,124바이트이고 다른 다섯 파일을 함께 보관할 때의 추가 용량은 813,403,186바이트입니다. 이 차이는 정리한 용량에 합산하지 않습니다.

Mac 모의 수업, Linux 파일 검사, 브라우저 안내 시험은 성공 기록을 다시 읽은 뒤 이번 검사용 임시 폴더만 정리합니다. 같은 이름의 이전 폴더는 재사용하지 않습니다. 빌드 서버의 승인 원본, 보관용 ZIP, 지문과 결과는 유지합니다. 실패한 검사는 중단 원인을 해결하고 재시험이 통과한 뒤 원래 폴더의 소유자·내용·사용 여부를 다시 확인합니다.

[`--catalog --regression`](../testing/classroom-62.md#개발-pc에서-회귀시험-한-번에-실행)을 함께 사용하면 검사 전후 설치본 여섯 조합과 검증 화면이 일치할 때만 전용 시험 파일을 정리합니다. [Ubuntu ARM64 복원 시험](../testing/classroom-62.md#ubuntu-arm64에서-원본을-분리한-복원)은 새로 만든 가상 디스크와 입력 묶음을 정리해 원시 검증 기록 약 4.2MB만 남겼습니다. 두 차례 관측한 여유 공간 증가는 합계 약 12.65GB입니다.

[.62 최종 백업 시험](../testing/final-backup-62.md)은 합성 수업의 설치본, 백업·기록 사본과 격리한 복원본을 판마다 별도 폴더에 만듭니다. 두 실행 파일의 지문과 복원 후 재제출 결과까지 확인한 뒤 검증 기록을 다시 읽고 해당 실행의 임시 폴더만 정리합니다. 중단된 설치는 원인을 확인하고 같은 판의 재시험에 성공한 뒤 경로·소유자·사용 여부를 확인합니다. [이번 정리량](../testing/assets/recovery78/storage.json)은 파일 크기의 합계로, 이전 시험의 정리량과 분리했습니다. 실제 수업 백업과 독립 대장은 자동 정리하지 않습니다.

[.62 재빌드와 웹 시험](../testing/server-source-62.md)은 각각 전용 임시 폴더에 Git 사본과 빌드 파일을 만듭니다. 검사 성공 후 임시 작업만 정리합니다. 재현에 필요한 원본 ZIP과 빌드 도구, 최종 전달 폴더, 검사 결과는 보존합니다. 실패한 작업은 원인 확인과 재시험을 마친 뒤 그 작업의 파일인지 확인하고 정리합니다. [용량 기록](../testing/assets/source77/storage.json)의 누적 파일 크기에는 재실행한 작업도 포함됩니다. 디스크 여유 공간 변화는 초기 시험 사본 정리와 최종 전달용 사본 정리 구간에서 각각 측정했습니다.

[R10.49.62 교체·수업 시험](../testing/ubuntu-receipt-62.md)에서 교체용 설치 파일 여섯 조합은 하나씩 만들어 검증하고 정리합니다. Mac 복원 시험은 `--helper`로 검증된 도구 폴더를 지정하면 해당 판의 설치 파일도 임시 공간에만 만듭니다. `--replacement`로 직접 지정한 설치 파일은 보존합니다.

Ubuntu ARM64의 `ide_rehearsal.py --release 62 --node`는 갱신과 40명 동시 제출을 차례로 진행합니다. 각 시험의 두 판을 검증한 뒤 해당 복제 디스크와 입력 TAR를 정리합니다. 두 시험의 결과를 다시 확인하고 기본 디스크와 파일 목록까지 처음과 같을 때만 이번에 만든 기본 디스크를 지웁니다. `--verify`는 기존 결과를 읽기만 합니다. [정리 기록](../testing/assets/ubuntu76/storage.json)에서 `logical_bytes`는 누적 파일 크기입니다. 디스크 복제와 스파스 파일, 동시 작업 때문에 삭제 직전과 직후의 여유 공간 차이와 다를 수 있습니다.

[R10.49.62 갱신 검증](../testing/receipt-update-62.md)에서는 표준판과 Google 연동판의 원본 ZIP을 읽기 전용으로 사용합니다. 갱신본 재조립, Mac 설치·복귀와 관리 화면 시험은 각 실행의 검증 결과를 남긴 후 그 실행에서 만든 임시 공간만 정리합니다. 성공 기록의 `scratch_removed`가 참인지 확인합니다. 실패 기록은 원인을 확인할 때까지 보관합니다.

[R10.49.61 통합 설치본](../testing/classroom-61.md)은 `--catalog`로 여섯 조합을 차례로 계산합니다. 처음부터 여섯 ZIP을 디스크에 만들 필요가 없습니다. 현장에서 시험할 조합 하나만 새 경로에 만들고 `--check`로 대조합니다. Mac 설치·복원, Linux 파일 검사와 수령 시험은 새 작업 폴더에서 실행합니다. 성공한 시험은 기록을 다시 읽어 본 뒤 전용 임시 파일을 지웁니다. 실패 원인을 확인하는 동안에는 그 회차의 작업 폴더를 보존합니다. 시험용 서명과 모의 로그인 자료가 들어 있을 수 있으니 공개하지 마세요.

[Ubuntu 모의 수업 점검](ubuntu-station-61.md)은 매번 별도의 임시 폴더를 만듭니다. 유효한 시험 결과와 검증 기록, HTML 보고서를 저장하고 다시 읽은 뒤 해당 폴더의 시험 설치본과 가상환경, 모의 수업 데이터만 정리합니다. 완료 시 새 결과 폴더에 `summary.json`을 기록합니다. 보고서 전체는 `--verify-result`로 다시 확인합니다. 운영 자료, 도구, 서버 ZIP과 명시적으로 등록한 채점 이미지는 유지합니다.

개발 환경의 `practice/station61.py --node`는 새로 만든 Ubuntu 기본 디스크까지 관리합니다. 두 판의 게스트 시험에서 꺼낸 기록과 터미널 출력, 입력 파일 지문과 디스크 목록을 대조합니다. 재검증에 실패하거나 기본 디스크가 변경된 경우 원인을 조사할 수 있도록 보존합니다. `--base`로 기존 기본 디스크를 연결하면 자동 정리는 해당 실행이 만든 복제본과 입력 묶음까지만 적용됩니다.

빌드나 재현 시험이 통과하고 결과를 다시 확인할 수 있을 때 임시 사본을 정리합니다. 개발 PC에서 작업이 끝나는 시점에 실행합니다. 시간별 삭제 서비스는 설치하지 않습니다. 서버의 제출물·명단·백업 보관 주기는 [기관 운영 지침](institution-operations.md#저장-공간-관리)에서 따로 관리합니다.

## 어떤 파일이 남는가

[.62 Ubuntu x86-64 신규 설치 시험](../testing/classroom-62.md#ubuntu-x86-64-신규-설치)은 재시도 없이 통과하고 원본과 검증 기록이 다시 일치하면 입력 TAR를 삭제합니다. 전용 빌더를 새로 생성한 실행에서만 소유권과 지문 대조 후 해당 이미지도 정리합니다. `--reuse-builder`는 기존 준비 환경을 보존합니다. 복원 후 기동에 재시도가 필요했다면 종료 코드 2이며 정리를 보류합니다.

[앞선 네 실행](../testing/assets/fresh80-amd/storage.json)의 원시 자료 714,806,977바이트와 [다섯 번째 실행](../testing/assets/fresh81-amd/storage.json)의 178,703,679바이트를 보존했습니다. 실패 증빙 20개는 총 893,510,656바이트이며 로컬 전용 이미지 6개는 포함하지 않았습니다. 6차는 복원 후 재제출까지 통과하고 재검증을 마쳐 해당 입력 TAR 174,489,600바이트와 단위 시험 임시 자료 38,045,865바이트를 정리했습니다. 6차의 로그·원시 결과 4,223,816바이트, 비교에 사용한 Node.js 원본과 기존 빌더를 보관합니다. 이전 다섯 회차는 같은 조합으로 재현이 필요하므로 자동 정리에서 제외합니다.

| 작업 | 성공 뒤 자동 정리 | 보존 |
| --- | --- | --- |
| [실습실 연결 점검 검증](../testing/campus-61.md) | Mac의 합성 설치·복원본, 시험 인증서, 좌석별 JSON 등 해당 실행의 임시 폴더. 브라우저 시험은 두 화면을 다시 읽고 결과를 기록한 뒤 임시 입력을 정리합니다. | 배포 파일과 검증 요약, 모의 화면 두 장. 실패한 실행의 작업 폴더와 현장에서 직접 생성한 점검 기록은 자동 정리하지 않습니다. |
| [.61 Ubuntu x86-64 복원 시험](../testing/ubuntu-station-61.md#x86-64-서버-복원-검증) | 두 설치판의 결과와 입력 파일을 다시 읽고 대조한 뒤 이번 시험의 입력 TAR를 정리합니다. `--fresh-builder`로 만든 시험 이미지 두 개는 소유 표식과 지문을 다시 확인하고 정리합니다. | 기존 빌드 환경, 외부에서 받은 Node와 설치 ZIP, 검증용 소형 디스크와 로그. 검증 실패나 이미지 표식 변경 시 시험 자료를 보존합니다. |
| [Ubuntu 최종 백업 복원](../testing/ubuntu-final-backup-61.md) | `ide_rehearsal.py --final-only`가 만든 가상 디스크 복제본과 입력 TAR, 검증용 Ubuntu 기본 디스크를 순서대로 정리합니다. 원본 배포 ZIP과 Node 설치 파일은 유지합니다. | 결과, 입력 목록, 시험용 로그와 작은 보고 디스크. 실패하거나 예상하지 못한 파일이 생기면 해당 작업 폴더를 보존합니다. |
| [.61 최종 백업 복원 시험](../testing/final-backup-61.md) | 두 판을 순서대로 실행하고 판별로 합성 원본과 교체 설치본, 임시 인증서, 모의 학생 백업과 시험용 기록을 정리 | 판별 검증·정리 기록 2개. 실패한 실행의 전용 작업 폴더와 도구 배포 ZIP은 보존 |
| [웹 제출 응답 복구 시험](../testing/receipt-pressure.md#개발-pc에서-재현) | `--build-trial`로 만든 복사본의 Next.js 빌드와 전용 시험 폴더. 브라우저 확인과 임시 서버 종료, 결과 재확인까지 통과한 경우에만 정리 | 새 폴더에 `verified.json`과 `summary.json`. 원래 `web/.next`와 설치된 의존성은 유지. 실패하면 임시 빌드와 로그도 보존 |
| [.61 Ubuntu ARM64 수업 시험](../testing/ubuntu-ide-61.md#개발-환경에서-재현) | `ide_rehearsal.py`가 새로 만든 원본 한 개로 설치·갱신·40명 시험을 순차 실행합니다. 모드별 결과를 다시 읽은 뒤 해당 복제 디스크와 입력 TAR를 지웁니다. 세 시험과 오류 주입 결과가 모두 검증되면 시험 원본도 정리합니다. | 원본 배포 ZIP, Node 압축 파일, 게스트 로그와 결과 디스크, 검증 기록을 보존합니다. 실패하거나 가상 디스크가 바뀌면 임시 원본을 남깁니다. `--verify`는 읽기만 합니다. |
| [.61 서버 설치판 하나 재조립](ide-recovery-61.md#개발-pc에서-한-종류만-만들기) | 선택한 판의 시험용 원본과 내부 ZIP. `--verify-only`로 대조하면 완성 ZIP도 정리 | 일반 실행은 요청한 설치 ZIP 하나와 기록 두 개. 대조 전용은 기록 두 개. 실패 시 전용 작업 폴더 보존 |
| [.61 Mac 복원 시험](../testing/ide-recovery-61.md) | 새로 설치한 서버, 격리한 합성 서버, 시험용 인증서, 모의 수업과 백업 사본 | 연습·복원·재검사 결과. 기존 서버와 운영 백업은 시험 대상으로 받지 않음 |
| 서버 설치판 회귀시험 | 검증 중 만든 설치본 사본, 합성 수업 DB와 pytest 작업 폴더 | 검증·정리 기록 두 개. 오류가 나면 해당 단계의 작업 폴더도 보존 |
| [분반 운영 시작 검사](../testing/course-opening.md#재현) | 설치판 비교에 쓴 두 가상환경과 빌드 사본, 동시 요청 시험의 임시 수업 DB | 각 검사 폴더의 `verified.json`, `summary.json`과 직접 지정한 화면 캡처. 실패한 실행의 진단 폴더는 보존 |
| [설치판 구성 검토](dependencies-60.md) | `--check --test-report`로 원본 대조, 전체 시험과 최종 결과 재확인이 모두 끝나면 이번 실행의 시험 전용 폴더만 삭제 | 구성 명세, 검토 화면과 원문, 검증·정리 기록. 실패하면 작업 폴더와 시험 로그도 보존 |
| Mac IDE 임시 패키지 | 지정한 경로에서 원본과 내용이 일치하는 `Autograde IDE.app` | ZIP과 SHA-256, 앱 시작·학생 교대 시험 기록 |
| Ubuntu x86 모의 시험 | 검사에 사용한 합성 입력 TAR와 가상 결과 디스크 | 테스트 결과와 실패 원인. 변조 시험 중 바뀌거나 링크된 파일은 삭제하지 않음 |
| 통합판 재조립 시험 | 원본과 대조한 시험용 설치 ZIP 6개와 검증에만 쓴 부속 파일 5개 | 원본 배포 폴더와 시험 결과. 실행 중 이름·지문·파일 속성이 바뀌거나 검사가 실패하면 임시 자료도 보존 |
| 실제 가상 장비의 설치·갱신 | 결과와 입력 대조 후 해당 실행에서 만든 입력 TAR | 게스트 로그와 검증용 결과 디스크, 설치·갱신과 복귀에 필요한 원본 |
| 일반 개발 작업 | 이번 작업에서 생성하고 검증까지 마친 임시 복사본 | 릴리스 원본, 설치·복원 기준본, 문서가 참조하는 앱, Git 작업 파일, 학생 자료 |

실패하거나 사용 중인 빌드와 직접 내보낸 파일은 유지합니다. 저장소의 `build`와 `.cache`, 상위 `output`, Docker 이미지 전체를 일괄 삭제하지 않습니다.

## 서버 설치판과 채점기

발행 원본을 보유한 개발 PC에서 [서버 검사 명령](../../scripts/check_server_trial.py)을 사용하면 검증과 임시 파일 정리가 함께 끝납니다. 저장소 루트에서 일반 사용자로 실행합니다.

```bash
mkdir -p build
python3.12 -IB scripts/check_server_trial.py \
  --media ../output --release 60 \
  --with-grader --with-history \
  --output "build/verify-60-$(date +%Y%m%d-%H%M%S)"
```

| 선택 | 검사 범위 | 필요한 입력 |
| --- | --- | --- |
| 기본 | 설치 ZIP 6종과 갱신본, 직전 설치본에서 재구성한 결과, 평가 자료 5개 폴더의 재현성 | 해당 판과 직전 판의 발행 원본, 기존 오프라인 의존성 및 대조 자료 |
| `--compare-source` | 설치할 파일과 현재 소스를 검사 전후로 대조 | 해당 판의 소스와 Git |
| `--with-grader` | 채점기 포함 ZIP 6종을 메모리에서 하나씩 조립해 크기와 SHA-256 대조 | 같은 판의 좌석 점검 ZIP과 보관된 .55 채점기 원본 |
| `--with-history` | 이전 판의 갱신·복귀, 메뉴, 수령 도구와 내부 평가 자료 회귀시험 | pytest를 사용할 수 있는 Python 3.12, 과거 평가판 원본, [.60 시작 화면과 10개 하위 폴더](field-release-60.md#처음-여는-파일) |

발행 당시의 소스를 그대로 보관한 경우에만 `--compare-source`를 추가하세요. 이후 수정한 보고서 화면 등이 있으면 비교가 실패하는 것이 정상입니다. 원본 검사 결과가 현재 개발 소스까지 검증한 것으로 해석되지 않도록 `source.checkout_compared`를 함께 확인하세요.

원본 보관소 밖에 **새 검사 폴더**를 지정합니다. 기존 경로를 지정하면 시작 전에 중단합니다. 검사에 실패하면 그 폴더 안의 `work-*`에서 실패 단계의 자료를 확인하세요. 회귀시험을 시작했다면 `tests.log`와 생성된 `results.xml`을 확인할 수 있습니다. 누락된 원본이 있으면 먼저 복구하고 새 경로에서 재검사합니다.

검증 기록을 디스크에 쓴 뒤 다시 읽고, **해당 실행이 만든 작업 폴더 하나만** 정리합니다. 상위 폴더가 바뀌거나 기록 이름이 이미 사용 중이면 정리를 중단합니다. 읽기 전용 합성 수업 폴더는 해당 폴더 소유자의 쓰기 권한만 조정합니다. 파일이나 링크 대상의 권한은 바꾸지 않습니다.

- `summary.json`에 `passed: true`와 `scratch_removed: true`가 모두 있으면 검증과 정리가 끝난 상태입니다.
- `verified.json`만 있다면 정리 또는 최종 기록 단계를 확인합니다. `history_passed: null`은 회귀시험 옵션을 사용하지 않았다는 뜻입니다.
- [R10.49.60 검사 기록](../testing/assets/field60/summary.json)에서는 채점기 포함판 6종 977,482,267바이트를 디스크에 복사하지 않고 대조했습니다. 기본 설치본 재조립과 회귀시험에는 실행 중 임시 공간이 필요합니다.

### 정리 중 문제가 생기면

| 마지막으로 확인한 파일 | 의미와 조치 |
| --- | --- |
| `work-*`만 남음 | 실행 중이거나 시험 단계에서 멈춘 상태입니다. 실행한 터미널과 해당 단계의 로그를 확인합니다. |
| `.verified.json.part` 또는 `.summary.json.part` | 기록 중단 또는 게시 경합 가능성이 있습니다. 임시 파일을 성공 기록으로 사용하지 마세요. 남은 디스크 용량과 결과 폴더의 쓰기 권한을 확인합니다. |
| `verified.json`과 `work-*` | 시험 결과는 기록됐지만 정리가 끝나지 않았습니다. 기존 경로를 그대로 보존하고 정리 중단 원인을 확인합니다. |
| `verified.json`만 남음 | 본 검증은 끝났습니다. 마지막 정리 여부를 확정하려면 새 결과 폴더에서 재검사하세요. |
| 두 JSON과 정상 종료 | 최종 `summary.json`의 상태와 옵션별 검사 건수를 확인합니다. |

검사 스크립트는 기존 결과 폴더를 순회해 지우지 않습니다. 이번 실행 폴더에도 임의로 파일을 넣지 말고 별도 경로에 저장하세요. [설치본을 다시 실행하는 시험](../testing/field-installed-60.md#재현-방법과-현장-확인)도 직전 판의 서버 ZIP과 이번 갱신 ZIP만 보관하면 중간 서버 압축 파일과 가상환경을 다시 만들 수 있습니다.

## Mac IDE 임시 패키지 생성

개인 앱이나 배포용 원본은 별도 경로에서 관리합니다. 아래 절차는 이미 준비한 Code-OSS와 로컬 채점 이미지가 있는 Apple Silicon Mac 전용입니다. 저장소 루트에서 시작합니다. `SOURCE`는 준비를 마친 Code-OSS 경로, `IMAGE`는 시험용 Python 채점 이미지의 전체 고정 이름입니다. 사용자 계정으로 실행합니다.

```bash
set -eu
umask 077
: "${SOURCE:?Code-OSS 경로가 필요합니다}"
: "${IMAGE:?고정한 채점 이미지가 필요합니다}"
mkdir -p build/ide-trials
work="$(mktemp -d "$PWD/build/ide-trials/test-XXXXXXXX")"
app="$work/Autograde IDE.app"
node ide/code-oss/manage.mjs verify --source "$SOURCE"
node ide/code-oss/package-macos.mjs --source "$SOURCE" \
  --node "$(command -v node)" --output "$app"
(cd "$work" && shasum -a 256 -c "Autograde IDE.app.zip.sha256")
pin="$(cut -d ' ' -f 1 "$app.zip.sha256")"
python3.12 -B scripts/ide/check-python-mac-trial.py \
  --archive "$app.zip" --sha256 "$pin" --image "$IMAGE" --output "$work/qa"
```

시험에 통과하면 `retired_app_bytes`에 정리한 파일의 논리 크기가 표시됩니다. 보관하려면 시험 전에 해당 실행 폴더에 `.keep` 파일을 만드세요. `.building`이 있어도 보존합니다. 지정한 경로와 다른 곳에 둔 앱 또는 다른 출력 폴더로 실행한 시험에는 자동 정리를 적용하지 않습니다.

시험용 ZIP의 로컬 확인값은 재현을 위한 것입니다. 외부에서 받은 ZIP은 발행자가 제공한 별도의 확인값과 서명을 먼저 확인하세요. [기관용 IDE 배포](ide-signed-releases.md)

## 정리가 보류된 경우

`cleanup_pending`이 나오면 ZIP 및 시험 결과를 확인하세요. 앱이 열려 있거나 파일 추가·수정이 있으면 보류합니다. 열린 파일을 확인할 수 없는 경우, Git 추적, 심볼릭 링크로 바꾼 경로, 사용자 태그·리소스 포크, 시험 기록 불일치도 보류 사유입니다. 앱 내부의 프레임워크 링크는 ZIP과 대상 경로를 비교하고 링크를 따라가며 삭제하지 않습니다. Mac의 `ditto`가 비공개 작업 경로에 링크를 복원할 때 링크 자체 권한이 0755에서 0700으로 바뀐 경우만 예외로 처리합니다. 일반 파일과 폴더의 권한은 정확히 일치해야 합니다.

대조가 끝난 앱은 같은 시험 폴더의 `.retiring-*` 아래로 한 번에 옮깁니다. 검사 후 변경이나 중단이 발생하면 해당 경로의 남은 파일을 보존합니다. `review_folder` 또는 `review_required`가 표시되거나 정전 후 이 폴더가 남아 있으면, ZIP을 새 위치에 풀어 남은 파일과 비교하세요. 이 경로를 다음 정리에서 자동 삭제하지 않습니다.

```bash
python3.12 -ISB scripts/maintenance/verified_builds.py
python3.12 -ISB scripts/maintenance/verified_builds.py --apply
```

첫 명령은 확인만 합니다. `--apply`는 시험 완료 후 24시간이 지났고 파일과 검증 기록도 24시간 이상 변경되지 않은 전용 후보를 다시 검사합니다. 이미 확인한 과거 시험 6개와 `build/ide-trials`의 지정된 구조만 읽습니다. Git에서 제외된 경로인지, 현재 사용자의 앱이 실행 중인지, 원본 ZIP의 해시와 파일별 내용·경로·권한·링크가 같은지 대조합니다. 폴더 전체를 재귀 삭제하지 않습니다.

전체 작업 공간의 논리 크기와 디스크 여유를 보려면 `python3 scripts/maintenance/workspace_storage.py`를 실행합니다. 이 도구의 `--apply`는 기존의 컴파일·테스트 캐시 정리 기능입니다. 자동 정리 대상과 다르므로 개발 서버와 빌드를 종료한 뒤 사용합니다. 파일시스템에서 복제본과 스냅샷을 공유하면 논리 크기와 실제 회수한 디스크 용량이 다를 수 있습니다.

## 개발 PC에서 확인한 결과

### 이전 교수자용 패키지의 임시 ZIP

[정리 기록](../testing/assets/seat118/staging.json)에서 기존 작업 ZIP 9개, 1,187,377,193바이트를 정리하고 배포 원본 7세트를 재검증했습니다. 각 원본의 고정된 지문 목록, 목록에 적힌 **모든 파일**, 모의 수업 통과 기록과 대상 파일 지문이 일치해야 합니다. 조건이 맞지 않거나 파일을 사용 중이거나 변경했으면 보존합니다.

Mac 개발 장비에서 `python3.12 -ISB scripts/maintenance/verified_portal_copies.py`로 확인합니다. `--apply`를 붙이면 확인을 통과한 중간 사본만 정리합니다. 지정된 11개 경로가 없으면 빈 목록을 반환합니다. 추가된 두 경로는 `save23/deps`의 표준판·Google 연동판 시험용 ZIP입니다. 각 판의 최근 모의 수업 통과 기록과 `R10.49.19` 전달본 전체, 임시본 지문을 확인합니다. [정리 결과](../testing/assets/seat124/storage.json)에서 원본 위치와 대조한 파일 수를 확인할 수 있습니다. 24시간이 지나기 전의 파일, Git 추적 파일, `.keep`, `.building` 또는 자체 `SHA256SUMS`가 있는 작업 경로는 제외합니다. 같은 파일명이나 용량만으로 대상을 추가하지 않습니다. 복원할 때는 기록의 `delivery`를 `output`에서 찾아 `copy` 경로로 복사하고 기록의 지문과 대조하세요.

### 이전 측정

2026년 12월 27~28일 Apple Silicon Mac에서 합성 자료로 검증했습니다.

12월 28일 복원 시험 직후 `du -sk`로 확인한 개발용 `build`는 약 96.4GiB였습니다. 이 중 `python-class-demo` 약 75.0GiB와 `python-professor-check` 약 15.8GiB에는 이전 판의 설치·검토 원본, 현재도 쓰는 Nginx와 오프라인 의존성, 재개 자료가 섞여 있습니다. 이 두 경로 전체를 지우면 이전 판 검증을 재현할 수 없습니다. Mac 앱 검사에서 추가로 정리할 수 있는 풀린 앱은 없었습니다. 수치는 개발 당시의 측정값이며 신규 설치에 필요한 용량은 아닙니다.

| 검사 | 결과 |
| --- | --- |
| 과거 시험의 앱 9개 | 같은 원본 ZIP을 확보하고 파일을 대조했습니다. `build/python-class-demo`의 `du -sk`가 96,696,160 KiB에서 78,671,612 KiB로 약 17.19 GiB 감소했습니다. 배포 원본과 문서에서 참조하는 앱은 보존했습니다. |
| R10.49.60 서버와 채점기 | [임시 사본 약 3.61GiB를 정리](../testing/field-release-60.md)했습니다. 최종 정리 전후의 볼륨 여유 공간 차이는 약 2.31GiB였습니다. [설치 재검사](../testing/field-installed-60.md)에서 표준판과 Google 연동판이 각 235건을 통과했습니다. |
| R10.49.59 Ubuntu 가상 장비 | [설치와 복원](../testing/ubuntu-x86-59.md)을 확인한 뒤 입력 TAR 약 395MiB와 시험용 빌드 이미지 두 개를 정리했습니다. |
| R10.49.61 기관용 점검 도구 | [모의 수업과 동시 제출](../testing/ubuntu-station-61.md)을 확인하고 별도 경로에 발행한 도구로 보고서 4개를 재검사했습니다. 경로 오류 재현에 사용한 가상 장비 2개, 새 기본 디스크, 대체된 도구 4개의 논리 크기는 약 48.86GiB였습니다. 각 정리 직전과 직후 측정한 여유 공간 증가량의 합은 12.23GiB였습니다. APFS의 복제 블록과 가상 디스크의 빈 구간 때문에 두 값은 다릅니다. 시험에 사용한 실제 서버 ZIP과 최종 점검 도구는 보존했습니다. |
| R10.49.60 Ubuntu와 시작 화면 | [세 가상 장비](../testing/ubuntu-field-60.md)의 설치·갱신·40명 시험 후 각 복제 디스크와 입력 묶음을 자동으로 지웠습니다. 검증을 반복한 뒤 이 시험용 원본 디스크와 화면·단위 시험 임시 폴더 약 6.22GiB를 정리했습니다. 이 마지막 정리 전후의 여유 공간 차이는 약 6.24GiB였습니다. 게스트 로그, 결과 디스크와 JSON 등 재검사용 약 12MiB를 보존했습니다. |
| Mac IDE 0.5.38 임시 앱 | 학생 2명, 수령 4회, 학생별 저장 2회, 종료와 비정상 종료 후 복구를 확인했습니다. 시험 통과 뒤 자동 정리한 파일은 1,822,649,922바이트입니다. 원본 ZIP의 SHA-256과 시험 기록을 다시 확인했습니다. |
| Ubuntu 가상 장비 단위 시험 | 합성 디스크 정리를 적용한 시험 373건이 통과했습니다. 임시 폴더에 `report.raw`와 대용량 `input.tar`가 남지 않았습니다. 실패·파일 교체·링크 시험은 보존 동작을 확인합니다. |
| 최종 회귀 시험 | Mac 정리 도구 25건을 포함한 설치·복원·저장공간 검사 497건이 통과했습니다. [Ubuntu x86-64 시험 범위](../testing/ubuntu-x86-59.md) |

과거 앱의 첫 정리 중 프레임워크 링크가 앞서 지운 폴더를 가리켜 작업이 중단됐습니다. 남은 항목을 원본과 다시 대조한 뒤 정리했고, 현재 도구는 폴더를 탐색할 때 링크를 열지 않습니다. 검사가 끝난 복사본만 별도 경로에서 정리하도록 변경해 중단 시 남은 항목과 다음 빌드를 구분합니다.

회귀 검사만 실행할 때는 저장소 루트에서 다음 명령을 사용합니다. 이 검사는 임시 저장소를 생성하고 실제 앱을 변경하지 않습니다.

```sh
python3.12 -B -m pytest -q tests/unit/test_verified_builds.py tests/unit/test_x86_fixtures.py
```
