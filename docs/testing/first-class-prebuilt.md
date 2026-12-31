# Ubuntu AMD64 사전 빌드와 포털 자동 정리 시험

[전산 담당자 절차](../operations/first-class-prebuilt.md) · [표준판](assets/seat158/standard.png) · [Google 연동판](assets/seat158/google.png) · [설치 서버에서 직접 빌드한 경우](first-class-build-check.md)

2026년 12월 30일, 첫 수업 검토판 `7b9bba1fb0d4`의 두 판에서 공급자와 대상 서버를 분리해 시험했습니다. **두 판의 임시 점검이 통과했습니다. AMD64 출하는 계속 보류합니다.** 이후 [가상 서버의 신규 설치·교체·채점](first-class-prebuilt-x86.md)까지 별도로 확인했습니다. [직접 빌드 시험](first-class-x86.md)의 오류 원인과 실제 장비에서의 해결 여부는 확인하지 못했습니다.

| 원본과 결과 | 공급자에서 만든 웹 데이터 | 대상 서버 웹 컴파일 | 대상 서버 HTTP 검사 |
| --- | ---: | --- | --- |
| [표준판](assets/seat158/standard.json) · [파일 지문](assets/seat158/standard.sha256) | 3,333,609바이트 | 0회 | 6개 통과 |
| [Google 연동판](assets/seat158/google.json) · [파일 지문](assets/seat158/google.sha256) | 3,333,606바이트 | 0회 | 6개 통과 |

- Apple Silicon Mac에서 격리된 Ubuntu 24.04 AMD64 컨테이너로 시험했습니다. Node.js 26.15.1, npm 11.21.3, Python 3.12를 사용했습니다. 컨테이너에서 외부 네트워크와 호스트의 폴더, Docker 소켓은 사용할 수 없습니다.
- 공급자 측의 `compile`은 서명 전 내부 검토용 원본을 대조하고 실제 임시 빌드 및 응답 점검 후 웹 파일만 묶습니다. 캐시·진단 자료와 공급자의 미리 보기 키를 제외합니다. 서버 액션이 있는 다른 앱에는 사용할 수 없습니다. 배포 시에는 승인한 전체 도구 지문과 원본 설치판에 대한 발행자 인증이 각각 필요합니다.
- 별도의 새 컨테이너에서 `check`를 실행했습니다. npm은 버전 확인과 `ci`만 허용했고 `ci` 한 번을 확인했습니다. 서버에서 실행할 의존성은 원본 오프라인 캐시로 설치합니다. 대상별 키 생성 후 다시 묶어 원래 데이터와 일치함을 확인합니다. 서버에 다른 컴파일 경로를 자동 적용하지 않습니다.
- 두 환경 모두 Next.js를 루프백의 임시 포트에서 실행했습니다. `/app/healthz`, `/app`, `/app/student`, `/app/classroom`, 연결된 JS·CSS의 실제 바이트, 응답 헤더를 확인했습니다. 안내 파일을 바꾼 원본은 의존성 설치 전 거절했으며 Docker가 없는 시험 서버에서 `install`은 `target` 단계에서 중단했습니다. 각 명령 전후 임시 폴더와 원본 파일을 대조했습니다.
- 점검 안내는 Chrome 320·390·768·1366px, 밝은 화면과 어두운 화면, 키보드와 복사 동작, 공백이 있는 폴더명과 잘못된 도구 지문을 시험했습니다. 화면 예시는 실제 평가용 도구의 지문을 사용한 조작 예시입니다. 출하 서명을 의미하지 않습니다.
- [자동 시험](assets/seat158/summary.json) 248건을 통과했습니다. 기존 설치에 새 웹 파일을 적용했다고 표시하지 않는 조건과 복원 대기를 복원 완료로 표시하지 않는 조건은 단위시험으로 검증했습니다. **신규 설치 성공, systemd 운영, Docker 채점, 교체 복원, 실제 Google 로그인은 이 표에 포함하지 않습니다.**

## 기록만 대조

