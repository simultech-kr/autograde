# Python 기관판 R10.49.36 갱신 검증

교수자 시연은 [25분 무료 조건으로 실습하기](python-first-tariff.md)에서 시작합니다. [기관 갱신·복구 절차](python-classroom-update-1049-36.md)는 전산 담당자의 별도 시험 설치용입니다.

## 전달 자료

- `Autograde-Python-Update-R10.49.36.zip`의 SHA-256은 `7df10316f299b90c5d85e0950a82e0f43fa33a5ed927af7d6e6e7e01a1fe3411`입니다. ZIP 외부의 신뢰할 수 있는 경로에서 이 값을 확인합니다.
- [버전별 검증 결과](evidence/python-bicycle-update/check.json)에 도구와 각 설치 파일의 지문을 기록했습니다. 별도 [구성품 검토](python-bicycle-delivery-review.md)에 사용한 표준판과 Google 선택판의 두 원본 서버 파일을 그대로 사용합니다.
- 이 ZIP은 두 판을 모두 포함합니다. 기존 설치를 확인해서 같은 판으로만 갱신합니다. Git 작업 폴더, 파일럿 서버, Mac 시연 앱에는 적용하지 않습니다. 기존 배포판의 `source/`에서 도구를 실행하지 않습니다.

## 직접 확인한 범위

| 환경 | 확인한 결과 |
|---|---|
| .32~35 표준판 및 Google 선택판 | 같은 판에서 .36으로 갱신 계획 8개 통과. 같은 .36에 대한 최신 상태 확인 2개 통과 |
| 잘못된 요청 | 각 경로에서 10건씩 총 80건 거절. 사전 점검 전후 임시 설치본의 데이터, 권한, 변경 시각과 파일 식별 정보 유지 |
| .32 표준판 | 실제 설치 후 모의 학생의 기존 제출과 교수자 피드백 보존. 첫 기동 후 새 임시 답안을 저장하고 백업 복원 후 원문과 버전 확인 |
| .35 Google 선택판 | 기존 임시 답안의 원문·버전이 갱신과 백업 복원을 거친 뒤에도 일치. 다른 모의 학생에게 이 답안이 노출되지 않음. 로컬 모의 OAuth 설정 유지 |
| 위 두 전환의 장애 복구 | 원본 디렉터리 이동 직후 시험 프로세스를 종료하고 전환 기록으로 복구. 별도 시도에서 실제 웹 CSS 누락을 유도해 기존 프로그램 복귀 확인 |
| 위 두 전환의 정상 동작 | Next.js 빌드·기동, HTTPS, 관리자 MFA, 과제와 수강 명단, 60→100점, 이전 최고점과 코드 비교, 개인·일괄 피드백과 확인 상태, 재실행 무변경, 실제 백업 복원과 재기동 확인 |
| 이전 프록시와 새 후보 | 임시 Nginx와 TLS에서 같은 IP의 수업 페이지 요청 36건 뒤 교수자의 과제·성적 가져오기 요청을 시험. 기존 설정은 둘 다 HTTP 429, 새 후보는 둘 다 시험 서버에 도달해 HTTP 204 |

프록시 검사는 네트워크 요청 한도를 비교합니다. 학생 36명의 실제 가입이나 성적 변경을 수행하지 않습니다. 후보 파일을 생성해도 운영 설정은 바뀌지 않습니다. 사용자 설정이 있는 기관은 `custom-config` 안내를 보고 담당자가 차이를 대조합니다.

기준 환경은 macOS ARM64, Python 3.12, Node.js 26, Chrome, Nginx, Docker Linux ARM64의 임시 설치입니다. Google 계정 실인증, 실제 교내망, Ubuntu 물리 장비나 다른 6개 조합의 전체 서비스 전환은 이 결과에 포함되지 않습니다. 중단 전환 복구와 완료된 갱신의 이전 판 복귀는 다릅니다. 후자는 자동화하지 않으므로 접수 중지 후 만든 백업과 복원 시험이 필요합니다.

## 개발팀 재현

모의 계정만 쓰는 전용 Mac에서 실행합니다. 원본 `../output` 아래에 .32 교실 ZIP과 .33~36 기관판 폴더가 필요합니다. `Q`는 pytest, Playwright, Google 연동 의존성을 포함하는 Python 3.12 실행 파일입니다. 이전 버전의 Next.js 의존성 원본을 확보한 뒤 진행합니다.

```bash
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
work=$(mktemp -d "$PWD/build/upgrade-check.XXXXXX")
kit="$work/extracted"
mkdir "$kit" "$work/before"
"$Q" -IB scripts/build_classroom_update.py --target 36 \
  --server ../output/Autograde-Python-Institution-R10.49.36/server --output "$work/update.zip"
shasum -a 256 "$work/update.zip"
```

위의 별도 ZIP 지문과 대조한 후 진행합니다.

```bash
unzip -q "$work/update.zip" -d "$kit"
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
"$Q" -IB tests/isolated/check_bicycle_update.py --kit "$kit"
"$Q" -B tests/isolated/check_bicycle_proxy_switch.py --kit "$kit"
```

[경로 검사](../../tests/isolated/check_bicycle_update.py)는 실물 서버 배포본과 버전별 Next.js 빌드를 사용합니다. 전체 설치를 대신하는 시험이므로 실제 기동은 다음 단계에서 따로 확인합니다. [프록시 검사](../../tests/isolated/check_bicycle_proxy_switch.py)는 임시 인증서와 루프백 포트로 전용 Nginx 프로세스를 시작하고 종료합니다.

[전체 기동 시험](../../tests/isolated/test_python_dashboard_upgrade.py)은 서버 포트와 Docker를 점유합니다. 사용자 설치가 없는 시험 장비에서 한 번에 한 판씩 진행합니다. 각 판의 오프라인 wheel과 npm 캐시를 별도로 준비하고 승인한 채점 이미지를 미리 적재하세요. 아래 예시는 `cache`가 각 판의 시험용 복사본을 담은 상위 폴더이고 `image`가 로컬에 준비된 전체 이미지 다이제스트 참조인 경우입니다.

```bash
unzip -q ../output/Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip 'server/*' -d "$work/before"
check_classroom_transition() (
  edition=$1
  export PYTHONPATH="$PWD/src:$PWD" PIP_NO_INDEX=1 PIP_CONFIG_FILE=/dev/null
  export PIP_FIND_LINKS="$cache/$edition/wheels" npm_config_cache="$cache/$edition/npm"
  export npm_config_offline=true npm_config_audit=false npm_config_fund=false
  "$Q" -B -m pytest -p no:cacheprovider -q -s \
    tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
    --candidate-archive "$kit/server/$edition.tar.gz" --candidate-sha256 "$2" \
    --isolated-grading-image "$image" --python-editor-browser chrome \
    --upgrade-from-archive "$3" --upgrade-from-sha256 "$4"
)
check_classroom_transition standard 66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf \
  "$work/before/server/standard.tar.gz" 40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab
check_classroom_transition google 7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed \
  "$(cd ../output && pwd -P)/Autograde-Python-Institution-R10.49.35/server/google.tar.gz" \
  bd0b44da68e82333d9cce7ae0f4e30cfdfa4688dcf149941773008c87b99048e
```
