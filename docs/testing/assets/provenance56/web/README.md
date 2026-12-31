# 웹·자체 서버 대조 기록 26건

[검증 프로그램](../../../../../scripts/portal_provenance/web_packages.py) · [Cargo 입력 대조](../../../../../scripts/portal_provenance/swc_inputs.py) · [전체 결과](report.json)

## 근거를 읽는 법

- 설치 ZIP 6개와 갱신 ZIP 1개의 SHA-256을 먼저 확인합니다. 설치본의 외부 고지와 내부 고지 파일이 같은지 대조하고, 원본 npm 압축 파일 및 내장된 파일 경로와 해시를 비교합니다. 동일한 패키지라도 각 설치본에서 지문을 확인한 뒤 비교 결과를 재사용합니다.
- 기존 자료에 실행 파일 목록이 있는 23건에서 패키지별 파일 152개를 대조했습니다. 파일명과 내용이 모두 일치해야 합니다. 실제 패키지별로 중복되는 파일도 포함된 수치입니다. 별도 ARM64 SWC는 서버에 들어 있는 패키지와 바이너리에서 확인했습니다.
- 웹·자체 서버 26건 중 20건은 연결된 고지 원문을 해당하는 모든 설치본의 `NOTICES.txt`에서 찾았습니다. 대조할 때 원문 앞뒤 공백만 제거했습니다. 같은 문구를 여러 라이브러리가 사용할 수 있어 문구의 존재가 특정 부품에 대한 권리를 보장하지 않습니다. `cases[].evidence.profiles`에 지문, 일치한 바이트 길이와 원문 시작 줄을 남겼습니다.
- `component-0198`은 내장 semver 교체 전후 고지 지문, 교체 기록, 7.8.6으로 설치한 독립 npm 패키지를 대조했습니다. 교체용 `package.json`에는 버전이 없어 `provenance.json`의 교체 기록과 3개 파일 지문을 사용합니다. 자체 서버의 경우 변경 파일 7개의 지문과 wheel 전체, 두 갱신 입력과 설치본의 실제 서버 프로그램이 같은지 재검사합니다.

## SWC에서 발견한 경로 확인

Mac ARM64, Ubuntu AMD64와 ARM64의 SWC 네이티브 파일에서 각각 256개, 262개, 259개의 Cargo 패키지 경로를 찾았습니다. 세 파일에 공통으로 나타난 13개 경로를 대상으로 `Cargo.lock`과 패키지 원본을 대조했습니다. 최종 링크 목록은 별도 확인해야 합니다.

| 대상 | 비교 결과 | 확인이 더 필요한 내용 |
| --- | --- | --- |
| React Compiler 11개 | 패키지에 기록된 [기준 커밋](https://github.com/react/react/commit/ff7445e636429ab26ce3d388535a79c845d88c94)의 직후 [워크스페이스 도입 커밋](https://github.com/react/react/commit/a2942732b7959cab5ad382e17eb120458e7ccc75)에서 출시 소스 116개와 원래의 `Cargo.toml` 11개가 일치했습니다. [공유 명세](https://github.com/react/react/blob/a2942732b7959cab5ad382e17eb120458e7ccc75/compiler/Cargo.toml)의 버전 0.1.0, 라이선스, 저장소, 에디션과 Rust 버전도 대조했습니다. | 이전에 대조한 [병합본](https://github.com/react/react/pull/37465)에는 버전 0.0.1-oidc.0이 있습니다. 새 대조는 소스가 일치하는 지점을 제시하며, 해당 커밋을 사용해 직접 빌드했다는 증명은 아닙니다. |
| parcel_sourcemap 2.1.1 | [기록된 소스 트리](https://github.com/parcel-bundler/source-map/tree/a136bd6ba9f1d3cded501ae824341be0a54c5ce3/parcel_sourcemap)와 Rust 파일 6개 및 원래의 명세가 일치합니다. 명세에 MIT가 표시됩니다. | 대조한 저장소에서 별도 LICENSE·LICENCE·COPYING 파일을 찾지 못했습니다. 이 버전에 적용할 저작권 표시와 전문을 확인하세요. |
| swc_sourcemap 10.0.2 | [현재 패키지](https://static.crates.io/crates/swc_sourcemap/swc_sourcemap-10.0.2.crate)와 [9.3.4](https://static.crates.io/crates/swc_sourcemap/swc_sourcemap-9.3.4.crate) 모두 BSD-3-Clause를 선언합니다. `src/` 아래 Rust 파일 15개의 경로가 같지만 내용은 모두 다릅니다. | 9.3.4의 원문만 비교용으로 기록했습니다. 10.0.2용 원문과 권리 주체를 확인하세요. |

## 다시 실행하기

저장소 루트에서 Python 3.12와 curl을 사용합니다. `../output`에 R10.49.56의 원본 Sources, Server, Portal-Update 폴더가 있어야 합니다.

```bash
python3.12 -ISB scripts/portal_provenance/web_packages.py \
  --media ../output --cache build/provenance56/web --fetch \
  --output docs/testing/assets/provenance56/web/report.json --check
```

비어 있는 캐시에서 공급자 자료를 처음 받을 때만 `--fetch`를 지정합니다. 네트워크 없이 재검사하려면 이 옵션을 뺍니다. GitHub 응답의 작성자 정보와 집계값은 결과에 넣지 않습니다. 커밋·부모·트리·변경 경로만 별도로 고정하고 실제 소스 아카이브는 전체 SHA-256으로 확인합니다. 자료가 다르면 캐시나 고정값을 자동 교체하지 않습니다.
