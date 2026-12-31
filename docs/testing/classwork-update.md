# 과제·보고서 보호판 갱신 및 복원 검증

**판정** · 기관 평가용으로 Apple Silicon Mac에서 표준판과 Google 연동판의 갱신과 복귀를 확인했습니다. [담당자 절차](../operations/classwork-update.md)와 [새 기능 확인](../operations/classwork-protection.md)을 함께 사용하세요. 운영 배포와 학교 수령 승인 여부는 [출하 점검표](../operations/commercial-readiness.md)에서 따로 관리합니다.

## 어떤 파일로 시험했나

기존 `3d1ca87cd4ba`와 새 `7e38d1d20d87`의 보관된 설치 ZIP 4개, [유지보수 ZIP](assets/grade218/package.json)을 대조했습니다. 기존판의 학교 수령 검증을 새 판에 이월하지 않았습니다. [설치판별 대조값](assets/grade218/media.sha256)과 [검사기와 문서](assets/grade218/source.sha256)를 보존합니다.

| 시험 | 관찰 결과 |
| --- | --- |
| [표준판](assets/grade218/standard.json) · [Google 연동판](assets/grade218/google.json) | 각 판에서 구판 설치 → 갱신 → 이전 프로그램 복귀 → 재갱신 → 빈 설치 폴더에 새 판으로 복원했습니다. SQLite 스키마 29가 유지됐습니다. |
| 실제 서비스 | Mac에서 각 판을 5회 기동하고 중지했습니다. 매번 내부와 로컬 HTTPS 양쪽에서 교수자 로그인, 교수자·학생 포털, Next.js, 학생 시작 정보, 웹, API와 API 경로 등 8개 항목을 대조했습니다. |
| 수업 | 각 판에 합성 학생 2명, 교수자와 관리자 계정을 만들고 MFA와 분반 권한을 확인했습니다. Python 정답·오답 검증은 100점·0점이었습니다. 채점 작업자 2개, 고정된 Linux 채점 이미지, 실제 웹과 제출 API를 사용했습니다. |
| 교체 | 각 판에서 프로그램 교체 3회, 교체마다 최신 백업을 2회 대조했습니다. 교체 전후 설정·수업 파일의 지문을 대조했고 첫 시작 전에도 이전·새 프로그램을 구분했습니다. 이미 갱신한 판에서 같은 요청을 반복해도 다시 교체하지 않았습니다. |
| 복원 | 각 판에서 성공한 백업 원본 비교 8회를 기록했습니다. 이와 별도로 새 설치의 복원 대기 상태에서 기동 차단, 잘못된 백업 지문 거부, 원본 대비 접수·결과·공개 4건씩의 누락·추가·변경 0건을 확인하고 실제 복원했습니다. |
| [회귀시험](assets/grade218/regression.json) | 11개 모듈 208건 통과, 건너뜀 0건. 이 중 신규 54건은 설치 원본 호환, 이전 마이그레이션, 백업 시점, 작업 중단·복구, 직전 판 확인 등을 포함합니다. |
| [오프라인 안내서](assets/grade218/guide.json) | Chrome에서 Mac·Ubuntu 안내서, 두 설치판, 두 테마, 320~1366px 너비 8개를 조합한 64개 배치에서 가로 넘침을 검사했습니다. 외부 요청은 0건입니다. [데스크톱](assets/grade218/screens/light.png) · [좁은 화면](assets/grade218/screens/dark.png) |

## 수업 기록이 바뀌는 시점

| 확인 시점 | 접수 | 보고서 버전 합계 | 개인 마감 변경 이력 | 결과 |
| --- | ---: | ---: | ---: | --- |
| 기존 판에서 제출 후 | 2 | 2 | 1 | 새 백업을 만든 뒤 그 전 백업으로는 갱신 불가 |
| 첫 갱신 직후 | 2 | 2 | 1 | 이전 학생 세션 거부, 다시 인증해 본인 코드·자료·보고서·성적 확인 |
| 다른 학생의 보고서만 저장 | 2 | 3 | 1 | 운영 화면이 변경 없음에서 변경 있음으로 바뀜. 이전 백업 비교에서 `report_history_mismatch`, 기존 백업으로 프로그램 복귀 거부 |
| 같은 학생의 마감 연장 수정 후 두 학생 재제출 | 4 | 3 | 2 | 이전 과제 보관 요청은 HTTP 409, 두 학생의 제출·채점·조회 성공 |
| 직전 프로그램 복귀 후, 새 판으로 재갱신해 빈 장비 경로에 복원한 후 | 4 | 3 | 2 | 보고서 버전과 코드, 마감 이력, 개별 자료, 성적표, 선택 동의 철회 상태 보존. 타인 자료 다운로드 거부 |

