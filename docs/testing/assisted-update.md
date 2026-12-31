# 수업 서버 진단판 검증

[기관 전산 담당자 안내](../operations/assisted-update.md) · [기존 Mac 갱신 시험](portal-connection-update.md) · [앞선 Ubuntu 전체 시험](ubuntu-connection-update.md) · [후속 진단판의 인수·Ubuntu 갱신 검증](assisted-delivery.md) · [임시 파일 관리](../operations/build-storage.md)

2026년 12월 30일 검토한 진단판입니다. 기존 `7b9bba1fb0d4`에서 `6927bcf50145`로 가는 동일 판의 전환을 사용합니다. 설치용 ZIP과 전환 엔진을 그대로 유지하고 실행 단계 기록, 진단 응답과 오프라인 안내를 추가했습니다. 갱신 도구 지문과 명령은 [전산 담당자 안내](../operations/assisted-update.md#받은-파일-확인)에 있습니다.

## 기록과 배포 파일 대조

저장소 루트에서 실행하세요. 이 절차는 Docker, 서버 설치, 네트워크와 별도 작업 사본이 필요 없습니다.

```bash
set -eu
media="$(cd ../output && pwd)"
python3.12 -ISB tests/isolated/check_assisted_records.py --media "$media"
```

배포 파일이 없는 개발 환경은 `--media`와 해당 인자를 생략합니다. `matched=true`와 `new_installations=0`을 확인하세요. `media_checked=true`는 새 진단판 폴더 네 파일과 ZIP 한 개, 표준·Google판의 신구 설치 ZIP 네 개가 모두 저장된 지문과 일치했다는 뜻입니다. 저장소의 [대조 목록](assets/seat172/SHA256SUMS), [소스 107개](assets/seat172/source.sha256), [매체 9개](assets/seat172/media.sha256)를 사용합니다. 새 실행의 통과 여부와 공급자 서명은 이 명령으로 증명할 수 없습니다.

## 확인한 범위

| 환경 | 결과 | 근거 |
| --- | --- | --- |
| Apple Silicon Mac, 표준판 | 기존 수업 갱신·재제출·직전 판 복귀. 전환 두 방향에서 오래된 백업 거절 | [수업 기록](assets/seat172/standard.json) · [두 응답](assets/seat172/standard-support.json) |
| Apple Silicon Mac, Google판 | 동일한 수업 시나리오. Google 동의·Classroom은 모의 제공자로 확인 | [수업 기록](assets/seat172/google.json) · [두 응답](assets/seat172/google-support.json) |
| Ubuntu 24.04.5 AMD64 | Apple Silicon의 격리 컨테이너에서 3개 CLI 오류와 합성 자식 프로세스 응답 2개 확인 | [시험 버전과 결과](assets/seat172/linux.json) |
| Chrome | Mac·Ubuntu, 표준·Google, 화면 크기·테마 64조합. 페이지별 키보드 링크 18개, Bash 블록 12개 구문, 코드 16개, 직접 링크와 인쇄. 외부 요청 0건 | [결과](assets/seat172/guide.json) · [첫 화면](assets/seat172/desktop.png) · [오류](assets/seat172/diagnosis.png) · [모바일](assets/seat172/mobile.png) |
| 회귀 시험 | 1,473건, 추가 전달 ZIP 2건. 총 1,475건 통과, 건너뜀 0건 | [회귀](assets/seat172/verified-tests.json) · [ZIP](assets/seat172/supplement.json) |

**Mac 수업**은 판마다 HTTPS, Nginx, Next.js와 채점 작업자 두 개로 진행했습니다. 합성 학생 두 명이 각자 다시 제출한 뒤 최근 점수는 60·100점, 이전 최고점은 100·60점이었습니다. 본인 파일 다운로드 12회, 다른 학생의 파일 접근 거절 8회, 보고서 변경, 동의 철회, 복귀 후 IDE 접근·갱신 거절과 최종 백업의 접수 4건을 대조했습니다. 진단판의 지문과 시험별 작업 파일 크기를 제외하면 앞선 두 수업과 기록이 동일합니다. 진단 응답 네 건은 모두 `UPD-BACKUP-STALE`이었습니다.

**Ubuntu 진단**에서는 네트워크와 호스트 마운트 없이 비특권 계정으로 도구를 직접 실행했습니다. 잘못된 인자, 설치 기록 누락, 미완료 전환 기록을 구분했습니다. `SIGSEGV`가 포함된 Next.js 로그와 복구 응답, 응답 누락은 입력을 합성했습니다. 실제 장애를 일으키지 않았습니다. [기존 AMD64 시험의 첫 실패](ubuntu-connection-update.md#amd64-재시험-경위)는 원인 미확인입니다. 이전 도구로 두 CPU의 전환을 시험했으며 새 진단판의 Ubuntu 전체 전환과 기관 실장비는 추가 확인이 필요합니다.

**용량**은 Mac 두 시험 기록에 작업 파일 크기 합계 2,491,932,671바이트가 남았습니다. 시험 후 각 설치본과 합성 백업 파일은 자동으로 정리됐습니다. Docker 공유 경로는 판마다 빈 디렉터리 네 개가 남아 `scratch_removed=false`입니다. 이 합계를 실제 회수한 디스크 용량으로 해석하지 않습니다. Ubuntu 컨테이너와 임시 파일, 두 회귀 시험의 임시 경로도 제거됐습니다.

## 안내서만 검사

Python 3.12와 Chrome, Playwright가 있는 개발용 Mac에서 진행합니다. 캡처를 저장하지 않고 안내서만 확인할 수 있습니다.

```bash
set -eu
media="$(cd ../output && pwd)"
kit="$media/Autograde-Portal-Maintenance-6927bcf50145"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_assisted_guide.py --guide "$kit"
```

## 도구 재생성과 Ubuntu 진단 시험

패키지 생성 코드가 바뀔 때만 아래를 실행하세요. 별도의 임시 경로에서 진단판 ZIP을 만들고 보관한 지문과 대조합니다. 기존 파일을 덮어쓰거나 설치 ZIP을 복사하지 않습니다. Ubuntu 시험은 [로컬 이미지 지문](assets/seat172/linux.json)이 일치하는 Docker 환경에서만 실행합니다. 이미지를 내려받지 않습니다.

```bash
set -eu
umask 077
python3.12 -ISB - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, sys
sys.path.insert(0, str(Path.cwd()))
from scripts.pack_assisted_update import kit, pack
with TemporaryDirectory(prefix="ag-review-") as base:
    folder = Path(base).resolve() / kit.FOLDER
    kit.build(folder)
    pack(folder)
    digest, name = pack(folder, check=True)
    if digest != "3d13f5f5296203a2c9639abbc023fbb6d78dcfb7f67007c8156b55b385dd94e4":
        raise SystemExit("배포 ZIP의 지문을 확인하세요.")
    subprocess.run([sys.executable, "-ISB", "tests/isolated/check_assisted_linux.py",
                    "--guide", folder], check=True)
PY
```

위 시험은 임시 경로에 만든 재생성 사본을 종료 시 제거합니다. 진단만 반복할 때는 기존 폴더로 `python3.12 -ISB tests/isolated/check_assisted_linux.py --guide ../output/Autograde-Portal-Maintenance-6927bcf50145`를 실행합니다.

## Mac에서 전환을 다시 시험할 때

전용 장비와 [기존 시험의 오프라인 캐시·채점 이미지](portal-connection-update.md#합성-수업-재시험)를 준비합니다. 한 번에 한 판만 실행하며 성공 기록과 정리를 확인합니다. 중단되면 원인을 확인하기 전 새 사본을 만들지 않습니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd)"
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$run"
  "$PY" -IB tests/isolated/check_assisted_update.py --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
  test -s "$run/test/support.json"
done
```

기관 망·실계정·본인 동의·실습실 PC, 별도 장비에서의 백업 복원, 서명한 매체의 현장 인수는 [출시 조건](../operations/commercial-readiness.md)으로 남습니다.
