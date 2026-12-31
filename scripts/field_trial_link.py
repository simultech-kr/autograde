"""Read an Ubuntu trial in the equipment checklist, without altering the observations."""
from pathlib import Path
import json

from scripts import field_briefing as briefing

HERE = Path(__file__).resolve().parent


def _once(source, marker, replacement):
    if source.count(marker) != 1:
        raise ValueError("Ubuntu 실습실 결과 확인 화면의 구성을 확인하세요.")
    return source.replace(marker, replacement)


def _validator(target=41):
    # Share the released RESULT.html parser, including strict metric, duplicate
    # key, server and edition checks. Unlike the CPU-specific runner this desk
    # must read either Ubuntu architecture. Do not import the demo examples.
    base = (HERE / "field_briefing.js").read_text(encoding="utf-8")
    script = briefing._practice_template("js", base, "x86_64")
    script = briefing._publication_template("js", script).replace("@@target@@", str(target))

    def between(first, last):
        if script.count(first) != 1 or script.count(last) != 1 or script.index(first) >= script.index(last):
            raise ValueError("모의 수업 보고서 검증 코드를 확인하세요.")
        return script[script.index(first):script.index(last)]

    logic = between("function checkSelection(", "function describeBundle(")
    logic += between("const waves =", "const examplesOnly =")
    logic += between("function need(", "function observations(")
    logic = _once(logic, "ubuntu && row.arch === config.ubuntu_arch", "ubuntu")
    # For a deliberate 4 vs 8 comparison, validate against the open report
    # instead of changing the operator's selected worker count or edition.
    logic = _once(logic, "function parse(raw) {", "function parse(raw, matchSelection = true) {")
    logic = _once(logic, "validate(data, true);", "validate(data, matchSelection);")
    logic = logic.replace("Ubuntu 24.04 x86-64 시험용 PC", "Ubuntu 24.04 시험용 PC")
    meta = dict(servers=briefing.servers(target), checks=briefing.CHECKS, steps=list(briefing.capacity.STAGES),
                images=briefing.ubuntu.grader.IMAGES, tool=briefing._runner(target))
    return "const config=" + json.dumps(meta, separators=(",", ":")) + ";\n" + logic


def attach(source, *, target=41):
    def read(ext):
        return (HERE / f"field_trial_link.{ext}").read_text(encoding="utf-8")

    script = _once(read("js"), "/* VALIDATE_REPORT */", _validator(target))
    if "</script" in script.lower() or "</style" in read("css").lower():
        raise ValueError("잘못된 시작 화면 코드입니다.")
    source = _once(source, '<h2 id="results-title"><span class="number">3</span>이 PC의 결과 확인</h2>',
                   '<div><h2 id="results-title"><span class="number">3</span>모의 수업 기록 대조</h2>'
                   '<p class="trial-note">선택한 파일만 이 창에서 읽습니다. 서버 전송이나 현장 점검표 변경은 없습니다.</p></div>')
    source = _once(source, '<p class="readout">', '<div id="trial"><p class="readout">')
    source = _once(source, "시험마다 홈 폴더에 새 결과가 저장됩니다.</p>",
                   "같은 폴더의 <code>report.json</code>을 선택하면 위에서 정한 서버 판과 작업자 수를 대조합니다.</p>"
                   + read("html") + "</div>")
    source = _once(source, "</style>", read("css") + "</style>")
    return _once(source, "</script>", "\n" + script + "\n</script>")
