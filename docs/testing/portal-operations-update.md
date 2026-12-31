# 수업 포털 갱신·복귀 검증 기록

**판정은 모의 수업용 내부 시험 통과**다. [운영자 절차](../operations/portal-operations-update.md)와 [전용 ZIP 지문](assets/ops51-update/Autograde-Portal-Update-R10.49.51.zip.sha256)은 R10.49.50 기관 평가판에서 R10.49.51 시험판으로 전환할 때만 사용한다. 정답과 비공개 채점 자료가 들어 있어 학생에게 전달하지 않는다.

## 실제 설치와 모의 수업

각 시험은 새 임시 폴더의 **.50 설치 → 수업 개설과 제출 → .51 갱신 → 재제출 → .50 프로그램 복귀 → 재로그인과 결과 대조**를 모두 포함한다. 표의 시간은 전체 시험 실행 시간이다. 실제 수업 중단 시간은 설치 용량, 백업 대상과 장비에 따라 달라진다.

| 시험 장비 | 표준판 | Google 연동판 | 장애 재현 |
| --- | --- | --- | --- |
| Mac Apple Silicon · Python 3.12.7 · Node.js 26.13.0 | [165.2초](assets/ops51-update/macos-standard.json) | [181.6초](assets/ops51-update/macos-google.json) | 교체 도중 프로세스 종료와 새 Next.js CSS 누락 후 프로그램 복구 |
| Ubuntu 24.04.5 ARM64 가상 머신 · Python 3.12.3 · Node.js 26.15.1 | [150.0초](assets/ops51-update/ubuntu/standard.json) | [158.9초](assets/ops51-update/ubuntu/google.json) | 누락 백업, 잘못된 지문, 이전 판에서 백업할 수 없는 파일 차단 |

네 번 모두 Nginx, Next.js, Python 서버, SQLite와 Docker 채점기를 실행했다. 시험 장비 내부의 HTTPS 주소와 내부 서비스 각각 8개 경로를 네 차례 대조하고 서비스를 정상 종료했다. Ubuntu 시험은 [게스트 입력 파일](assets/ops51-update/ubuntu-staged.sha256)과 [실행 기록 및 두 결과 파일 지문](assets/ops51-update/ubuntu/vm.txt)을 대조했다. 실제 학교망, 공인 인증서, x86 실물 장비, Windows·WSL2는 이 시험에서 다루지 않았다.

### 학생과 교수자의 결과

| 시점 | 결과 |
| --- | --- |
| 갱신 전 | 모의 학생이 60점, 100점 순으로 제출했다. 교수자용 정산 CSV와 ZIP, 학생 임시본과 자료 다운로드 이력을 확인했다. |
| 갱신 후 | 수령 코드를 발급해 API에서 인증했다. 새 코드로 한 번 더 제출해 60점을 받았다. 최신 점수 60점, 이전 최고점 100점, 제출 3건이 표시됐다. |
| 복귀 직전과 직후 | 같은 과제의 **최신 제출**은 60점, **공개 최고점**은 100점이었다. CSV 점수, ZIP 안의 제출 ID와 코드 지문, 실제 코드, 내보내기 검사기를 두 기준으로 각각 확인했다. |
| 복귀 후 | 새로 로그인해 API로 세 원본과 점수를 모두 대조했다. 개인 임시 코드, 학생별 PDF, 수령 이력과 강의자료 Git 버전이 유지됐다. 새 .50 백업에서 세 접수를 확인했다. |

초기 시험에서 성적표의 기본 내보내기가 재제출 후에도 100점일 것으로 가정해 검사가 중단됐다. [기준별 내보내기 검사](../../tests/isolated/operations_round_trip.py)는 60점과 100점의 서로 다른 코드와 점수를 명시적으로 대조한다. 성적 산출 규칙은 변경하지 않았다.

### 권한·메뉴·수업 준비 화면

- 관리자와 분반 담당 교수가 각각 MFA로 로그인했다. 분반 담당 교수의 기관 플러그인 설정, 계정 관리 및 관리자 준비 점검 조회는 HTTP 403으로 차단됐다. Google 연동판에서 비어 있는 클라이언트 설정을 거부했고 모의 클라이언트와 리디렉션 주소를 검사했다. 외부 Google 로그인, Classroom 권한 부여와 철회는 검증하지 않았다.
- 같은 분반에서 화면을 이동할 때 상단과 업무 메뉴가 유지됐다. 제출 상세에서 필터를 유지하는 상위 링크, 소스에서 제출 이력으로 돌아가는 링크와 실제 제공된 학생 포털 화면 파일을 검사했다. [화면별 탐색 시험](portal-task-return.md)과 [준비 카드 정렬 시험](operations-backup-safety.md)도 참고할 수 있다.
- 시험용 웹·API 인증서는 두 시간 후 만료되도록 발급했다. 두 주소에 **24시간 미만 남음** 경고가 각각 표시되고 전체가 확인 필요 상태인지 검증했다. 내부 Next.js, 교수자·학생 포털, 채점 작업자, 백업, 과제 검증과 내보내기 카드는 정상이었다. 학교 외부에서 접속할 수 있는지는 이 시험으로 판단할 수 없다.

### 전환과 복귀의 안전 조건

