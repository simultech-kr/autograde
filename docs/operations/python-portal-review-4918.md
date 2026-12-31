# Python 수업용 R10.49.18 재검증

**교수자 대면 시연은 진행할 수 있습니다. 기관 판매 승인은 보류합니다.** 수업에는 모의 학생을 사용합니다. 서비스 중인 학교 서버에 시험 도구를 적용하지 마세요.

## 시연 담당자

1. 준비된 Apple Silicon Mac에서 Docker Desktop을 시작하고 `피드백 수업 시작.command`를 더블클릭합니다. Chrome의 수업 전환 창에서 교수자를 선택합니다.
2. 자전거 대여료의 **테스트 3 → 실패 3명 → 공통 피드백 작성**에서 A와 B를 선택합니다. 공개 전 명단과 내용을 확인하고 두 학생에게만 공개합니다.
3. A가 40분과 41분을 비교해 추가 과금 계산을 고칩니다. 예제 실행으로 점수가 바뀌지 않는 것을 먼저 보고 공식 제출합니다.
4. A의 최신 점수 100점과 이전 최고 60점, B의 재제출 대기, C의 힌트 미수신을 확인합니다. 교수자 화면에서 수정한 두 줄을 비교합니다.
5. **시연 종료 → 종료하고 삭제**로 마칩니다. 임시 분반은 사라집니다. 직접 내보낸 파일과 촬영한 안내 화면은 남습니다.

Mac 전용 준비본에는 교수자 정답과 비공개 테스트가 들어 있습니다. 폴더를 학생에게 배포하지 마세요. 설치 폴더 옆의 다른 장비용 자료와 구분합니다. 별도 컴퓨터에 복사해 실행하는 독립 앱이 아닙니다. Chrome이 준비되지 않았거나 채점기를 시작할 수 없을 때는 `수업 시연 안내.html`로 같은 수업의 아홉 단계를 설명할 수 있습니다.

## 전산 담당자

준비 도구와 서버 버전을 구분합니다. 두 준비 ZIP은 같은 이름을 사용하므로 별도 폴더에 보관하고 SHA-256으로 식별합니다.

| 항목 | SHA-256 |
| --- | --- |
| R10.49.18 최초 준비 ZIP | `481dcb9f8a09e9021250d4d7a32088ee17b01867ae1fe43bbe31b56f6ab62eee` |
| 판 선택을 유지하는 준비 ZIP | `7bd976f1a2727b4edda8ba7299f4d08b64a8ec16510c25241a1917ccfdbf4529` |
| 두 ZIP의 동일한 내부 기관 ZIP | `7f27bac5d1f5c5ad040d967f1df5a602a316104cf147dd203d17d95e85e7a346` |
| 시험용 웹 교체 후보의 provenance.json | `0324ca5c4e4fd362a1d60db7d6003fcaedbfc439709813822a5d1a3229a55013` |

새 준비 ZIP을 새 폴더에 풀고 `START.html`에서 설치판, 장비, 오프라인 여부를 고릅니다. 의존성 ZIP은 최초 배포본의 `operations/offline/<판>/<장비>.zip`을 해당 수령 폴더의 `offline/<판>/<장비>.zip`에 둡니다. 준비 후 **server/INSTALL.md**만 따라가세요. 준비한 판과 경로가 일치해야 신규 전개가 진행됩니다. `--stage-install`은 파일을 전개합니다. 실제 기관 설정이나 서비스 기동까지 승인하는 단계가 아닙니다.

준비 ZIP 교체만으로 서버 코드, 웹 의존성, 실행 중인 서비스는 바뀌지 않습니다. 격리 채점기 기동 오류의 원인·조치 안내는 다음 서버 빌드용 소스에 들어 있습니다.

## 개발·품질 담당자

