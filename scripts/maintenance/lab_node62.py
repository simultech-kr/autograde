"""Run the .62 seat and launcher regressions on the development Mac."""
from pathlib import Path
import re
import subprocess


NODE = ".cache/node-v26.13.0-darwin-arm64/bin/node"
# Per-file floors include nested tests. An empty Node test file can pass as one test.
MODULES = {
    "scripts/ide/windows-field-guide.test.mjs": 15,
    "scripts/ide/package-windows-classroom-check.test.mjs": 5,
    "scripts/ide/check-windows-classroom.test.mjs": 31,
    "ide/code-oss/shared-session.test.mjs": 37,
    "ide/code-oss/wsl-launcher.test.mjs": 26,
}


def _count(tap, minimum):
    rows = re.findall(rb"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)$", tap, re.M)
    counts = {key: int(value) for key, value in rows}
    total = counts.get(b"tests", 0)
    if (len(rows) != 6 or total < minimum or counts.get(b"pass") != total
            or any(counts.get(k) != 0 for k in (b"fail", b"cancelled", b"skipped", b"todo"))
            or not re.search(rb"\n# duration_ms [0-9]+(?:\.[0-9]+)?\n\Z", tap)):
        raise ValueError("좌석 회귀시험 결과가 누락되었거나 전부 통과하지 못했습니다.")
    return total


def run(project: Path, work: Path) -> dict:
    """Leave logs in the current qa_run.attempt, including on interruption."""
    node = project / NODE
    for entry in (node, *(project / path for path in MODULES)):
        if entry.resolve(strict=True) != entry or not entry.is_file():
            raise ValueError("고정된 Node.js와 좌석 회귀시험 파일을 확인하세요.")
    env = dict(HOME=str(work), TMPDIR=str(work), PATH=f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin")

    def invoke(name, *args):
        output = work / name
        with output.open("xb") as log:
            subprocess.run([node, *args], cwd=work, env=env, check=True, timeout=120,
                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        return output.read_bytes()

    if invoke("node.log", "-p", "process.platform+'-'+process.arch+' '+process.version").strip() != b"darwin-arm64 v26.13.0":
        raise ValueError("개발용 Mac에 Node.js v26.13.0 arm64가 필요합니다.")
    total = 0
    for path, minimum in MODULES.items():
        tap = invoke(Path(path).stem + ".tap", "--test", "--test-reporter=tap", project / path)
        total += _count(tap, minimum)
    return dict(tests=total, node="v26.13.0", modules=list(MODULES))
