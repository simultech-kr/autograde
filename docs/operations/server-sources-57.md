# 배포 검토 43건을 담당자별로 처리하기

**R10.49.57 내부 검토용** · [검증 기록](../testing/provenance-57.md) · [공급자 회신 관리](source-responses.md) · [출시 점검표](commercial-readiness.md)

기술 대조가 끝난 43건에 대해 어떤 파일이 일치했고, 어떤 질문에 문서가 필요한지 확인합니다. 담당자의 실제 회신이 적용되지 않은 배포 자료에는 계속 **검토 필요 43건**이 표시됩니다. 기술 대조는 계약이나 재배포 허가를 대신하지 않습니다.

[기관 평가판 시작](classroom-57.md)에서 **배포 검토**를 선택하세요. R10.49.56과 목록 번호가 같아도 파일과 지문이 다릅니다. 다른 판의 서명 회신을 복사하지 마세요.

## 1. 필요한 항목만 골라 보기

`Autograde-Provenance-R10.49.57.zip`을 전용 폴더에 풀고 **START.html**을 엽니다. 개발사 내부의 검토용 자료입니다. 정답·학생 자료를 입력하거나 서버에 연결할 필요가 없습니다.

![기술 검토 목록과 검색·필터·일괄 저장](../testing/assets/provenance57/screen/overview.png)

1. **배포 파일**에서 기종과 설치판을 확인하고 **이 파일의 검토 항목 보기**를 선택합니다. 갱신판은 외부 패키지를 다시 넣지 않으므로 기존 서버 설치본도 확인합니다.
2. **확인 범위**에서 담당 분야를 고릅니다. 웹·자체 서버 26건, Python 7건, 브라우저 실습 6건, 이미지 처리 4건입니다. 배포 파일을 먼저 선택했다면 그 파일에 해당하는 항목만 표시됩니다.
3. 구성요소를 열어 **기술 대조 결과 → 추가 확인할 내용**을 확인합니다. **항목별 근거**에서 파일 경로와 지문을, **분야별 원본**에서 비교 대상과 한계를 확인합니다. 기존 검토 요청서와 새로운 대조 결과를 함께 검토하세요.
4. 한 항목은 **검토 메모 저장**, 담당 분야 전체는 **메모 모아 저장**으로 받습니다. 브라우저의 대량 다운로드 제한을 피하려면 합본을 사용하세요. 검색과 필터에 맞는 순서로 한 파일에 담깁니다. **현재 목록 CSV 저장**은 내부 진행표로 사용합니다. 자료를 전송하기 전 수신 대상과 공유 범위를 검토하세요.

## 2. 담당자별로 확인할 내용

| 담당자 | 추가 확인할 내용 |
| --- | --- |
| 제품 책임자 | 자체 wheel의 프로그램 버전 표기와 배포판 번호를 구분합니다. 변경 파일 11개와 추가된 instructor_seat.js와 기관의 설치·복제·갱신 범위를 확인합니다. |
| 웹·브라우저 실습 | 실제 빌드에 포함된 소스와 변경 이력을 공급자에게 요청합니다. 두 소스맵의 해당 버전용 고지, 내장 코드의 원저작자 표시, 개별 라이브러리의 링크 범위를 구분합니다. |
| Python | 시스템 라이브러리와 패키지에 포함된 항목을 구분합니다. 설치할 OS의 실제 구성, 수정 내역과 필요한 원문을 검토합니다. |
| 이미지 처리 | 입력 원본, 패치, 실제 로드한 파일과 일치하는 빌드 기록을 확인합니다. 이 릴리스와 함께 제공할 고지·대응 소스의 범위를 검토합니다. |
| 출하 담당자 | 서버 전용 6종과 갱신판 1개의 범위를 확인합니다. 채점기 통합 ZIP, IDE와 별도 런타임에는 별도의 [검토 범위](../testing/faculty-release.md)가 있습니다. |

## 3. 원본과 보완 자료 대조

저장소 루트에서 macOS나 Ubuntu의 Bash와 Python 3.12를 사용합니다. 원본의 게시 증명 검증에는 별도 패키지가 필요합니다. 처음 한 번만 아래와 같이 검증용 가상환경을 구성합니다. 운영 서버의 Python 환경은 유지합니다.

```bash
python3.12 -m venv .venv-sources
.venv-sources/bin/python -m pip install -r scripts/portal_followup/requirements.txt
.venv-sources/bin/python -m pip check
```

아래 지문은 재현 기준입니다. 실제 수령 시에는 신뢰할 수 있는 별도 경로의 지문과 대조하세요.

```bash
set -eu
umask 077
release=57
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.57"
board="$media/Autograde-Provenance-R10.49.57"
index="$kit/index.json"
tool="$PWD/scripts/portal_followup/responses.py"
pin=6b34efa0996062e8d84956c0850ce715d43ce9e056eafaed506d11a2e1c8260a
zip_pin=2cf49c91b34dd0c86e463618f6b468eab0b75cc44808c29bc8f1883be1c3a915
.venv-sources/bin/python -IB scripts/build_portal_sources.py audit --release "$release" \
  --media "$media" --kit "$kit/Autograde-Sources-R10.49.57.zip" \
  --sha256 "$zip_pin" --unpacked "$kit"
python3.12 -ISB scripts/build_portal_provenance.py --release "$release" --media "$media" --output "$board" --check
cmp "$index" "$board/index.json"
python3.12 -ISB "$tool" status --index "$index" --index-sha256 "$pin"
```

원본의 782개 기록과 7개 배포 파일을 대조하고 **보완 자료**에서 `technical_cases=43`, `checked=true`를 확인합니다. 보완 자료 ZIP의 SHA-256은 `eb0f3cd2927a63fcf150a6e955329f228d69e0f40195bb2efec2c6e261a070e1`입니다. 원본 검토 ZIP은 유지합니다. 보완 자료만 다시 만들려면 두 번째 명령에서 `--check`를 빼고 새 출력 경로를 사용합니다.

## 4. 회신 기록과 연결

위 세션에서 [회신 관리 2~4단계](source-responses.md#2-회신-문서와-검토-상태-연결)를 따릅니다. `index.json`은 **기존 Sources 원본**을 사용합니다. `--batch`에 지정하는 세 값은 회신 폴더, 검토자 공개키 경로, 별도 확인한 공개키 지문입니다.

```bash
out="$HOME/Autograde-Review-57-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB scripts/build_portal_provenance.py --release "$release" --media "$media" \
  --batch "$batch" "$pub" "$fp" --output "$out"
```

묶음별로 `--batch`를 반복합니다. 기존 묶음을 누락하면 그 안의 검토 내역은 반영되지 않습니다. 동일 항목의 여러 회신을 함께 지정하거나 서명·증거 파일이 다르면 생성을 중지합니다. 결과의 `verified_batches`와 접수 대장을 대조합니다.

완료된 검토 기록은 **검토 필요**에서 빠집니다. 검토자 지문과 문서 지문은 비공개 화면과 `status.json`에만 나타납니다. 회신 원문이나 개인키를 복사하지 않으며 비공개 화면은 ZIP으로 묶지 않습니다. 서명 검증 통과는 제품 판매 승인과 별도로 관리하세요.
