"""Build the offline, read-only classroom handover from the pinned operations ZIP."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_handoff as handoff
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot.operations_guide import article
from scripts.ubuntu_release import BOARD, resolve
from scripts import build_board_restore_setup as replacement

TEMPLATE = ROOT / "scripts/portal_installer/ubuntu_board_restore.html"
ERROR = "수업 현황판의 운영 ZIP과 복원 점검표의 판·지문·경로를 확인하세요."
STEPS = (
    ("source", "원본 A", "최종 백업", "자동 시작과 쓰기를 멈춘 후 마지막 백업과 원본 대장을 대조합니다.", 3),
    ("target", "교체 장비 B", "복원 전", "빈 장비에 같은 설정으로 복원을 준비하고 A의 최신 data 사본과 백업을 대조합니다.", 4),
    ("restored", "교체 장비 B", "복원 직후", "승인 후 한 번만 복원합니다. 시작하거나 새 백업을 만들기 전에 대조합니다.", 5),
)


def step(number, phase, host, label, hint, anchor):
    return f'''<section id="step-{phase}" data-state="locked">
<div class="row"><b class="number">{number:02d} · {host}</b><span class="badge" id="state-{phase}">대기</span></div>
<h3>{label}</h3><p>{hint}</p><a href="#transfer-{anchor}">절차와 명령 보기</a>
<div class="entry"><label for="pin-{phase}">{phase} 단계의 report_sha256</label>
<input id="pin-{phase}" type="text" placeholder="별도 보관한 지문 64자"
    spellcheck="false" autocomplete="off" autocapitalize="off" aria-describedby="alert" disabled>
<button type="button" id="pick-{phase}" disabled>{phase}.json 열기</button>
<input hidden type="file" id="file-{phase}" accept=".json,application/json" aria-label="{label} 점검 기록" disabled>
</div></section>'''


def operations_guide(manual):
    # TRANSFER.md originally prepared B with the standalone deployment script.
    # The integrated intake has its own restore-only command, offline package
    # cache and layout. Keep the other steps tied to the shipped article.
    begin = manual.index("A와 같은 ZIP을 설치 안내서")
    end = manual.index("`result.restore_pending=true`", begin)
    manual = manual[:begin] + """A와 같은 판·CPU·로그인 방식을 확인하세요. 통합 수령본의 서명과 준비 폴더의 파일 지문을 확인합니다. 새 장비라면 B의 설치 전용 계정으로 **별도 터미널**에서 `autograde-new/START.html`을 따라 설정 파일 준비, 채점 이미지 등록과 설치 전 점검까지만 진행합니다. 이미 복원 대기 중이면 준비 작업을 반복하지 말고 아래 `inspect`부터 다시 확인하세요.

- `autograde-new/classroom-setup/classroom.local`에서 기관 ID와 설치 경로는 A와 같아야 합니다. B의 TLS 인증서와 키를 별도로 준비하세요. 배포 코드는 `autograde-new/classroom-setup/Autograde-Institution-Python/source`에 있습니다.
- **일반 설치, 설치 재시도, 관리자 생성과 시작은 하지 마세요.** 신뢰 경로로 따로 받은 복원 준비 도구를 `autograde-new`의 상위 폴더에 두고 별도 지문과 대조하세요. 기존 전용 폴더와 설치 폴더를 혼용하지 마세요.
- B에서 1단계의 전용 폴더와 변수들을 준비한 터미널로 돌아옵니다. 2단계에서 전달한 `source.json`을 B 설치 계정 소유인 전용 폴더(0700)에 파일 권한 0600으로 두세요. 현재 위치를 `autograde-new`로 옮깁니다. 아래 점검 명령은 상단에서 원본 기록을 대조하면 나타납니다.

```bash
COMMAND_FOR_RESTORE
```

**점검 결과가 new인 경우에만** 같은 명령의 `inspect`를 `install`로 바꿔 한 번 실행합니다. 이미 `restore-pending`이면 설치를 건너뜁니다. 실패하거나 다른 상태가 나오면 경로와 자료를 보존하고 점검하세요. 설치 후 상태를 확인합니다.

```bash
python3.12 -ESB "$cli" status --profile "$profile"
```

""" + manual[end:]
    heading = "## 5. 학생 접속을 열기 전"
    start = manual.index(heading)
    following = manual.index("2. 관리자와 합성 학생", start)
    manual = manual[:start] + heading + """

원본 A를 중지한 채 교체 장비 B에는 시험 좌석만 연결하세요. 첫 관리자를 등록하지 않고 1단계에서 지정한 설치 경로를 사용합니다. **Google 연동판만** B의 인증 파일과 승인 주소를 확인하고 아래 검사를 실행합니다. 표준판은 건너뛰세요.

