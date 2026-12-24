# Python 수업 포털 · Ubuntu 24.04 LTS ARM64 시험 설치

설치할 서버의 `uname -m` 결과가 `x86_64`이면 [Ubuntu x86-64 설치 안내](python-ubuntu-amd64.md)를 따른다.

## 교수자 시연

[교수자용 시연](python-faculty-portal.md)은 서버 없이 진행할 수 있다. 자료실의 `handoff/preview/START-HERE.html`에서 **포털 수업 3분 둘러보기**를 연다. **내 수업 과제 만들기**에서 배점을 바꾸고 정답·오답·시작 코드를 실행한다. 학생에게는 공개 연습 ZIP만 건넨다. 정답과 비공개 테스트를 보여 주기 전 화면 공유를 중지한다.

**학기 정산 시연**에서는 같은 과제를 100점에서 60점으로 다시 낸 학생을 본다. 최신 제출 기준이면 60점 답안이, 공개 최고점 기준이면 100점 답안이 선택된다. 두 기준으로 성적 CSV와 전체 학생 제출 ZIP을 각각 받고, 같은 학생의 점수와 선택된 코드가 일치하는지 확인한다. 채점 기준을 바꾸기 전에 적용할 기준을 학생에게 알린다.

`HOSTS.html`은 Mac과 Ubuntu 가상 머신에서 수행한 시험 기록이다. 교수자 ZIP 안의 `web-class.html`은 Mac에서의 기록만 담는다. 두 화면 모두 수업 중인 학생의 실시간 데이터는 사용하지 않는다.

## 전산 담당자용 파일 선택

[오프라인 설치본 대조](python-package-review.md)에서 **Ubuntu 24.04 · ARM64**를 직접 선택하면 Apple Silicon Mac용 ZIP도 구분할 수 있다.

1. **포털을 설치할 서버**에서 `uname -m`을 실행한다. Ubuntu 24.04 LTS의 `aarch64` 서버가 대상이다. `x86_64`와 Apple Silicon Mac에는 이 Ubuntu ZIP을 사용하지 않는다. [Apple Silicon Mac용 자료실](python-portal-delivery.md)은 별도로 만든다.
2. Ubuntu용 자료실 `handoff/START.html`에서 **전산 담당자**를 누른다. `Autograde-Portal-R10.35-ubuntu-arm64.zip`을 선택하고 파일명·바이트 수·SHA-256을 확인한다. 기관에서 별도로 받은 해시 및 발행자 정보를 대조한다. 아래 값은 이 시험을 재현하기 위한 기록이다.
3. 비어 있는 시험 디렉터리에 압축을 풀고, 최상위 `START.html`의 **설치 순서 보기**를 따른다. `INSTALL.md`는 내부 설치본의 안내서 사본이다. 포함된 채점기 파일은 ZIP 최상위의 `Autograde-Python-Grader-linux-arm64.pyz`이다. `installed`, `differences`, `restored`는 비교 예시다.
4. 기관에서 승인한 두 HTTPS 주소와 인증서, 채점 이미지, 허용할 네트워크와 별도 시험 경로를 준비한다. 설치 전 계획에서 대상을 확인한다. 학생 데이터가 있는 서버에서 시험을 수행하지 않는다. Python·npm 의존성을 받으려면 외부 저장소 또는 내부 미러가 필요하다.
5. 학생 PC에서 실습 ZIP을 받고 제출·재제출, 점수 확인, 로그아웃과 좌석 교대를 시험한다. 교수자는 점수를 공개하거나 학기 정산 자료를 전달하기 전 모의 분반의 성적과 제출 파일을 대조한다.

## 2026년 12월 16일에 확인한 범위

Ubuntu 24.04.5 LTS ARM64 가상 머신에 CPU 8개와 메모리 10 GiB를 배정했다. Python 3.12.3, Node.js 26.13.0, npm 11.20.0, Nginx 1.24.0, Docker 29.1.3과 containerd 이미지 저장소를 사용했다. 학생 연습은 브라우저용 Python 3.12.7, 공식 채점은 격리된 Linux ARM64 Python 3.12.14로 구성했다.

| 60명 동시 제출에서 단계별 P95 | Ubuntu 첫 제출 | Ubuntu 재제출 | Mac 첫 제출 | Mac 재제출 |
| --- | ---: | ---: | ---: | ---: |
| 전송 시작부터 접수까지 | 0.873초 | 1.061초 | 1.073초 | 1.055초 |
| 서버 접수부터 결과 공개까지 | 25.699초 | 25.126초 | 38.152초 | 38.384초 |
| 전송 시작부터 학생 포털 API의 점수 확인까지 | 27.905초 | 28.089초 | 40.134초 | 40.100초 |

