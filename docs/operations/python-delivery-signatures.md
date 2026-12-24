# Python 수업 자료와 설치본을 열기 전 서명 확인

R10.33의 브라우저 수업은 [수령자별 세 파일의 대조와 서명 확인](python-portal-delivery.md)을 사용한다. 다른 버전의 목록과 서명은 섞지 않는다.

[R10.26 통합 자료실](../testing/python-course-room.md#배포본-구분)에는 교수자용 6개, 학생용 12개, 기관용 3개가 있다. [브라우저 강의실](../testing/python-portable-classroom.md#파일-식별)의 별도 목록은 13개다. 두 목록의 서명은 서로 바꿔 쓸 수 없다. 새로 작성한 ZIP은 고정 목록에 포함되지 않는다. 발행자 서명과 공증이 남아 있다.

## R10.23 교수자 자료실

[자료실 사용과 검증 절차](python-term-delivery.md)를 먼저 확인한다. 아래는 2026년 12월 16일 내부 시험의 SHA-256이다. 임시 키를 사용한 검증 시연만 마쳤다. 발행자 서명과 Apple 공증은 남아 있다.

| 확인 대상 | SHA-256 |
| --- | --- |
| 전달 목록 `verification/delivery.json` | `bfc9280a8f987d31e9b3e155d39347be1afda3f827fe76be6a456686f64668a7` |
| 교수자 오프라인 ZIP R10.22 | `434bcfe444db45e3343a0875dd2cda830bc69181598a4329498632ea06d55f57` |
| 교수자 10회 ZIP | `81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6` |
| Mac 앱에 포함한 수업 서버 ZIP | `5c2bd80cff51e23578d93063ae015392d9889c2e6031a913b1984afebb883425` |
| Apple Silicon Mac 앱 ZIP R10.23 | `0fb08d978218e0131dad85e1980b340b5fcfe02b069374d506f902d15ec86cef` |
| Mac 앱 고지 ZIP | `43ace579e92c88b5eb60e3927c1243d8705ab6c23fbbee29d4d489ac3296f73b` |
| 기관 설치 점검 ZIP | `f87a4eb084b0bd2ba2e9fc9496299b240ec0678311d3227c8d1dbd38d01d1c7e` |
| 기관 서버 설치본 tar.gz | `f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99` |
| 서버와 Mac 앱의 공통 wheel | `691f99d33c00f8ccb6c98fb07f7bba6ee3a001f882e9fd56398725da566c2cc1` |
| 설치 점검 ZIP 안의 `Autograde-Inspect.pyz` | `ff54cec407c7e35fee77fc91ef3b0ae0b8c67d95ec8fc2977be01aef4fb24a3c` |

발행 전 Mac 앱의 외부 고지 연결 1,418건과 원문 파일 682개를 대조했다. 우선 검토 26건과 소속을 확정하지 못한 경로 10건을 검토 담당자와 확인한다. 이 대조 결과만으로 재배포 권한을 판정하지 않는다.

## R10.22 학기 실습 일괄 검증

2026년 12월 16일 시험한 내부 검토용 파일이다. [교수자 시연 절차](python-semester.md#기본-실습-일괄-검증)와 [기관 설치 점검](../testing/python-institution-install.md#r1022-기본-실습과-설치-점검)을 구분한다. Mac 앱과 기관 설치본은 동일한 Python 서버 wheel을 사용한다.

| 검토 대상 | SHA-256 |
| --- | --- |
| 교수자 전용 `Autograde-Python-Professor-R10.22.zip` | `434bcfe444db45e3343a0875dd2cda830bc69181598a4329498632ea06d55f57` |
| 교수자용 `시연-시작.html` | `ec41bfe63b970f15c1c3ee5b6220a3b276605d99b63297fd1c3dcfde33518bf7` |
| 학생용 `Autograde-Python-02-signal.zip` | `ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e` |
| 전산 담당자용 `Autograde-Installation-Review-R10.22.zip` | `e653c144a0658f6affa3d3cacbf0780291b841f0354590ef43457192e6ae4e35` |
| Apple Silicon용 `Autograde-Class-Mac-arm64.zip` | `83a5c18567efb5d3257812f545e481d413967884d7a92ae77d231c3d543d7752` |
| Mac 시연 안내 `START.html` | `0241e0882cde0ae13bebdd3d31fbd7ac76f78b1a207b154d49174ac9ebdff45e` |
| 앱 안의 `Autograde-Python-Class.zip` | `23d66ecc59e51f8dc4e06b054ddd9ddb28bb381a8117f8b1a49c01f57f9e1f03` |
| `Autograde-Institution-Python.tar.gz` | `23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70` |
| `school_autograde-0.1.0-py3-none-any.whl` | `ccd48460d6b0181a5d613e8ff583c68f799e24f86038bf60ea719e68ad776695` |
| 오프라인 대조 도구 `Autograde-Inspect-R10.22.pyz` | `055765eddf4a018a333935c69ad1800c1c7f5fda344482dfbbf9dba200dca07f` |

Mac 앱의 임시 서명 CDHash 전체 값은 `165f4f7663317002fbbdf2e6f2d48d0317b8a32f0a4146f3f0ce2848424db923`이다. 기관 설치본은 수정 중인 소스에서 만든 시험판이다. `production_approved=false`를 유지한다. 전달받은 폴더와 별개의 신뢰할 수 있는 경로로 검증값을 대조한다. 판매용 파일은 재배포 권리 확인, 공급자 서명, Mac 공증과 서명 후 재시험이 필요하다.

## R10.21 교수자 시연과 기관 시험판

[시연 시작 안내](python-semester.md#교수자-첫-시연)와 [새 기관 설치 시험](../testing/python-institution-install.md#r1021-학기-일정과-40명-동시-제출)을 재현할 때 쓰는 SHA-256이다. HTML과 학생용 ZIP은 이전 검토본을 그대로 재사용한다. 전체 시연 ZIP에는 정답이 들어 있으므로 학생에게 보낼 때에는 학생용 ZIP 하나만 꺼낸다.

| 파일 | SHA-256 |
| --- | --- |
| 교수자용 `Autograde-Python-Professor-R10.21.zip` | `cfcb2a7208336c1831f856a6b6ce280484020ae838a00d98971cf9abc1b4c637` |
| 교수자용 `시연-시작.html` | `71a9b4163db7a84734db0ec69de7ba881e91ce7d5829a9c5b9b3d1b3911c40f3` |
| 교수자 실습 `Autograde-Python-Faculty.html` | `c5d00b1f00c54f112f2ef037ffe7eaf64229ca60c96f39f28395f28529a329e4` |
| 학생용 `Autograde-Python-02-signal.zip` | `ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e` |
| Mac 교수자 앱 `Autograde-Class-Mac-arm64.zip` | `8e741a57ea280ba645b637a4e0380a30f9686394150276d57cee3099ccab7d9a` |
| Mac 앱 안내 `START.html` | `71f8a38c5ef3624fbee81ee2a5cfa3c3d1dd2aba0cd254c7ac7030b2a7e85c74` |
| Mac 내장 `Teacher.zip` | `94769647cc9eee13eca8f5b8aae80f6844ce077d94dbc24df720b4ab4c806e1a` |
| Mac 내장 `IDE.zip` 0.5.38 | `3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07` |
| 기관 시험판 `Autograde-Institution-Python.tar.gz` | `e774c79a396a8ed73ac2ccb1738920e8e626e6f8a7b38aa7d65dbb10b64d77c5` |
| 기관과 Mac 공통 `school_autograde-0.1.0-py3-none-any.whl` | `c938eecef266e5a0c9e2d6c643b1db49ddd7b15edc77f37b70684c867e75f997` |

Mac 앱의 전체 CDHash는 `52785420aeef53f3a09276b796d890113a2ea2f3130c76c0153eb162132c1ed6`, IDE는 `7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa`이다. 로컬 임시 서명을 확인한 시험판이다. 기관 승인 서명과 Apple 공증, 구성 요소 재배포 승인, 실습실 인수 기록은 별도로 확인한다. R10.20 기관 검토본에는 이 변경이 포함되지 않는다.

## R10.20 Mac 시연 후보

[교수자 시연 절차](python-semester.md#교수자-전용-시연-zip)에서 사용한 파일을 서로 구분하기 위한 SHA-256이다. 임시 서명본이므로 기관의 배포 승인, 개발자 신원 확인이나 공증을 대신하지 않는다. 학생에게는 해당 회차의 연습 ZIP만 전달한다.

| 파일 | SHA-256 |
| --- | --- |
| 교수자 시연 `Autograde-Python-Faculty.html` | `c5d00b1f00c54f112f2ef037ffe7eaf64229ca60c96f39f28395f28529a329e4` |
| Mac 교수자 앱 `Autograde-Class-Mac-arm64.zip` | `7a202f87bdfa40a7846aabcb54bcc5c4f42afa8f543c6c992b42735405934f7a` |
| 교수자 안내 `START.html` | `0a972f7f6c7f1ec4f332ea977c2f9efd61ee2cf7121775081df2b770559488ab` |
| 내장 서버 `Teacher.zip` | `b583bde251c4b29d941e1abce30ea7a6ae06c2b5990112b41ea583a6535c51d1` |
| 학생용 `Autograde IDE.app.zip` | `3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07` |
| 별도 확장 `autograde-vscode-0.5.38.vsix` | `b19624b19b39a3f5c29ad088cdda250bd15c2b425a8e1d7b7e52170703316fed` |

교수자 앱의 전체 CDHash는 `666c8d5a3fa2c676a52e6a196924bc30b16795f2c3228228a839db2a99ec19d4`, 내장 IDE는 `7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa`이다. Mac 설치 점검에는 ZIP 해시와 구분해서 사용한다. 동일 버전으로 조립했더라도 이 값이 다르면 새 검토가 필요하다.

### R10.20 전달 파일 대조

| 대상 | 파일 | SHA-256 |
| --- | --- | --- |
| 교수자 전용 | `Autograde-Python-Faculty-Only-R10.20.zip` | `13124d8dd9091348b14d7ba894e7e3c3698c09f961ebc1477b4e4992207933a8` |
| 교수자 전용 | `시연-시작.html` | `0a9b7f4be91eca0c796eae8dd102ef0fb88b2f6a5f5e3cdc22a413837dad65b6` |
| 기관 | `Autograde-Class-Mac-Review-R10.20.zip` | `ba2369d71dd6450eedfd9f572f1864929a89e1a2799d7f62285f2fa7c1e8f213` |
| 기관 | 압축 해제한 `REVIEW.html` | `714af66447fcefcb196076e18dd1aec1c1e2f823689fb125425523e4e44b3e7d` |
| 검증 담당자 | 외부 전달본 15개를 기록한 `delivery/verification/delivery.json` | `1c251cffcd4d5608e356efa61cfd464863f1d78e2c9769b6dd5cdfe29e84a5a2` |
| 검증 담당자 | 기관 ZIP 내부의 원본 14개 목록 `verification/delivery.json` | `db57744db1c0b779429c510a503da34c7618422f3a593a3dd058a6c51597f318` |

교수자 전용 휴대용 ZIP과 시작 화면은 15개 전달본을 검증한 후 따로 만든다. 휴대용 ZIP에는 정답을 확인할 수 있는 교수자 화면이 들어 있다. 파일을 옮긴 뒤에는 원본과 별도로 받은 해시와 비교한다. 예를 들어 Mac에서는 `shasum -a 256 Autograde-Python-Faculty-Only-R10.20.zip`을 실행한다. 발급자의 실제 서명은 포함하지 않았다.

## R10.19 Mac 시연 후보

[실습 파일 혼동과 성적 정산](../testing/python-release-rehearsal.md#r1019-실습-파일-혼동과-성적-정산) 시험에 사용했다. 검증용 해시는 내부 시험본 구분을 위한 값이다. 교수자 Mac 앱, 학생 IDE와 VSIX 모두 이전 R10.18 기관 검토 묶음과 구분해 보관한다. 이전 해시 목록이나 서명으로 이 후보를 승인할 수 없다.

| 파일 | SHA-256 |
| --- | --- |
| 교수자용 `Autograde-Class-Mac-arm64.zip` | `2743e8abad0026ef9fb32e13e1e5b89514ee085c9e072534f424d95ac8f36c3c` |
| 교수자 안내 `START.html` | `f050e300f6f87952c47d47ebb0af0ea4a6ac4050106ad1b62bf3953c5d7cbfe9` |
| 내장 서버 `Teacher.zip` | `9eb9c0ba477cb9d3dc24fe162b3fe8b138d3db4aaf86431d9bb0fdda02cc53f6` |
| `Autograde IDE.app.zip` | `8b78a91cad94e66306e0d20e08d3149f80a28619cbd78747e71206deb46d289b` |
| `autograde-vscode-0.5.37.vsix` | `69b458f53705f3c215ef4f4c1ea888b92286491fef41e4c6e6a5e0a3c6dcddf4` |
| 10회차 학생용 `Autograde-Python-10-summary.zip` | `8d75803bf274a3d2e3a3ada42f85e7312297d4cd40eaa97ef92cef41f55443e6` |

**제작 환경** · [교수자 앱 조립 절차](python-semester.md#개발자-재현-절차)에서 `scripts/build_instructor_mac.py --release R10.19`를 명시한다. 검증한 0.5.37 IDE ZIP과 위 교수자용 서버 ZIP이 필요하다. 학기 실습 ZIP은 R10.18과 같다. `semester_delivery.py`, `build_semester_review.py`, `check_semester_handoff.py`에도 `--release R10.19`를 명시한다. 기본값은 R10.18이다.

### R10.19 전달본 구분

[기관 검토 자료](python-delivery-review.md#r1019-학기-실습-기관-검토)는 원본 14개에 기관 검토 ZIP 한 개를 더한다. 전체 전달본에는 15개용 목록과 검증 도구를 쓴다. 기관 검토 ZIP 안의 14개용 목록은 검토 당시의 원본을 기록한다.

| 대상 | SHA-256 |
| --- | --- |
| 원본 14개용 `verification/delivery.json` | `f25255d99699daf0ae36f1d603cfa45ea9b7fd93f17a43659257b3c05c32206b` |
| `institution/Autograde-Class-Mac-Review-R10.19.zip` | `ad83fa7ca7883e80a48ff3f533e643820b65e3710594baf143d14af52611f9e9` |
| 15개용 `verification/delivery.json` | `2fb583f048c5f2083847b9dbd9df8c41cbe6a09170a331c8f084ceaf2a49161c` |
| 15개용 `verification/VERIFY.html` | `68baa90fa02522c09e4168458099f1cf8a3258a7809eb11f43f03cdb032d7df6` |
| 15개용 `verification/Autograde-Verify.pyz` | `4bb4d8caea4866a7ac8adcae4766f52f31b62620ff8f21a346645c6ae0d404eb` |
| 별도 교수자용 `시연-시작.html` | `225bbe73d930f38540cc1193d29f4a10826f2c5459ad5e5b4616321eab0e3691` |
| 별도 교수자용 `Autograde-Python-Faculty-Only-R10.19.zip` | `85104d8f111eb6683e949fdb24f28c489a138b95889dd185d0ad042e0fca6953` |

마지막 두 파일은 교수자 내부 시연용으로 별도 생성하며 15개용 서명 범위에 포함되지 않는다. 이 표는 시연 후보 파일을 구별하기 위한 값이다. 공식 서명은 발급하지 않았다. 실제 인수에는 기관이 독립적으로 확인한 발급자 공개키 지문과 해당 배포 목록의 서명, Mac 앱의 Developer ID 서명과 공증을 별도로 확인한다.

## R10.18 Python 수업 시연

[교수자용 시연 안내](python-semester.md)를 따른다. 평가용 배포 목록에는 교수자 파일 4개와 학생용 실습 ZIP 10개가 들어 있다. 전체 폴더와 최상위 `START.html`은 개발자의 로컬 설명용이다. 아래 표에서 필요한 파일만 골라 전달한다.

| 파일 | 용도 | SHA-256 |
| --- | --- | --- |
| `Autograde-Python-Faculty.html` | 교수자 오프라인 편집·모의 채점 | `3a5f4ac5a771896ec6cc5de523c21eb0db02a7afed8fc3cfc1c139cfebc4a96d` |
| `mac/Autograde-Class-Mac-arm64.zip` | 교수자 계정에 설치할 앱 | `6e4838fe6d4fe3f1fd127fe5ce88712aaf46cb3acc77002d8529f2df6ba7d4c2` |
| `mac/START.html` | 교수자용 설치 안내 | `8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa` |
| `semester/Autograde-Python-Semester-Teacher.zip` | 교수자용 10회 실습과 채점 자료 | `81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6` |
| `semester/student/Autograde-Python-02-signal.zip` | 학생용 반복문 연습 예시 | `ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e` |

앱의 `CandidateCDHashFull sha256`은 `2427c6ef7032a4f174f09e905b540d501c4469ecc39da9c4e50ecb0887314898`이다. 앱 내부의 서버 ZIP은 `b8a046a7083e5383cbcb812478d4acd20c4405d456edc09d329d2fb3508fdd51`이다. R10.16의 기관 검토서와 R10.12 서버 해시는 이 앱에 적용하지 않는다.

`verification/delivery.json`의 해시는 `8724458e1c081e06086d56cc55f804a154e8eac798418bf5d107c6dec8fe9fe6`이다. 배포 담당자가 [재현 절차](python-semester.md#개발자-재현-절차)의 `--check`를 실행하면 자료와 별도 검증 도구를 다시 대조한다. 이 과정에서 발급자 서명은 생성하지 않는다. 실제 인수 시에는 기관 승인 절차에 따라 별도로 발급한 `delivery.json.sig`와 독립된 경로로 받은 공개키 지문이 필요하다. 해당 서명이 없는 현재 결과물은 로컬 검토용이다. 앱도 임시 서명본으로 Developer ID 서명과 공증은 별도다.

### R10.18 기관 검토본

[기관 검토 묶음](python-delivery-review.md#r1018-학기-실습-기관-검토)은 위 14개 파일을 그대로 유지하고 기관 담당자용 검토 ZIP 1개를 추가했다. 이 묶음으로 전달할 때는 아래 **15개용** 목록과 도구를 함께 사용한다. 검토 ZIP 내부의 `verification/delivery.json`은 검토 대상이었던 14개 원본에 대한 기록이다. 두 목록의 검증 도구와 서명은 서로 바꿔 쓸 수 없다.

| 파일 | SHA-256 |
| --- | --- |
| `institution/Autograde-Class-Mac-Review-R10.18.zip` | `c550ba43528c3a629c0bdb8da959e081529ae69b5666e7c86269af1f8037e7a8` |
| `verification/delivery.json` | `2a14948bc9d93ab128424123c825e81a98f8cf5017066b64d4613b1043ac88dc` |
| `verification/VERIFY.html` | `fba0c45bf63339e0d7ad2f7dbc4c1b6e0f269dbc5f0d49c481a67309d0c527e8` |
| `verification/Autograde-Verify.pyz` | `3a62ac40d5bd072083c98f8f8736613bcbb1e18dfd6bde1432449d4db08877ca` |

현재는 서명을 발급하지 않은 내부 검토본이다. 오프라인 자동 시험의 임시 키와 서명은 폐기했다. 인수 시에는 별도로 확인한 발급자와 실제 서명, Mac 앱의 Developer ID와 공증 여부를 확인한다.

## R10.17 Python 학기 실습 검토본

[시연 순서와 사용 범위](python-semester.md)를 확인합니다. 아래 SHA-256은 해당 시험본을 구분하기 위한 값입니다. Mac 앱은 로컬 임시 서명 상태이고 기존 기관 서명 묶음의 대상에 포함되지 않습니다. 학생에게는 `semester/student/`의 실습별 ZIP만 전달합니다.

| 검토 파일 | SHA-256 |
| --- | --- |
| `mac/Autograde-Class-Mac-arm64.zip` | `56b48a303c054a0001f489184575f30ca0eb72f6bde917aac26115635481416f` |
| `mac/START.html` | `86fa090bb85ae93b409f66f21ede1e6a310c525ed5db9c7b7c0d043d2e61bc65` |
| `semester/Autograde-Python-Semester-Teacher.zip` | `81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6` |
| `semester/student/Autograde-Python-02-signal.zip` | `ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e` |

앱의 `CandidateCDHashFull sha256` 값은 `67c0410a9e3f37b0a0675b5b67a4fc76cc084a5275f7388896bce80caeeb69d2`입니다. 교수자 PC에서 압축을 푼 뒤 `codesign --verify --deep --strict "Autograde Class.app"`으로 확인합니다. 파일과 값이 다르면 해당 배포본의 출처와 버전을 다시 확인합니다.

## R10.16 교수자용 Mac 앱

[내 과제 이어 쓰기](instructor-mac.md#직접-만든-문제를-다음-수업에서-이어-쓰기)를 제공하는 시험판이다. 교수자용 ZIP은 정답과 비공개 채점 자료를 포함한다. 단독 안내서만 학생 화면 설명에 사용할 수 있다. 아래 SHA-256은 동일 파일 여부를 확인하는 데 사용한다. Apple Developer ID 서명과 공증은 남아 있다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Class-Mac-arm64.zip` | `dbccb53cc5a21bacb2f80dad5a10b37506df547bddb40d3253392883bbc6c022` |
| 단독 `START.html` | `09ca2dcc021796a386290843c42bc1d5b0e388d3d13ec15c77f87a4af19e9ccf` |
| `Autograde-Class-Mac-Review-R10.16.zip` | `5d34841dfde775d8c29b9409d05126bd4a809491a644055c0ee474303978674a` |
| `verification/delivery.json` | `5dc952cdfa34542ccdc8688f866dbc195765444a9deb6f4d4ef1c20eea69edcc` |

[수령자별 파일](python-delivery-review.md#r1016-교수자-앱과-학생-실습-파일) 7개를 이 버전의 `delivery.json`에 연결했다. 교수자는 앱과 안내서, 학생은 주제별 실습 ZIP, 전산 담당자는 검토 ZIP을 확인한다. 이전 버전의 배포 목록과 서명을 섞지 않는다.

현재 묶음에는 공급자 서명이 없다. `verification/VERIFY.html`과 `verification/Autograde-Verify.pyz`는 별도 경로에서 확인한 공개키 지문과 해당 목록의 서명이 있어야 통과한다. 서명이 준비되기 전에는 위 해시로 파일이 같은지만 대조한다. 평가용 도구의 성공 결과는 Apple 공증이나 기관 배포 승인을 의미하지 않는다.

[제작과 검증 방법](../testing/python-release-rehearsal.md#r1016-교수자-앱-검증)에서 앱을 확인한다. 보관함은 동일 macOS 계정에서만 다시 열며 학생이나 다른 교수자와 공유하는 파일로 쓰지 않는다.

## R10.15 교수자용 Mac 앱

[시연 절차](instructor-mac.md)에 사용할 로컬 임시 서명본이다. 아래 SHA-256은 이 시험판 두 파일의 동일성을 대조하는 값이다. 배포자 신원은 별도로 확인해야 한다. Apple Developer ID 서명과 공증은 남아 있다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Class-Mac-arm64.zip` | `1eff75250b9eca21cb2caeed8ffcb830bb1a09e65cc59bf7d601b7f46cf536fe` |
| 단독 `START.html` | `f3e5ad4ab969f0c0c3c361a11964ae58378103f933a754fcc624b394cce071c3` |

포함된 IDE는 R10.14의 Mac 앱(확장 0.5.36)이며 교수자 채점 환경과 학생용 실습 자료는 R10.12 검토본이다. 전체 앱과 ZIP은 교수자 전용이다. 학생에게 전달할 파일은 해당 앱의 **학생용 ZIP 저장**으로 만든다. 이 버전은 과제 보관함을 제공하지 않는다.

## R10.14 Mac 교수자 시험판

[시연용 패키지](../testing/python-release-rehearsal.md#r1014-mac-교수자-시연)는 R10.12 교수자 ZIP과 확장 0.5.36 내장 Mac 앱, 시작 파일, 모의 수업 화면 안내서로 구성한다. 아래 값은 이번 로컬 검증본의 SHA-256이며 공급자 서명이나 Apple 공증을 대신하지 않는다. 교외 배포와 실습실 운영용 승인은 별도로 진행한다. 학생에게는 아래 교수자 패키지 대신 R10.12 학생 자료만 배포한다.

| 파일 | SHA-256 |
| --- | --- |
| Autograde-Python-Mac.zip | `387df52460873d6b3908df8e3a6459d1780536f4e4fe9ce8ab87d4c22285373d` |
| 오프라인 START.html | `84ddb044d4d33be2040c4ca71c63668df8219422f466c6a310dc123c629539a9` |
| Autograde IDE.app.zip | `180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096` |
| 별도 일반 VS Code 시험용 autograde-vscode-0.5.36.vsix | `10e2456ee232e2ac1ea07e8b48e35e09224fceabb7f15ea526500856bae06f51` |

## R10.12 교수자와 학생용 수업 자료

[덧셈 초안과 재제출 시연](python-class-demo.md#덧셈-초안으로-시작하기)을 위한 서명 전 내부 검증본이다. [수령자별 파일 선택](python-delivery-review.md#r1012-python-수업-배포-검토)을 확인한다. 학생용 실습실과 과제별 네 ZIP은 [R10.9의 학생용 파일](#r109-교수자와-학생용-수업-자료)과 바이트 단위로 같다. 아래의 교수자·기관 자료와 확인 도구는 새 버전으로 교체했다. 수령 시 [서명 검증 절차](#r103-python-수업-자료)에 같은 버전의 목록과 도구를 사용한다.

| 파일 | SHA-256 |
| --- | --- |
| `instructor/Autograde-Python-Class.zip` | `0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990` |
| `institution/Autograde-Python-Class-Review-R10.12.zip` | `71b45685b198f457d4b4cb1cfc5cde06c1867c0c0b6434d37cb398034b5c12c5` |
| `verification/delivery.json` | `3d3d84973a1e151f8a7bf9caed5bc652806faff28d157d01ebca580e22e4b4d5` |
| `verification/Autograde-Verify.pyz` | `f7d8177682e40a3e2c2eb3feff8e8509f58778b8ea7fde7eac829befc8e74124` |
| `verification/VERIFY.html` | `8d57a3fe1eba6f537db64d1a9036c3d63b5914cfe248bdc820c68cf78434f107` |

## R10.9 교수자와 학생용 수업 자료

[테스트 표로 직접 출제하는 시연](python-class-demo.md#표에서-여러-테스트-추가)용이다. [수령자별 파일 선택](python-delivery-review.md#r109-python-수업-배포-검토)에서 필요한 ZIP을 확인한다. 학생에게는 `student` 아래에서 고른 파일만 전달한다. 교수자 ZIP에는 정답과 비공개 테스트가 들어 있다.

아래는 **서명 전 내부 검증본**의 SHA-256이다. [서명 및 수령 확인 절차](#r103-python-수업-자료)에는 같은 버전의 검증 도구와 목록을 함께 사용한다. 별도 경로로 배포자의 공개키 지문을 확인한다. 기관 서버용이나 이전 교수자 시연 자료의 목록과 섞지 않는다.

| 파일 | SHA-256 |
| --- | --- |
| `instructor/Autograde-Python-Class.zip` | `d717f9775dc08106ee97f0b98679d145422751f1db3256f45557b639e90644d7` |
| `student/Autograde-Python-Lab.zip` | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |
| `student/Autograde-Python-01-studio.zip` | `437b02ab212d197f202e51aae428bab14061e0fd4ab35be83095339437cea9c0` |
| `student/Autograde-Python-02-signal.zip` | `ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e` |
| `student/Autograde-Python-03-route.zip` | `80976cef81749936ca6a33de1ebd07a80fba4a49b5ff8c79f693823ca5512446` |
| `student/Autograde-Python-04-votes.zip` | `b649ae14424d6c99c582e550503dd381f44afc879b3dbc77e1c7e244f3f52b65` |
| `institution/Autograde-Python-Class-Review-R10.9.zip` | `1ad7af2cdf2e3f9702fec8f0723952824b49caa696514a2f642a00d5ee5814f7` |
| `verification/delivery.json` | `bbe0de2c7bb42fc9271f1017ae2ced27b376f99ceee74e11c8f41805094e2b0d` |
| `verification/Autograde-Verify.pyz` | `2e95cb8a7a085f348876d51307a8a4fbac55052361ed17b8f125cbf00bd86e51` |
| `verification/VERIFY.html` | `1ecef3337adb346df15785e2bdd2a2dd552fcb6629ede56c9ed905bb71116731` |

## R10.7 교수자와 학생용 수업 자료

교수자에게는 `instructor/Autograde-Python-Class.zip`을, 학생에게는 `student` 아래의 실습 파일만 전달한다. [종료 전에 받을 수 있는 자료](../testing/python-release-rehearsal.md#시연이-끝나기-전에-필요한-자료를-남기는-방법)를 참고한다. 수업 자료 검토 ZIP은 전산 담당자용이다. [수령 대상별 확인 순서](#r103-python-수업-자료)는 이전과 같으며 검증 도구와 배포 목록을 R10.7의 `verification`에서 함께 가져온다.

| 수업용 파일 | SHA-256 |
| --- | --- |
| `Autograde-Python-Class.zip` | `300f82294630ae692958e89935fc1627abefc02516a7e296d145feaf66428cd1` |
| `Autograde-Python-Lab.zip` | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |
| `Autograde-Python-Class-Review-R10.7.zip` | `9281e49d59840a1c2fd1fec166be31de0cc6906566caf3be057f33e1a24d4da3` |
| `delivery.json` | `3ef0727c628a7c05c458f329c6534b78224cd99e841f28aeb1e8730f1393cdf5` |
| `Autograde-Verify.pyz` | `8e0fb06bf7de7595a174e1534beec60fa8f553d1f1a0f71608b6351167bcf82a` |
| `VERIFY.html` | `9a015da6ad0af55fe8ce86e803cd9c19a9fdda3519d25d1be90b7784da4cb357` |

## R10.11 복원 시험

**기관 전산 담당자 전용 내부 평가본**이다. [교체 서버 시험](../testing/python-institution-install.md#r1011-교체-서버에서-수업-이어가기)에 필요한 ZIP 한 개만 확인한다. 학생에게는 연습용 ZIP만 제공한다. R10.10 확인 도구와 섞지 않는다. 검증 화면과 도구의 검사값은 기관이 신뢰하는 별도 경로에서 확인한다.

| 원본 파일 | SHA-256 |
| --- | --- |
| `Autograde-Python-Recovery-R10.11.zip` | `195bef1dea7c961b099d26e7222f32d9f5218d07af77043c9cfb98afe12e0142` |
| `verification/delivery.json` | `3681b9874a7b916090103131cf1006b40c95848ee99ec802c34a867c8ce8de51` |
| `verification/Autograde-Verify.pyz` | `c4577cb0455187c160521993fbc45a9535056cb004f0dd2d5234afd568df03a5` |
| `verification/VERIFY.html` | `7358b879a4d8318790e8f002598329c90f778b9437ba4833d4900f3a6e56642f` |

배포 담당자는 원본 ZIP과 같은 폴더에 확인 도구를 만든다. 저장소 루트에서 `files`에 원본이 있는 절대 경로를 지정하고 실행한다.

```bash
python3.12 -IB scripts/build_institution_handoff.py \
  --artifact "$files/Autograde-Python-Recovery-R10.11.zip" \
  --output "$files/verification"
```

공급자는 승인받은 서명 환경에서 이 버전의 `delivery.json`만 [서명 명령](#공급자의-발급-순서)으로 서명한다. 수령자는 **R10.11 복원 시험 파일 확인** 화면에 ZIP, 공급자의 서명, 별도 경로로 확인한 공개키 지문을 입력한다. 터미널을 쓰면 검증용 폴더에 서명과 공개키를 넣고 ZIP과 `verification`이 함께 있는 위치에서 Bash로 실행한다.

```bash
(
  set -e
  read -r -p '학교에서 확인한 공개키 지문 > ' fingerprint
  python3.12 -ISB verification/Autograde-Verify.pyz \
    --public-key verification/signer.pub --fingerprint "$fingerprint" \
    --signature verification/delivery.json.sig --audience institution \
    --artifact Autograde-Python-Recovery-R10.11.zip
)
```

내부 시험은 일회성 키로 진행했다. 정식 공급자 서명은 발급하지 않았다. 서명을 확인할 수 없으면 수령 승인으로 처리하지 않는다. `classroom-private.tar.gz`는 기관이 시험을 실행한 뒤 생성되는 비공개 파일로 배포 목록에 포함하지 않는다.

## R10.10 기관 설치 시험

학교 전산 담당자가 받을 파일은 아래 두 ZIP과 전용 `verification` 폴더다. [수업 시험](../testing/python-institution-install.md#r1010-테스트-표와-설치-패키지-준비)과 [설치본 대조](python-delivery-review.md#r1010-설치본-대조)에 사용한다. 교수자 시연판 R10.9의 확인 도구와 구분한다. 아래 값은 **서명 전 내부 평가본**을 기준으로 한다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R10.10.zip` | `1bc1e39aea090e223607fbdee947ffe29ea041cbfa7802fc1799f8d3f418df14` |
| `Autograde-Installation-Review-R10.10.zip` | `db1c12c47c5b7fb5785f46436d826fad09a20d9d155d0b05f003f53ff0ff90a7` |
| `verification/delivery.json` | `fca4a8a123b54b612c5e01c2587bfed4d7245b3663b53e15410d3bd3601f2897` |
| `verification/Autograde-Verify.pyz` | `db89b21a8a5cd92183ad4ac6d591e3df0f4cef0eb3fb505edbc812452eb29201` |
| `verification/VERIFY.html` | `e0761b574b3e0a3308a9c1df9af92a82a4eb6f2e8d8bcb9eb8c724f605a61399` |

배포 담당자는 저장소 루트에서 두 ZIP을 보관한 폴더를 `files`에 지정하고 새 검증 도구를 만든다.

```bash
python3.12 -IB scripts/build_institution_handoff.py \
  --artifact "$files/Autograde-Institution-Evaluation-R10.10.zip" \
  --artifact "$files/Autograde-Installation-Review-R10.10.zip" \
  --output "$files/verification-new"
```

발급 담당자가 위 기준과 대조한 `delivery.json`만 승인된 서명 환경으로 옮긴다. 아래 [공급자 발급 순서](#공급자의-발급-순서)의 서명 명령을 사용하되 과거 다섯 파일용 목록과 섞지 않는다. 승인된 서명과 공개키 지문을 준비한 뒤 [수령 절차](#기관-평가판-수령-절차)를 따른다. 내부 시험에서는 임시 키로 두 ZIP을 확인했고 파일이 1바이트 변경되면 브라우저와 터미널 모두 검증을 중단했다.

## R10.8 기관 설치 시험

기관 전산 담당자는 [기관 평가판 수령 절차](#기관-평가판-수령-절차)를 확인한다. 아래 두 ZIP은 [수업 재현](../testing/python-institution-install.md#r108-문법-점검과-정산)과 [설치본 대조](python-delivery-review.md#r108-설치본-대조)에 사용한다. R10.7 교수자·학생 자료의 `verification` 폴더와 별개로 보관한다. 아래 값은 서명 전 내부 시험 원본의 SHA-256이다. 기관에 납품할 때는 공급자가 서명하고 수령자가 별도 경로로 확인한 공개키 지문과 대조한다.

| 기관 전용 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R10.8.zip` | `2e7292300493d0ce52fa04fec733f66459617754a5b8421a4cbe0181057291a2` |
| `Autograde-Installation-Review-R10.8.zip` | `1a17a889d944daff3db166039193e36c51bd4ba18d7f54f24bf80fcad5d0d381` |
| `delivery.json` | `153565a465ad641e48443a224dfc84896e0bbd514d862f11f942f51442cb08aa` |
| `Autograde-Verify.pyz` | `ff53bbef9bdd9ac56225dcbf5a89f8bcf2fe288cd95e0506ca128a44bf61b62a` |
| `VERIFY.html` | `a3228934076e46171d09a92dbca83ebd00ac2b51927cf60b63c2ac65d8700d6c` |

발급 담당자는 두 ZIP을 같은 폴더에 놓고 그 폴더를 `files`로 지정한다. 아래 명령은 새 확인 도구를 만든다. 다른 버전과 섞거나 원본을 변경하면 중단된다.

```sh
python3.12 -IB scripts/build_institution_handoff.py \
  --artifact "$files/Autograde-Institution-Evaluation-R10.8.zip" \
  --artifact "$files/Autograde-Installation-Review-R10.8.zip" \
  --output "$files/verification-new"
```

## R10.4 기관 설치 시험

기관용 `verification`은 아래 ZIP **두 개**만 취급한다. 수업 자료의 검증 도구와 이름이 같아 별도 폴더에 보관한다. [설치 시험](../testing/python-institution-install.md#r104-학생-포털-연습-파일)과 [설치본 대조](python-delivery-review.md#r104-실습-환경-포함-설치본-대조) 순서로 사용한다. 두 목록 모두 서명 전 내부 시험본이다. 실제 공급자의 서명과 별도 경로에서 확인한 공개키 지문이 필요하다.

| 기관 전용 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R10.4.zip` | `88e1504c256ed0cb674fc18800252daadf1d3e232496ac5cdbe0955abee0d647` |
| `Autograde-Installation-Review-R10.4.zip` | `ffb747811425f38fcf00fa2fa8502e62eec41709b4654c1a9561391da01c89a8` |
| `delivery.json` | `e935ef2c8a32a8c15602fa02b192aab8b8dfcc7af5ca1454dd2dea76dc979e89` |
| `Autograde-Verify.pyz` | `d99e0e9cd4cd07e960ef4096db288a865017f5a747f9e4c0c76a922242408d3b` |
| `VERIFY.html` | `bbcc2d75eb79dfc92ada12b51de9a969fea8138622eeeb813d56b19ea4863f8a` |

```sh
python3.12 -IB scripts/build_institution_handoff.py \
  --artifact "$files/Autograde-Institution-Evaluation-R10.4.zip" \
  --artifact "$files/Autograde-Installation-Review-R10.4.zip" \
  --output "$files/verification-new"
```

## R10.3 Python 수업 자료

[수업 자료 검토 도구](python-delivery-review.md#r107-python-수업-배포-검토)에서 생성한 `verification` 폴더를 사용한다. 이전 R9.x 시연판의 목록과 서명은 호환되지 않는다. 교수자용 1개, 학생용 5개, 기관 검토용 1개를 파일별로 구분한다. 자료를 공개할 때는 수령자에게 필요한 ZIP만 전달한다. **교수자 ZIP을 학생에게 전달하면 정답과 비공개 테스트가 노출된다.** 검증기는 수신자 구분을 확인하는 도구이며 파일의 열람 권한을 제한하지 않는다.

| R10.3 평가 파일 | 2026년 12월 16일 검사한 SHA-256 |
|---|---|
| `delivery.json` | `b65f35c6ac447b568f1a8538717432f9a2d30fbbfe6f52273b8c7c219540030e` |
| `Autograde-Verify.pyz` | `67031158d562b20dee8ac2bfbe0366f8f307d7ee1ff551194a5e281608d4ce36` |
| `VERIFY.html` | `dbc19b76026459dea501dbbc120350e783a736b7bd9d07660402cd1b660d1c82` |
| `Autograde-Python-Class-Review-R10.3.zip` | `edc3261478de0065434fa771b2645ee103d12574abdae07b43a79a0497822063` |
| `Autograde-Python-Class.zip` | `b23713d288f484535edf0b5bc74d71fc9f1ef5abb7c91946a87e89f9fe8161b2` |

아래는 이전 시연판의 확인값이다. 연습 ZIP 학생 포털 배포는 R10.3부터 제공한다.

| R10.2 평가 파일 | 2026년 12월 16일 검사한 SHA-256 |
|---|---|
| `delivery.json` | `3b21dd30f542233829e504b8e00f54bc5cd2b3dececf500f7b933b4c31efce68` |
| `Autograde-Verify.pyz` | `9929b7fdbccda193e982ade1aa1713d4137edc8af8be0c3cac6cd28fcd641fb9` |
| `VERIFY.html` | `96dba42b20948d093c13acc9a326e5dc595d46c5aadc07b3b7782e35a3c97ca2` |
| `Autograde-Python-Class-Review-R10.2.zip` | `a72835f321d76fa61b992c0972bce8489b697301f66261752b2f3bc1a0bcfc35` |

**현재 배포 목록은 미서명 상태다.** 생성 도구는 개인키나 서명을 만들지 않는다. 검증 시험에 사용한 키는 시험 종료와 함께 폐기한다. 해시 대조만으로 파일을 보낸 사람을 확인할 수 없다.

1. 기관 평가 자료를 전달할 때는 배포 담당자가 신뢰하는 사본의 목록과 7개 ZIP의 해시·수신 대상을 직접 검토한다. 승인 후에만 담당자의 서명 환경에서 기존 평가용 Ed25519 키로 아래 절차를 진행한다. 개인키는 배포 폴더나 서버, 저장소에 복사하지 않는다.
2. 수령자는 학교에서 미리 검증한 `VERIFY.html`을 연다. 대상과 받은 파일을 선택하고 `delivery.json.sig`와 별도 경로로 확인한 지문을 넣는다. 대상 구분, 서명, 파일 내용이 모두 일치해야 한다. 공식 서명을 발급받기 전에는 이 단계를 통과할 수 없다.
3. 수령자는 터미널에서 `verification`과 `instructor` 폴더가 함께 보이는 위치로 이동한다. 공개키와 서명은 `verification`에 준비한다. 실제 받은 파일에 따라 `--audience`에 `student`, `instructor`, `institution`을 선택한다. 서명 시 사용한 이름 그대로 파일을 유지한다.

```sh
# 승인된 배포 담당자의 서명 환경에서만 실행한다.
ssh-keygen -Y sign -f "$signing_key" -n autograde-evaluation-v1@simultech-kr delivery.json
```

```sh
# 수령자 컴퓨터에서 Bash로 실행한다.
read -r -p '학교에서 별도로 확인한 공개키 지문 > ' fingerprint
python3.12 -ISB verification/Autograde-Verify.pyz \
  --public-key verification/signer.pub --fingerprint "$fingerprint" \
  --signature verification/delivery.json.sig --audience instructor \
  --artifact instructor/Autograde-Python-Class.zip
```

아래 1분 연습에는 기존 R9.x 시연 자료를 사용한다. R10.10 서버를 확인하려면 [기관 평가판 수령 절차](#기관-평가판-수령-절차)를 따른다.

## 교수자 1분 시연

`Autograde-Signature-Practice.zip`을 새 폴더에 풀고 **START.html**을 연다. 이 파일만 별도로 열어도 두 내장 예제를 확인할 수 있다.

1. **원본 확인**을 누른다. 수령 대상, 연습용 서명, 용량과 파일 내용이 모두 일치하는지 확인한다.
2. **변경 예제 확인**을 누른다. 같은 이름, 같은 용량이어도 한 바이트가 바뀌면 파일 내용 확인에서 중단된다.
3. **학생**을 선택하고 같은 폴더에 있는 `Signal-Practice.html`을 직접 선택한다. **서명과 파일 확인**을 누른다. 이제 수령 대상을 **교수자**로 바꾼다. 앞선 성공 결과가 사라지고 다시 확인하면 수령 대상이 다르다고 안내한다.
4. **입력 지우기**로 끝낸다. 학생에게 전달할 자료는 공개용 HTML 한 개다. 정답이 들어 있는 교수자 ZIP은 학생과 공유하지 않는다.

연습 폴더의 공개키와 지문은 이 시연에만 사용한다. 연습용 개인키는 자료를 만드는 동안 임시 폴더에 생성한 다음 폐기했다. 연습 결과로 실제 배포자의 신원을 확인할 수 없다. 연습용 묶음을 다시 만들면 공개키와 서명이 달라진다.

## 기관 평가판 수령 절차

수령자에게 검증 도구와 배포 파일을 모두 같은 출처에서 처음 제공한다면, 먼저 기관이 신뢰하는 경로에서 **검증 도구의 검사값과 배포자 공개키 지문**을 확인한다. 파일과 함께 받은 지문으로 해당 파일의 출처를 판단하지 않는다. 학교 전산팀이 미리 설치해 둔 도구를 사용해도 된다. 공개키 지문은 비밀번호나 개인키와 다르다.

현재 기관용 검증 도구에는 공식 배포자 서명이 포함되어 있지 않다. 학교와 공급자가 공개키 지문을 확인하고 서명을 발급한 후 아래 절차를 진행한다. 연습용 서명을 복사해서 이 단계를 건너뛸 수 없다.

1. **전산 담당자**가 별도 경로로 검증한 R10.10의 `verification` 폴더에서 **VERIFY.html**을 연다. 설치 폴더나 학생이 작성한 파일을 선택할 필요가 없다.
2. 화면 상단에서 **R10.10 기관 설치 파일 확인**과 전산 담당자 전용 안내를 확인하고 파일 이름을 변경하지 않은 원본 ZIP을 하나씩 고른다.
3. 공급자가 발급한 **delivery.json.sig**를 선택한다. 학교에서 별도로 확인한 **SHA256:**으로 시작하는 공개키 지문을 입력한다.
4. **서명과 파일 확인**을 누른다. 세 항목이 모두 일치하면 안내된 대상과 버전을 확인한다. 실패하면 실행과 재배포를 멈추고 학교 전산 담당자에게 연락한다. 입력 필드를 바꾸면 이전 판정이 사라진다.

| 수령 대상 | 확인 가능한 파일 | 용도 |
| --- | --- | --- |
| 전산 담당자 | `Autograde-Institution-Evaluation-R10.10.zip` | 기관 평가판 서버와 제출 시험 |
| 전산 담당자 | `Autograde-Installation-Review-R10.10.zip` | 설치 후 소스와 패키지 대조 |

패키지의 수신 대상을 확인하는 기능이다. 접근 권한이나 암호화 기능은 없으므로 수신자별로 전달 경로를 나눈다. 브라우저는 로컬에서 파일을 읽는다. 32MiB를 초과하면 서명된 목록의 8MiB 구간별 SHA-256을 처음부터 끝까지 대조한다. 작은 파일은 전체 SHA-256을 확인한다. 결과에 표시되는 전체 검사값은 서명된 기준값이다.

### 전산 담당자의 터미널 검증

Mac 또는 Ubuntu에서 Python 3.12와 OpenSSH를 사용한다. `verification` 폴더에 공급자의 공개키와 서명 파일을 준비한다. **ZIP 두 개와 verification 폴더가 함께 보이는 위치**에서 Bash로 실행한다. 검사 경로에는 상위 폴더 표시(`..`) 또는 심볼릭 링크를 사용할 수 없다.

```bash
read -r -p '학교에서 별도로 확인한 공개키 지문 > ' fingerprint
verify_institution_zip() {
  python3.12 -ISB verification/Autograde-Verify.pyz \
    --public-key verification/signer.pub --fingerprint "$fingerprint" \
    --signature verification/delivery.json.sig --audience institution \
    --artifact "$1"
}
verify_institution_zip Autograde-Institution-Evaluation-R10.10.zip &&
  verify_institution_zip Autograde-Installation-Review-R10.10.zip
```

터미널은 전체 파일의 SHA-256과 모든 구간 검사값을 확인한다. 검증 도구의 종료 코드 0은 대상과 서명, 파일이 일치했다는 뜻이다. 1은 검증 실패, 2는 입력 오류다. 두 파일 모두 통과한 후 [설치본 대조](python-delivery-review.md#r1010-설치본-대조)와 [수업 모의 시험](../testing/python-institution-install.md#r1010-테스트-표와-설치-패키지-준비)을 별도로 진행한다.

## 공급자의 발급 순서

아래 다섯 파일의 준비 예시는 이전 통합 배포본 R9.8용이다. **R10.10**은 [기관용 두 ZIP의 목록 생성](#r1010-기관-설치-시험)을 사용한다. 승인된 서명 키로 목록을 서명하는 명령만 공통이다.

1. 배포 담당자가 승인된 파일 5개의 검토를 마친다. 아래 명령은 저장소 루트에서 Bash로 실행한다. `files`에는 같은 폴더에 준비한 원본들을 지정한다. 이 폴더는 공급자 전용이며 수업에 공유하지 않는다. 출력은 기존 폴더 밖의 새 경로를 사용한다.

```bash
read -r -p '배포 원본 5개가 있는 폴더 > ' files
tool=scripts/build_delivery_signature.py
artifacts=(
  --artifact "$files/Autograde-Python-Workshop-R9.7.zip"
  --artifact "$files/Autograde-Institution-Evaluation-R9.8.zip"
  --artifact "$files/Autograde-Installation-Review-R9.8.zip"
  --artifact "$files/Signal-Practice.html"
  --artifact "$files/Autograde-Ubuntu-0.5.34-R9.4.zip"
)
python3.12 -ISB "$tool" build --output receiver
python3.12 -ISB "$tool" prepare "${artifacts[@]}" --output reviewed
```

2. 검토한 목록은 [delivery.json](../../scripts/delivery_signature/delivery.json)이다. 파일을 교체하거나 다시 빌드하면 변경된 대상과 내용을 재검토하고 모든 검사값, 도구 내 고정값과 시험을 갱신한다. `prepare`는 목록의 파일을 전부 대조하며 누락·중복·내용 차이가 있으면 발급을 중단한다.
3. 기관과 합의한 서명 담당자가 **reviewed/delivery.json 한 개만** 서명 환경으로 가져간다. 서명 담당자는 배포 목록의 파일별 수령 대상과 검사값을 승인 기록에 대조한다. 이번 목록의 SHA-256은 `e8c9965effd5bf96e870ffeaae257b7820f92a148fb5c04165c552dbe6875668`이다. 승인받은 전용 Ed25519 키를 사용한다. 개인키는 학교, 수업 서버, 검증 도구와 저장소에 전달하지 않는다.

```bash
# 서명 환경에서 승인된 키의 경로를 지정한다.
read -r -p '승인된 서명 키 경로 > ' signing_key
ssh-keygen -Y sign -f "$signing_key" \
  -n autograde-evaluation-v1@simultech-kr -O hashalg=sha512 delivery.json
```

4. 서명 담당자에게서 공개키와 `delivery.json.sig`를 받아 공급자의 작업 폴더로 돌려놓는다. 사전 등록된 지문과 대조하고 배포할 파일 5개를 다시 확인한다. 아래 명령은 개인키를 읽지 않는다.

```bash
read -r -p '사전에 등록된 공개키 지문 > ' fingerprint
python3.12 -ISB "$tool" seal "${artifacts[@]}" --output sealed \
  --signature delivery.json.sig --public-key signer.pub --fingerprint "$fingerprint"
```

5. `sealed`에는 검증한 서명과 목록, 키 주석을 제거한 공개키 및 검사값만 들어간다. 검증 도구와 공급자 지문을 독립적으로 제공하고, 각 대상에게 필요한 파일과 서명만 전달한다. 갱신·키 변경·철회가 발생하면 기존 목록의 사용을 중단하고 해당 기관이 신뢰하는 경로로 새 검증 도구와 지문을 공지한다.

이 도구는 인터넷 연결 없이 동작하므로 서명 키의 실시간 철회나 최신판 여부를 조회하지 않는다. 기관이 승인한 목록인지 별도로 확인해야 한다. IDE 업데이트 채널의 서명, 운영체제 코드 서명과 공증, 재배포 권한, 실제 수업 인수와 출시 승인은 각각 별도다. 도구는 `production_approved`를 항상 `false`로 유지한다.

## 시험 기록과 재현

2026년 12월 16일 Apple Silicon Mac에서 원본 5개를 임시 키로 대조했다. 오프라인 Chrome과 터미널 모두 일치했다. 연습용과 기관 평가용 서명을 바꿔 넣거나 파일 한 바이트를 변경했을 때 검증이 중단됐다. 대용량 확인 중 수령 대상을 바꾼 경우 이전 판정은 되살아나지 않았다. 브라우저 너비 320·390·740·820·1240px에서 확인했다. 공급자의 실제 키를 사용하지 않았으며 기관 평가용 시험 키와 서명은 폐기했다.

| 배포 전 대조할 파일 | SHA-256 |
| --- | --- |
| 시연용 ZIP | `2c65e073963791ca983f8798ad7991293e1a558e127b04bf8007d5f906940791` |
| 기관 평가용 검증 도구 ZIP | `48539d9fd7d74700072c8a150dfb7d67cad5738f94dfa447f456e4a87f3e3b85` |
| `VERIFY.html` | `a2db35bc81f24778baef6a7126e9f3d135f9c7b3c3ab877d36529a8090c2a72a` |
| `Autograde-Verify.pyz` | `f9ded36d23de7027630dc475951dd954e99e981a8455b4028e98ed3a96e7239d` |

```bash
python3.12 -ISB scripts/build_delivery_signature.py practice --output practice
node --test tests/js/delivery-sshsig.test.cjs
python3.12 -m pytest -q tests/unit/test_delivery_signature_cli.py tests/unit/test_build_delivery_signature.py
python3.12 -m pytest -q tests/isolated/test_delivery_signature_browser.py --python-editor-browser chrome
```

서명 도구의 명령과 메시지 형식은 [OpenSSH ssh-keygen 설명서](https://man.openbsd.org/ssh-keygen.1) 및 [SSHSIG 프로토콜](https://github.com/openssh/openssh-portable/blob/master/PROTOCOL.sshsig)에 따른다. 브라우저에서는 [Web Crypto의 서명 검증 기능](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/verify)을 사용한다.
