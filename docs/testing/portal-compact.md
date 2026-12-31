# R10.49.51 기관 시험판 설치와 배포 파일 대조

[설정 화면부터 실제 설치·재제출까지 이어지는 검증](portal-setup.md)은 아래의 같은 원본 ZIP을 사용합니다.

[설치본 선택 방법](../operations/portal-compact.md) · [전체 대조 결과](assets/compact51/audit.json) · [지문 목록](assets/compact51/SHA256SUMS) · [갱신·복귀 실험](portal-operations-update.md)

**시험용 신규 설치 자료 6종**을 만들었다. 기존 운영자 ZIP과 배포 원본은 변경하지 않았다. 운영 승인과 발행자 서명, 재배포 검토는 별도로 진행한다. 실제 수업 서버나 외부 계정에 연결하지 않았다.

## 확인한 구성

| 시험 서버 | 판 | 서버용 wheel | 웹 패키지 | 대조 파일 | 관련 검토 건수 | 고지 원문 수 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Apple Silicon Mac](assets/compact51/mac.json) | 표준 | 12 | 66 | 13,810 | 33 | 182 |
| 같은 Mac | Google | 20 | 66 | 14,178 | 34 | 189 |
| [Ubuntu 24.04 x86-64 에뮬레이션](assets/compact51/amd64.json) | 표준 | 12 | 66 | 13,810 | 33 | 182 |
| 같은 환경 | Google | 20 | 66 | 14,178 | 34 | 189 |
| [Ubuntu 24.04 ARM64](assets/compact51/arm64.json) | 표준 | 12 | 66 | 13,810 | 34 | 177 |
| 같은 환경 | Google | 20 | 66 | 14,178 | 35 | 184 |

서버용 wheel 수는 의존성만 센 값이다. 자체 서버, 설치 소스, 별도 교체한 Next.js 내장 semver까지 포함한 대조 단위는 표준판 81개, Google 연동판 89개다. 6종 모두 `pip check`, Next.js 빌드 및 `prepare.py --inspect`를 통과했다. 실제 검사 범위는 설치된 소스, 지정된 가상환경 패키지와 웹 의존성이다. 생성된 `.next`, 실행기, pip 설치 기록, OS, DB, 학생 자료와 채점 이미지 자체는 검사하지 않는다.

- **Mac**에서 [실제 설치 도구](../../tests/isolated/check_compact_mac.py)를 사용했다. 계획 단계는 경로를 만들지 않았고 새 설치 후 같은 설정으로 실행했을 때 기존 설치를 인식했다. 각 설치 사본의 웹 잠금 파일 첫 바이트만 바꾸고 크기는 그대로 두었다. 검사기는 두 경우 모두 해당 경로와 변경 사유를 반환하고 종료값 1로 끝났다. Docker의 로컬 이미지만 확인했다.
- **Ubuntu**에서는 [격리 시험 도구](../../tests/isolated/check_compact_ubuntu.py)가 각 판에 새 컨테이너를 사용했다. 처음 빈 환경의 OS 패키지를 받을 때만 네트워크를 사용했다. 설치 자료를 넣은 후에는 통신, 호스트 마운트와 Docker 소켓 없이 배포판의 실제 설치 함수를 실행했다. SWC, Sharp와 Next.js를 로드하고 웹 패키지 66개와 시험 도구 부재를 확인했다. 실제 Ubuntu 장비의 전체 사전 검사와 서비스 시작은 이 실험에 포함하지 않았다.
- **브라우저**에서 [설치본 선택 36개 조건](assets/compact51/picker/report.json)과 [내부 안내 38개 조건](assets/compact51/guide/report.json)을 확인했다. Chrome의 밝은·어두운 테마와 JavaScript 사용·해제를 포함한다. 페이지별로 너비 조합이 다르다. 키보드로 이동했을 때 상단과 왼쪽의 현재 단계가 함께 바뀌도록 수정했다. x86-64 표준판의 다운로드 지문 일치, 같은 크기 다른 내용의 거부, 판을 바꾸면 이전 결과를 지우는 동작을 시험했다. 안내 화면의 클립보드는 성공과 거부를 모의했다.
- [회귀 시험 552건](assets/compact51/regression.txt)에는 [부분 폴더 발행 방지와 링크 거부](../../tests/unit/test_portal_compact.py), 설치 대조, 배포 검토, 갱신과 복귀 검사가 포함된다. [다시 생성한 6종](assets/compact51/reproduced.json)은 [처음 확정한 결과](assets/compact51/build.json)와 같았다. [Ubuntu x86-64 표준판만 별도로 생성한 ZIP](assets/compact51/singlecheck.json)도 전체 묶음의 해당 ZIP과 바이트가 같다.

## 검토 자료 범위

[구성 선별 코드](../../scripts/portal_compact/profile.py)는 고정된 .50 검토 ZIP, 대조 도구의 설치 기준, 실행 환경별 원본 압축 파일과 .51 두 판의 서버 지문을 확인한다. 서버 wheel은 .51 지문으로 바꿔 대조하며 원본 잠금 목록과 브라우저 실습 ZIP도 확인한다. 웹 패키지는 SHA-512, 각 패키지 파일은 SHA-256과 대조한다.

