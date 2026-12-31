# R10.49.55 배포 파일과 공급자 회신 검토

개발사 배포 담당자와 제품 책임자용입니다. **검토가 필요한 항목은 43건입니다.** 표준판·Google 연동판의 설치 ZIP 6개와 갱신 ZIP 1개를 대조했습니다. 회신 화면 시험에는 가상 문서와 시험용 서명만 사용했습니다. 실제 공급자 회신, 재배포 권리, 발행자 서명과 판매 승인은 별도로 확인해야 합니다.

## 1. 배포 자료 확인

이 문서의 지문과 검토 43건은 **서버 전용 설치판과 갱신판** 기준입니다. [채점기를 포함한 통합판](classroom-55.md)은 별도 파일입니다. [통합판 구성 목록](../testing/assets/classroom55/components.json)의 `packages`에서 설치판별 서버 검토 ID와 채점기 CPU를 찾고, `graders`에서 해당 CPU의 구성과 고지 파일을 확인하세요. [이미지 대조 절차](../testing/classroom-55.md)를 거친 후 추가 구성물에 대한 검토와 서명을 별도로 진행하세요.

macOS 또는 Ubuntu에서 저장소 루트를 열고 Bash로 실행합니다. `../output`에 같은 판의 `Autograde-Server-R10.49.55`, `Autograde-Portal-Update-R10.49.55`, `Autograde-Sources-R10.49.55` 폴더를 둡니다. 마지막 폴더에는 원본 ZIP과 해제한 자료가 함께 있어야 합니다. 검증용 Python 환경은 처음에 한 번 준비합니다.

```bash
python3.12 -m venv .venv-sources
.venv-sources/bin/python -m pip install -r scripts/portal_followup/requirements.txt
.venv-sources/bin/python -m pip check
```

신뢰하는 별도 경로로 받은 지문과 아래 두 값을 먼저 대조하세요. `zip_pin`은 변경 파일 수를 바로잡은 **출처 검토 ZIP 전체**, `pin`은 회신을 연결할 **목록 파일**의 SHA-256입니다.

```bash
set -eu
umask 077
release=55
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.55"
index="$kit/index.json"
pin=a5d5e02729d67b01802fbb40b86640c033e24e024c518366b97d1232d7a295ce
tool="$PWD/scripts/portal_followup/responses.py"
zip_pin=634bb3dcc3d19aa9bc297fdca1613f70417af308f3defdda695d61a4ecb7e9e5
.venv-sources/bin/python -IB scripts/build_portal_sources.py audit --release "$release" \
  --media "$media" --kit "$kit/Autograde-Sources-R10.49.55.zip" \
  --sha256 "$zip_pin" --unpacked "$kit"
python3.12 -ISB "$tool" status --index "$index" --index-sha256 "$pin"
```

`checked`와 `unpacked_checked`가 모두 `true`이고 배포 파일 7개, 기록 782개로 표시되는지 확인합니다. 서명 묶음을 지정하지 않은 첫 조회에서는 **검증된 묶음 0개 · 검토 필요 43 / 43건**으로 표시됩니다. 판이나 지문이 다르면 작업을 중지하고 원본을 다시 대조하세요.

## 2. 담당자에게 검토 요청

1. `START.html`을 열고 **배포 파일**에서 판과 기종을 선택해 **이 파일의 검토 항목 보기**를 누릅니다. 갱신 시에는 기존 설치본도 검토합니다. 여러 파일에 같은 항목이 포함되므로 파일별 건수를 합산하지 않습니다.
2. **검토 항목 → 확인 범위**에서 담당 분야를 선택하고 **검토 요청서 열기**로 질문과 원문을 확인합니다. **외부 패키지**에는 96개 파일의 출처와 지문이 있습니다. 이름이 같아도 지문이나 적용 범위가 다르면 개별 확인합니다.
3. 제품 책임자는 **자체 서버 변경**에서 `component-0261`을 엽니다. .54와 wheel 버전 표기는 같지만 계정 관리 이력 모듈이 추가되고 기존 모듈 5개와 `RECORD`가 변경됐습니다. `first-party/changes.json`과 대조한 뒤 설치·복제·갱신의 계약 범위를 확인합니다.
4. `worklist/`의 요청서는 내부 초안입니다. 발송과 접수 내역은 별도로 기록합니다. **현재 목록 CSV 저장**은 필터에 맞는 행만 내보냅니다. CSV와 회신 원문은 검토 폴더 밖에 보관하세요.

## 3. 회신 접수와 재확인

위 Bash 세션에서 [회신 관리 절차의 2단계부터](source-responses.md#2-회신-문서와-검토-상태-연결) 진행합니다. `release=55`와 위 목록 지문을 유지하세요. `prepare`로 회신 원문을 항목 ID에 연결하고 담당자가 서명한 뒤 `status --batch`로 검증합니다. 이전 판의 서명 묶음은 재사용할 수 없습니다.

서명 묶음과 공개키를 준비한 뒤 새 보고서는 다음과 같이 생성합니다. `--release`를 생략하면 .53이 선택됩니다.

```bash
out="$HOME/review-status-R10.49.55-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB scripts/build_portal_sources.py report --release 55 \
  --kit "$kit" --batch "$batch" "$pub" "$fp" --output "$out"
```

새 폴더의 `START.html`에서 **자료 미접수**, **자료 접수**, **추가 확인**을 확인합니다. 원본 화면의 **미적용**은 회신을 불러오기 전의 상태입니다. 담당자가 대조를 마친 항목만 검토 완료로 기록하세요. 검토 자료와 보고서는 담당자만 열람하도록 관리합니다.