각 환경에서 로컬 HTTPS로 한 번씩 측정했다. P95는 60명 중 57명 이상이 해당 단계에 도달한 시간이다. 구간이 겹치므로 합산하지 않는다. 브라우저 화면을 그리는 시간과 학교 네트워크 지연은 측정하지 않았다. 이 수치를 운영체제 성능 순위나 실제 동시 수용 인원 보증에 사용하지 않는다.

- 각 환경에서 채점 작업자 4개가 모의 학생 60명의 첫 제출과 재제출 120건을 처리했다. 점수 상승 30명과 하락 30명, 이전 점수 60건, 실습 ZIP 60건, 두 가지 정산 기준의 내보내기와 로그아웃을 대조했다.
- Ubuntu에서 신규 설치·반복 설치, MFA, 백업, R10.34 → R10.35 갱신과 복귀를 통과했다. 별도 검사에서 설치 파일 12개를 변경하고 차이가 표시되는지 확인했다. 원복 후 보고서 해시가 최초 설치와 일치했다.
- 전달 화면에서 3종의 ZIP을 내려받고 같은 크기의 내용 변경을 거부했다. 서명 검증에는 폐기한 시험 키만 사용했다.
- 검토 대상 구성 항목은 230건이다. 패키지 안에서 직접 고지를 찾지 못한 5건은 `@img/sharp-libvips-linux-arm64`, `@next/env`, `@next/swc-linux-arm64-gnu`, `client-only`, `saxes`다. 설치 화면에서 **고지 유형 → 직접 고지 없음**으로 찾는다. 원문 적용 범위와 재배포 조건 검토, 발행자 서명, 실습실 인수 및 운영 승인이 남아 있다.

## 시험 재현

Ubuntu 평가 ZIP을 확인한 후 압축을 푼 최상위에서 실행한다. 운영 서비스가 없는 전용 시험 장비와 일반 사용자 계정이 필요하다. `--check` 전에 `START.html`의 채점 이미지 준비를 마친다. 결과는 새 파일에만 쓴다. 이전 버전 ZIP을 풀어 얻은 설치 파일이 있는 경우에만 갱신 시험을 추가로 실행한다.

```sh
set -eu
umask 077
sha256sum -c SHA256SUMS
python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz --check
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
kit=Autograde-Institution-Python.tar.gz
digest=cef5def4adee5cd9b5d2c7044144f8666de25ab6f17fd2f0299919781a5f7493
python3.12 -ISB check-python-institution.pyz --kit "$kit" --sha256 "$digest" \
  --image "$image" --web-class-size 60 --report ubuntu-web60.json
```

```sh
python3.12 -ISB check-python-institution.pyz --kit "$kit" --sha256 "$digest" \
  --image "$image" --previous ../R10.34/Autograde-Institution-Python.tar.gz \
  --previous-sha256 eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9 \
  --report upgrade.json
```

점검 기록의 `passed`와 각 `runs[].checks`를 확인한다. `production_approved`는 시험을 통과해도 `false`다. 새 기록은 시작 시각과 측정값이 달라진다. 아래 시험 파일의 해시를 새 시험에 맞춰 덮어쓰지 않는다.

```text
88d58e755c3f3a151bd7efa63723806e74e2a624b2d5c263bf7f7aa5250cee97  Autograde-Portal-R10.35-ubuntu-arm64.zip
0046763040c97846b7a764be3fdcefe869c7a3ea80216447be37e3503a937603  handoff/verification/delivery.json
cb0fccf83aac06675e351c305a64d3b39b18f3463ee44544d1a6bc0f49c6345f  ubuntu-web60.json
4e0e0abbf97c83686de09807bab96324281cb3d73ee884d1657a920817c44665  upgrade.json
ed91dbe05474c76247a59738333edacc2916eda68e02d13cd76a78e2a18982f7  HOSTS.html
```

평가판 담당자는 저장소의 `scripts/collect_ubuntu_materials.py`로 해당 설치의 wheel과 npm 캐시에서 고지 자료를 수집한다. `scripts/build_ubuntu_evaluation.py`는 검토한 설치·변경·복원 기록과 자료 해시가 맞는 경우에만 지정된 Ubuntu ZIP을 만든다. `scripts/render_portal_hosts.py`로 Mac 기록과 검토한 Ubuntu 기록을 대조하고 [수신자별 전달 절차](python-portal-delivery.md)에 따라 자료실을 구성한다.