- 시험 전용 `pytest`, `pluggy`, `pygments`, `packaging`, `iniconfig`가 실제 서버 설치 목록에 없었다. `@img/sharp-wasm32`와 `@emnapi/runtime`의 참조 경로는 고정된 잠금 파일에서 FreeBSD·wasm32용으로만 이어졌다. 이 7개를 빼고 TypeScript 등 웹 빌드에 필요한 항목을 유지했다. 조합별로 제외한 압축 패키지 원본의 합은 5,488,509바이트다. 내부 의존성 ZIP은 기존 파일보다 5,505,073~5,506,091바이트 작다. 외부 ZIP은 서버와 안내·고지·대조 도구도 포함하므로 크기를 구분한다.
- 종전 검토 작업 50건 중 6종에 공통인 항목은 29건, 한 종 이상에 연결된 항목은 43건이다. 단일 설치본의 `review.json`은 33~35건을 표시한다. 재배포 검토에서 승인한 항목은 없다. 이전 목록에서 제외한 7건은 종전 전체 매체에 여전히 포함된다.
- [검토 자료 대조 도구](../../tests/isolated/check_compact_records.py)로 각 ZIP의 실제 설치 파일 및 시험 기록 지문과 원문·참고 자료 354개 경로를 연결했다. `NOTICES.txt`는 주요 고지 원문과 비교 자료이며, `prior_board`의 경로는 앞선 판의 검토 ZIP에서 찾는다. 별도 고지 원문 미연결 6건, 개별 버전 미확인 8건, 네이티브 파일 및 추가 자료 검토가 남았다. 브라우저 실습 ZIP의 일치만으로 그 안의 라이브러리 빌드 버전을 확정할 수 없다.

## 기존 검토 기록 정정

[기존 .50](assets/compact51/archived.json)에서 개별 근거 50개에만 `R10.49.49`가 표시됐다. [생성기](../../scripts/build_portal_evidence.py)가 검토할 판을 개별 파일에 전달하도록 고쳤다. [정정본](assets/compact51/corrected.json)은 전체 618개 중 해당 문서 50개의 배포판 필드와 지문 목록만 달라졌다. 원문과 검토 결과는 그대로다.

| 용도 | 검토 ZIP의 SHA-256 |
| --- | --- |
| 기존 기관 수령 기록과 설치 기준을 재검증할 때 | `f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3` |
| 개별 근거의 배포판 표기를 정정한 사본을 읽을 때 | `3fd50eddb52a9c3e0a973ad2c24e41b660eeae33beb9e49b134e5eb74a1c59ea` |

기존 원본이 지문과 일치하면 `--check`는 표기 오류를 별도 경고로 알린다. 새 생성은 올바른 판을 기록한다. 정정본은 별도 폴더에 두고 기존 납품 지문이나 서명 검증 입력으로 교체하지 않는다. 선별 설치본에서는 판 번호가 틀린 개별 문서를 입력으로 사용하지 않는다.

## 재현 절차

Python 3.12가 필요하다. 아래 경로는 예시다. 원본 보관 폴더에 .50 검토 ZIP, .50 설치 대조 pyz, .50 Ubuntu 현장 시험 ZIP과 고정한 Mac용 원본 의존성 두 판을 보관한다. 한 종만 만들 때도 원본 전체를 대조한다. 시험판 폴더에는 .51 서버 두 판의 원본 tar.gz를 둔다. 대상별로 보관할 파일 수를 줄이려면 첫 두 명령 모두에 `--edition standard --target ubuntu-amd64`처럼 같은 옵션을 지정한다.

```sh
python3.12 -ISB scripts/build_compact_portal.py --media /archive/releases \
  --trials /archive/Autograde-Operations-Preview --output /work/kits
python3.12 -ISB scripts/build_compact_portal.py --media /archive/releases \
  --trials /archive/Autograde-Operations-Preview --output /work/kits --check
```

[선택 화면 검사](../../tests/isolated/check_compact_picker.py)와 [설치 안내 검사](../../tests/isolated/check_compact_guide.py)는 Playwright와 Chrome이 있는 시험 환경에서 실행한다. 전체 행렬을 재현할 때에는 6종이 모두 필요하다. 결과 폴더는 먼저 만들고 각각 새 하위 경로에 저장한다.

```sh
python3.12 -IB tests/isolated/check_compact_picker.py --kits /work/kits --output /work/results/picker
python3.12 -IB tests/isolated/check_compact_guide.py --kits /work/kits --output /work/results/guide
python3.12 -IB tests/isolated/check_compact_mac.py --kits /work/kits --output /work/results/mac.json
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --kits /work/kits \
  --architecture amd64 --node /archive/node-v26.15.1-linux-x64.tar.gz --output /work/results/amd64.json
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --kits /work/kits \
  --architecture arm64 --node /archive/node-v26.15.1-linux-arm64.tar.gz --output /work/results/arm64.json
```

두 빌드 명령의 표준 출력을 각각 결과 폴더의 `build.json`과 `reproduced.json`에 보관한다. [교차 검사](../../tests/isolated/check_compact_records.py)에 `--kits /work/kits --results /work/results`와 `--original` 및 `--corrected`로 이전 검토 ZIP 두 경로를 지정한다. 예전 전체 매체의 재현에는 기존 지문을 사용한다.
