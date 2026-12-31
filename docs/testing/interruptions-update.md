# 수업별 채점 중단 확인판 갱신과 복원 시험

**판정** · Mac의 모의 수업에서 학교판과 새 포털 사이의 전환, 채점 복구, 새 경로 복원을 확인했습니다. 운영 출하 승인은 보류합니다. 현장 담당자는 [유지보수 절차](../operations/interruptions-update.md)를 사용하세요.

## 검토 대상

- 기존 학교판 `3d1ca87cd4ba`와 검토판 `e27cbae6b282`의 표준판·Google 연동판 [설치 지문](assets/grade223/media.sha256)을 사용했습니다. 중간 검토판 `7e38d1d20d87`은 지원 전환에서 제외했습니다.
- [갱신 ZIP과 내부 실행 도구](assets/grade223/package.json), [오프라인 빌드 연습 도구](assets/grade223/build-tool.json), [중단 점검기 2판](operations-check.md)을 별도로 대조합니다. 운영 서버나 실제 학생 계정에는 적용하지 않았습니다.
- [최종 시험 기록](assets/grade223/reuse.json)은 Apple Silicon Mac과 로컬 HTTPS, SQLite 29, 작업자 두 개, Linux ARM64 Python 채점 이미지에서 얻었습니다. 각 시험은 새 설치 경로에서 시작했습니다. 교체 전·후와 복원 후 내부·HTTPS 경로 각 8개를 5회 기동에 걸쳐 확인했습니다.

## 수업별 시험

각 시험에서 갱신 → 직전 프로그램 복귀 → 재갱신을 진행하고 빈 설치 경로로 복원했습니다. 4개 시험 합계는 프로그램 전환 12회, 오프라인 원본 대조 28회, 새 설치 경로 복원 4회입니다. 각 전환의 백업 확인 2회는 전환 자체의 조건입니다.

| 수업 | 표준판 | Google 연동판 | 통과 조건 |
| --- | --- | --- | --- |
| 보고서와 재제출 | [기록](assets/grade223/standard.json) | [기록](assets/grade223/google.json) | 제출 4건, 보고서 버전 3개, 개인 마감 2건, 성적과 동의 철회 유지 |
| 중단된 채점 | [기록](assets/grade223/incident-standard.json) | [기록](assets/grade223/incident-google.json) | 접수 1건, 재시도 1회, 복원 뒤 원래 제출로 100점 공개 |

**보고서와 재제출** · 학생 둘의 이전 최고점은 각각 100점과 60점이고 최신 제출은 60점과 100점입니다. 최신·최고 기준 내보내기를 각각 확인했습니다. 제출 건수가 같은 상태에서 보고서만 한 번 편집해도 기존 백업으로 진행할 수 없었습니다. 이전 학생 쿠키와 다른 학생의 개인 자료 다운로드가 거부됐습니다.

**중단된 채점** · 합성 서버 전용 Docker 연결 경로만 일시적으로 끊어 중단 상황을 만들었습니다. 시험용 연결을 되살려 이미지와 엔진을 확인했습니다. 갱신·복귀·재갱신 직후 자동 재채점이 발생하지 않았습니다. 담당 교수자에게 관리자 전용 현황 접근은 403, 같은 요청의 중복 복구는 409가 반환됐습니다. 원래 접수와 제출물 지문, 재시도 이력, 학생의 결과를 새 설치 경로에서도 확인했습니다.

## 빌드와 캐시

[최종 실행 기록](assets/grade223/build-tests.json)에서 확인한 단일 실행의 단계별 소요 시간입니다. 명령별 제한은 900초입니다. 장비 성능 기준이나 서비스 응답 시간으로 해석하지 않습니다.

| Mac 설치판 | 검증한 패키지 | npm ci | Next.js 빌드 |
| --- | ---: | ---: | ---: |
| 표준판 새 포털 | 80 | 7.420초 | 17.054초 |
| 표준판 기존 학교판 | 80 | 6.358초 | 19.638초 |
| Google 연동판 새 포털 | 88 | 6.277초 | 18.498초 |
| Google 연동판 기존 학교판 | 88 | 8.963초 | 15.847초 |

같은 에디션의 기존 학교판 수령 자료에서 필요한 의존성을 추출해 새 포털을 먼저 빌드했습니다. 만들어진 캐시로 기존 학교판도 빌드했습니다. 다른 에디션의 수령 자료와 기존 캐시 경로에 새 캐시를 발행하는 요청은 거부됐습니다. 연습 과정에서는 서비스가 기동되지 않았고 임시 폴더가 정리됐습니다.

**Ubuntu 24.04 AMD64·ARM64** · 에디션별 오프라인 원본과 Python·npm 의존성의 지문 및 추출 결과를 대조했습니다. [기종별 검증 구분](assets/grade223/build-reuse.json)에서 `inputs_only`로 표시합니다. [이전 AMD64 시험의 중단](operations-check.md#이전-amd64-시험의-중단)은 다른 버전의 기록입니다. 원인 확정이나 이번 판의 Ubuntu 실행 성공으로 해석할 수 없습니다.

## 화면과 회귀 시험

[안내 화면 기록](assets/grade223/guide.json)은 Chrome에서 Mac·Ubuntu 안내 각 2개 에디션, 밝고 어두운 테마, 320~1366픽셀의 8개 너비로 총 64개 배치를 확인했습니다. 키보드 선택, 복사와 실패 시 대체 동작, 인쇄, 외부 요청 0건도 확인했습니다. 조합별 Bash 예제 12개는 실제 파일을 확인하고 설치 동작은 대체 명령으로 검사했습니다. [밝은 화면](assets/grade223/screens/light.png)과 [어두운 화면](assets/grade223/screens/dark.png)을 참고하세요.

| 시험 | 통과 | 확인한 내용 |
| --- | ---: | --- |
| [갱신과 수업 회귀](assets/grade223/regression.json) | 500 | 전환 도중 중단과 재개, 두 번의 집계 불일치, 권한, 마감, 보고서, 채점 복구 |
| [연습 도구와 입력](assets/grade223/probe-tests.json) | 53 | 에디션·기종 대조, 입력 변경, 시간 초과, 실패 단계, 임시 파일 정리 |
| [보관 기록 점검](assets/grade223/archive-tests.json) | 72 | 결과·판정·실행 환경·필드 형식이 달라지면 대조 실패 |

## 기록 대조

저장소 루트에서 실행합니다. 보관 위치를 변경했다면 `media`를 수정하세요. 아래 명령은 기존 파일을 읽기만 하며 서버를 시작하지 않습니다.

```bash
media="$(cd ../output && pwd -P)"
proof="docs/testing/assets/grade223"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$proof/media.sha256"
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media"
python3.12 -ISB scripts/maintenance/operations_records.py --media "$media"
python3.12 -ISB tests/isolated/check_interruptions_update.py --media "$media" --verify
python3.12 -ISB tests/isolated/check_build_rehearsal.py --media "$media" --verify
```

원본이나 대조 기준이 달라지면 현장 배포를 보류합니다. 당시 [개발용 임시 파일 정리](../operations/build-storage.md#학교판-직접-갱신과-빌드-연습)는 합성 수업과 도구 검증용 작업 파일에만 적용했습니다.

## 출하 전에 남은 일

실물 Ubuntu에서의 설치·갱신·복원과 부하 시험, 기관 네트워크에서의 인증서와 접속 확인, 실제 Google OAuth·Classroom 연결, 실습실 좌석 교대와 재수령, 새 학교별 발급과 수령, 구성 명세와 재배포 조건 검토가 남아 있습니다. [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)에서 이전 판의 기록과 구분합니다.
