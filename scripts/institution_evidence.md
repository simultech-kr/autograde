# Autograde Python @RELEASE@ · 기관 검토 자료 2판

기관의 전산·구매 담당자용 자료입니다. 전달받은 ZIP의 SHA-256을 별도 채널로 확인한 뒤 새 폴더에 모두 풀고 [START.html](START.html)을 Chrome으로 여세요. 수업 서버, 로그인과 인터넷 연결이 필요 없습니다. 학생용 실습 파일과 기관 설치본은 1판과 같습니다.

## 담당자가 먼저 확인할 내용

1. [배포 파일 확인](check-files.html)에서 학생에게 전달할 파일을 고릅니다. 교수자 시연 ZIP에는 정답이 있습니다. **학생용 ZIP 저장**으로 검수된 자전거 대여료 연습 자료만 꺼내세요. 임의로 수정한 과제는 이 목록에 포함되지 않습니다.
2. [근거와 남은 작업](evidence.html)에서 담당할 설치 환경과 검토 내용을 고릅니다. 각 항목을 펼치면 대조 내역과 아직 필요한 판단이 보입니다. [대조 기록](evidence.json)과 [검토 내역 CSV](evidence.csv)는 기존 점검 36건 전체를 담고 있습니다. 필터는 화면에만 적용됩니다.
3. [전체 구성 명세](START.html)에서 **점검 필요**를 선택하고 검토한 항목에 표시합니다. **기록 저장**으로 내보낸 JSON을 같은 2판에서 다시 열 수 있습니다. 1판 기록은 1판에서 열어 주세요. 표시는 개인 진행 상황이며 기관의 배포 승인과 별개입니다. 담당자나 학생의 개인정보, 계약서를 넣지 마세요.
4. [남은 점검 CSV](issues.csv)에서 총 35행을 확인합니다. 밀로(Milo)는 고지문과 실행 자료를 원본 0.9.0과 대조해 버전 확인을 마쳤습니다. string-hash의 선언과 CC0 공식 참조문을 연결했으며 적용 범위는 검토 중입니다. unistore의 과거 고지는 현재 버전 고지로 대체하지 않았습니다.

## 명세 읽기

[전체 CycloneDX 명세](software.cdx.json)는 배포 구성요소 495행을 담고 있습니다. 고지문·보충 자료 296개를 [원문 ZIP](notices.zip)에 모았습니다. 원문 미연결 6개와 독립 버전 미확인 8개는 점검 35개에 포함됩니다. 직접 연결한 원문과 하위 의존성의 추가 원문은 구분합니다. 후자는 이 폴더의 `evidence/` 안에 따로 있습니다.

| 환경 | 브라우저·채점기 포함 | 확인할 행 |
| --- | ---: | ---: |
| [표준판 · Ubuntu](targets/standard/ubuntu-amd64/software.cdx.json) | 374 | [31](targets/standard/ubuntu-amd64/issues.csv) |
| [표준판 · Mac](targets/standard/macos-arm64/software.cdx.json) | 374 | [31](targets/standard/macos-arm64/issues.csv) |
| [Google 선택판 · Ubuntu](targets/google/ubuntu-amd64/software.cdx.json) | 382 | [31](targets/google/ubuntu-amd64/issues.csv) |
| [Google 선택판 · Mac](targets/google/macos-arm64/software.cdx.json) | 382 | [31](targets/google/macos-arm64/issues.csv) |

설치 환경별 명세에 같은 파일이 다시 나타날 수 있습니다. Google 선택판의 추가 구성만으로 로그인이나 Classroom의 실제 활성화 여부를 알 수는 없습니다. 해당 기능은 운영 기관의 관리자 설정을 확인하세요.

- [SWC 원본 대조](rust.html)에는 Mac 256개, Ubuntu 262개의 Rust 패키지 경로가 있습니다. 중복 제거한 265개의 이름·버전을 Cargo.lock과 대조하고 소스 압축 파일의 SHA-256을 확인했습니다. 패키지에서 고지를 읽은 195개, 저장소 참고 자료가 있는 20개, 추가 원문이 필요한 50개로 구분합니다. 바이너리 안에 경로가 남지 않은 코드는 포함되지 않습니다.
- [네이티브 라이브러리](evidence.html#native)에서 libvips의 버전 표기 28개와 별도 표기된 libnsgif, Python 패키지의 공급자 명세 41개를 확인합니다. 상위 명세에 이 수를 더하지 않습니다. 공급자 분류는 실제 호스트에서의 실행 기록과 다를 수 있습니다.
- [브라우저 실행 파일](browser/README.md)과 [Babel 입력](babel/README.md)은 비교한 소스와 실행 자료의 범위를 설명합니다. 버전 표기가 없는 번들에 상위 제품의 버전을 복사하지 않습니다.

macOS에서는 이 폴더에서 `shasum -a 256 -c SHA256SUMS`, Ubuntu에서는 `sha256sum -c SHA256SUMS`로 파일을 대조하세요. 이 자료는 **기관 평가용**입니다. 서명, 공증, 호스트 도구와 IDE, 전체 의존 관계, 기관별 계약 및 재배포 조건은 별도 검토가 필요합니다.