- 갱신과 복귀 전에 중지 상태에서 새 백업을 만들고 프로그램 교체 전후 두 번씩 최신 사본을 대조했다. 보존 대상은 과제, 제출, 계정, 좌석, 파기 이력이다. 직전 판의 반대 방향 전환 기록이나 다른 설치판으로 바꿀 수 없다.
- SQLite 스키마 28을 유지하고 프로그램과 가상환경만 교체했다. 전환 직전과 직후 두 DB의 지문, 기관 설정, Nginx 구성과 Google 선택판의 모의 인증 설정이 같았다. .51에서 들어온 제출은 .50으로 복귀한 뒤에도 유지됐다.
- .50 백업이 잠금 파일과 이름이 비슷한 모의 학생 파일을 누락하는 상황에서 갱신 준비서를 발행하지 않았다. .51에 그런 자료가 남아 있으면 .50으로 복귀할 수 없다. 학생 파일은 삭제하지 않는다.
- [트랜잭션 시험](../../tests/unit/test_ops_transaction_recovery.py)은 실제 임시 SQLite와 파일을 사용하고 빌드, 기동과 백업 확인은 대체했다. 전환 6곳, 복귀 7곳에서 프로세스를 끝내고 복구 자체도 4곳에서 다시 중단했다. 물리적인 전원 차단과 디스크 고장은 시험하지 않았다.

## 시험 재현

[선정 회귀 시험 499건](assets/ops51-update/combined.txt)과 별도 [VM 결과 검사 19건](assets/ops51-update/vm-policy.txt)이 통과했다. 이전 신규 설치 시험 수와 합산하지 않는다. 시험 ZIP과 .50 두 설치판을 기본 `../output` 아래에 두고 저장소 루트에서 실행한다. 아래는 Bash 기준이다.

```bash
media="$(cd ../output && pwd -P)"
update="$media/Autograde-Operations-Update-R10.49.51/Autograde-Portal-Update-R10.49.51.zip"
digest=cebe92f6eb8830db40d3a01ffb51c1e276cec804bf4678c5884727dcb2b1d851
python3.12 -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_{portal_ops_update,ops_transaction_recovery,portal_ops_guide,fast_update_recovery,portal_ux_update,portal_classroom_release,upgrade_release,upgrade_backup,portal_update,portal_ux_release,portal_lab_release,operations_readiness,backup_health,backup_tree_completeness}.py \
  tests/integration/test_operations_readiness_http.py tests/unit/test_operations_vm_round_trip.py
```

실제 Mac 시험에는 Python 시험 환경, 로컬 ARM64 채점 이미지, Nginx와 Docker, 오프라인 의존성 묶음이 필요하다. 기존 서비스의 포트를 사용하고 있으면 시험이 시작되지 않는다. 별도 시험 장비에서 실행한다.

```bash
for edition in standard google
do
  python3.12 -IB tests/isolated/check_operations_switch.py \
    --media "$media" --update "$update" --sha256 "$digest" \
    --edition "$edition" --interruptions || break
done
```

[Mac 실행기](../../tests/isolated/check_operations_switch.py)와 [Ubuntu 게스트 실행기](../../tests/isolated/classroom_vm/fast_update.py)의 `portal51-upgrade`는 [공통 HTTPS 시험](../../tests/isolated/check_fast_classroom_upgrade.py)을 사용한다. Ubuntu 시험은 별도의 가상 머신에서 두 판을 차례로 검사한다. .50 서버 원본은 각 운영자 ZIP에서 확인한 해당 판의 tar.gz를 사용한다. .46 실습실 묶음에서는 오프라인 의존성과 채점기를 가져온다.

## 갱신 도구와 안내 화면

[갱신 ZIP 생성기](../../scripts/build_operations_update.py)는 전달받은 두 시험판의 지문을 확인한다. [재현 시험](../../tests/isolated/reproduce_operations_update.py)에서는 기존 .50에서 바뀌지 않은 파일과 실습 ZIP을 가져오고 .51에서 변경된 소스 8개를 반영했다. Python wheel과 서버 의존성 목록을 오프라인으로 다시 만들었다. 시험판의 안내·프로필 예시·최초 제작 메타데이터는 재사용했다. 두 서버 압축 파일과 최종 갱신 ZIP의 지문이 [원본과 일치](assets/ops51-update/reproduced.json)했다. 이 대조로 발행자 신원을 확인할 수는 없다.

```bash
python3.12 -ISB tests/isolated/reproduce_operations_update.py --media "$media" --update "$update"
python3.12 -IB tests/isolated/check_operations_guide.py "$update" /private/tmp/ops51-guide-new
```

[Chrome 오프라인 시험](assets/ops51-update/guide.json)은 안내 화면을 너비 7종, 밝은·어두운 테마, JavaScript 활성·비활성 조합으로 검증했다. 복사 성공과 거부를 모의 처리했고 외부 요청은 없었다. 개인정보가 없는 예시 교수자 확인서의 출력은 한 쪽이다. [시험 코드](../../tests/isolated/check_operations_guide.py)는 시스템 클립보드와 실제 설치 폴더를 사용하지 않는다.

| 화면 | 데스크톱 | 모바일 |
| --- | --- | --- |
| 갱신 준비 | [밝은 테마](assets/ops51-update/start-1366.png) | [어두운 테마](assets/ops51-update/start-375.png) |
| 이전 판 복귀 | [밝은 테마](assets/ops51-update/return-1366.png) | [어두운 테마](assets/ops51-update/return-375.png) |
| 교수자 확인서 | [밝은 테마](assets/ops51-update/handoff-1366.png) | [어두운 테마](assets/ops51-update/handoff-375.png) |

**출하 조건**은 [상용화 점검표](../operations/commercial-readiness.md)에서 관리한다. 이 시험판에는 정식 서명과 납품 승인이 없으며 기존 설치판의 승인 자료가 승계되지 않는다.
