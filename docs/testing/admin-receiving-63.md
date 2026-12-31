# .63 기관 배포 ZIP 대조 결과

[전산 담당자 사용법](../operations/admin-receiving-63.md) · [시험 기록 지문](assets/lookup89/SHA256SUMS) · [서버 갱신·복원 시험](lookup-recovery-63.md)

**Mac과 Ubuntu 24.04에서 수업 서버 ZIP을 열기 전에 검사했습니다.** 전산 담당자에게 개발 저장소가 없어도 됩니다. 전달받은 작업에 필요한 ZIP만 각자 보관된 경로에서 고릅니다. 실제 학생 백업과 수업 데이터는 입력하지 않습니다.

| 작업 | 필요한 ZIP | 서명 및 실물 파일 대조 |
| --- | --- | --- |
| 기존 .62 서버 갱신 | 갱신 1개 | .63 갱신 ZIP |
| 중지된 원본과 대조해 복원 | 갱신·교체와 .62 설치본 1개 | Ubuntu 표준 Classroom 및 Mac Google 연동판 Compact |
| 장비 반납 전 최종 백업 준비 | 위 세 파일과 최종 백업 도구 | 브라우저에서 두 로그인 방식 × 세 대상의 Compact 전부와 Ubuntu 표준 Classroom |

검증기 ZIP `Autograde-Verify-R10.49.63.zip`은 139,988바이트입니다. 내부 검토용 SHA-256은 `637a9976c34d090d14de8355ac4592a7e47284678c0effcef94db89ed4738f82`입니다. [개별 파일 지문](assets/lookup89/tool.json)을 함께 보관합니다. 운영 배포나 외부 제공 전에는 최종 소스를 확정하고 별도 신뢰 경로로 발행자와 서명 자료를 확인해야 합니다.

## 화면에서 확인한 내용

![선택한 갱신 ZIP의 내용이 일치하지만 발행자 서명은 확인되지 않은 결과](assets/lookup89/verify-1366-light.png)

[375px 어두운 테마](assets/lookup89/verify-375-dark.png) · [Chrome 시험 기록](assets/lookup89/browser.json)

- Chrome에서 인터넷 연결을 차단하고 320·375·768·1024·1366px 및 밝은·어두운 화면으로 검사했습니다. 외부 요청과 페이지 오류는 없었습니다.
- 파일이 틀리면 해당 행에서 입력으로 돌아갈 수 있습니다. 같은 크기의 변경본, 일부만 전송된 파일, 이름 오류와 누락을 구분했습니다. 잘못된 파일만 다시 고쳐 검사를 마쳤습니다.
- 장비나 계정 방식을 바꾸면 이전 설치 원본을 비우고 판정을 취소합니다. 읽는 도중 초기화하거나 화면을 다시 열었을 때도 이전 성공 표시가 남지 않았습니다.
- 다른 판의 배포 목록에 대한 서명과 잘못된 공개키 지문을 거부했습니다. 서명 확인을 시작한 뒤 지문을 지워도 파일 대조 성공으로 바뀌지 않았습니다. **시험용 임시 키**로 정상 서명 경로를 확인했습니다. 발행자의 실제 키는 사용하지 않았습니다.

브라우저에서는 전체 파일 크기와 8MiB 단위의 순서별 SHA-256을 대조합니다. 파일 시스템 경로나 링크 상태와 파일 전체 지문을 대조하려면 터미널 검증기를 사용합니다.

## 터미널과 호환성

| 실행 환경 | 독립 프로세스 검사 | 비고 |
| --- | ---: | --- |
| [Apple Silicon Mac](assets/lookup89/macos.json) | 54/54 | 네트워크 차단, Python 3.12.7 |
| [Ubuntu ARM64](assets/lookup89/arm64.json) | 54/54 | 네트워크·호스트 마운트 없는 컨테이너, Python 3.12.3 |
| [Ubuntu x86-64](assets/lookup89/amd64.json) | 54/54 | Apple Silicon에서 실행한 타 아키텍처 컨테이너, Python 3.12.3 |

