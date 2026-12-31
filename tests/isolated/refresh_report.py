"""Publish a self-contained, offline teaching report from verified aggregate VM receipts."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "docs/testing/assets/refresh-linux59/capacity40"
REPORT = ROOT / "docs/testing/assets/refresh59/index.html"
RUN_PROOF = "77cd90d0955fb11d57d31588171650aa114fa02b7baf165134ac56e570c6bb2a"
original = sys.path[:]
try:
    sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(ROOT)]
    import first_class_verify as gate
    from scripts.institution_receiving.receive import _write
    from scripts.qa_files import _read, _require
finally:
    sys.path[:] = original


def read_runs():
    verified = _read(DATA / "verified.json", 64 << 10)
    _require(sha256(verified).hexdigest() == RUN_PROOF, "검증된 40명 수업의 원본 기록을 사용하세요.")
    proof = json.loads(verified, object_pairs_hook=gate._unique)
    _require(proof["inputs_sha256"] == gate.input_pin(59, "capacity40") and proof["ok"] is True
             and proof["release"] == "R10.49.59" and proof["mode"] == "capacity40"
             and proof["production_approved"] is False and proof["virtual_machine"] is True,
             "Ubuntu 시험의 입력 자료와 확인 기록을 대조하세요.")
    runs = {}
    for edition in ("standard", "google"):
        name = edition + ".json"
        raw = _read(DATA / name, 128 << 10)
        _require(sha256(raw).hexdigest() == proof["receipts"][name], "시험 기록이 바뀌었습니다.")
        data = json.loads(raw, object_pairs_hook=gate._unique)
        gate.validate_capacity(data, edition, "capacity40", 59)
        runs[edition] = data
    return runs


def render():
    panels, rows = {}, []
    for key, run in read_runs().items():
        edition = "표준판" if key == "standard" else "Google 연동판"
        for phase, label in (("first", "첫 제출"), ("final", "재제출")):
            wave = run["waves"][phase]
            # Limit the portable file to counts, durations and sample positions.
            times = [run["metrics"][phase + "_receipt_seconds"], wave["receipt_to_running_seconds"],
                     wave["running_to_graded_seconds"], wave["graded_to_publication_seconds"],
                     run["metrics"][phase + "_visible_seconds"]]
            panels[key + "-" + phase] = {
                "times": times, "timeline": wave["timeline"], "peak": wave["queue_peak"],
                "lag": run["refresh"]["publication_to_visible_seconds"],
                "late": run["refresh"]["published_after_minute"],
                "reads": run["portal_reads"]["requests"],
            }
            cells = "".join(f"<td>{v['p95']:.3f}</td>" for v in (times[0], times[1], times[-1]))
            rows.append(f'<tr><th scope="row">{edition} · {label}</th>{cells}</tr>')
    payload = json.dumps(panels, allow_nan=False, separators=(",", ":"))
    _require("<" not in payload and "&" not in payload, "표시할 측정값을 확인하세요.")
    html = _read(HERE / "refresh_report.html", 40 << 10).decode()
    _require(html.count("@@DATA@@") == html.count("@@TABLE@@") == 1, "보고서 양식을 확인하세요.")
    return html.replace("@@DATA@@", payload).replace("@@TABLE@@", "\n".join(rows)).encode()


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--check", action="store_true")
    output.add_argument("--output", type=Path)
    args = cli.parse_args()
    html = render()
    if args.check:
        _require(_read(REPORT, 512 << 10) == html, "공개한 수업 시험 화면이 측정 기록과 다릅니다.")
    else:
        _write(args.output, html)
    print(sha256(html).hexdigest())
