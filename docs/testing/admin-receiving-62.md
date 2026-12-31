# 전산 담당자용 자료 확인 시험 · R10.49.62

빈 장비에 설치할 ZIP 한 개를 받았다면 [신규 설치 파일 확인](classroom-62.md)을 사용하세요.

**서버 갱신과 장비 교체용 여섯 파일을 설치 전에 대조합니다.** 브라우저와 터미널 모두 오프라인에서 작동합니다. 서명 검증은 일회용 시험 키로 확인했습니다. 실제 발행자 키를 사용하거나 서명본을 발급하지 않았습니다.

[담당자 사용 설명서](../operations/admin-receiving-62.md) · [전달 파일 구성](server-source-62.md) · [검증 기록 지문](assets/verify78/SHA256SUMS)

## 현장에서 보이는 결과

![Chrome에서 파일 여섯 개가 일치하며 발행자 서명이 확인되지 않았다는 안내가 표시된 화면](assets/verify78/unsigned-1366-light.png)

[375px 어두운 테마](assets/verify78/unsigned-375-dark.png) · [브라우저 시험 결과](assets/verify78/browser.json)

표시가 **파일 일치 · 서명 미확인**이면 선택한 파일과 검증기 안에 있는 목록만 일치한 상태입니다. 서명 검증을 시도한 후 입력이 불완전하거나 지문이 다르면 실패합니다. 서명 확인까지 통과해도 운영이나 판매 승인으로 취급하지 않습니다.

## 시험 범위

| 환경 | 확인한 내용 |
| --- | --- |
| 오프라인 Chrome 159 | 320~1366px 다섯 너비와 두 테마, 키보드 이동, 검사 중 재선택, 변조·중복·누락과 잘못된 서명 등 오류 조건 15개. 외부 요청과 페이지 오류 0건 |
| [Apple Silicon Mac](assets/verify78/macos.json) | 네트워크 차단 후 서명 확인, 권한이 제한된 새 폴더에 복사, 저장된 서명 자료로 다시 대조 |
| [Ubuntu 24.04 ARM64](assets/verify78/arm64.json) · [Ubuntu 24.04 x86-64](assets/verify78/amd64.json) | CPU별 컨테이너에서 일반 계정으로 같은 시험을 반복. 호스트 경로 연결과 시험 중 통신 없이 확인 |
| [압축을 푼 검증기](assets/verify78/from-zip.json) | 검증기 ZIP의 다섯 파일과 체크섬 대조 후 새 폴더에서 터미널 도구 실행. 미서명 파일 대조 결과로 사본이나 확인서를 만들지 않음 |
| [회귀 시험](assets/verify78/tests.json) | 검증기와 기존 갱신·재구성·빌드 검사 10개 모듈 168건 통과. [통합 검사](assets/verify78/pair.json)에서 전달 파일과 검증기 지문을 다시 대조 |

터미널 시험은 각 환경에서 여섯 파일의 끝 바이트를 하나씩 변경했습니다. 변조 6건과 미서명 복사, 누락·변경된 지문, 다른 목록의 유효한 서명, 원본 내부로 복사, 기존 결과 덮어쓰기 등 12가지 오류를 각각 거부했습니다. 수령 대상의 실제 디스크, 외부 담당자가 관리하는 발행키와 별도 신뢰 경로는 검증 범위 밖입니다.

## 발행 담당자의 준비와 보관

전산 담당자용 자료와 검증기는 별도 폴더에 둡니다. 두 묶음의 `SHA256SUMS`는 서로 다릅니다. 검증기 ZIP에는 수업 서버와 정답을 넣지 않습니다. 별도 배포되는 .61 설치 원본과 [.62 최종 백업 도구](final-backup-62.md#개발팀의-도구-검사)는 이 검증기의 대상에서 제외합니다.

저장소 루트에서 일반 계정으로 실행합니다. `parent`에 전산 담당자용 폴더가 이미 있고, 검증기 출력 폴더는 아직 없는 경우의 예입니다. 검증기 폴더가 있으면 생성 단계를 생략하세요.

```bash
set -eu
umask 077
parent="$(cd .. && pwd -P)"
media="$(cd ../output && pwd -P)"
admin="$parent/Autograde-Admin-R10.49.62"
tool="$parent/Autograde-Verify-R10.49.62"
python3.12 -ISB scripts/build_admin_verifier.py --folder "$admin" --output "$tool"
```

개발팀은 제작 당시 폴더의 ZIP과 풀린 다섯 파일 전체를 대조합니다. 두 번째 명령은 [원본 보관 위치](server-source-62.md#개발팀의-재검사)를 요구합니다. 둘 다 읽기 전용입니다.

```bash
python3.12 -ISB scripts/build_admin_verifier.py --folder "$admin" --output "$tool" --check
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" \
  --check-admin "$admin" "$tool"
```

| 파일 | 내부 기준 SHA-256 |
| --- | --- |
| 검증기 ZIP | `30b2813f4ac3f668ee7112a1ee88c6c07d26321813f85233f6a2d197e089a1fb` |
| VERIFY.html | `66ca3b08a0d9dcf3e7e680524d9025ce548136f85f5d2c4d19fce1fa5dc09c9f` |
| Autograde-Receive.pyz | `b5088c483906362c5ff38c8ab8993177d5ff1e5beacd9e60401f837322da38b3` |
| delivery.json | `8b82f8f632452dfaddd364b5f4d159ab47c0ea9bb95d41ec1b82c9c7cd0c7db3` |

서명 절차가 승인되면 발행 담당자가 `delivery.json`의 원본 바이트와 내부 배포 범위를 별도로 확인합니다. 기존 기관 평가용 OpenSSH 서명 규격은 Ed25519, SHA-512, 용도 `autograde-evaluation-v1@simultech-kr`입니다. 서명은 별도 발행 환경에서 만듭니다. 개인키는 검사기에 입력하지 않습니다. 배포하는 `delivery.json.sig`와 `publisher.pub`는 전달 폴더 밖에 두고, 검증기 지문과 발행자 공개키 지문을 수령자가 독립적으로 확인할 수 있도록 합니다.

## 개발 환경에서 반복하기

`build` 폴더 아래 아직 없는 출력 경로를 사용합니다. Mac 브라우저 환경에 Playwright와 Chrome이 필요합니다. Ubuntu 확인은 로컬 Docker에서 해당 기종의 Ubuntu 24.04 원본 이미지가 필요합니다. 패키지 준비 단계의 빈 컨테이너에서만 APT에 연결합니다. 시험용 개인키는 검증기 실행 전에 폐기합니다.

```bash
python3.12 -IB tests/isolated/check_receipt_verifier.py \
  --folder "$admin" --tool "$tool" --output "$PWD/build/receipt-browser"
for cpu in macos arm64 amd64
do
  python3.12 -ISB tests/isolated/check_admin_verifier.py \
    --tool "$tool" --folder "$admin" --arch "$cpu" --output "$PWD/build/receipt-$cpu.json"
done
```

[정리 기록](assets/verify78/storage.json)은 회귀 시험의 임시 파일과 초기 화면 사본, 재검사에 사용한 임시 파일의 누적 크기를 담고 있습니다. 실제 디스크 여유 공간 증가량과 구분합니다.
