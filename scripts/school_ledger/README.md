# Autograde 학교용 설치 전 발급 확인

학교 전산 담당자가 새 설치를 준비할 때 사용합니다. 이 절차에서는 서버를 설치하거나 실행하지 않습니다. 공급사가 발급을 취소했거나 새 번호로 교체했다면 준비를 중단합니다.

## 1. 자료를 확인합니다

Apple Silicon Mac 또는 Ubuntu 24.04 ARM64·AMD64에서 일반 계정, Python 3.12 전체 패키지와 OpenSSH가 필요합니다. 이번 상태 확인과 준비 시험은 Apple Silicon 표준판에서 진행했습니다. 기관 평가용입니다.

- 별도 연락 경로에서 확인한 **ZIP의 SHA-256**과 받은 파일을 대조한 후 빈 로컬 폴더에 풉니다. 폴더 안에 `tool/School-Status.pyz`가 있어야 합니다. 같은 매체의 지문만 신뢰하지 마세요.
- 그 옆 `shipment`에는 공급사가 전달한 `order`와 `support` 두 폴더만 둡니다. 동기화 폴더나 링크는 피하세요. 발급 확인 파일은 `shipment` 밖에 보관합니다.
- Bash에서 작업 폴더로 이동하고 아래 세 단계를 같은 터미널에서 진행합니다. 오류가 나면 멈추고 안내에 따라 확인하세요.

```bash
set -eu
umask 077
cd "$(pwd -P)"
tool="$PWD/tool/School-Status.pyz"
read -r -p '별도로 확인한 School-Status.pyz SHA-256 > ' pin
test "$(python3.12 -ISB -c 'import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$tool")" = "$pin"
read -r -p '기관 코드 (ORG- 포함) > ' org
read -r -p '발급 번호 (ORD- 포함) > ' number
read -r -p '공급사 공개키 지문 (SHA256: 포함) > ' fingerprint
read -r -p '설치판 (standard 또는 google) > ' edition
read -r -p '기종 (macos-arm64, ubuntu-arm64, ubuntu-amd64) > ' target
args=(--shipment "$PWD/shipment" --expect "$edition" --target "$target"
      --institution "$org" --order-id "$number" --fingerprint "$fingerprint")
```

## 2. 학교에서 확인을 요청합니다

```bash
ticket="$(mktemp -d "$PWD/request-XXXXXXXX")"
echo "$ticket"
python3.12 -ISB "$tool" request "${args[@]}" --request "$ticket/request.json"
```

서명 세 개와 파일 11개가 확인되면 `request.json`이 생깁니다. 이 파일은 발급 명세 지문, 요청 시각, 임의의 확인값과 형식 번호를 담고 있습니다. **학교가 만든 원본을 유지하고 복사본만 공급사로 보내세요.** 수령 폴더나 학교의 로그인 정보는 보내지 않습니다.

## 3. 응답을 확인하고 새 폴더에 준비합니다

공급사가 돌려준 `response.json`과 `response.json.sig`를 위에 표시된 요청 폴더에 넣습니다. 요청 원본은 교체하지 마세요.

```bash
proof=(--request "$ticket/request.json" --response "$ticket/response.json"
       --signature "$ticket/response.json.sig")
python3.12 -ISB "$tool" check "${args[@]}" "${proof[@]}"
python3.12 -ISB "$tool" prepare "${args[@]}" "${proof[@]}" --output "$ticket/verified"
```

성공하면 `verified/status.json`에서 응답 시각(UTC)을 확인하고 `verified/classroom/START.html`을 엽니다. 확인한 시각은 응답을 작성한 시각입니다. 요청 후 24시간이 지났거나 응답 뒤에 발급 내역이 바뀌었을 가능성이 있으면 2단계부터 다시 진행하세요. 두 장비의 시각도 확인하세요.

- **취소·교체**가 표시되면 이전 자료를 설치하지 마세요. 공급사에 새 번호와 자료를 요청하세요.
- **요청 불일치·서명 오류**가 나면 같은 요청에 대한 응답·서명 쌍인지, 별도로 확인한 지문이 맞는지 대조하세요.
- **경로 오류**라면 기존 준비 폴더를 유지하고 새 경로를 사용하세요. 이 도구는 오프라인 확인 이후의 변경을 계속 감시하지 않으며 기존 설치를 중지하지 않습니다.
