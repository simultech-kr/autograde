# 첫 수업 통합 설치판 검증

[설치와 모의 수업 절차](../operations/first-class-install.md) · [설치 화면 1366px](assets/seat153/landing-1366.png) · [설치 화면 375px](assets/seat153/landing-375.png) · [이전 검토판](first-start.md)

2026년 12월 29일 Apple Silicon Mac에서 **`7b9bba1fb0d4`**를 시험했습니다. 설치판에 포함된 `setup-status`와 교수자 홈의 모의 수업 자료를 사용했습니다. 두 판은 각각 새 폴더에 설치했고 합성 계정만 사용했습니다.

## 무엇을 확인했나

| 범위 | 확인한 결과 |
| --- | --- |
| [설치 묶음](assets/seat153/candidate.json) | 허용한 설치 입력 477개와 빌드 입력 19개를 고정했습니다. 두 ZIP의 입력 버전은 동일합니다. `source_commit`은 검토용 Git 묶음의 식별자입니다. |
| [안내 화면](assets/seat153/landing.json) | Chrome 159에서 신규 설치와 복원, 표준판과 Google 연동판, 375px와 1366px, 밝고 어두운 테마를 조합했습니다. 키보드 선택과 안내 전환을 검사했습니다. 실제 다운로드 16회의 해시가 일치했고 외부 요청은 0건이었습니다. |
| [표준판](assets/seat153/standard.json) · [Google 연동판](assets/seat153/google.json) | 설치 전 점검, 재설치 시 중복 방지, 설치 파일 대조 후 실제 계정 등록을 시험했습니다. `create → create → resume → ready → service-active → ready` 순서입니다. 복구할 작업이 없을 때 `recover-upgrade`는 기동 흔적을 만들지 않았습니다. 첫 등록 전 `start`와 `proxy-start`가 차단됐습니다. 빈 계정 DB를 만든 후 관리자를 등록하고 다시 실행해도 계정이 추가되지 않았습니다. |
| 설치한 포털 | 개인 관리자 MFA와 담당 교수자 권한, 내부 및 로컬 Nginx HTTPS 경로를 확인했습니다. 두 판에서 각각 교수자 ZIP과 개별 자료 세 개를 받고 응답 헤더와 내용을 대조했습니다. |
| 공개 범위 | 내려받은 명단으로 두 학생의 수강을 활성화했습니다. 자료와 성적을 올리고 공개 전 상태를 확인한 뒤 각자 PDF와 선택한 성적 열만 받는지 확인했습니다. 학생 포털과 학생용 API에 타인의 성적과 교수자 메모가 표시되지 않았습니다. |
| 채점 | IDE API로 덧셈 과제를 수락하고 시작 파일을 대조했습니다. Linux ARM64 Docker의 고정된 Python 채점기로 두 번 채점했습니다. 첫 학생은 최신 60점·이전 최고 100점, 다른 학생은 미제출이었습니다. |
| 자동 정리 | 설치 시험에서 임시 파일 **1,372,145,609바이트**를 정리했습니다. Mac Docker 작업 공간은 판마다 빈 경로 네 개만 남겼습니다. 서버 ZIP과 검토용 Git 묶음은 저장소 밖에 한 세트만 보관합니다. |

[설치·등록 547건](assets/seat153/regression.json), [기관 설치 패키지 390건](assets/seat153/kit.json), [기존 갱신 도구 239건](assets/seat153/compatibility.json)이 통과했습니다. 각 묶음의 임시 폴더도 정리했습니다.

**별도 검증 항목** · Mac 자동 기동은 `launchd`가 로그 파일을 먼저 여는 상황을 모사했습니다. 실제 재부팅과 자동 기동, 새 설치판의 Ubuntu 실물 장비 인수, 백업으로 전체 서버 복원, 데스크톱 IDE, 외부 Google 인증과 Classroom, 기관망 접속은 이 결과에 포함하지 않습니다. 발행자 서명과 운영 승인은 남아 있습니다.

## 기록만 대조

저장소 루트에서 실행합니다. 원래의 배포 파일이나 설치 디렉터리가 필요하지 않습니다. 이전 세 단계의 소스 대조는 임시 복사본에 [변경분](assets/seat153/previous.diff)을 역으로 적용해 수행합니다. 복원한 코드를 실행하지 않습니다.

```bash
set -eu
proof=docs/testing/assets/seat153
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_current_portal_records.py
```

원본 묶음이 있는 개발 장비에서는 ZIP을 풀지 않고 설치판과 당시 Git 번들의 소스·빌드 입력을 대조할 수 있습니다. 두 번째 명령은 임시 Git 저장소에서 파일별 지문과 권한을 확인합니다. 번들에 있는 코드는 실행하지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
candidate="$media/Autograde-Portal-Review-7b9bba1fb0d4/candidate"
python3.12 -ISB scripts/build_portal_candidate.py verify --candidate "$candidate" \
  --candidate-sha256 4747ec622bb756fcd5391c8da16613780ce51394ad47582c83a13c3fb13a619b
python3.12 -ISB scripts/check_portal_snapshot.py --candidate "$candidate"
```

현재 개발 소스와도 일치해야 하는 빌드 작업에서는 위 두 명령에 이어 `python3.12 -ISB scripts/portal_source_bundle.py --inspect | cmp - "$candidate/source/inputs.json"`을 실행합니다. 저장소 첫 화면의 Ubuntu 안내가 바뀌어 `README.md`가 당시 번들과 다릅니다. 이 비교가 실패한 작업 폴더를 동일한 설치판으로 재발행하지 마세요.

## 변경 후 재시험

안내 화면은 Playwright와 Chrome을 갖춘 장비에서 아래 시험만 실행할 수 있습니다. `--portal`에는 검증할 설치판의 `portal` 폴더를 지정하세요. 설치·채점은 실행하지 않습니다.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
portal="$(cd ../output && pwd)/Autograde-Portal-Review-7b9bba1fb0d4/candidate/portal"
run=$(mktemp -d "$PWD/build/landing.XXXXXXXX")
"$PY" -IB tests/isolated/check_first_start_landing.py --portal "$portal" --output "$run/screens"
```

실제 설치와 채점은 별도 Apple Silicon 검증 장비에서만 수행하세요. 아래 시험은 해당 검토판 지문을 고정하고 로컬 wheel, npm 캐시, Nginx, Node.js와 Docker의 지정 채점 이미지를 사용합니다. 다른 버전을 시험할 때는 새 설치판의 입력과 지문을 별도로 승인하세요. 이전 기록을 수정하지 마세요.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$run"
  "$PY" -IB tests/isolated/check_first_class_install.py \
    --media "$(cd ../output && pwd)" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
  test -f "$run/test/summary.json"
done
```

정리가 멈추면 새 설치 사본을 만들기 전에 [임시 폴더가 남았을 때의 절차](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)를 따르세요. 운영 DB, 원본 백업, 승인된 재현 자료는 임시 정리 대상에서 제외합니다.