원본 매체가 있는 작업 폴더에서 실행합니다. 도구를 실행하거나 웹을 다시 빌드하지 않습니다. 확인할 판과 파일 목록, 실행 결과의 지문이 남은 증빙과 일치해야 합니다. 이 과정은 독립적인 서명 확인이나 새 시험을 대신할 수 없습니다.

```bash
set -e
media="$(cd ../output && pwd -P)"
review="$media/Autograde-Ubuntu-Web-Review-7b9bba1fb0d4"
records="$PWD/docs/testing/assets/seat158"
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
for edition in standard google; do
  cmp "$records/$edition.sha256" "$review/$edition/SHA256SUMS"
  cmp "$records/$edition.json" "$review/$edition/result.json"
  (cd "$review/$edition" && shasum -a 256 -c SHA256SUMS)
  python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt.py \
    --media "$media" --edition "$edition" --directory "$review/$edition"
done
```

## 변경한 도구 다시 시험하기

기존 AMD64 시험용 Docker 환경과 원본 매체가 필요합니다. `work`는 [빌드 비교 시험](first-class-build-check.md#중단-후-재개)에서 승인된 빌더 경로이며 `node`는 그 시험에 사용한 Linux x64 Node.js 26.15.1 원본 `.tar.gz`입니다. 새 시험의 출력 위치는 원본 매체와 구분합니다. 두 판을 동시에 실행하지 않습니다.

```bash
set -e
umask 077
out="$PWD/build/prebuilt-review-01"
mkdir -p "$out"
for edition in standard google; do
  if [ -e "$out/$edition" ] || [ -L "$out/$edition" ]; then
    python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt.py \
      --media "$media" --edition "$edition" --directory "$out/$edition"
  else
    python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt.py \
      --media "$media" --edition "$edition" --directory "$out/$edition" \
      --work "$work" --node "$node"
  fi
done
```

한 판이 끝나면 검증한 전용 폴더에 도구와 안내, 결과, 지문 목록 4개를 함께 게시합니다. 도중에 실패하면 미완성 폴더를 남기지 않습니다. 공급사와 현장의 시험 환경이 일치하는 동안 완료한 판은 같은 폴더에서 대조만 합니다. 도구가 바뀌어 대조가 실패하면 이전 결과를 보존하고 새 경로를 사용하세요. 새 빌드의 Next.js 빌드 ID는 달라질 수 있습니다.

공급자용과 대상용 도구를 따로 만드는 경우 `scripts/build_prebuilt_portal.py`의 `supplier`와 `target`을 사용합니다. 공급자 도구에만 `compile --kit "$kit" --output "$payload"`이 있습니다. 대상 도구를 만들 때 `--payload`와 `--approved-sha256`에 독립적으로 검토한 파일과 지문을 입력합니다. 격리 시험에서만 이 값을 시험 중 만들어 자동 대조합니다.

## 공간 사용과 보존 범위

- 시험 컨테이너는 한 번에 하나만 실행하고 전송용 설치 ZIP과 TAR은 임시 파일로 관리합니다. 공급자와 대상 서버에서 사용하는 작업 폴더는 종료와 함께 제거합니다. [최종 도구 대조 후](assets/seat158/storage.json) 이 작업 중 교체한 도구와 임시 사본 13개, 13,891,764바이트를 정리했습니다.
- [개발판 포털 검사](assets/seat158/compact.json)는 별도로 로컬 Next.js 빌드와 Chrome 검사 11개 묶음을 통과했습니다. 임시 빌드와 캡처 74장을 포함한 122,271,339바이트를 자동 정리했습니다. 파일이 열려 있는 경우와 새 저장소에 상위 배포 폴더가 없어도 정리 기록으로 재개하는 경우는 단위시험에서 확인했습니다. [정리 절차](../operations/build-storage.md#포털-화면을-반복해서-검사할-때)를 참고하세요.
- 용량은 논리 파일 크기입니다. 실제 디스크 여유 증가는 공유 블록과 파일 시스템 상태에 따라 달라집니다. 원본 매체·의존성·예전 시험에서 잠긴 디스크는 포함하지 않습니다.
