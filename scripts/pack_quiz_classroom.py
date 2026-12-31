"""Build the R10.49.44 offline faculty tour and new-install-only evaluation package."""
import argparse
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import pack_python_classroom as previous
from scripts.python_source_4944 import ARCHIVES, BASE_HASH, ENGINE


NAME = "Autograde-Python-Setup-R10.49.44"
SCRIPTS = ROOT / "scripts"
PINS = {
    "CHECK.json": "9c66382b60de2b143144311e4bceaddb1cada3c7bd20e02370b12fe79c3181ae",
    "README.md": "654873cbe5fccf6bf81768f95cd2a415d631e4a840e53570f701977371b63205",
    **{f"server/{edition}.tar.gz": digest for edition, (_, digest) in ARCHIVES.items()},
}
RECOVERY = {
    "python_source_4930.py": ENGINE,
    "python_source_base_4944.json": BASE_HASH,
    "python_source_4944.py": "6d0ba309c3ff38948df0de86d2ac48303ccf159f8b902432d90d9bd7dd31261f",
}
PREPARE = "20b8e46c302ebb0e24dbc59429c540e906fd6cd6e6e2049aed51d60a0d3f29b8"
LAB = "c82d558b423770e55b1c6e97647b85db338ba0a6acd3c18fd6e5c964b059e308"
ANSWERS = "f1ca7b6448527ea3dcd238b48b1d0f6861657f085f03673ab7f020ded34eff5e"
IMAGES = {
    "python-score-catalog/examples-1320.png": "dbd7272e7ec4e0ef7ba7d1b9faaef87145fd6a4fd422eef85951a79846edd5c1",
    "python-score-catalog/receipt-1320.png": "fc3ddec73e30894cc28c3fa9ccffda9a3df0c44195d46b1e4a91572ae491796c",
    "python-compact-mac-113/student-score-60.png": "46f8589fe9f15b03c9bd063889e7021793f7d11483edc5fb0a5f7cd497f70f06",
    "python-compact-mac-113/student-feedback.png": "24f9e4ea1dcb7aaa05a51762b1ad5179e3cb606ae581902ee51222791541f192",
    "python-compact-mac-113/student-score-100.png": "4dcf71d66ae73e6d4dda33c1064a59ca49a0320ebcff5e5ddb358dfb453644f7",
    "python-compact-mac-113/teacher-comparison.png": "5b06ed02ce86296700255b80ae5194640661e0d5aebba8e1846c0738b8054968",
}
TEMPLATES = {
    "RECOVER.md": "b30eac33fc20f6c69ad62d7bd0df76212ac43e2524233caccec9baaefb68cee0",
    "start.html": "785ca2f39ddab5fc4b154aeb689476e8a47abc9a8117f7390c9c8ef88e639b6e",
    "start.js": "4550091c044226ab4aa6a42095de12c335cd3da3b07e047c359576d488b7cc85",
    "style.css": "1fe2e48582e47207abe54cca26377725c53e00d12df5b0df48cb0ce1c5f13db4",
    "tour.html": "4125a8bf4aba1ec2931a7946e5f05c7ee9a97afd46bcd1cebca57a4c24dd44db",
    "tour.js": "45ed7766b9672f3be8b50465857c5310d2fc74ccb73e08c7ac935ead69edfc84",
}


def asset(name):
    return previous.pin(SCRIPTS / "quiz_handoff" / name, TEMPLATES[name]).decode()


def render(page, **values):
    script = asset(page + ".js")
    values.update(CSS=asset("style.css"), JS=script,
                  JS_PIN=b64encode(sha256(script.encode()).digest()).decode())
    template = asset(page + ".html")
    for key, value in values.items():
        marker = "__" + key + "__"
        if template.count(marker) != 1:
            raise ValueError("Unexpected template slot " + marker)
        template = template.replace(marker, value)
    if re.search(r"__[A-Z0-9_]+__", template):
        raise ValueError("Incomplete guide")
    return template


def walkthrough():
    presenter = previous.pin(SCRIPTS / "bicycle_mac/quiz-presenter.html", ANSWERS).decode()
    values = {}
    for key in ("attempt", "revision"):
        # Preserve whitespace and the escaped Python comparison operators.
        body, = re.findall(r'<textarea id="' + key + r'"[^>]*>(.*?)</textarea>', presenter, re.S)
        values[key.upper()] = body
    for index, (path, pin) in enumerate(IMAGES.items(), 1):
        image = previous.pin(ROOT / "docs/operations/evidence" / path, pin)
        values[f"IMAGE_{index}"] = "data:image/png;base64," + b64encode(image).decode()
    return render("tour", **values)


