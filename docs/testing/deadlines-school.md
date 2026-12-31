# 학생별 마감판의 학교별 발급과 수업 시험

**`3d1ca87cd4ba` · SQLite 29 · 기관 평가용**
[학교와 공급사의 작업 순서](../operations/deadlines-school.md) · [실제 발급 화면 예시](assets/grade212/registry.png) · [출하 전 남은 일](../operations/commercial-readiness.md#현재-출하-판단)

임시 서명 키와 합성 주문으로 학교별 발급부터 수업까지 시험했습니다. 학교별 수령은 두 판과 세 기종에서 통과했습니다. **학교가 수령한 파일로 직접 수업까지 진행한 조합은 Apple Silicon 표준판입니다.** 운영 서버, 실제 수강생과 공급사 서명 키를 사용하지 않았습니다.

## 수령할 파일

| 대상 | SHA-256 |
| --- | --- |
| [수령 ZIP](assets/grade212/intake.json) `Autograde-School-Intake-3d1ca87cd4ba.zip` | `4a598302713909b2acc8185f79f5ead259250eccb1ff4a2e97348ab072365106` |
| `tool/School-Intake.pyz` | `4117b8b2ad69c2a9e5e2ee2382bf6f63cb7df715fed456f2aeafd6ef3863fbdb` |
| [수업 준비](assets/grade212/opening.json) `Autograde-School-3d1ca87cd4ba.zip` | `a752abb14f66468084989fbd3753480a74244571fb53d1d7b987bcb51aa07f7b` |
| 서버 목록 `delivery.json` | `a8ac0a3ec87b5d35c6d53c3079e1a3e6da80eb970bb6bca7b7977015294b525b` |
| 의존성 목록 `offline.json` | `77ef88cadf7a7078db168dd253939ce1c9b6775f371a950167df0a243bc50274` |

수령 ZIP은 125,985바이트이며 실행 파일, 안내 화면, 지문 목록만 들어갑니다. 공급사는 해당 학교의 `shipment`를 따로 준비합니다. [기준 명세](assets/grade212/school.json)는 도구·목록·기종별 고지와 채점기 지문을 묶습니다. 명세에 서명할 때와 학교에서 실행할 때 같은 수령 도구인지 대조합니다. 지문은 별도 승인 경로에서 받은 값과 대조하세요.

## 학교별 수령

| 실행 환경 | 표준판 | Google 연동판 | 범위 |
| --- | --- | --- | --- |
| [Apple Silicon](assets/grade212/school-macos-arm64.json) | 통과 | 통과 | Mac 일반 계정 |
| [Ubuntu ARM64](assets/grade212/school-ubuntu-arm64.json) | 통과 | 통과 | 24.04 컨테이너 |
| [Ubuntu AMD64](assets/grade212/school-ubuntu-amd64.json) | 통과 | 통과 | 24.04 컨테이너 |

각 조합에서 ZIP을 풀고 실제 명령을 14회씩 총 84회 실행했습니다. 발급 요청 3개를 만들고 유효·취소·교체를 구분했습니다. 응답 대기 후 재개, 한 파일만 도착한 경우, 예전 응답 두 번, 확인만 하고 종료, 취소·교체 건 차단과 기존 폴더 보존을 확인했습니다. 서명 4개와 파일 11개를 확인하고 준비한 서버 파일은 표준판 505개, Google 연동판 506개입니다. 학교 안내 자료 등을 포함하면 522개와 523개입니다. 이 단계는 오프라인 설치 파일과 Python 채점기의 검증까지만 수행합니다.

- [기종별 오프라인 자료](assets/grade212/offline-profiles.json)를 두 번씩 만들어 바이트 일치를 확인하고 잘못된 CPU 조합 네 건을 거부했습니다. [Mac의 두 판](assets/grade212/offline-macos.json)은 임시 서명을 사용해 네트워크 없이 빌드하고 비교했습니다.
- [대장 시험](assets/grade212/registry.json)은 직전 판 유효 건에 새 교체 초안을 연결합니다. 서명이 없을 때 원본이 유지되고, 서명 검증 후 교체와 확정이 함께 기록됩니다. 기존 응답 재확인 거부, 새 응답과 대장 백업·복원도 확인했습니다.
- [회귀 시험](assets/grade212/tests.json)은 17개 모듈에서 320건 통과, 생략 0건입니다. 직전 판 초안 취소와 재발급, 한 번호에 대한 동시 교체 신청도 포함합니다.

## Mac에서 학교 수령본으로 수업하기

[표준판 시험 기록](assets/grade212/class.json) · [시험 코드](../../tests/isolated/check_deadlines_class.py)

1. 새 학교 작업 폴더에서 최종 수령 ZIP으로 상태 요청을 만들고 서명된 응답을 확인했습니다. 공급사 임시 키를 제거한 뒤 준비했습니다. 수령한 서버 폴더와 원본 ZIP의 파일을 대조하고 수령본으로 검증, 사전 검사, 설치와 재실행을 수행했습니다. 채점기는 이번 도구로 확인한 기존 로컬 이미지로 실행했습니다.
2. 첫 관리자 설정, MFA와 교수자 권한 범위, 서비스 시작 전후 상태를 확인했습니다. 재시작 전후 내부·HTTPS 각 8개 경로를 확인했습니다. Chrome에서 수업 준비 자료와 관리자 진단을 대조했습니다. Next.js, 외부 경로, 포털, 작업자, 백업, Python 채점, 내보내기 7개 항목을 통과했습니다. 여기서 외부 경로는 루프백 HTTPS입니다.
3. 학생 두 명을 등록하고 한 명이 첫 제출에서 100점을 받았습니다. 교수자 화면으로 그 학생만 45분 연장하고 재제출했습니다. **최신 60점, 이전 최고 100점**과 보고서 3개 버전, 각 버전에 연결된 제출 코드를 확인했습니다. 다른 학생은 해당 보고서와 코드를 볼 수 없었습니다.
4. 학생 포털과 IDE용 API에서 두 학생의 마감이 구별됐습니다. 연장 사유는 학생에게 전송되지 않았습니다. 종료한 서버의 SQLite 무결성, 변경 이력과 각 접수 시점의 마감이 보존된 것을 대조했습니다. 수업 후 제출 2건을 포함한 백업을 확인하고 작업 파일을 정리했습니다.

첫 시도는 브라우저 시험용 Python에서 별도 격리가 필요한 발급 작업을 실행해 준비 단계에서 멈췄습니다. 공급사와 수령 도구는 `-ISB`로 별도 실행하고 브라우저 시험은 `-IB`에서 진행합니다. [시험 자료 정리](../operations/build-storage.md#학생별-마감판-학교-수령-시험)에 보존 범위를 기록했습니다.

## 화면과 고지 검토

| 화면 | Chrome에서 확인한 범위 |
| --- | --- |
| [공급사 화면](assets/grade212/supplier-browser.json) | 228개 배치에서 기종 선택, 파일 대조와 고지 열기 |
| [기종별 고지](assets/grade212/disclosure-browser.json) | 912개 배치, 파일 다운로드 18건, 불일치 복구 96건, 늦게 도착한 읽기 결과 12건 제외 |
| [오프라인 준비 안내](assets/grade212/offline-guide.json) | 240개 배치. 파일 변경·누락·링크를 각각 24건 거부 |
| [수업 준비](assets/grade212/opening-browser.json) | 336개 배치. 다른 진단과 직전 판 결과를 거부 |
| [학교용 수령 화면](assets/grade212/school-browser.json) | 16개 배치. 복사할 명령 5개와 키보드 조작 확인 |
| [발급 대장](assets/grade212/board.json) | 24개 배치. 검색·버전·상태 필터, 양방향 이동, 미확정 주문 안내 4개 경로 |

[구성 목록](assets/grade212/components.json)은 기종 간 중복을 정리한 98개 패키지를 다룹니다. [구성 대조](assets/grade212/match.json)와 [고지 자료](assets/grade212/notices.json)를 구분합니다. 각 조합에서 직접 고지를 찾지 못한 패키지 5개와 내장 구성 요소를 검토해야 합니다. 전체 SBOM과 재배포 권리 확인은 미완료입니다.

[별도 Mac 구성 시험](assets/grade212/opening-mac.json)은 실제 Next.js·Nginx와 모의 API를 사용했습니다. 표준판의 CSS 누락, API 경로 오류와 복구도 확인했습니다. Google 연동판의 실제 계정 인증이나 학생용 데스크톱 IDE, 실물 Ubuntu AMD64 수업 서버와 교내망 인수를 확인한 범위에는 포함하지 않습니다. [Ubuntu ARM64 가상 서버 시험](deadlines-ubuntu.md)은 별도의 설치·갱신 기록입니다.

## 기록 대조

저장소 루트의 Bash에서 원본과 결과를 먼저 대조합니다. Python 3.12와 OpenSSH가 있는 일반 계정을 사용합니다. 아래 명령은 공급사 대장과 학교 주문을 만들지 않습니다.

```bash
set -eu
evidence="$PWD/docs/testing/assets/grade212"
media="$(cd ../output && pwd -P)"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$evidence/source.sha256"
(cd "$media" && shasum -a 256 -c "$evidence/media.sha256")
python3.12 -ISB scripts/build_deadlines_intake.py --media "$media" --check
```

원본 구성까지 바뀌었는지 확인하려면 마지막 명령에 `--review`를 붙입니다. [직전 판 보관 기록 대조](deadlines-desk.md#기록-대조)와 새 판 자료의 지문은 구분합니다. 학교별 자료만 확인하려면 가상 서버나 설치 시험을 새로 실행할 필요가 없습니다.

### 새 시험이 필요할 때

- 수령 도구 변경 시 `python3.12 -ISB tests/isolated/check_deadlines_school.py --media "$media" --target macos-arm64 --output "$fresh/result.json"`으로 별도 시험합니다. `fresh`는 배포 폴더 밖의 새 비공개 폴더입니다. Ubuntu는 Docker 시험 호스트에서 `ubuntu-arm64` 또는 `ubuntu-amd64`를 지정합니다. 브라우저만 확인할 때는 Playwright가 있는 Python에 `-IB`와 `--target browser`를 사용합니다.
- 발급 명령만 시험하려면 `python3.12 -ISB tests/isolated/check_deadlines_ledger.py --media "$media" --output "$fresh/ledger.json"`을 사용합니다. 실제 고객 주문과 운영 키를 사용하지 않습니다.
- 전체 수업 재시험은 전용 Apple Silicon 계정에서만 진행합니다. 시험 버전의 Node.js, Nginx, Chrome, Playwright, 로컬 Docker 채점 이미지와 검증된 의존성 보관 위치가 필요합니다. 기존 서버를 중단하거나 기존 설치 경로를 지정하지 않습니다.

```bash
umask 077
read -r -p 'Playwright가 설치된 Python 3.12 절대 경로 > ' browser_python
read -r -p '표준판 시험용 오프라인 자료의 절대 경로 > ' offline
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
"$browser_python" -IB tests/isolated/check_deadlines_class.py \
  --media "$media" --offline "$offline" --output "$run/test"
```

검증 후 `summary.json`에서 `passed`와 `stopped`, 작업 파일 정리 결과를 확인합니다. 중단된 시험 사본은 원인을 확인하고 재시험에 통과한 뒤에만 정리합니다.
