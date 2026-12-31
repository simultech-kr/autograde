# Ubuntu 수업 서버 설치 전 점검과 x86-64 수업 검증

[오프라인 점검 화면](assets/seat131/readiness.html) · [설치 담당자 안내](../operations/ubuntu-course-readiness.md) · [점검 준비 화면](assets/seat131/review/prepare.png) · [필수 조치와 권장 사항](assets/seat131/review/issues-1280.png) · [휴대폰 예시](assets/seat131/review/issues-375.png)

대상은 `ac34029ae9c2` 기관 검토판입니다. [앞선 시험](ubuntu-course-delivery.md)에서는 ARM64 가상 서버의 수업 흐름과 AMD64 컨테이너의 빌드·HTTP를 확인했습니다. 이번 시험은 같은 ZIP의 등록 지문을 확인한 다음, 별도 x86-64 가상 서버에 자체 Docker 엔진을 띄워 채점까지 수행합니다. 운영 서버와 학교 네트워크에는 연결하지 않습니다.

## 설치 전 진단

| 시험 | 확인 내용 |
| --- | --- |
| [Chrome 오프라인 시험](assets/seat131/review/summary.json) | 320·375·768·1024·1280px, 밝은·어두운 테마에서 서버 단독과 ZIP 4종의 명령, 선택 변경 시 이전 판정 초기화, 권한 거부 시 직접 복사, 상태 정렬과 인쇄 호출을 확인했습니다. 외부 요청은 0건입니다. 실제 파일로 받은 점검기와 원본을 대조했습니다. 복사와 인쇄는 대체 호출을 사용했습니다. |
| 기록 거부 | 각 화면에서 불완전한 JSON, 용량 초과, 다른 버전, 종합 결과 모순, 운영 승인 표시, 항목 누락, 잘못된 CPU 자료형, ZIP 일치 표시 모순, 중복된 항목을 확인했습니다. 유효한 기록 다음에 이 파일들을 열어 직전 통과 표시가 남지 않는지 검사했습니다. 기록의 문구는 화면에 삽입하지 않습니다. JSON은 서명된 인수 증빙이 아닙니다. |
| [실제 설치 전 차단 시험](assets/seat131/blockers.json) | Ubuntu AMD64 컨테이너에서 설치 계정으로 실행했습니다. 원본 표준판 ZIP은 통과했지만 Node.js·npm·Docker가 없고 18082번 포트가 사용 중이어서 정확히 네 가지를 필수 확인으로 표시했습니다. 소켓을 닫은 뒤 하드링크된 ZIP과 끝의 한 바이트가 바뀐 ZIP을 각각 거부했습니다. 컨테이너 안의 합성 사본만 바꿨습니다. |
| [회귀시험](assets/seat131/regression/summary.json) | 설치·인수·임시 파일 정리 시험 573건과 점검기·화면 생성·합성 x86-64 기록에 관한 67건이 모두 통과했습니다. 최초 브라우저 시험에서 CPU와 판을 뒤바꿔 읽은 시험 코드를 수정했습니다. Docker Desktop의 비활성 터널은 연결된 인터페이스가 아니므로 활성 루프백과 외부 경로 부재를 확인하도록 컨테이너 시험을 수정했습니다. |

## 가상 서버의 인수 범위

