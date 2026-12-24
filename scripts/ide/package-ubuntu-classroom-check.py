"""Build an offline copy of the read-only Ubuntu classroom diagnostic."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import stat
import zipfile


HERE = Path(__file__).resolve().parent
README = """# Ubuntu 0.5.34 좌석 점검

Ubuntu x86-64에서 install-python-demo.sh로 설치한 0.5.34 사용자 설치본 전용입니다.
기관에서 별도로 받은 ZIP의 SHA-256을 확인한 뒤 새 폴더에 풀어 주세요.
설치한 일반 계정으로 ubuntu-check 폴더를 열고 다음 명령을 실행합니다.
학생 정보나 비밀번호는 입력하지 마세요.

~~~bash
sha256sum -c SHA256SUMS
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
bash ./check-ubuntu.sh --verify-settings --portal-url "$portal" --api-url "$api"
echo "$?"
~~~

- 기관에서 안내한 HTTPS 도메인과 포트만 입력합니다. 설치본의 두 기본 주소와 항상 대조합니다.
- 포털 /app/healthz, 채점 API /readyz와 /v1/healthz, 내장 Python 3.12가 모두 정상이면 3/3입니다.
- 종료 코드 0은 점검 통과, 1은 도구·사용법 오류, 2는 조치할 항목이 있다는 뜻입니다.
- settings_mismatch는 기본 주소가 달라 그 서비스에 접속하지 않았다는 뜻입니다.
  /v1/healthz만 실패하면 API 포트와 Nginx의 /v1/ 전달 대상을 확인하세요.
- 점검 모듈만 검사할 때는 bash ./check-ubuntu.sh --verify-only를 실행하세요. 이 경우 좌석 점검은 생략합니다.

Git 저장소나 별도 Node·Python, IDE 압축 파일은 필요 없습니다. 점검은 IDE를 열거나 설치 파일과 좌석 설정을
바꾸지 않습니다. 실제 로그인·공식 제출·채점과 좌석 교대는 기관의 합성 수업으로 확인하세요.
"""


def build(output):
    checksum = output.with_suffix(output.suffix + ".sha256")
    if output.suffix != ".zip" or any(p.exists() or p.is_symlink() for p in (output, checksum)):
        raise ValueError("Choose a new .zip and checksum destination")
    module = (HERE / "check-ubuntu-classroom.mjs").read_bytes()
    digest = sha256(module).hexdigest()
    if "classroom_sha256=" + digest not in (HERE / "install-ubuntu-ide.sh").read_text().splitlines():
        raise ValueError("Ubuntu installer does not pin this diagnostic")
    template = (HERE / "ubuntu-classroom-entry.sh").read_text(encoding="utf-8")
    if template.count("__CHECKER_SHA256__") != 1:
        raise ValueError("Expected one diagnostic pin")
    files = {
        "README.md": README.encode("utf-8"),
        "check-ubuntu.sh": template.replace("__CHECKER_SHA256__", digest).encode("utf-8"),
        "check-ubuntu-classroom.mjs": module,
    }
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo("ubuntu-check/" + name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | (0o755 if name.endswith(".sh") else 0o644)) << 16
            z.writestr(info, data)
    payload = buffer.getvalue()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as f:
        f.write(payload)
    line = f"{sha256(payload).hexdigest()}  {output.name}\n"
    with checksum.open("xb") as f:
        f.write(line.encode("utf-8"))
    print(line, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
