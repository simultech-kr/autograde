# Python 시연 앱의 Mac 배포 검증

현재의 Autograde Python.app 1.8은 [Mac 1.8 서명과 공증 절차](python-bicycle-signing.md)를 사용하세요.

아래는 이전 [교수자 시연본 10.49.14](python-mac-live-1049-14.md)의 설치 프로그램을 배포용으로 준비하는 절차다. 교수가 실습할 때는 개발자 인증서나 공증 계정이 필요하지 않다.

**현재 상태는 내부 시연용이다.** 원본 교수자 ZIP의 임시 서명 설치기는 배포용 검사에서 거부됐다. 공증을 신청하지 않았다. 이 도구가 만드는 배포 후보는 Mac 설치 ZIP이다. 교수자 통합 ZIP에는 기존 설치기와 정답이 그대로 남으므로 공개 배포에 사용하지 않는다.

[이전 10.49.8](python-mac-1049-8.md#시험본-식별)과 [10.49.7](python-mac-1049-7.md#시험본-식별)도 원본 세트를 유지한 경우에만 검증한다. 이전 버전을 검증하려면 아래 명령의 모든 버전과 통합 ZIP 검증값을 함께 바꾼다. 설치 ZIP과 내부 실행 파일을 다른 버전과 혼용하지 않는다.

## 10.49.14 검증 범위

이 버전의 설치 앱에는 교수자용 등록 ZIP과 예시 정답이 내장되어 있다. 배포용 서명이 완료된 뒤에도 교수자 전용으로만 제공한다. 학생은 별도 연습 ZIP을 사용한다.

평가판의 설치 ZIP SHA-256은 `9c10b52bf33acc3459f6479f02bc60e4cdf2c79008d1429a1c9525355b07328a`이며 내부 설치 파일의 SHA-256은 `2b7d13a2ab1e1ece824cc27994a5b8109040ba10210e2a80dda7cef1ab1a8be1`이다. 서명 리허설에서 임시로 생성한 해시는 원본과 다르다. 원본 확인에는 아래의 교수자 ZIP 검증값을 사용한다.

| 구분 | 확인한 내용 |
| --- | --- |
| 원본 식별 | 교수자 ZIP, 그 안의 설치 ZIP, 설치기에 든 Trial.pyz 세 파일의 크기 또는 SHA-256을 대조한다. 입력 ZIP을 수정하지 않는다. |
| 임시 서명 리허설 | 설치기를 포함한 실행 파일 75개, 아키텍처별 서명 78개, Python 패키지 14개를 확인했다. 새로 서명한 임시 파일은 삭제한다. |
| 변경 감지 | 서명으로 변할 수 있는 항목을 제외한 서버·포털·고지·패키지 내용과 권한을 검토본과 대조한다. 실행 파일의 각 아키텍처와 변경된 패키지의 RECORD도 검사한다. |
| 설치 시험 | 원본 평가본은 별도 홈 두 곳에서 설치를 통과했다. 공증된 배포본의 설치·실행 시험은 남아 있다. |

### 과거 전체 설치본의 시험 기록

아래 표는 [이전 전체 설치본](python-mac-trial-install.md)의 기록이다. 당시 버전의 코드와 함께 참고한다. 현재 서명 도구의 `--installer`는 10.49.2 전체판과 고정된 10.49.7·10.49.8·10.49.14 설치 파일을 구분한다.

| 검사 | 결과 |
| --- | --- |
| 내부 시연본 | Apple Silicon Mac에서 두 모의 학생이 각각 60점 → 100점 → 60점과 60점 → 100점을 받았다. 두 정산 기준의 점수와 코드 원본, 미제출자 한 명의 점수 공란을 확인했다. |
| [오픈소스 고지](python-mac-trial-install.md#오픈소스-고지-확인) | 설치 ZIP 제작 전과 서명 후에 구성요소와 원문, 앱에 기록한 고지 페이지 검증값을 다시 대조한다. 원문 미연결 3건, 선언만 확인한 2건과 상위 고지의 적용 범위는 추가 검토가 필요하다. |
| 임시 서명 리허설 | Python 패키지 14개의 파일 목록과 해시를 검증했다. 설치기를 포함한 실행 파일 78개에서 아키텍처별 서명 81개를 확인했다. |
| 기존 ZIP의 배포 거부 | 실제 내부 평가용 설치 ZIP이 Developer ID 검사에서 차단됐다. Apple 제출 API를 호출하지 않았다. |
| 실제 배포 | 미검증이다. 유효한 Developer ID Application 인증서와 개인 키, Apple 공증 승인, 배포본 설치와 수업 검증이 필요하다. |

기존 Playwright의 Node에는 디버깅 등 여섯 개의 권한이 있었다. 새 서명 단계에서는 정확히 지정한 Node에만 JIT 권한을 부여한다. 나머지 파일은 추가 권한을 허용하지 않는다. 두 아키텍처를 포함한 greenlet 파일 3개는 각 아키텍처를 따로 확인한다. [Apple의 공증 요건](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)에 따라 Hardened Runtime, 배포용 인증서 및 보안 타임스탬프를 검사한다.

## 1. 원본 확인과 로컬 리허설

macOS 15 이상 Apple Silicon, Python 3.12와 Xcode 도구를 준비한다. 저장소 루트에서 실행한다. [별도로 기록한 지문](evidence/python-1049-14/mac-live.json)과 받은 파일을 대조하고 출력 경로에는 새 이름을 사용한다. 아래 명령은 인증서와 공증 계정을 사용하지 않는다.

```sh
INPUT=/path/to/Autograde-Python-Professor-10.49.14-arm64.zip
SOURCE_PIN=826fc377de11f2694d9061443619de3a1eb9b2af384d285e81381fe3dee7d07e
python3.12 -ISB scripts/mac_trial_sign.py rehearse \
  --professor-zip "$INPUT" --sha256 "$SOURCE_PIN" --output rehearsal.json
```

원본과 내장 CPython의 파일 지문을 먼저 검증한다. 네이티브 파일을 서명한 뒤 영향을 받은 wheel의 RECORD, 설치 인덱스, 설치 시작 프로그램, Trial.sha256을 차례로 갱신한다. 설치 앱을 마지막에 서명하고, 압축을 풀어 다시 검사한다. 원본과 서명 뒤의 설치 파일 해시를 따로 기록한다.

리허설은 JSON 보고서만 남긴다. 임시 서명에는 같은 개발자 팀임을 증명할 수 있는 Team ID가 없어 이 Mac에서는 Python, Nginx의 라이브러리 로딩이 차단됐다. 라이브러리 검증을 해제하지 않는다. 배포 인증서가 없어도 리허설은 가능하며, 서명 실패를 임시 서명으로 대체해 ZIP을 만들지는 않는다.

## 2. 승인받은 배포 담당자의 서명

재배포 범위와 고지를 검토한 후 승인된 빌드 Mac에서 실행한다. `security find-identity -v -p codesigning`으로 팀과 **Developer ID Application** 인증서의 지문을 확인한다. 개인 키, Apple 암호, API 키는 명령줄이나 저장소에 넣지 않는다. 이 단계에서는 보안 타임스탬프를 위해 네트워크가 필요하다.

```sh
TEAM='개발자 팀 ID 10자리'
IDENTITY='배포용 인증서 지문 40자리'
ARCHIVE=Autograde-Python-Setup-10.49.14-signed.zip
python3.12 -IB scripts/mac_trial_sign.py sign \
  --professor-zip "$INPUT" --sha256 "$SOURCE_PIN" --team-id "$TEAM" \
  --identity "$IDENTITY" --output "$ARCHIVE"
```

결과 JSON의 `sha256`은 공증에 제출할 ZIP, `installer_sha256`은 그 안의 서명된 .pyz에 해당한다. 두 값을 별도로 기록한다. 이 ZIP은 공증을 기다리는 파일이다.

제출 전에 아래 명령으로 보관한 ZIP을 다시 검사한다. 이 명령은 공증 서비스를 호출하지 않는다. `Verified`는 해당 팀의 배포 서명이 확인됐다는 뜻이며 공증 결과는 3단계에서 확인한다.

```sh
ZIP_PIN='서명 단계의 sha256'
python3.12 -ISB scripts/mac_trial_notary.py verify \
  --archive "$ARCHIVE" --sha256 "$ZIP_PIN" --team-id "$TEAM"
```

## 3. Apple 제출과 승인 확인

조직의 공증 담당자가 키체인 프로필을 준비하고 **외부 전송을 승인한 뒤** 진행한다. 아래에서 `submit` 명령은 Apple에 ZIP을 전송한다. 자격 증명 준비는 [Apple 공증 절차](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)를 따른다.

```sh
PROFILE='키체인 프로필 이름'
python3.12 -IB scripts/mac_trial_notary.py submit \
  --archive "$ARCHIVE" --sha256 "$ZIP_PIN" --team-id "$TEAM" \
  --keychain-profile "$PROFILE" --submit-to-apple
```

제출한 ZIP과 그 옆의 `.notary.json` 기록을 함께 보관한다. 진행 상황은 아래 명령으로 확인한다.

```sh
python3.12 -IB scripts/mac_trial_notary.py status \
  --archive "$ARCHIVE" --sha256 "$ZIP_PIN" --team-id "$TEAM" \
  --keychain-profile "$PROFILE"
```

- `In Progress`이면 같은 ZIP을 다시 보내지 않고 나중에 조회한다.
- 통신이 끊겨 제출 ID가 비어 있으면 Apple 제출 내역에서 ID를 찾아 위 조회 명령에 `--submission-id`와 해당 ID를 추가한다. 승인 로그의 해시까지 일치해야 제출 ID를 복구한다. 담당자가 Apple 내역에서 실제 제출이 없음을 확인한 때에만 비어 있는 기록 파일을 별도 폴더에 보존하고 제출을 재시도한다.
- `Invalid` 또는 `Rejected`이면 공증 로그에서 원인을 확인하고 수정 후 새 파일명과 해시로 서명부터 다시 진행한다.

## 4. 배포 후보 생성과 별도 Mac 인수

`Accepted`를 확인한 후 진행한다. [Apple의 Mac 배포 파일 제작 지침](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution)에 따라 앱에 티켓을 첨부하고 다시 압축한다. 승인 로그의 제출 ID와 SHA-256, 원본 앱 내용, 재압축한 설치기의 티켓과 Gatekeeper 검사를 모두 통과해야 새 ZIP을 생성한다.

```sh
FINAL=Autograde-Python-Setup-10.49.14-stapled.zip
python3.12 -IB scripts/mac_trial_notary.py finalize \
  --archive "$ARCHIVE" --sha256 "$ZIP_PIN" --team-id "$TEAM" \
  --keychain-profile "$PROFILE" --output "$FINAL"
```

배포 후보 ZIP의 새 SHA-256과 2단계의 `installer_sha256`을 독립적으로 전달한다. 설치기를 승인받아도 내장 앱이 해당 Mac에서 실행되는지는 별도 확인이 필요하다. 검증 담당자는 같은 버전의 소스와 고정된 채점 이미지가 있는 별도 Mac에서 아래 명령을 실행한다. `--team-id`를 생략한 시험은 내부 평가용이다.

```sh
FINAL_PIN='finalize 결과의 sha256'
SIGNED_PIN='sign 결과의 installer_sha256'
python3.12 -IB tests/isolated/check_mac_static_setup.py --release 10.49.14 \
  --setup "$FINAL" --sha256 "$FINAL_PIN" --installer-sha256 "$SIGNED_PIN" \
  --team-id "$TEAM" --evidence acceptance-mac
```

공증 티켓과 Gatekeeper를 먼저 검사한다. 두 설치 경로 모두에서 설치한 앱의 식별자와 팀 서명, 실행 정책, 전용 Python과 빌드된 정적 포털을 확인한다. 원본 평가 ZIP의 해시나 리허설 보고서의 해시는 서명 후의 설치 파일에 사용할 수 없다. 검사나 실행이 차단되면 배포를 중단한다. 새 Mac에서 기관이 실제로 제공할 방식으로 내려받아 Finder에서 열고, 수업 시작부터 재제출·학기 정산·종료까지 시험한다. macOS 15와 26, 시연 대상 환경의 결과를 따로 남긴다. 교수자 독립 시연, 기관 인수, 구성요소별 재배포 조건은 [판매 준비 목록](commercial-readiness.md)에서 관리한다.
