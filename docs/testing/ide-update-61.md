# R10.49.61 갱신과 복귀 검증

[담당자 안내](../operations/ide-update-61.md) · [출시 전제](../operations/commercial-readiness.md) · [기록 대조값](assets/deployment-65/SHA256SUMS)

이 기록은 기존 설치의 갱신 시험입니다. 별도 설치판을 사용하는 [신규 설치·백업 복원 시험](ide-recovery-61.md)도 확인하세요.

## 검증 대상

기존 .60 서버와 오프라인 의존성 캐시를 그대로 사용했습니다. 내부 갱신 ZIP 한 개가 표준판과 Google 연동판을 구분합니다. 학생 데이터 없이 만든 시험본이며 소스 기록에 `modified=true`, `trial=true`, `production_approved=false`가 남습니다. 서명한 외부 공급본은 별도로 검증해야 합니다.

| 항목 | 결과 |
| --- | --- |
| 갱신 ZIP | `Autograde-Portal-Update-R10.49.61.zip` · 21,075,446바이트 |
| SHA-256 | `e39865bde91041cf4c43ba6183154d20b68466dc70fcf21ccdabf5e80f4e0d46` |
| [원본 재빌드](assets/deployment-65/rebuild.json) | 각 판 447개 파일, 각 판의 .60 의존성 잠금값 유지, 동일한 ZIP 재생성 |
| [백업과 복원](assets/deployment-65/backups.json) | 176건 통과 |
| [갱신과 복귀](assets/deployment-65/switch.json) | 83건 통과. 이전 판 재조립과 합성 중단 시험 포함 |
| [임시 파일 정리](assets/deployment-65/storage.json) | 60건 통과. 실패 시 보존, 외부 링크와 교체된 폴더 보호 포함 |

ZIP 안의 `START.html`에서 문서 내부 링크 15개의 대상과 중복 ID 유무를 확인했습니다. 명령 블록 14개는 Bash 구문을 검사했습니다. 중단 복구 명령까지 모두 실서버에서 실행했다는 의미는 아닙니다.

## Mac에서 확인한 흐름

[표준판 기록](assets/deployment-65/mac-standard.json)과 [Google 연동판 기록](assets/deployment-65/mac-google.json)은 각각 독립적인 Apple Silicon 설치입니다. 합성 계정, 일시적인 인증서, 루프백 HTTPS, 로컬 Docker의 고정 Python 채점 이미지와 Chrome을 사용합니다. 학생 PC나 학교 서버에는 접속하지 않습니다.

1. .60에서 관리자와 교수자 MFA, 수업 등록, 수강, 과제 수령, 웹·IDE 제출 및 채점을 확인합니다. 합성 학생의 1차 60점과 2차 100점, 개인 초안과 자료를 보존합니다. 오래된 백업과 잘못된 검증값은 거부합니다.
2. .61로 갱신해 학생 화면에서 최신 100점과 이전 최고 60점을 확인합니다. 세 번째로 60점 답안을 제출하고 성적 CSV와 제출물 ZIP의 최신·최고점 정책을 대조합니다. SQLite 스키마는 28을 유지합니다.
3. 프로그램을 직전 .60으로 되돌린 뒤 세 답안, 초안, 강의자료와 수령 이력을 다시 확인합니다. 학생 화면의 최신 60점과 이전 최고 100점, 새 과제 수령 코드로 조회하는 세 버전이 일치해야 합니다. 포털은 320·375·768·1100·1366px에서 메뉴와 점수 배치를 검사한 뒤 점수를 새로고침합니다.
4. 각 판에서 기동 네 번과 정상 종료 네 번을 확인합니다. 매번 내부와 HTTPS의 여덟 경로를 검사합니다. 단기 시험 인증서 만료 경고는 예상 결과입니다. 실제 기관 도메인과 외부망의 유효성을 확인한 것은 아닙니다.

## IDE 이력 검사 범위

- 표준판은 중지한 합성 설치의 저장 서비스로 코드 두 버전과 승인된 VSIX 한 개를 만들었습니다. .61 갱신 후, .60 복귀 직후, 다시 기동해 시험을 마친 뒤에 각각 다운로드한 원본과 식별자를 대조합니다. VSIX를 학생 PC에 설치하거나 실행하지 않습니다.
- Google 연동판은 IDE 이력이 없는 수업으로 검사합니다. Google 설정 파일 누락과 로컬 구성 점검만 포함합니다. 외부 Google 로그인과 Classroom 수강 목록 연결은 별도 확인 대상입니다.
- 양쪽에서 계정·좌석·과제·제출·파기 기록과 원본 파일을 대조합니다. .61의 백업 판독기는 저장본과 확장 배포 이력 대조 결과도 필수로 요구합니다. .60은 이 다섯 필드를 제공하지 않습니다. 각 방향에서 현재 실행 중인 판독기를 확인하며, 버전을 판별하지 못하면 갱신을 중단합니다.
- 첫 업로드 거부로 남은 실제 빈 `archives`는 허용합니다. 숨김 파일, 링크, 하위 폴더, 남은 Git 이력과 검사 도중 변경은 정상으로 표시하지 않습니다. 빈 상태를 캐시하지 않아 이후 정상 저장도 반영합니다.
- .61에서만 읽을 수 있는 새 채점 규칙이 있으면 .60 복귀를 거부합니다. 전환 중단과 재개는 파일 교체 도중 오류를 주입한 자동 시험으로 확인했습니다. [Ubuntu ARM64 갱신·복귀](ubuntu-ide-61.md)와 [.61 운영 도구의 복원](ide-recovery-61.md)은 별도 시험에서 확인했습니다. 실장비 전원 차단과 최신 원본 유실은 시험하지 않았습니다.

## 재현

저장소 루트에서 Python 3.12 시험 환경을 사용합니다. `media`에는 .60 기관 서버 원본과 .60 및 .61 갱신 ZIP을 버전별 폴더에 둡니다. 매번 새 경로를 지정하세요.

```bash
media="$(cd ../output && pwd -P)"
qa="$(mktemp -d /private/tmp/ag61-XXXXXXXX)"
python3.12 -IB scripts/check_ide_update.py --media "$media" --output "$qa/rebuild"
python3.12 -IB tests/isolated/check_mac_ide_release.py --media "$media" \
  --edition standard --with-ide-data --output "$qa/standard"
python3.12 -IB tests/isolated/check_mac_ide_release.py --media "$media" \
  --edition google --output "$qa/google"
```

첫 명령은 발행 ZIP을 검증하고 두 서버 원본으로 같은 바이트를 재조립합니다. 같은 개발 소스와 커밋 상태에서 `--from-source`를 추가하면 .60의 고정 Python 실습 패키지를 사용해 두 서버도 다시 빌드합니다. 개발 소스나 빌드 입력이 바뀌면 검증에 실패할 수 있습니다. 이때 시험용 지문을 임의로 바꾸지 않습니다.

Mac 시험에는 일반 사용자 권한, 로컬 Docker 소켓과 기존 ARM64 채점 이미지, Git, Nginx, Node.js 26과 npm, Python 시험 의존성, Playwright와 Chrome이 필요합니다. 서버 전환 시험은 한 번에 하나만 실행합니다. 성공하면 `verified.json`을 기록하고 전용 실행 폴더만 정리한 뒤 `summary.json`을 남깁니다. 실패한 폴더는 임시 키와 합성 계정이 포함될 수 있어 공유하지 마세요.
