# Python 수업 시연 자료 전달

## 교수자 통합본 받기

**Python 수업을 시연할 때는 교수자용 통합 ZIP을 사용한다.** 교내 서버나 학생 계정 없이 [5분 실습](python-faculty-portal.md#5분-시연)과 [실습실 점검](python-field.md)을 해 볼 수 있다. 전달 폴더 전체를 학생이 접근하는 곳에 올리지 않는다.

| 대상 | 전달할 ZIP | 확인한 후 시작할 파일 |
| --- | --- | --- |
| 교수자 | `instructor/Autograde-Python-Classroom-R10.39.zip` | `START-HERE.html` → **이 PC에서 Python 점검** |
| 학생 | `student/Autograde-Python-Lab.zip` | `Autograde-Python-Lab.html` → 자전거 요금 실습 |

1. **학교에서 별도로 확인한** 통합본용 `verification/VERIFY.html`을 Chrome으로 연다. 화면 상단에 **Python 수업 · R10.39**가 표시된다. 서버로 파일을 보내거나 압축을 풀지 않는다.
2. **현재 시연본에는 실제 배포자 서명이 없다.** 출처를 아는 시연본은 **시연본 파일 대조**를 선택하고 수령 대상과 ZIP을 지정한 뒤 **파일 내용 대조**를 누른다. 파일명·크기·내용이 맞으면 **파일 내용이 일치합니다**가 표시된다. 배포자 서명은 **미확인**으로 남는다.
3. 서명된 평가본을 받았다면 기본 **배포자 서명 확인**을 사용한다. ZIP과 함께 받은 `delivery.json.sig`와 학교에서 별도 경로로 확인한 공개키 지문을 입력한다. **서명과 파일이 일치합니다**가 표시되는지 확인한다. 서명에 실패하면 사용을 멈추고 통합본용 서명을 다시 요청한다. 파일 대조만으로 대신하지 않는다.
4. 출처를 확인한 ZIP을 새 폴더에 모두 풀고 위 표의 파일을 연다. 직접 출제한 과제의 `Autograde-Student-…zip`은 이 두 파일의 목록에 없다. [학생용 문제 미리보기](python-faculty-portal.md#내-과제로-모의-채점하기)로 확인한다.

### 통합본 준비와 서명

배포 담당자는 [통합본 재현](python-field.md#배포-담당자용-재현) 후 같은 터미널에서 다음을 실행한다. `$bundle`은 교수자 통합 ZIP의 경로다. 새 폴더에만 만들며, 학생용 ZIP은 검사한 통합 ZIP에서 꺼내 별도로 대조한다.

```bash
desk="$out/classroom-delivery"
python3.12 -ISB scripts/build_classroom_delivery.py build --instructor "$bundle" --output "$desk"
python3.12 -ISB scripts/build_classroom_delivery.py check "$desk"
```

`check`는 파일 6개를 대조한다. 추가 파일이나 링크가 있어도 중단한다. 서명 파일과 공개키는 폴더 밖에 둔다. 아래 SHA-256은 검토한 소스에서 다시 만들 수 있다. ZIP과 함께 받은 검증 화면이나 지문만으로는 배포자를 확인할 수 없다.

| 통합본 검증 파일 | SHA-256 |
| --- | --- |
| `delivery.json` | `91bd62905286cce532ebadb8ccb83f3a83a6de539c99b2ab65ec5124872db0e6` |
| `VERIFY.html` | `3b2a401f7467c0ad16b3b84f12cb1dd175716cd0469c16d3b8439c87e54c1b4c` |
| `Autograde-Verify.pyz` | `0d340af94327160a0355b52ec3d095f8a877e039443e3ba238f02b365cd9ccc1` |

승인된 발행 담당자는 **서명 전용 장비**의 빈 작업 폴더에 검토한 `delivery.json` 한 개를 복사하고 위 해시를 대조한다. `signing_key`는 담당자가 지정한 Ed25519 키의 경로다. 개인키를 전달 폴더나 수신 PC로 옮기지 않는다.

```bash
ssh-keygen -Y sign -f "$signing_key" -n autograde-evaluation-v1@simultech-kr delivery.json
```

배포 담당자는 받은 서명과 공개키의 경로를 `proof`와 `public_key`에 지정하고, 별도로 확인한 `SHA256:` 지문을 `fingerprint`에 지정한다. 기관 자료실의 기본 시연·서버 설치용 목록은 이 목록과 달라서 학생용 ZIP이 같아도 서명을 공유하지 않는다.

```bash
python3.12 -ISB scripts/build_classroom_delivery.py check-signed "$desk" \
  --signature "$proof" --public-key "$public_key" --fingerprint "$fingerprint"
```

두 ZIP 모두 통과하면 `evaluation_signature_matches_fingerprint`가 `true`다. 이 결과는 해당 지문으로 서명된 평가본과의 일치만 뜻한다. `production_approved`는 계속 `false`다. 교수자와 학생에게는 각자의 ZIP과 서명만 따로 전달하고 학교가 확인한 검증 화면과 지문을 안내한다.

개발 환경에서만 아래 명령으로 임시 키를 사용해 두 화면 너비에서 오프라인 Chrome과 터미널을 시험한다. 인수용으로 쓸 수 있는 서명이나 키를 남기지 않는다.

```bash
python3.12 -IB tests/isolated/check_classroom_signature.py "$desk" --portal "$dir/handoff"
```

## 서버를 함께 전달할 때

**R10.41 기관용 자료실**은 Apple Silicon Mac 서버를 함께 시험할 때 사용한다. 학생과 교수자에게는 해당 ZIP 하나만 전달한다. 기관 담당자가 `START.html`에서 대상별 파일을 선택하고 별도 경로로 확인한 `verification/VERIFY.html`에서 대조한다. [설치와 갱신 절차](python-mac-draft-install.md)를 따른다.

| 대상 | 자료실의 파일 |
| --- | --- |
| 교수자 | `instructor/Autograde-Python-Classroom-R10.39.zip` |
| 학생 | `student/Autograde-Python-Lab.zip` |
| 전산 담당자 | `institution/Autograde-Portal-R10.41-macos-arm64.zip` |

교수자 ZIP의 60명 성적표는 R10.39 모의 시험 기록이다. R10.41 시험은 별도 `web-class-60.html`을 사용한다. 교수자 ZIP에는 정답이 들어 있다. 서버 설치 전 학생에게는 공개용 연습 ZIP만 전달한다.

[한 파일로 바로 실습하기](python-faculty-portal.md#한-파일로-바로-실습하기)에 쓰는 별도 체험용 HTML은 이 자료실 밖에 보관한다. 검증하는 자료실에 파일을 추가하지 않는다.

**기관용 3종의 대조 기준**은 아래와 같다. 같은 학생용 파일을 쓰더라도 위의 2종 세트와 기관용 3종은 검증 도구와 서명을 서로 교체할 수 없다. 이 평가판에는 배포자 서명이 없다.

| 파일 | SHA-256 |
| --- | --- |
| `delivery.json` | `756fd37d83e521e4e4483d5fe673c169c7d6dae8aa55269dffa919f69e5298b4` |
| `VERIFY.html` | `62e83e503a0f5fcb86494eab597039425217baaaca1039f6bd22f609178214a8` |
| `Autograde-Verify.pyz` | `1ca0210a6b55fd96d045ae6e66450de116f08fb61a05547a1676e8924db52912` |

## R10.39 교수자 시연 자료

**서버 설치를 함께 검토할 때**는 아래 기관 자료실의 기본 시연본 `Autograde-Python-Demo-R10.39.zip`을 사용한다. 새 폴더에 모두 풀고 `START-HERE.html`을 Chrome에서 연다. **내 수업 과제 만들기**에서 덧셈 예제의 모의 채점을 실행한 다음 **정산 파일 대조하기**에서 같은 학생의 최신 제출 60점과 공개 최고점 100점을 비교한다. 이 시연에는 기관 서버나 실제 학생 정보가 필요 없다.

**실제 수업을 준비하려면** 전산 담당자에게 [Apple Silicon Mac 신규 설치와 단계별 갱신](python-mac-draft-install.md) 안내와 [Mac R10.39·Ubuntu R10.35 설치본 대조](python-package-review.md)용 검토 ZIP을 함께 전달한다. 교수자가 수업 시연과 실습실 점검을 함께 할 경우 [교수자 현장 실습 ZIP](python-field.md) 한 개로 진행한다. 이 ZIP은 수신자 검증 화면에서 선택하는 기본 시연 ZIP과 파일 구성이 다르다. 검토 ZIP과 실습실 점검 도구는 모두 자료실 폴더 밖에 둔다.

교수자 개인의 `.agdraft` 작업본이나 포털 등록용 ZIP을 전달 폴더에 추가하지 않는다. [세 파일의 차이](python-faculty-portal.md#작업본-저장과-복원)를 확인한다.

담당자 PC의 `handoff/START.html`에서 받는 사람을 선택한다. **자료실 전체는 교수자 전용**이다. 학생용 ZIP에는 공개 연습 화면 한 개만 들어 있다. [3분 시연과 5분 직접 실습](python-faculty-portal.md)을 먼저 열어 본다.

| 수신자 | 전달할 파일 | 시작하기 |
| --- | --- | --- |
| 교수자 · Mac 서버 시연 | `instructor/Autograde-Python-Demo-R10.39.zip` | `START-HERE.html`에서 **포털 수업 3분 둘러보기** 또는 **5분 실습** 선택. 비공개 채점 자료 포함 |
| 학생 | `student/Autograde-Python-Lab.zip` | 압축을 풀고 `Autograde-Python-Lab.html`에서 예제 실행. 다른 과제는 교수자가 공개한 포털 링크로 이동 |
| 전산 담당자 · Apple Silicon Mac | `institution/Autograde-Portal-R10.39-macos-arm64.zip` | 압축을 풀고 `START.html`에서 신규 설치 또는 R10.38에서 갱신을 선택. 이전 버전은 한 단계씩 갱신 |
| 전산 담당자 · Ubuntu 24.04 LTS ARM64 | `institution/Autograde-Portal-R10.35-ubuntu-arm64.zip` | [설치·모의 수업 점검](python-ubuntu-evaluation.md)을 읽고 서버의 `uname -m` 출력이 `aarch64`인지 확인 |
| 전산 담당자 · Ubuntu 24.04 LTS x86-64 | `institution/Autograde-Portal-R10.35-ubuntu-amd64.zip` | [서버 준비 점검](python-ubuntu-amd64.md)을 읽고 서버의 `uname -m` 출력이 `x86_64`인지 확인 |

자료실 하나에는 시험 서버용 ZIP 하나만 넣는다. **Mac R10.39는 교수자 R10.39**, 이전 Mac R10.38은 교수자 R10.38과 짝지어 사용한다. Ubuntu R10.35 서버의 권장 조합은 교수자 R10.35.2다. 수신자 검증 화면과 전달 명세가 달라지므로 기존 폴더의 ZIP만 바꾸거나 다른 자료실의 서명을 재사용하지 않는다.

교수자 R10.39의 `Autograde-Semester-Check.html`은 모의 분반과 선택한 파일 간의 일치를 확인한다. 실제 Mac R10.39 포털에서 **과제·평가 → 학기 과제 정산**을 열면 같은 줄에서 점수 CSV, 제출물 ZIP과 해당 원본의 검증값을 담은 대조 도구를 받을 수 있다. [정산 파일 대조 절차](python-semester-check.md)를 따른다. Ubuntu R10.35와 이전 Mac R10.38에는 이 다운로드 버튼이 없다.

### Mac R10.39 자료실 확인

자료실을 만드는 컴퓨터와 설치 서버가 다를 수 있다. Ubuntu 서버에서 확인한 값을 `build`, `check`, `check-signed` 명령에 `--server-uname x86_64` 또는 `--server-uname aarch64`로 전달하면 서버용 ZIP이 맞지 않을 때 중단한다. Apple Silicon Mac은 `--server-uname arm64`로 확인한다.

저장소 루트에서 검토한 ZIP 두 개로 새 자료실을 만든다. 출력 폴더는 미리 만들지 않는다. 이미 만들어진 자료실을 검사할 때는 마지막 줄의 경로만 해당 폴더로 바꿔 실행한다.

```sh
base=build/python-class-demo/python-institution-r1039
python3.12 -ISB scripts/build_portal_delivery.py build --server-uname arm64 \
  --instructor "$base/Autograde-Python-Demo-R10.39.zip" \
  --institution "$base/Autograde-Portal-R10.39-macos-arm64.zip" \
  --output "$base/handoff-new"
python3.12 -ISB scripts/build_portal_delivery.py check "$base/handoff-new" --server-uname arm64
```

`check` 결과에 `release`가 `R10.39`, `files`가 34인지 확인한다. 시험 자료실의 `publisher_signed`와 `production_approved`는 모두 `false`다. 오프라인 Chrome에서 수신자별 ZIP 3개를 내려받아 대조했고 같은 크기로 내용을 바꾼 파일 3개를 거부했다. 서명 기능은 임시 키로 시험했다. 실제 발행자 확인과 기관 인수는 별도 절차다.

아래 SHA-256은 Mac R10.39 자료실의 전달 파일과 명세에 적용한다.

```text
87acc332015485c058c44e7fa26310ff2551fcace6f25d2947973454598f6f6c  student/Autograde-Python-Lab.zip
cfac0edd9413429810f3d3dfd549b0d0fc2d585ccd3ecc9890c4aa726f70f5a8  instructor/Autograde-Python-Demo-R10.39.zip
493c71f4ae28c233687c18715b4860ad05f700fa406da56e7a4a31482ed79115  institution/Autograde-Portal-R10.39-macos-arm64.zip
1b009250eda66bb5684025fce450985e804048251c79bb1ccea169bfa46a7232  verification/delivery.json
```

### Ubuntu R10.35와 이전 자료실

Mac R10.38에서는 R10.37에서 한 단계 갱신한 뒤 교수자 R10.38을 사용한다. Mac R10.37, R10.36, R10.35는 교수자 R10.35.2 조합을 유지한다. 기본 학생 파일은 R10.34.1과 동일한 자전거 실습이다. 교수자가 직접 만든 문제는 모의 채점을 통과한 뒤 편집기에서 학생용 연습 ZIP을 따로 내려받는다.

아래는 Ubuntu x86-64용 예시다. Ubuntu ARM64인 경우 `--server-uname` 두 곳을 `aarch64`로 바꾼 뒤 `--institution`에 검토한 `Autograde-Portal-R10.35-ubuntu-arm64.zip` 경로를 지정하고 새 출력 폴더를 사용한다.

```sh
base=build/python-class-demo/python-faculty-drafts
python3.12 -ISB scripts/build_portal_delivery.py build --server-uname x86_64 \
  --instructor "$base/Autograde-Python-Demo-R10.35.2.zip" \
  --institution "$base/handoff/institution/Autograde-Portal-R10.35-ubuntu-amd64.zip" \
  --output "$base/handoff-new"
python3.12 -ISB scripts/build_portal_delivery.py check "$base/handoff-new" --server-uname x86_64
```

[기관용 시험 결과와 인수 조건](commercial-readiness.md#r1035-python-교수자-시연)을 확인한다. 아래 R10.34 예시의 설치 파일과 혼용하지 않는다.

## 기존 R10.34 조합

## 교수자 시연과 배포

담당자 PC에서 `handoff/START.html`을 Chrome으로 연다. 오른쪽 위의 **교수자 시연 시작**으로 자전거 대여료 문제를 연다. 30분과 31분을 비교하고 60점 → 100점 → 60점으로 답안을 바꾸면 마지막 점수와 이전 최고점의 차이를 볼 수 있다. [시연 순서와 실제 제출](../testing/python-browser-practice.md)도 참고한다.

**폴더 전체를 학생에게 보내지 않는다.** 시연용 HTML과 교수자용·기관용 ZIP에 정답 또는 비공개 채점 자료가 있다. 배포 담당자 화면은 파일 선택을 돕는다. 디렉터리 자체에 대한 접근 제어 기능은 없다. 학생에게 제공하는 공유 폴더에는 학생용 ZIP만 복사한다.

| 받는 사람 | 전달 폴더의 파일 | 압축을 푼 뒤 |
| --- | --- | --- |
| 학생 | `student/Autograde-Python-Lab.zip` | `Autograde-Python-Lab.html`에서 예제 3개를 실행하고 main.py 저장 |
| 교수자 | `instructor/Autograde-Python-Demo-R10.34.zip` | `START-HERE.html`로 예제와 공식 점수의 차이, 재제출과 학기 정산 시연 |
| 전산 담당자 | `institution/Autograde-Portal-R10.34-macos-arm64-review2.zip` | 최상위 폴더의 `START.html`에서 Apple Silicon Mac 시험 설치, Linux arm64 채점기, 구성 요소와 출처 확인 |

1. 처음에는 학생용 파일이 선택된다. 교수자용은 정답을 포함한다는 안내 확인 후에만 다운로드가 가능하다. 받는 사람을 바꾸면 직전 확인과 파일 대조 결과가 초기화된다.
2. **전달할 ZIP 선택**에서 실제 전송할 파일을 고른다. 브라우저에서 파일명, 크기와 SHA-256을 검사한다. 서버로 전송하지 않는다. 브라우저가 중복 다운로드로 파일명에 (1)을 붙이면 빈 폴더에 원래 이름으로 저장하고 다시 확인한다.
3. **수신자용 검증 화면 열기**는 해당 수신자 유형을 유지한다. 서명 파일과 별도로 확인한 발행자 공개키 지문이 있어야 서명 검사가 가능하다. 시연본에는 실제 발행자 서명이 없다. 내부 파일 일치, 서명 검증, 운영 승인 세 결과를 구분한다.

## 기관용 출처 확인

전산 담당자가 **출처 대조 5건 보기**를 누르면 npm 안에서 독립적인 직접 고지 파일을 찾지 못한 항목만 표시한다. 항목별로 비교 방법, 원본 주소와 해시, 남은 확인 사항을 확인한다. 직접 고지 여부는 그대로 유지한다.

| 확인 항목 | 대조한 자료와 한계 |
| --- | --- |
| @next/env, @next/swc-darwin-arm64 16.4.6 | 두 패키지와 next의 빌드 출처 서명을 대조했다. [같은 커밋의 저장소 고지](https://raw.githubusercontent.com/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/license.md)가 next 안의 원문과 일치한다. 네이티브 구성 요소와 내장 모듈 검토가 남는다. |
| @img/sharp-libvips-darwin-arm64 1.3.4 | 빌드 출처 서명을 확인했다. [해당 커밋의 구성 요소 고지](https://raw.githubusercontent.com/lovell/sharp-libvips/ebb95f8add54eee8bed840e3fb587e4cbec857d7/THIRD-PARTY-NOTICES.md) 본문과 구성 버전 28개를 배포 파일에 대조했다. libvips 8.18.7, libnsgif와 GNU 참조 문서를 따로 표시한다. |
| saxes 6.0.0 | npm이 기록한 소스 커밋의 [LICENSE](https://raw.githubusercontent.com/lddubeau/saxes/211fa0ebec9b628affc09219199639887174bfc3/LICENSE)와 AUTHORS를 수록했다. README와 패키지 명세를 비교했다. 빌드 서명은 확인하지 않았다. |
| client-only 0.0.1 | next 안의 사본 3개와 정확히 일치한다. 원본 저장소와 저작권 고지를 확인하기 전까지 사본을 근거로 저작권자를 추정하지 않는다. |

**내부 검토 결과** · 기관용 ZIP을 다시 만들 때 기존 447개 파일 중 안내 화면, 검토 JSON, 체크섬 목록만 갱신했다. 나머지 444개 파일과 설치 프로그램, 검사 도구, 채점기는 그대로다. 비교 자료 14개를 추가했다. 구성 271건과 고지·보완 파일 445개가 연결된다. R10.33에서 고정한 공개 자료와 검증 기록을 다시 사용했다. npm 잠금 파일과 브라우저 실습 ZIP의 해시는 이전 버전과 같다.

**버전 일치 확인** · R10.33과 R10.34의 기존 전달 폴더를 각각 확인할 수 있다. 교수자와 전산 담당자용 ZIP의 버전이 다르면 전달 폴더를 만들 수 없다. 두 버전의 학생용 연습 ZIP은 같다.

## 담당자용 자료 만들기

저장소 루트에서 실행한다. 아래는 macOS 기준이다. Python 3.12 표준 라이브러리만으로 두 ZIP에서 전달 폴더를 만든다. 이미 검토된 원본을 사용하며 이전 폴더를 덮어쓰지 않는다. 학생 ZIP은 교수자용 ZIP에 포함된 파일을 별도 해시로 검사한 뒤 분리한다.

```bash
set -eu
base="$PWD/build/python-class-demo"
demo="$base/python-class-r1034/Autograde-Python-Demo-R10.34.zip"
it="$base/python-class-r1034/handoff/institution/Autograde-Portal-R10.34-macos-arm64-review2.zip"
work="$(mktemp -d "$PWD/build/portal-review.XXXXXXXX")"
python3.12 -ISB scripts/build_portal_delivery.py build \
  --instructor "$demo" --institution "$it" --output "$work/handoff"
python3.12 -ISB scripts/build_portal_delivery.py check "$work/handoff"
```

검사 대상 27개 파일 중 하나라도 바뀌거나 불필요한 파일이 추가되면 검사는 중단된다. Finder가 생성한 숨김 파일도 확인 대상이다. 별도의 서명 파일과 실습 결과는 전달 폴더 바깥에 둔다.

### 서명 확인

검토와 발행자 승인을 마치면 발행자의 관리 환경에서 `verification/delivery.json`에 대한 Ed25519 분리 서명을 준비한다. 평가판 서명 용도는 `autograde-evaluation-v1@simultech-kr`이다. 이 도구는 개인키를 요구하지 않는다. 공개키 지문은 배포 파일과 별도의 신뢰 가능한 경로에서 확인해야 한다.

```bash
python3.12 -ISB scripts/build_portal_delivery.py check-signed "$work/handoff" \
  --signature "$proofs/delivery.json.sig" --public-key "$proofs/issuer.pub" \
  --fingerprint "$confirmed_fingerprint"
```

`proofs`는 서명과 공개키가 있는 별도 경로다. `confirmed_fingerprint`는 별도 확인한 SHA256 지문이다. 평가판 서명과 세 파일을 모두 확인해도 운영 승인은 자동으로 바뀌지 않는다. 권한 있는 발행자 서명이 없는 상태에서 임시 시험 키를 배포용으로 사용하지 않는다.

### 출처 자료 재현

자료를 갱신할 때만 필요하다. curl, Node.js, npm에 포함된 Sigstore 4, R10.34 빌드 당시 내려받은 패키지가 있는 npm 캐시, 최초 검토 ZIP이 필요하다. 검증 호스트에서 공용 저장소와 신뢰 메타데이터 서비스에 접속한다. 개인키와 운영 계정은 사용하지 않는다.

```bash
prior="$base/python-class-r1034/Autograde-Portal-R10.34-macos-arm64.zip"
lib="$(npm root -g)/npm/node_modules/sigstore"
python3.12 -ISB scripts/portal_origins.py fetch --cache "$work/refs"
node scripts/verify_portal_origins.cjs "$lib" "$work/refs" "$work/tuf" --self-test > "$work/result.json"
python3.12 -ISB scripts/portal_origins.py build \
  --original "$prior" --cache "$work/refs" --verification "$work/result.json" \
  --npm-cache "$(npm config get cache)" --output "$work/$(basename "$it")"
cmp "$it" "$work/$(basename "$it")"
```

검증 호스트에서는 `lib`에 설치된 npm의 Sigstore 4 디렉터리를 지정한다. 네트워크에서 받은 원문은 [고정 목록](../../scripts/portal_origins.lock.json)과 비교한다. 등록 정보가 수정되거나 고정 해시가 다를 때는 근거를 다시 검토한 뒤 새 버전으로 발행한다. 임의로 새 체크섬으로 덮어쓰면 안 된다.

### 내부 재현 시험

Playwright와 Chrome이 설치된 시험용 Python으로 실행한다. 서명 시험은 실행 후 제거되는 테스트용 임시 키를 사용한다.

```bash
mkdir "$work/screens"
python3.12 -IB tests/isolated/check_portal_delivery.py "$work/handoff" "$work/screens"
python3.12 -IB tests/isolated/check_portal_delivery_signature.py "$work/handoff"
```

Chrome에서 세 파일을 실제로 내려받아 해시를 확인했다. 같은 이름과 크기의 변조본을 모두 거절했고 320·375·768·1366px 화면을 확인했다. 서명 검증은 수령자별 CLI 8건, 전체 파일 대조 4건, 오프라인 Chrome 18건을 통과했다. 실사용 기관의 서명과 현장 인수는 미완료다.

### 검토된 파일의 SHA-256

```text
b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f  Autograde-Python-Lab.zip
08cf6f2331e18160a0e202e2432d21f1fabddec94636feaf82467d7e3855f3ee  Autograde-Python-Demo-R10.34.zip
2a56676a238df96505762f6fdf919475efd95ea2321e2c144932b2dc000ca2b1  Autograde-Portal-R10.34-macos-arm64-review2.zip
01e726fc3d395c61b64e80f07fb15aac77876cdc6387dfafd537146ddac569fa  delivery.json
c1871c119f25f3e55b023be0ded0f545b9c084017276bf450d5ae1aed4282e05  VERIFY.html
a496a759f92e9a51b92b28f559fed4267690601e2bb0a34a3a3297e2db116f88  Autograde-Verify.pyz
```
