# Python 수업 서버 복원과 학생별 제출본 대조

[교체 서버 설치 절차](../operations/installed-submissions.md#교체-서버에-복원할-때) · [시험 기록 지문](assets/seat106/SHA256SUMS) · [개발 사본 정리](assets/seat106/storage.json)

2026년 12월 29일 한국 시간 · 기관 설치용 내부 평가판 · Apple Silicon Mac 한 대

**마감 뒤에도 학생 본인이 두 번 제출한 원본과 점수를 확인할 수 있는지 검증했습니다.** 같은 Mac에서 원래 서버를 중지하고 경로를 옮긴 후 원래 절대 경로에 빈 서버를 새로 설치했습니다. 복원한 DB가 원본과 다른 파일인지 확인했습니다. 별도 물리 장비, 학교 네트워크, 외부 Google 인증, Windows 실물 좌석까지 검증한 결과는 아닙니다.

## 전달본

[설치판 제작 정보](assets/seat106/release.json) · [지정한 소스 입력](assets/seat106/source.json) · [두 번 제작한 결과](assets/seat106/build.json)

| 전달 폴더 | 파일 | SHA-256 |
| --- | --- | --- |
| `Autograde-Portal-Python-5a5da6358baf` | `Autograde-Portal-standard.zip` | `471bec30b28aec2fae41f67861130e70f8e73c6b3d5ffbf91c99396a899f86cb` |
| 같은 폴더 | `Autograde-Portal-google.zip` | `a41c9cb4c96532b50682f56a58bee3218bbda962f1e876daefb99385fdfe9a00` |
| `Autograde-Portal-Python-5a5da6358baf-Source` | `server.bundle` | `eb646073b27f9866b942f4f484266d8dd890695efddc0b8e514b26b766204a2c` |

`5a5da6358baf`은 설치·빌드에 필요한 파일로 구성한 평가용 스냅숏 식별자입니다. Git 원격 브랜치 이름이나 운영 승인 번호로 사용하지 않습니다. **이전 설치판에서 만든 백업은 해당 판에서 복원**합니다. 새 배포 도구를 사용하려면 버전 갱신 절차와 복원 시험을 따로 진행합니다.

## 확인 결과

| 확인한 동작 | [표준판](assets/seat106/standard.json) | [Google 선택판](assets/seat106/google.json) |
| --- | ---: | ---: |
| 웹 / IDE 프로토콜 모의 학생 | 20 / 20명 | 20 / 20명 |
| 마감 직전 재제출 후 재시작 시 남은 건 | 38건 | 38건 |
| 새 서버에서 소유자·시각·코드·점수를 대조한 공식 제출 | 80건 | 80건 |
| 학생별 제출 ZIP과 원본 코드 일치 | 80건 | 80건 |
| 다른 학생의 제출 ZIP 요청 차단 | 40건 | 40건 |
| 기존 학생 웹 세션 / IDE 토큰 / 교수자 웹 세션 거부 | 40 / 20 / 1건 | 40 / 20 / 1건 |
| 최신·최고 기준별 교수자 CSV와 ZIP 대조 | 모두 일치 | 모두 일치 |
| 복원 후 모의 IDE 재제출 점수 / 이전 최고 | 60 / 100점 | 60 / 100점 |
| 교체 서버에서 새로 만든 백업의 접수 | 81건 | 81건 |

- [이전 시험과 같은 제출 시나리오](installed-submissions.md)를 두 설치판에서 각각 재실행했습니다. 실제 로컬 HTTPS와 격리된 Linux 채점 작업자 2개를 사용했습니다. 서버 프로세스를 중단하고 재시작해 마감 후 접수 내역을 확인했습니다.
- 각 학생의 답안은 고유합니다. **첫 제출 60점, 이후 100점**인 경우 첫 제출은 최신·최고 기준 모두에서 빠집니다. 그래서 정산 ZIP에 들어간 답안 외에 보관소의 원본 전부를 확인했습니다. DB의 접수·결과·수강 정보를 연결하고 해당 서버 안의 저장 경로, 압축 파일의 크기와 지문, 내부 목록과 `main.py` 바이트를 대조했습니다. 복원 후 학생 계정에서도 직접 내려받아 확인했습니다.
- 복원 대기 중 관리자 생성, 시작, 프록시 시작, 백업 및 서비스 관리자의 직접 기동을 거부했습니다. 잘못된 백업 지문으로 시도한 뒤에도 대상이 비어 있고 잠금 파일이 남지 않았습니다. 같은 경로에서 정확한 지문과 중지된 원본 데이터를 사용해 대조·복원했습니다. 성공 직후에는 중지 상태였습니다.
- 모의 수업에 한해 마감을 연장한 다음 새 수령 코드로 IDE에 연결했습니다. 재제출 후 **첫 백업의 파일 지문이 그대로 유지**되는지 확인했습니다. 운영 수업의 마감은 변경하지 않았습니다.
- [배포·실행기 274건](assets/seat106/deploy.json), [설치 및 복원 관련 223건](assets/seat106/regression.json), [공통 wheel의 작업자 장애 복구 6건](assets/seat106/worker.json)이 통과했습니다. Windows 실행기는 Mac의 PowerShell에서 WSL 호출을 모의했습니다. 작업자 강제 종료 6건은 별도 모의 채점기 시험입니다.
- [설치 화면 20개 조합](assets/seat106/ui.json)은 Chrome에서 320·390·768·1120·1440px, 두 설치 목적과 두 로그인 판을 확인했습니다. 보이는 다운로드와 지문, 선택한 안내, 버튼의 높이와 가로 넘침을 대조했습니다.

## 기록만 대조

저장소 루트에서 실행합니다. ZIP을 풀지 않고 Python 표준 라이브러리로 대조합니다. 새 서버나 시험용 학생을 만들지 않습니다. 파일 지문은 별도 채널에서 받은 지문과도 확인하세요.

```sh
set -eu
media=../output/Autograde-Portal-Python-5a5da6358baf
records=docs/testing/assets/seat106
(cd "$media" && shasum -a 256 -c SHA256SUMS)
(cd "$media-Source" && shasum -a 256 -c SHA256SUMS)
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_worker_commit_operator.py --media "$media" --verify-records "$records"
```

## 교체 과정 재시험

전용 Mac에서 [오프라인 환경 준비](installed-submissions.md#재시험과-정리)를 마친 뒤 실행하세요. 채점 이미지를 미리 준비하고 `offline`을 판별 캐시가 있는 경로로 변경합니다. 실제 수업이 있는 서버에서는 실행하지 마세요. 시험이 만든 관리 프로세스를 중단하며, 대조에 실패하면 전용 시험 경로를 보존합니다.

```sh
set -eu
umask 077
media=../output/Autograde-Portal-Python-5a5da6358baf
offline=/path/to/airgap
py=.cache/asgi-acceptance/bin/python
image=docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6
folder=$(mktemp -d /private/tmp/agcl.XXXXXXXX)
printf '%s\n' "$folder"
for edition in standard google
do
  case "$edition" in
    standard) pin=471bec30b28aec2fae41f67861130e70f8e73c6b3d5ffbf91c99396a899f86cb ;;
    google) pin=a41c9cb4c96532b50682f56a58bee3218bbda962f1e876daefb99385fdfe9a00 ;;
  esac
  "$py" -IB tests/isolated/check_installed_class.py --replacement --operator "$edition" \
    --archive "$media/Autograde-Portal-$edition.zip" --sha256 "$pin" \
    --image "$image" --offline "$offline/$edition" --output "$folder/$edition"
done
"$py" -IB tests/isolated/check_worker_commit_operator.py --media "$media" --output "$folder/worker"
```

판별 성공 기록은 `summary.json`에 남습니다. `replacement`에서 결과를 확인합니다. 원본·교체 설치와 모의 학생의 코드 및 백업은 해당 시험 전용 임시 경로에서만 만들어지며 성공 후 함께 정리됩니다.
