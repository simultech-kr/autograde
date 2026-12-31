"""Build the standalone internal Ubuntu classroom rehearsal guide from four pinned release files."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent / "station_guide_one"
VERSION = "R10.49.54"
PROFILES = tuple(product(("standard", "google"), ("amd64", "arm64")))
RUNS = ("01", "02", "03")

# SHA-256 of the exact machine-generated .54 rehearsal.json with only elapsed_seconds normalized.
# The full validator and the four offline reference records are checked by test_station_one_results.py.
RESULT_PINS = {
    ("google", "arm64"): "56d2a2b753ba7adaa1d1e941ccfef3357c28b5fa5b1d3dd8d9191a1f4d44bfb5",
    ("standard", "arm64"): "caf245e1376c908853d66acb1bd753c6d0a93f7940b12d98623ccb9d7dfedbc5",
    ("google", "amd64"): "091e0ef3c9dfeda6d81fb6112ecc96f96a95ffb1d3a589fbf33e88bb5d2f675f",
    ("standard", "amd64"): "599959dfe2eefcea538e0d8bbe7c5f1c6229eec439901fb05693cff5e08ec46d",
}


def _catalog(records, *, version=VERSION):
    if not isinstance(records, list) or len(records) != len(PROFILES):
        raise ValueError("두 판의 CPU별 파일 네 개를 지정하세요.")
    entries = {}
    for row in records:
        if not isinstance(row, dict) or row.keys() != {"file", "edition", "cpu", "sha256", "size"}:
            raise ValueError("시험 파일 목록의 항목을 확인하세요.")
        edition, cpu = row["edition"], row["cpu"]
        expected = f"Autograde-Practice-{version}-{edition}-ubuntu-{cpu}.pyz"
        if ((edition, cpu) not in PROFILES or (edition, cpu) in entries or row["file"] != expected
                or not isinstance(row["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
                or type(row["size"]) is not int or not 0 < row["size"] < (1 << 32)):
            raise ValueError("시험 파일의 이름, 판, CPU, 지문과 크기를 확인하세요.")
        entries[edition, cpu] = row
    if len({entry["sha256"] for entry in entries.values()}) != len(entries):
        raise ValueError("서로 다른 시험 파일에 같은 지문이 있습니다.")
    return entries


def _options(row, *, version=VERSION, result_pins=RESULT_PINS):
    """All values used by the shell are from a validated release profile, never from the browser."""
    series = version.rsplit(".", 1)[-1]
    if not re.fullmatch(r"[0-9]+", series):
        raise ValueError("시험 버전을 확인하세요.")
    edition, cpu = row["edition"], row["cpu"]
    prefix = f'''(
set -eu
umask 077
KIT="$HOME/media{series}/{row['file']}"
PIN="{row['sha256']}"
'''
    linux = f'''test "$(uname -s)" = Linux || {{ echo 'Ubuntu 시험 서버에서 실행하세요.'; exit 1; }}
test "$(dpkg --print-architecture)" = "{cpu}" || {{ echo '시험 서버의 CPU와 선택한 파일이 다릅니다.'; exit 1; }}
printf '%s  %s\\n' "$PIN" "$KIT" | sha256sum -c -
'''
    check = prefix + '''if [ "$(uname -s)" = Darwin ]; then
printf '%s  %s\\n' "$PIN" "$KIT" | shasum -a 256 -c -
else
''' + linux + '''fi
python3.12 -ISB "$KIT" --verify-only
)'''
    ubuntu = prefix + linux + 'python3.12 -ISB "$KIT" '
    result = {**row, "verify": check, "preflight": ubuntu + "--preflight\n)", "runs": {},
              "expected": result_pins[edition, cpu]}
    for run in RUNS:
        directory = f"practice{series}-{edition}-{cpu}-{run}"
        command = ubuntu + f'--rehearse "$HOME/{directory}"'
        result["runs"][run] = {
            "rehearse": command + "\n)",
            "install": command + " --install-grader\n)",
            "path": "~/" + directory,
        }
    return result


def _hash(value):
    return "'sha256-" + b64encode(sha256(value.encode("utf-8")).digest()).decode("ascii") + "'"


def _templates():
    return tuple((HERE / name).read_text(encoding="utf-8") for name in ("guide.html", "guide.css", "guide.js"))


def render(records: list[dict]) -> bytes:
    entries = _catalog(records)
    profiles = {"/".join(k): _options(entries[k]) for k in PROFILES}
    return _bundle(profiles, VERSION, *_templates())


def _bundle(profiles, version, page, css, js):
    data = json.dumps(profiles, ensure_ascii=False, sort_keys=True, separators=(",", ":")).replace("<", r"\u003c")
    if js.count("__PROFILES__") != 1:
        raise ValueError("설치판 목록을 확인하세요.")
    js = js.replace("__PROFILES__", data)
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
           f"style-src {_hash(css)}; script-src {_hash(js)}")
    for key, value in {"__CSP__": csp, "__VERSION__": version, "__STYLE__": css, "__JS__": js}.items():
        if page.count(key) != 1:
            raise ValueError("화면 구성 파일을 확인하세요.")
        page = page.replace(key, value)
    return page.encode("utf-8")
