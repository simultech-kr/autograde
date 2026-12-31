# Autograde Python 1.10 배포 서명과 공증

**Mac 1.11 담당자**는 [새 수업 묶음의 원본과 서명 리허설](python-mac-workbook-111.md#검증과-배포-범위)을 먼저 확인하세요. 새 빌드는 기본·분반 점검에 이어 묶음 점검까지 통과해야 합니다. 아래 원본 지문은 1.10 전용입니다.

**현재 판정은 교수자 내부 시연 가능, 외부 배포 보류입니다.** [수업 시연](python-mac-faculty-110.md)에 쓸 원본은 임시 서명본입니다. 이 안내는 외부 평가 후보를 준비하는 배포 담당자용입니다. 교수자에게 인증서나 키를 요청할 필요가 없습니다.

## 지금까지 확인한 것

[자동 검사 기록](evidence/python-mac-faculty-110/signing.json) · [기준 원본과 구성품 검토](python-mac-faculty-110.md#배포-자료-대조)

| 항목 | 확인한 내용 |
|---|---|
| 원본 | Apple Silicon, 앱 1.10.0 빌드 11, 수업 서버 R10.49.41, 7,837개 파일. 원본 ZIP의 SHA-256은 아래에 고정했습니다. |
| 내장 프로그램 | Mach-O 파일 72개, 아키텍처별 서명 73개를 검사했습니다. greenlet에 arm64와 x86_64 두 개가 있습니다. 앱은 Apple Silicon용입니다. |
| 권한 | 원본 Node의 권한 6개 중 JIT 실행만 유지하도록 구성했습니다. [Apple의 공증 오류 안내](https://developer.apple.com/documentation/security/resolving-common-notarization-issues)와 [JIT 실행 권한 설명](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.cs.allow-jit)을 참고하세요. |
| Python 파일 목록 | 서명 뒤 cffi, cryptography, greenlet, playwright의 RECORD에서 대상 파일의 검증값과 크기만 갱신합니다. 나머지 행과 파일은 원본을 대조합니다. 앱의 Build.json은 서명 전 입력 기록입니다. 실제 서명 후 검증값은 출력 JSON의 signed_components에서 확인합니다. |
| 모의 수업 | JIT만 허용한 Node와 원본 Python·Nginx를 조합한 임시 사본으로 기본 수업과 분반 수업을 각각 실행했습니다. 과제 복사, 검증과 공개, 60점에서 100점으로 재제출, 코드 비교 및 정리를 통과했습니다. |
| 미확인 | 이 Mac에서 유효한 Developer ID Application 서명 자격을 찾지 못했습니다. 실제 배포 서명과 해당 서명 상태에서의 수업, Apple 승인과 티켓 검사, 학교의 별도 Mac 시험은 남았습니다. |

임시 서명으로 모든 실행 파일에 Hardened Runtime을 적용해 본 결과 Python이 내장 모듈을 읽을 때 Team ID 검증에서 중단됐습니다. [Apple의 라이브러리 검증](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.cs.disable-library-validation)을 유지합니다. 정식 후보를 만들 때는 같은 팀으로 내부 실행 파일부터 앱까지 서명하고, 다른 경로에 ZIP을 풀어 전체 수업이 실제로 끝날 때만 후보를 내보냅니다.

[이전 1.9 기록](evidence/python-mac-faculty-19/signing.json)과 [앞선 1.8 서명 리허설 기록](evidence/python-bicycle-signing/check.json)도 보관합니다. 도구는 원본 ZIP과 설치 파일의 검증값을 함께 확인해 1.8, 1.9, 1.10을 구분합니다. 1.10은 분반 수업에서 자동 저장과 임시본 복원 단계도 통과해야 합니다. 1.8에는 분반 수업이 없어 해당 단계는 적용하지 않습니다.

## 1. 원본 확인과 리허설

Apple Silicon, macOS 15 이상에서 일반 사용자로 실행합니다. 예시의 시작 위치는 저장소 루트입니다. Python 3.12, Apple 개발 도구, 실행 중인 로컬 Docker Desktop과 Chrome, [수업 점검을 통과한 채점기](python-bicycle-mac.md#실제-제출을-위한-수업-시작-전)가 필요합니다. 진행 중인 모의 수업은 먼저 종료하세요.

```sh
q="$PWD/.cache/asgi-acceptance/bin/python"
source_zip="../output/Autograde-Python-Bicycle-Mac-1.10/Autograde-Python-Mac-Preview.zip"
"$q" -IB scripts/bicycle_mac_sign.py preflight --archive "$source_zip"
```

예상하는 원본 ZIP의 SHA-256은 `26bf0ceb3073612e994f5b749e25f66d098a81e8de07edcdf72b47e59211f7d3`입니다. 같은 소스의 다른 빌드에도 이 검증값을 재사용하지 마세요. preflight는 앱 실행과 서명 없이 로컬 개발 도구, 유효한 인증서 개수, 원본 내용과 Node 권한을 점검합니다. 키체인 이름과 인증서 지문은 출력하지 않습니다. 종료 코드 1은 JSON의 issues를 확인하세요. 종료 코드 2는 입력이나 검증 오류입니다. 인증서가 없어도 리허설은 가능합니다.

```sh
"$q" -IB scripts/bicycle_mac_sign.py rehearse --archive "$source_zip"
```

성공하면 native_files는 72, architecture_signatures는 73, node_rehearsal_stages와 node_section_stages의 마지막 값은 모두 PASSED입니다. full_signed_classroom과 exported는 false입니다. 모든 임시 사본은 작업 후 정리됩니다. 외부에 제공할 ZIP은 남지 않습니다.

## 2. 인증서가 준비된 Mac에서 후보 만들기

배포 책임자가 사용할 팀의 Developer ID Application 인증서와 개인 키가 키체인에 준비된 후 실행합니다. [Apple 배포 서명 안내](https://developer.apple.com/documentation/xcode/creating-distribution-signed-code-for-the-mac)를 참고하세요. 아래에서 TEAM은 승인한 팀 ID 10자리, IDENTITY는 해당 인증서의 대문자 40자리 지문입니다. 키 파일과 비밀번호를 인수로 전달하지 마세요. 이 단계에서 서명 타임스탬프를 요청합니다.

```sh
release=$(mktemp -d "$HOME/Autograde-Signing.XXXXXXXX")
candidate="$release/Autograde-Python-1.10-signed.zip"
"$q" -IB scripts/bicycle_mac_sign.py sign --archive "$source_zip" \
  --team-id "${TEAM:?Team ID}" --identity "${IDENTITY:?Developer ID 지문}" \
  --output "$candidate" > "$release/sign.json"
```

명령이 실패하면 여기에서 중단합니다. 기존 후보 ZIP은 덮어쓰지 않습니다. sign.json에서 full_signed_classroom과 exported가 모두 true이고 classroom_stages와 section_stages 모두 PASSED로 끝나는지 확인합니다. sha256을 별도 기록으로 보존하고 아래의 SIGNED_SHA에 지정합니다. 압축을 풀어 수정하거나 후보 파일에서 새로 계산한 값을 승인 기록으로 사용하지 마세요.

```sh
"$q" -IB scripts/bicycle_mac_notary.py verify --archive "$candidate" \
  --sha256 "${SIGNED_SHA:?후보 ZIP 검증값}" --team-id "$TEAM"
```

## 3. 배포 책임자가 Apple 전송을 승인한 경우에만 제출

이 단계의 submit은 정답과 수업 예제가 포함된 후보 ZIP을 Apple에 전송합니다. 시연용 앱과 ZIP은 교수자만 사용합니다. 자료의 외부 제공 조건과 전송 승인 여부를 확인하세요. PROFILE에는 [Apple의 공증 절차](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)에 따라 준비한 키체인 프로필 이름을 사용합니다.

```sh
"$q" -IB scripts/bicycle_mac_notary.py submit --archive "$candidate" \
  --sha256 "$SIGNED_SHA" --team-id "$TEAM" --keychain-profile "${PROFILE:?키체인 프로필}" \
  --submit-to-apple
```

후보 ZIP 옆의 `.zip.notary.json`을 함께 보관합니다. 전송 직후 응답이 중단되면 다시 제출하기 전에 Apple 제출 기록을 확인합니다. ID가 기록되지 않았다면 다음 status에 `--submission-id`와 해당 제출 ID를 추가합니다. 승인 시 Apple 로그의 제출 ID, 상태, ZIP 검증값을 대조합니다.

```sh
"$q" -IB scripts/bicycle_mac_notary.py status --archive "$candidate" \
  --sha256 "$SIGNED_SHA" --team-id "$TEAM" --keychain-profile "$PROFILE"
```

In Progress이면 같은 건의 상태를 나중에 다시 확인합니다. Invalid 또는 Rejected이면 원인을 해결한 다음 새 후보를 만듭니다. Accepted일 때만 아래 명령을 실행합니다.

## 4. 최종 ZIP과 별도 Mac 검사

```sh
final="$release/Autograde-Python-1.10-stapled.zip"
"$q" -IB scripts/bicycle_mac_notary.py finalize --archive "$candidate" \
  --sha256 "$SIGNED_SHA" --team-id "$TEAM" --keychain-profile "$PROFILE" \
  --output "$final" > "$release/final.json"
```

승인 상태를 다시 확인하고 티켓을 붙입니다. 티켓 외에 다른 파일이 바뀌거나 최종 압축본의 티켓·서명·Gatekeeper 검증이 실패하면 출력을 중단합니다. final.json의 sha256은 **새 ZIP**의 지문입니다. submitted_sha256은 Apple에 제출한 후보를 가리킵니다.

별도 Mac에는 최종 ZIP을 준비하고 별도로 받은 검증값을 FINAL_SHA에 지정합니다. 검증 도구가 있는 신뢰한 저장소에서 q, final, TEAM을 해당 Mac의 값으로 설정해 다음을 실행합니다.

```sh
"$q" -IB scripts/bicycle_mac_notary.py verify-final --archive "$final" \
  --sha256 "${FINAL_SHA:?최종 ZIP 검증값}" --team-id "$TEAM"
```

이어서 학교에서 사용하는 방식으로 내려받고 새로 설치합니다. [Apple의 Mac 배포 시험 안내](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution)를 참고해 실제 첫 실행, 기존 설치본에서 갱신, 네트워크가 끊긴 상태의 실행과 [교수자 수업 점검](python-mac-faculty-110.md)을 확인합니다. Gatekeeper 설정을 해제하지 마세요. 앱의 식별자와 안내는 내부 평가용입니다. 공증을 통과해도 구성품 재배포 검토와 기관 현장 시험 결과를 별도로 확인해야 합니다.