세 환경에서 같은 54건을 실행했습니다. 서명 성공 5건, 파일만 대조한 6건과 오류 조건 43건입니다. 다른 판·장비 선택, 중복 옵션, 링크, 서명과 공개키 불일치, 변경 파일, 진단에 불필요한 인수 노출을 검사했습니다. [빌드·목록·기존 판 호환 단위 시험](assets/lookup89/contracts.json) 53건은 별도입니다.

x86-64 첫 실행에서는 마지막 작업 폴더 대조가 실패했습니다. 새 작업 폴더에서 Python만 기동해도 `.cache`가 생기는 것을 확인했습니다. 이후 시험은 이 단계를 따로 기록하고 기존 파일의 속성이 보존됐는지 확인합니다. 그 상태에서 개별 명령이 끝날 때마다 파일 목록과 원본 속성을 대조했습니다. 세 환경 모두 동일한 실행 파일로 재검사를 마쳤습니다.

**수업 서버의 x86-64 갱신은 별도 검증 대상입니다.** 첫 가상 머신 시험의 표준판에서 .62 제출 2건과 백업을 확인했지만 .63 갱신 적용 단계에서 중단됐습니다. [실패 증거](assets/lookup89/vm-incomplete.json)에 따라 해당 실행의 갱신과 복귀는 미통과로 기록했습니다. 검증기가 ZIP을 확인했다는 이유로 기관 운영을 승인하지 않습니다. [표준판 재시험](lookup-recovery-63.md#ubuntu-x86-64-표준판-재시험)은 전환과 재제출, 복귀까지 통과했습니다.

## 재현하기

개발팀의 격리된 시험 장비에서만 실행합니다. .62 표준 Ubuntu x86-64 원본과 .62 두 판의 재구성 원본, .63 세 ZIP을 준비합니다. Chrome과 Playwright가 있는 Python 3.12 시험 환경을 사용합니다. `--check`는 기존 검증기 폴더를 읽습니다. 새 검증기를 만들 때만 `--check`를 빼고 새 경로를 지정합니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Verify-R10.49.63"
run="$(mktemp -d "$PWD/build/verify63.XXXXXX")"
py="$PWD/.cache/asgi-acceptance/bin/python"
"$py" -ISB scripts/build_lookup_verifier.py --media "$media" --output "$tool" --check
"$py" -IB tests/isolated/check_lookup_verifier.py --media "$media" --tool "$tool" --output "$run/browser"
```

다음 명령은 Mac의 네트워크 차단 프로세스와 로컬 Docker의 Ubuntu 두 환경에서 실행합니다. Ubuntu 기본 이미지가 준비돼 있어야 합니다. 빈 준비 환경에서만 패키지 설치에 네트워크를 씁니다. 검증기는 외부 통신과 호스트 폴더 연결 없이 동작하고, 해당 시험에서 만든 준비 이미지와 컨테이너만 정리합니다.

```sh
for platform in macos arm64 amd64
do
  "$py" -ISB tests/isolated/check_lookup_platforms.py --media "$media" --tool "$tool" --platform "$platform" --output "$run/$platform.json"
done
```

[검증기와 시험 코드 지문](assets/lookup89/sources.json) · [임시 사본 정리](assets/lookup89/storage.json)

검사와 중간 포장 과정에서 정리한 누적 파일 크기는 1,804,962,550바이트입니다. 컨테이너 전송량과 서버 시험용 가상 머신은 제외했습니다. 마지막 중복본 정리 구간에서 측정한 디스크 여유 공간 증가량은 1,048,576바이트입니다.

최종 배포 폴더에서 [검증기를 다시 실행](assets/lookup89-repeat/browser.json)했습니다. ZIP과 내부 파일 지문, 화면 두 장과 브라우저의 판정이 일치했고 터미널 54건도 다시 통과했습니다. 같은 검사를 중복 집계하지 않았습니다. 이번 재검사에서 802,662,503바이트를 추가 정리해 [누적 정리량](assets/lookup89-repeat/storage.json)은 2,607,625,053바이트입니다. [재검사 기록 지문](assets/lookup89-repeat/SHA256SUMS)도 함께 남겼습니다.