def lesson(guide):
    """Choose one consistent live path. Do not extract again or switch to an unrelated exercise."""
    intro, install, enrol, create, _, _, _, marks, end = guide.split("\n## ")
    intro += ("\n먼저 `START.html`을 열어 설치할 판을 선택하세요. `Python-Class.html`은 상호작용할 수 있는 화면 안내입니다.\n"
              "Mac 시연판 1.13과 단일 장비용 임시 서버 점검 묶음 `Autograde-Ubuntu-Field-R10.49.44`는 별도입니다.\n")
    _, remaining = install.split("3. `Autograde-Institution-Python/START-HERE.md`")
    install = (install.splitlines()[0] + "\n\n1. 새 시험 장비에서 `START.html`의 **설치 파일 준비**를 한 번만 실행하세요.\n"
               "2. 출력한 `installation/Autograde-Institution-Python/START-HERE.md`" + remaining
               .replace("\n4. ", "\n3. ").replace("\n5. ", "\n4. "))
    create = create.split("2. 1~3문제를 선택한")[0] + """2. **최장 연속 통과**만 선택하고 통과 기준을 **70점**으로 정합니다.
   **문제와 예제 3개**에서 기대 출력을 확인하고 **과제 목록 확인**을 누릅니다.
3. 문제 한 개, 합계 100점과 분반·일정을 확인한 뒤 **비공개 초안 만들기**를 누릅니다.
   조건을 바꾸려면 저장 전에 **조건 수정**을 선택합니다.
4. 학생 대상 화면 공유를 멈춥니다. **초안 열기**에서 문제와 채점 코드를 확인하고 실행에 동의합니다.
   **현재 저장 버전 검증 시작**을 눌러 정답 100점과 예시 오답 60점을 확인한 뒤 **학생 화면 미리보기**를 엽니다.
5. **학생 공개 → 브라우저 + IDE**에서 연습 ZIP 제공, 웹 공식 제출 성적 반영과 분반 공개를 확인합니다.
   **과제와 브라우저 실습 함께 공개**를 누릅니다. 채점 직후 결과가 공개되도록 설정했는지 확인합니다.

"""
    submit = """모의 학생 · 첫 제출과 재제출 비교

1. 교수자는 화면 공유를 멈추고 `Python-Class.html`의 **3. 첫 제출**에서 첫 풀이를 확인합니다.
   모의 학생의 **내 수업 → 브라우저에서 실습**에서 `longest_streak(scores)`의 `return -1` 줄 전체를 바꿉니다.
2. **예제 실행**에서 3개 중 2개가 통과합니다. **제출 전 확인하기**에서 답안을 확인하고 확인란을 선택한 뒤
   **이 코드로 공식 제출**을 한 번 누릅니다. 60점과 **평가 항목·수정 힌트 보기**에서 테스트 3과 5를 확인합니다.
3. **과제로 돌아가기 → 작성한 코드 이어서 실습**을 엽니다. 함수 본문을 **5. 재제출**의 수정 코드로 바꾸고
   예제 3개가 모두 통과하면 다시 공식 제출합니다. 최신 100점과 이전 최고점 60점을 확인합니다.
4. 교수자는 **학기 정산 → 과제별 점수·제출본 → 접수 이력 → 직전 제출과 코드 비교**에서 +40점과 수정한 코드를 확인합니다.

"""
    return "\n## ".join((intro, install, enrol, create, submit, marks, end))


def welcome(guide):
    lab = previous.pin(SCRIPTS / "classroom_shared_4942.html", LAB).decode()
    lab = lab.replace("R10.49.42", "R10.49.44").replace('<details open>', """
<p class="warn">이 안내는 새로 설치한 수업 서버를 사용합니다.
별도 묶음 <strong>Autograde-Ubuntu-Field-R10.49.44</strong>는 시험용 PC 한 대에서 모의 학생 20명으로
임시 서버를 점검합니다. <strong>Mac 시연판 1.13</strong>은 교수자 개인 시연용 앱입니다.
두 도구 모두 수업 서버와 독립적으로 동작하며 이 ZIP에 포함되지 않습니다.</p>
<details open>""", 1)
    return render("start", GUIDE=previous.instructions(guide), LAB=lab)


def prepare():
    # Bind both archive names before extraction even if a local manifest has been regenerated.
    base = previous.pin(SCRIPTS / "prepare_python_classroom.sh", PREPARE).decode()
    pins = "".join(f"{pin}  {path}\n" for path, pin in sorted(PINS.items()) if path.endswith(".tar.gz"))
    guard = """verify_archives() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c - >/dev/null
    else
        shasum -a 256 -c - >/dev/null
    fi
}
if ! verify_archives <<'ARCHIVES'
""" + pins + """ARCHIVES
then
    echo "설치 파일이 원본과 다릅니다. 원래 ZIP을 확인하세요." >&2
    exit 1
fi
"""
    return base.replace("if ! verify_files; then", guard + "if ! verify_files; then", 1).encode()


def assemble(folder):
    files = {name: previous.pin(folder.absolute() / name, pin) for name, pin in PINS.items()}
    for name, pin in RECOVERY.items():
        files["recovery/" + name] = previous.pin(SCRIPTS / name, pin)
    files["recovery/RECOVER.md"] = asset("RECOVER.md").encode()
    files["prepare.sh"] = prepare()
    files["Python-Class.html"] = walkthrough().encode()
    guide = lesson(files["README.md"].decode())
    files["START.html"] = welcome(guide).encode()
    files["README.md"] = guide.encode()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    return files


def pack(folder, output):
    output = output.absolute()
    if (output.name != NAME + ".zip" or output.parent.resolve(strict=True) != output.parent
            or os.path.lexists(output)):
        raise ValueError("Use a new file named " + NAME + ".zip")
    files = {NAME + "/" + name: data for name, data in sorted(assemble(folder).items())}
    with TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp) / output.name
        with ZipFile(archive, "x") as z:
            for name, data in files.items():
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                item.compress_type = ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED
                z.writestr(item, data)
        with ZipFile(archive) as z:
            if z.namelist() != list(files) or any(z.read(key) != data for key, data in files.items()):
                raise ValueError("The completed package differs from reviewed inputs")
        archive.chmod(0o600)
        os.link(archive, output)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(pack(args.server, args.output), args.output.name, sep="  ")
    except (ValueError, OSError) as error:
        parser.error(str(error))
