# R10.49.56 이미지 처리 구성 확인

[검사 결과](report.json) · [고정 원본 35개](../../../../../scripts/portal_provenance/image_packages/sources.json) · [검증 도구](../../../../../scripts/portal_provenance/image_packages.py) · [회귀 시험](../../../../../tests/unit/test_provenance_image.py)

## 확인한 범위

- 표준판과 Google판의 Mac ARM64, Ubuntu AMD64, Ubuntu ARM64 설치용 ZIP 6개에서 Sharp 네이티브 모듈과 libvips의 npm 압축 파일을 꺼냈습니다. 같은 기종의 두 판에서 지문이 같아 기종마다 한 쌍씩 추가 점검했습니다.
- [제작사의 빌드 스크립트](https://github.com/lovell/sharp-libvips/blob/ebb95f8add54eee8bed840e3fb587e4cbec857d7/build/posix.sh)에 고정한 버전을 대입해 원본 28개와 패치 5개 URL을 대조했습니다. 이 중 proxy-libintl은 버전표에는 있고 빌드 스크립트상 macOS·musl 조건부로 선택됩니다. GNU libc 기반 Ubuntu는 해당 조건 밖입니다.
- [libvips 8.18.7](https://github.com/libvips/libvips/releases/tag/v8.18.7) 안의 GIF 소스·헤더 4개와 COPYING이 [NetSurf 1.0.0 원본](https://download.netsurf-browser.org/libs/releases/libnsgif-1.0.0-src.tar.gz)의 해당 파일과 일치했습니다. 이 별도 원본까지 29개에서 고지 후보 46개를 찾아 파일별 지문을 기록했습니다. 내장 GIF 바이너리의 독립 버전 표기는 확인하지 못했습니다.
- glib, mozjpeg, librsvg, libultrahdr, libvips의 외부 패치 5개를 임시 디렉터리의 원본 23개 파일에 적용하고 전후 지문을 기록했습니다. libvips 패치는 Git 입력에 한해 끝에 줄바꿈을 추가했습니다. 빌드 스크립트의 인라인 수정, Cargo 의존성 갱신 및 실제 공급자 빌드를 재현한 결과로 해석할 수 없습니다.
- Ubuntu 24.04의 ARM64와 AMD64 에뮬레이션에서 네트워크와 호스트 파일 연결 없이 네이티브 모듈을 로드했습니다. 전역 설치·Wasm 사용 여부, 실제 로드된 libvips 8.18.7 경로와 바이너리 지문까지 일치했습니다. GIF 버퍼 입출력은 모듈의 지원 기능 조회로 확인했습니다. Mac에서는 링크 참조 문자열만 대조했습니다.
- 기관 운영 서버의 동적 로드 경로, 공급자의 실제 링크 목록과 빌드 입력, 전체 고지 및 대응 소스 제공 범위는 별도 검토가 필요합니다. 보고서에는 원문 전체가 아닌 URL·지문과 비교 결과가 담깁니다.

## 재현 절차

저장소 루트에서 Bash, Python 3.12, Git, Docker, curl과 shasum을 사용합니다. `../output`에 .56 Server와 Sources 원본이 필요합니다. 첫 준비에서 Docker 두 기종의 Ubuntu 이미지, Node.js 원본과 Ubuntu의 서명된 apt 목록을 받습니다. ARM64 Mac의 Docker에서 두 기종 실행을 확인했습니다. Node.js 원본 파일 두 개를 보유했다면 준비 전에 해당 폴더를 `NODE_ARCHIVES`로 지정할 수 있습니다.

```bash
set -eu
umask 077
work="$PWD/build/provenance56/new-image-test"
image=ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2
docker pull --platform linux/arm64 "$image"
docker pull --platform linux/amd64 "$image"
bash scripts/portal_provenance/image_packages/prepare-runtime.sh "$work"
python3.12 -ISB scripts/portal_provenance/image_packages.py --media ../output \
  --work "$work" --fetch --output "$work/report.json"
cmp "$work/report.json" docs/testing/assets/provenance56/image/report.json
python3.12 -B -m pytest -q tests/unit/test_provenance_image.py
```

기존 캐시가 있다면 준비 단계를 생략하고 `--fetch` 없이 다른 출력 파일명을 지정합니다. 소스 URL의 내용이 바뀌거나 apt 패키지 버전을 보관소에서 더 이상 제공하지 않으면 지문을 임의로 변경하지 말고 원본 보관본과 대조합니다. 로컬 재검사 두 번의 보고서가 일치했고 네트워크를 사용하지 않는 회귀 시험 21건이 통과했습니다.