```bash
python3.12 -ESB "$cli" check-google --profile "$profile"
```

Google 설정의 `result.google_client_ready=true`는 오프라인 점검 결과입니다. `result.redirect_uri`가 승인된 주소인지 확인합니다. 로그인과 선택한 Classroom 권한은 기동 후 기관 시험 계정으로 확인하세요. B만 수동으로 시작합니다.

```bash
python3.12 -ESB "$cli" start --profile "$profile"
python3.12 -ESB "$cli" status --profile "$profile"
```

`result.running=true`를 확인하고 전산 담당자가 TLS와 프록시 연결을 점검합니다. 기관 프록시를 쓰면 다음 한 줄을 건너뜁니다. 전용 프록시를 승인받고 인증서와 빈 포트를 사용할 수 있을 때만 실행하세요.

```bash
python3.12 -ESB "$cli" proxy-start --profile "$profile"
```

웹과 API의 내부 연결 및 HTTPS를 확인합니다.

```bash
python3.12 -ESB "$cli" check --profile "$profile"
```

1. `ok=true`와 `result.internal`, `result.https`의 각 항목을 확인하고 시험할 분반을 선택하세요. 자동 시작은 B에서 별도로 구성합니다.
""" + manual[following:]
    guide = article("transfer", manual)
    _require(guide.count("COMMAND_FOR_RESTORE") == 1 and "--for-restore" not in guide, ERROR)
    return guide.replace("COMMAND_FOR_RESTORE",
                         '<span id="inspect">원본 A의 점검 기록을 먼저 대조하세요.</span>')


def render(media, release=BOARD):
    _require(release == BOARD and media.resolve(strict=True) == media, ERROR)
    profile = resolve(release)
    profile.check_evidence()
    # Read the exact guide shipped with the approved operations tool, not a
    # current documentation checkout. Do not run or extract any ZIP member.
    raw = _read(media / (profile.kit + ".zip"), 1 << 20)
    _require(sha256(raw).hexdigest() == profile.operations, ERROR)
    with ZipFile(BytesIO(raw)) as kit:
        manual = kit.read(profile.kit + "/TRANSFER.md").decode()
        tool = kit.read(profile.kit + "/Autograde-Transfer.pyz")
    setup_digest = sha256(replacement.build()).hexdigest()
    guide = operations_guide(manual)
    _require(all(f'id="transfer-{i}"' in guide for i in range(1, 8)), ERROR)
    guide = guide.replace('<button class="copy" type="button">명령 복사</button>', '')
    guide = guide.replace('<h1 tabindex="-1">', '<h2 tabindex="-1">').replace('</h1>', '</h2>')
    body = _read(TEMPLATE, 65536).decode()
    steps = "".join(step(i, *values) for i, values in enumerate(STEPS, start=1))
    for key, value in (("RELEASE", release), ("BOARD", release), ("GUIDE", guide), ("STEPS", steps),
                       ("TOOL", sha256(tool).hexdigest()), ("ZIP", profile.operations), ("SETUP", setup_digest)):
        marker = f"@@{key}@@"
        _require(body.count(marker) == 1, ERROR)
        body = body.replace(marker, value)
    for tag in ("script", "style"):
        start, stop, key = f"<{tag}>", f"</{tag}>", f"@@{tag.upper()}@@"
        _require(body.count(start) == body.count(stop) == body.count(key) == 1, ERROR)
        data = body.split(start)[1].split(stop)[0].encode()
        body = body.replace(key, b64encode(sha256(data).digest()).decode("ascii"))
    _require("@@" not in body, ERROR)
    return body.encode()


def publish(media, target, *, verify, release=BOARD):
    _require(target.name == f"Autograde-Ubuntu-Restore-{BOARD}.html"
             and target.parent.resolve(strict=True) == target.parent, ERROR)
    if not verify:
        handoff._new(media, target, media / ("Autograde-Ubuntu-Intake-" + BOARD), media / resolve(BOARD).kit)
    page = render(media, release)
    if not verify:
        _write(target, page)
    _require(_read(target, len(page)) == page, ERROR)
    return sha256(page).hexdigest()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--release", choices=(BOARD,), action="append", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=_cli_path)
    group.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if len(args.release) != 1:
        parser.error("판은 한 번만 지정하세요.")
    os.umask(0o077)
    file = args.output or args.verify
    print(publish(args.media, file, verify=bool(args.verify), release=args.release[0]), file.name)