기존 Next.js 16.4.6 내장 semver 7.3.2는 [GitHub 권고문](https://github.com/advisories/GHSA-rfgr-cjwv-66j6)의 영향 범위에 포함됩니다. 실제 서비스에서 해당 경로의 악용 가능성을 판정한 것은 아닙니다. 재현 도구는 [Next.js 빌드 구성](https://github.com/vercel/next.js/blob/v16.4.6/packages/next/taskfile.js#L1863-L1868)을 기준으로 기존 파일과 동일한 결과를 확인한 후 7.8.6을 별도 컴파일합니다. 원본 ZIP, 잠금 파일 및 원본의 SBOM은 유지합니다.

Mac에서 최초 배포본을 이용해 **내부 시험본**을 별도 경로에 만들 수 있습니다. [Mac 실시간 수업 설치 조건](python-live-4918.md)을 먼저 확인하세요. 아래의 첫 명령은 인터넷을 사용합니다. 미리 검토한 입력 파일 다섯 개를 보유했다면 `--inputs`로 그 디렉터리를 지정해 인터넷 없이 빌드합니다.

```bash
python3.12 -IB scripts/next_semver_rebuild.py build --output ./candidate
python3.12 -IB scripts/prepare_faculty_live_4918.py \
  --delivery ../output/Autograde-Python-R10.49.18 \
  --output "$HOME/Autograde-Mac-Review-4918" --candidate ./candidate
```

교체는 별도 시험 복사본의 npm 설치 직후, 첫 빌드 전에만 합니다. Next 패키지 정보와 원본 세 파일의 해시를 확인한 뒤 원자적으로 교체합니다. 빌드 후 다시 검증하고 시연 실행 때도 파일을 대조합니다. 교체가 실패하면 해당 시험본을 사용하지 마세요. 최초 배포 ZIP에서 새 시험 폴더에 다시 설치할 수 있습니다. `npm ci`를 다시 실행하면 원본이 복구되어 교체 효력이 사라집니다.

Ubuntu 시험에는 로컬 Ubuntu 24.04 amd64 이미지 ID와 CPython 3.12의 bin/lib 묶음, [Node.js 26.15.1 Linux x64 배포본](https://nodejs.org/en/blog/release/v26.15.1)이 필요합니다. 승인된 파일의 해시는 `tests/isolated/check_ubuntu_portal.py`를 확인하세요. 아래 명령은 기관 서버가 아닌 별도 QA 장비에서 실행합니다.

```bash
for edition in standard google; do
  python3.12 -ISB tests/isolated/check_ubuntu_portal.py \
    --edition "$edition" --setup "$NEW_SETUP_ZIP" \
    --offline "$ORIGINAL_DELIVERY/operations/offline/$edition/ubuntu-amd64.zip" \
    --runtime "$CPYTHON_TAR" --node "$NODE_TARBALL" \
    --ubuntu-image "$LOCAL_UBUNTU_IMAGE_ID" --candidate ./candidate || exit 1
done
```

외부망과 호스트 폴더를 연결하지 않은 Ubuntu 24.04.5 x86-64 컨테이너에서 두 판을 검사했습니다. Apple Silicon에서 실행한 게스트입니다. 실제 배포 도구로 가상환경·wheel 설치와 원본 웹 빌드를 수행하고 별도 복사본에서 교체 후보를 빌드합니다. 각각 교수자·학생 화면, 상태 API, JS·CSS 16개를 HTTP로 점검합니다. 격리 채점기가 없을 때 정식 모드의 기동 거부를 먼저 확인합니다. 로그인 검사는 별도 임시 설정의 내장 HTTP 서버로 수행하며 두 합성 계정의 세션 분리를 확인합니다. 이 과정에서 Ubuntu 채점이나 운영 서버의 TLS·ASGI 경유 로그인은 검증하지 않습니다.

## 판매 승인에 필요한 추가 증빙

- 대상 Ubuntu 실기기에서 승인된 채점기와 TLS·Nginx를 연결해 실제 실습실 좌석의 동시 제출, 재제출, 교대와 별도 장비 백업 복원을 인수합니다.
- Google 기능을 판매 범위에 포함하면 기관이 승인한 별도 계정으로 OAuth 동의, 학번 매칭, Classroom 수업 조회와 권한 철회를 검증합니다.
- 교체본을 정식 배포하려면 설치·업데이트 시 교체 유지, 각 의존성 배포본의 구성과 라이선스 명세, 출처, 서명과 롤백을 확정해야 합니다. 공급처가 수정한 정식 Next.js가 준비되면 내장 파일을 재검증합니다.
- 판매 패키지와 시연본을 구분하고 담당 교수가 지원 없이 실제 수업의 준비·진행·정산을 끝낼 수 있는지 인수합니다.