학생 A의 최신 점수는 60점, 이전 최고점은 100점입니다. B의 최신 점수는 100점, 이전 최고점은 60점입니다. 두 경우 모두 교수자가 받은 최신·최고 제출물을 원본과 대조했습니다. 이전 판 복귀는 프로그램 전환입니다. DB를 복원하는 시험에서는 기존 설치 경로를 비워 새 배포본으로 다시 설치하고 복원된 DB가 원본과 다른 파일인지도 확인했습니다.

## 검증 범위

- Apple Silicon, Python 3.12, Node.js 26.13.0, Nginx 1.31.10, Docker의 Linux ARM64 채점기를 사용했습니다. 접속은 `127.0.0.1`로 제한했습니다. 시험 인증서의 외부 인증서 경고는 예상한 결과입니다. 기관의 실제 DNS·인증서·방화벽·서비스 관리자와 실습실 좌석은 시험하지 않았습니다.
- Google 연동판은 배포본의 Google 의존성 로딩과 자체 수업 계정을 시험했습니다. 실제 외부 OAuth 승인과 Classroom 호출은 포함하지 않았습니다.
- 중단 시험에서는 SQLite, 파일 이동, 잠금과 전환 기록을 실제 사용하고 빌드, 기동 검사, 백업 응답 일부를 대역으로 바꿨습니다. 실제 장비의 전원을 끄지 않았습니다. [중단과 복구 코드](../../tests/unit/test_classwork_update_recovery.py)를 참고하세요.
- 안내서의 Bash 구문을 검사하고 공백이 포함된 임시 경로에서 실제 ZIP과 도구의 지문을 대조했습니다. 변경된 ZIP, 연습 실패, 판·경로·지문 변경, 확인값 재사용을 거부했습니다. 이 시험에서는 전환 명령과 복원 연습을 대역으로 받았습니다. 실제 전환 시험에서는 같은 도구를 직접 호출했습니다.
- 키보드 확인, 판 전환 시 확인 초기화, 복사 실패 시 텍스트 선택과 인쇄 표시를 검사했습니다. 복사 성공 시험은 브라우저 안에서 내용을 비교했고 컴퓨터의 클립보드를 덮어쓰지 않았습니다. Ubuntu에서의 이번 전환과 복원은 미검증입니다.

## 기록 대조

보관 자료가 있는 저장소 루트에서 실행합니다. Python 3.12 표준 라이브러리로 두 세대의 설치 원본, 안내서와 실행 파일, 시험 기록을 읽습니다. 서비스·컨테이너를 실행하지 않습니다. 검토한 소스가 이후 변경됐다면 당시 원본으로 대조하세요.

```bash
set -eu
M="$(cd ../output && pwd -P)"
U="$PWD/docs/testing/assets/grade218"
(cd "$U" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$U/source.sha256"
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
python3.12 -ISB tests/isolated/check_classwork_update.py --media "$M" --verify
```

`installed_now=false`는 보관 기록을 확인했다는 뜻입니다. `--verify`를 생략하면 설치 원본과 유지보수 도구만 대조합니다. 새 검토본을 생성할 때는 별도의 빈 작업 폴더에서 다음 명령을 사용합니다. 기존 폴더와 ZIP을 덮어쓰지 않습니다.

```bash
work="$(mktemp -d)"
kit="$(cd "$work" && pwd -P)/Autograde-Portal-Maintenance-7e38d1d20d87"
python3.12 -ISB scripts/build_classwork_update.py --output "$kit"
python3.12 -ISB scripts/build_classwork_update.py --output "$kit" --pack
python3.12 -ISB scripts/build_classwork_update.py --output "$kit" --pack --check
```

## Mac에서 다시 시험하기

전용 시험 장비의 QA Python 환경과 두 설치판의 오프라인 캐시, 고정된 Linux 채점 이미지가 준비된 경우에만 실행하세요. 기존 서비스와 동시에 실행하지 않습니다. 두 판을 순서대로 시험하며 설치 경로는 매번 새로 만듭니다.

```bash
set -eu
M="$(cd ../output && pwd -P)"
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
"$PY" -IB tests/isolated/check_classwork_guide.py --media "$M" \
  --folder "$M/Autograde-Portal-Maintenance-7e38d1d20d87" --browser
for edition in standard google
do
  run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
  printf '%s\n' "$run/test"
  "$PY" -IB tests/isolated/check_installed_classwork.py --media "$M" \
    --operator "$edition" --output "$run/test" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
done
```

성공 시 `summary.json`을 확인합니다. `scratch_removed=false`인 경우 `retained_empty_directories`는 Mac 파일 공유가 잡고 있는 빈 경로 수입니다. 채점 자료가 남아 있으면 통과로 처리하지 않습니다. 실패 시 [작업 자료 보존과 정리](../operations/build-storage.md#과제와-보고서-보호판-갱신-시험)를 따르세요.
