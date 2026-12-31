# IDE 접수 조회를 포함한 기관 서버 갱신 시험 · R10.49.63

[설치 담당자 절차](../operations/lookup-update-63.md) · [학생 안내](../operations/ide-receipt-85.md) · [검사 파일 목록](assets/server87/SHA256SUMS)

**표준판과 Google 연동판 모두 .62에서 접수한 답안을 .63에서 찾았고, .63에서 제출한 답안은 .62로 복귀한 뒤에도 남았습니다.** Apple Silicon Mac의 별도 시험 설치에서 HTTPS, Nginx, Next.js, Python 서버, SQLite와 Docker 채점기를 함께 사용했습니다. 외부 Google 로그인과 교내망은 시험하지 않았습니다.

## 학생의 제출과 교수자의 확인

| 시점 | 기대한 동작과 관찰한 결과 |
| --- | --- |
| .62 설치 | 모의 수업에서 웹 60점, IDE API 100점 순으로 제출했습니다. 조회 경로는 `404 not_found`를 반환했습니다. |
| .63 갱신 | 갱신 전 두 번째 요청으로 접수번호와 소스 지문이 일치했습니다. 새 접수를 만들지 않았습니다. |
| .63에서 다시 제출 | 세 번째 제출 60점과 이전 최고 100점이 구분됐습니다. 세 번째, 두 번째 순으로 조회해도 각각의 접수번호가 일치했고 최신 접수는 세 번째로 유지됐습니다. |
| 해당 학생에게 없는 요청 조회 | 응답의 `submission`은 비어 있었습니다. 전체 이력을 다시 대조해 접수 세 건과 코드·점수가 그대로임을 확인했습니다. |
| .62로 프로그램만 복귀 | 경로가 다시 `404 not_found`를 반환했습니다. 세 접수번호와 원본, 최신 60점과 이전 최고 100점, 성적 내보내기, 비공개 초안, 개인별 자료, MFA를 확인했습니다. |

| 시험 기록 | 전체 실행 | 정상 종료 | 백업 대조 기록 | IDE 조회 |
| --- | ---: | ---: | ---: | --- |
| [표준판](assets/server87/mac-standard.json) | 134.2초 | 4회 | 6건 | 원래 접수 3회, 없는 키 1회, 미지원 2회 |
| [Google 연동판](assets/server87/mac-google.json) | 140.4초 | 4회 | 6건 | 동일 |

각 설치에서 서버에 저장한 IDE 작업 버전 두 개와 확장 한 건을 대조했습니다. 모의 계정으로 인증하고 실제 HTTPS 제출과 조회를 실행했습니다. 서버의 반환값과 보존 여부를 검사하기 위해 시험 클라이언트가 요청 키를 지정했습니다. 이 시험에서는 VS Code를 직접 조작하지 않았습니다. 별도의 [Mac VS Code 0.5.39 화면·응답 유실 시험](ide-receipt-86.md)에서 같은 네 소스 파일을 사용했습니다.

## 갱신 파일 확인