Apple Silicon에서 보관한 Ubuntu 24.04.5 x86-64 커널과 QEMU TCG, Nehalem-v1 가상 CPU 2개, Node.js 24.18.0과 동봉된 npm을 사용했습니다. [이전 판의 실행 환경 비교](classroom-62.md#ubuntu-x86-64-신규-설치)에서 완료된 조합입니다. 이 버전을 기관의 유일한 선택으로 고정하지 않습니다. 실제 설치판의 실행 제한 시간과 채점 설정은 유지하고 에뮬레이션을 기다리는 시험 클라이언트의 대기 시간만 조정했습니다. 운영 패키지의 내용 및 발행 지문은 바꾸지 않았습니다.

| 검증 단계 | 결과 |
| --- | --- |
| [표준판](assets/seat131/standard/summary.json) | 최초 시도에 설치·합성 수업·재기동·백업 대조를 완료했습니다. |
| [Google 연동판 1차](assets/seat131/google-first.json) | 설치 전 점검과 의존성 설치 후 Next.js의 webpack 빌드 작업자가 SIGSEGV로 종료됐습니다. 채점과 수업 단계에는 도달하지 못했습니다. |
| [Google 연동판 2차](assets/seat131/google/summary.json) | 동일한 입력 TAR, Node.js와 시험 스크립트를 지문으로 대조하고 파일을 복제해 새 가상 서버에서 완료했습니다. Google 설정이 없을 때 기동 거부를 확인한 다음 합성 설정으로 기동했습니다. 외부 계정은 사용하지 않았습니다. |

**두 판에서 완료한 절차**는 다음과 같습니다.

1. 서로 다른 빈 가상 서버에서 CPU와 설치 파일, 내부 포트, Docker 권한을 확인했습니다. 설치 전 채점기가 없으면 거부하는지 확인한 후 각 판에서 독립적으로 이미지를 등록했습니다. 설치 성공 후 같은 설정은 재설치 없이 통과하고 바뀐 설정은 거부했습니다.
2. Docker가 고정 정답과 오답을 각 5항목으로 채점해 100점과 0점을 반환했습니다. 관리자를 생성하고 Nginx HTTPS와 내부 8개 경로를 대조했습니다. 관리자 MFA, 분반 개설, 합성 학생의 가입과 활성화, 과제 검증과 공개를 확인했습니다.
3. 학생이 IDE용 API로 과제를 수락하고 시작 파일을 받은 뒤 서로 다른 코드로 두 번 제출했습니다. 수업 개요의 수락·제출 인원이 (0,0) → (1,0) → (1,1) → (1,1)로 바뀌었습니다. 학생 포털·API와 교수자 정산 CSV에서 최신 60점, 이전 최고 100점을 대조하고 로그아웃과 API 권한 해제를 확인했습니다.
4. 서비스 재기동 뒤 HTTPS를 확인하고 서비스를 중지했습니다. 백업의 틀린 지문을 거부한 뒤 정상 백업으로 임시 복원 연습을 실행했습니다. 계정 이력과 접수·채점·공개 각 2건이 일치했습니다. 영구 복원을 수행하지 않아 `restored=false`가 정상입니다.

[두 CPU의 결과 대조와 용량 기록](assets/seat131/storage.json)에서 수업·정산·백업 결과와 서버 원본 지문이 일치했습니다. 두 번의 성공한 실행에서 지운 호스트 임시 파일의 논리 크기는 451,205,300바이트입니다. 첫 실패의 재현용 로그와 결과 디스크는 무손실 압축을 풀어 다시 대조했고, 해당 파일과 요약 기록은 총 6,787바이트를 개발 PC에 별도 보존했습니다. APFS 복제본과 게스트 디스크의 논리 크기를 실제 회수한 여유 공간으로 합산하지 않았습니다.

**판정은 기관 검토 가능, 출하 보류입니다.** Google 판의 첫 빌드 종료 원인은 확인되지 않았습니다. 같은 입력의 재시험 통과만으로 해결됐다고 판단할 수 없습니다. 실물 서버에서 양쪽 판의 반복 빌드와 서비스 기동을 확인하세요. [빌드 중단 시 보존할 정보](../operations/ubuntu-course-readiness.md#점검을-통과한-뒤-웹-빌드가-중단될-때)를 참고하세요.

표준판에 사용한 초기 점검기는 SHA-256이 `ddac978c…`로 시작합니다. 이후 일반 파일의 하드링크와 전달 폴더 아래 도구를 거부하도록 보완했습니다. 표준판의 최초 기록은 정확히 해당 기록의 지문이 맞는 경우에만 이전 입력으로 대조합니다. 새 시험은 현재 점검기를 사용합니다. 표준판의 최종 점검기 검사는 위 별도 차단 시험을 참조하세요.

**출하 전 실물 확인**은 기관의 실제 서버와 좌석에서 진행합니다. 가상화 시험은 실물 Intel·AMD 장비의 성능이나 외부 접속을 보장하지 않습니다. 설치한 장비를 재부팅한 뒤 외부 HTTPS·기관 인증서, 별도 IDE 두 좌석의 수령·제출·교대와 종료 후 로컬 정보 삭제, 동시 접수, 별도 장비의 실제 복원과 재제출을 확인하세요. Google 옵션은 실제 기관 계정으로 로그인·Classroom 권한 허용 및 철회까지 점검합니다. 승인된 공급자 서명과 현장 인수 확인은 별도입니다.

## 기록만 대조

저장소 루트에서 실행합니다. 설치판 재생성, Docker 기동, 서비스 변경 없이 도구·기록과 이전 ARM64 결과를 확인합니다. 생성된 `storage.json`에는 이번 두 시험의 호스트 임시 파일 크기만 합산합니다. 컨테이너 내부의 가상 디스크, 물리 디스크 여유 공간이나 구판 시험을 합치지 않습니다.

<!-- seat131-note -->
**소스 대조 범위** · [당시 소스 목록](assets/seat131/source.sha256) 17개 가운데 14개는 직접 확인합니다. 이 문서도 목록에 포함되어 있어 이번에 수정한 안내와 명령만 메모리에서 되돌린 후 15번째 지문을 확인합니다.

이후 현황판과 공용 좌석용 설치판을 지원하면서 화면 생성기 `scripts/ubuntu_course_review.py`와 브라우저 시험 `tests/isolated/check_course_review.py`가 변경됐습니다. 두 파일은 당시 지문만 남아 있어 **seat131 당시 원본 두 개를 직접 대조할 수 없습니다.** 이 두 경로만 [seat151 소스 목록](assets/seat151/source.sha256)으로 현재 파일을 검사합니다. [당시 생성한 화면](assets/seat131/readiness.html), 점검기, 두 설치판의 채점·재제출 및 정리 기록은 계속 seat131 자료로 대조합니다.

<!-- seat131-note-end -->
```bash
set -eu
proof=docs/testing/assets/seat131
media=../output
release=ac34029ae9c2
catalog="$media/Autograde-Ubuntu-Delivery-$release"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
# seat131-check
set -o pipefail
python3.12 -ISB - <<'CHECK'
from hashlib import sha256
from pathlib import Path

def inventory(seat, pin):
    raw = Path(f"docs/testing/assets/seat{seat}/source.sha256").read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise SystemExit(f"seat{seat} 소스 목록이 변경됐습니다.")
    return {name: digest for digest, name in (line.split("  ") for line in raw.decode().splitlines())}

original = inventory(131, "d111adb1d5400b42741eb41fb9ea3c476b4911057ba14c15f1276e7e17b2c020")
later = inventory(151, "1f3a210aa27288b7a865e8ee9aa872fb5da821a4bcba808cd615e982298b36f1")
changed = {"scripts/ubuntu_course_review.py", "tests/isolated/check_course_review.py"}
for name, pin in original.items():
    data = Path(name).read_bytes()
    if name == "docs/testing/ubuntu-course-readiness.md":
        before, rest = data.split(b"<!-- seat131-note -->\n")
        data = before + rest.split(b"<!-- seat131-note-end -->\n")[1]
        before, rest = data.split(b"# seat131-check\n")
        data = before + b'shasum -a 256 -c "$proof/source.sha256"\n' + rest.split(b"# seat131-check-end\n")[1]
    if sha256(data).hexdigest() != (later[name] if name in changed else pin):
        raise SystemExit(f"지문 불일치 · {name}")
print("seat131 소스 15개 및 seat151 기준의 변경된 두 스크립트 일치")
CHECK
# seat131-check-end
(cd "$media" && shasum -a 256 -c ../autograde/docs/testing/assets/seat131/media.sha256)
python3.12 -ISB tests/isolated/check_course_readiness_records.py \
  --media "$media" --previous docs/testing/assets/seat130 --evidence "$proof" | cmp - "$proof/storage.json"
```

[기존 설치판 전체의 기록 대조](ubuntu-course-delivery.md#기록만-대조)는 별도로 유지합니다.

## 변경한 범위만 다시 시험

점검 화면은 아래처럼 새 폴더에서 생성합니다. 기존 인수 기록을 덮어쓰지 않습니다. 설치판 검증 경로에는 문서나 점검기를 넣지 않습니다.

```bash
set -eu
run=$(mktemp -d "$PWD/build/ubuntu-preflight.XXXXXXXX")
qa=.cache/asgi-acceptance/bin/python
python3.12 -ISB scripts/ubuntu_course_review.py --catalog "$catalog" --output "$run/readiness.html"
"$qa" -IB tests/isolated/check_course_review.py --page "$run/readiness.html" --catalog "$catalog" --output "$run/review"
"$qa" -IB tests/isolated/check_course_readiness_records.py --media "$media" --regression "$run/regression"
```

서버와 설치 경로를 다시 시험할 때만 다음을 사용합니다. 준비된 개발용 Apple Silicon Mac과 로컬 전용 빌더·이미지, 검증된 Linux x64 Node 원본이 필요합니다. 일반 기관 PC에서 실행하지 마세요. 다른 CPU나 빌더를 임의로 지정하지 않습니다. 가상 서버가 정상 종료하고 새 기록을 확인한 뒤 다음 판을 진행합니다. 실패한 작업을 지우거나 기존 디렉터리에서 시작하지 마세요.

```bash
set -eu
vm=tests/isolated/classroom_vm
work=build/fresh80-amd/builder3
node=build/field82/node-v24.18.0-linux-x64.tar.gz
python3.12 -ISB "$vm/check_course_blockers.py" --work "$work" --media "$media" --output "$run/blockers.json"
for edition in standard google; do
  python3.12 -ISB "$vm/check_course_x86.py" --edition "$edition" --work "$work" --node "$node" \
    --media "$media" --output "$run/$edition"
  python3.12 -ISB "$vm/check_course_x86.py" --edition "$edition" --media "$media" --output "$run/$edition" --verify
done
python3.12 -ISB tests/isolated/check_course_readiness_records.py \
  --media "$media" --previous docs/testing/assets/seat130 --evidence "$run"
```