- [프로그램 대조](assets/server87/programs.json)와 [작업본 재빌드](assets/server87/source.json)에서 검토한 입력 457개 중 직접 포함되는 소스 444개와 추가 입력 13개를 확인했습니다. .62와 달라진 입력은 `platform_http.py`, `platform_portal.py`, `platform_service.py`, `platform_state.py`입니다. 각 Python wheel의 290개 파일과 소스 286개를 확인했습니다. 두 판의 Python 의존성이 각각 이전 판과 같았습니다.
- [최종 ZIP 재조립](assets/server87/final.json)과 [기존 .62 ZIP 재조립](assets/server87/regression62.json)이 각 원본과 바이트 단위로 일치했습니다. 갱신본에는 서버만 들어 있습니다. 개발 중인 Git 작업본에서 빌드했고 `modified=true`, `production_approved=false`입니다.
- [기본 회귀 83건](assets/server87/cases.json)과 [실제 두 판의 전환 검사 8건](assets/server87/switch.json)을 통과했습니다. 다른 판이나 같은 버전으로 잘못 전환, 수정한 모듈, 누락한 IDE 이력, 백업 없는 적용·복귀를 거절했습니다. 중단 시 표시할 후속 조치는 모의 결과로 점검했습니다. 이번에 실서버 전원을 차단하는 시험은 하지 않았습니다.
- [Chrome에서 START.html 확인](assets/server87/guide.json). 밝은 테마와 어두운 테마로 각각 1,366·768·375·320px에서 복구 설명과 확인란을 조작했습니다. 페이지 가로 넘침과 외부 요청이 없었습니다.
- [Mac 설치 준비 검사](assets/server87/preflight.json). 첫 시험에서 경로가 길었고 다음 시험에서 Nginx를 찾지 못했습니다. 짧은 경로와 기존 시험용 Nginx를 사용해 다시 실행했습니다. 이제 시험기는 제어 소켓 100바이트 한도와 필수 실행 파일을 캐시 복사 전에 확인합니다. 영문·한글 경로의 99·100바이트는 다음 단계의 도구 누락을, 101·115바이트는 경로 초과를 보고했습니다. 여덟 번 모두 출력 폴더가 생기지 않았습니다.

## 내부 재검사

별도 시험 장비에서 일반 계정으로 저장소 루트에서 실행합니다. Python 3.12 개발 가상환경을 사용합니다. `media`는 검증된 .62·.63 갱신 ZIP이 각 동명 폴더에 있는 상위 경로입니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
run="$(mktemp -d /private/tmp/ag63.XXXXXX)"
py="$PWD/.cache/asgi-acceptance/bin/python"
"$py" -IB scripts/check_lookup_update.py --media "$media" --output "$run/media"
```

`--from-source`는 같은 빌드 환경과 Git 이력을 포함해 두 서버를 다시 만들 때 사용합니다. 작업본 또는 커밋이 달라지면 실패할 수 있습니다. 위 기본 검사는 보관한 두 갱신 ZIP과 도구, 검토 기록으로 재조립합니다.

Mac 시험은 [기존 .62 복원에 필요한 원본](../operations/receipt-replacement-62.md)인 .61 Mac 서버 두 판, .62 교체 도구와 .62 갱신 ZIP이 더 필요합니다. 시험한 장비에는 Node.js 26.13.0과 npm 11.20.0, Git, Nginx, Docker 및 사전 검증한 로컬 ARM64 채점 이미지가 있었습니다. `PATH`와 루프백 포트 사용 여부를 확인하고 바로 앞의 터미널에서 두 판을 차례로 실행합니다.

```sh
for edition in standard google
do
  "$py" -IB tests/isolated/check_mac_lookup_release.py --media "$media" \
    --edition "$edition" --with-ide-data --output "$run/$edition"
done
```

각 `summary.json`에서 `passed`, `scratch_removed`가 모두 참인지 확인합니다. 최초 실행의 검사 경로는 재사용하지 않습니다. 실패하면 해당 시험 자료를 보호하고 원인을 파악합니다. [이번 정리 기록](assets/server87/storage.json)에 성공 뒤 삭제한 파일의 누적 크기와 마지막 정리 구간의 실제 여유 공간을 구분했습니다.

## 출시 전 남은 범위

이번 ZIP은 원본 .62 기관 시험 설치만 대상으로 합니다. 후속 [Ubuntu ARM64 전환과 Mac의 .63 재설치 복원](lookup-recovery-63.md)을 확인했습니다. Ubuntu x86-64 전환, 실제 장비 간 복원, 실제 Windows·Ubuntu IDE 좌석, 학교망과 실제 인증, 변경 사항을 확정한 소스에서의 빌드, 재배포 검토와 정식 서명이 남아 있습니다. [출시 조건](../operations/commercial-readiness.md)을 충족하기 전에 운영 설치나 학생 자동 업데이트에 사용하지 않습니다.
