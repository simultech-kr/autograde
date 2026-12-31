"""Compare two completed 40-student trials offline. Never execute submitted files or start a service."""
from argparse import ArgumentParser
from hashlib import sha256
import os
import sys

from scripts.portal_installer import field_engine as engine
from scripts.qa_files import _cli_path, _read, _require

REVIEW = "같은 설치판과 CPU로 실행한 기본·전용 시험의 원본 파일 3개씩을 확인하세요."
OUTPUT = "원본 결과 밖의 새 HTML 파일 경로를 사용하세요."


def read(folder, *, dedicated, digest):
    result = engine.trial.pair(folder)
    edition, cpu = result["edition"], result["architecture"]
    _require(edition in engine.report.PINS and cpu in engine.CHECKERS, REVIEW)
    if dedicated:
        html = engine.result_page(result, edition, cpu, digest)
    else:
        engine.report.validate(result, edition, cpu, engine.CHECKERS[cpu])
        html = engine.report.render(result)
    _require(html == _read(folder / "RESULT.html", 256 << 10), REVIEW)
    return result


def series(record):
    trial = record["trial"]
    return [trial["first"]["receipt_seconds"], trial["second"]["receipt_seconds"],
            *(trial["timing"][k] for k in engine.report._METRICS)]


def change(before, after):
    # An interval can round down to zero. A relative reduction is then undefined.
    if before == after:
        return "변화 없음"
    direction = "단축" if after < before else "증가"
    if before <= 0:
        return f"{after:.3f}초 {direction}"
    delta = abs(after - before) / before * 100
    if delta < 0.05:
        return f"0.1% 미만 {direction}"
    if delta > 9999:
        return f"{abs(after - before):.3f}초 {direction}"
    return f"{delta:.1f}% {direction}"


def compare(baseline, dedicated, digest):
    left = read(baseline, dedicated=False, digest=digest)
    right = read(dedicated, dedicated=True, digest=digest)
    _require(all(left[k] == right[k] for k in ("edition", "architecture", "kit_sha256", "archive_sha256")), REVIEW)
    first, second = series(left), series(right)
    labels = ["첫 제출 접수", "재제출 접수", *engine.report._METRICS.values()]
    def table(name, measure):
        rows = []
        for label, base, new in zip(labels, first, second, strict=True):
            a, b = base[measure], new[measure]
            rows.append(f'<tr><th scope="row">{label}</th><td>{a:.3f}</td><td>{b:.3f}</td>'
                        f'<td>{change(a, b)}</td></tr>')
        return (f'<section><h2>{name}</h2><table><caption>단위는 초입니다. 대기·채점·공개 구간은 첫 제출 기준입니다.</caption>'
                '<thead><tr><th scope="col">구간</th><th scope="col">기본</th><th scope="col">전용</th>'
                '<th scope="col">변화</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></section>')
    label = engine.report._LABEL[left["edition"]] + " · " + engine.report._CPU[left["architecture"]]
    ids = [sha256(engine.trial._encode(r)).hexdigest()[:12] for r in (left, right)]
    a, b = first[-1]["p95"], second[-1]["p95"]
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>첫 제출 채점 시간 비교 · {label} · Autograde</title>
<style>{engine.report._CSS}
th:first-child{{width:35%}}td:last-child,th:last-child{{width:27%}}tbody tr:last-child{{color:var(--accent);font-weight:700}}
@media(max-width:580px){{td,th{{padding:7px 2px}}th:first-child{{width:29%}}}}
@media print{{table{{margin:6px 0}}section{{padding:5px 10px}}}}</style></head><body>
<header><strong>Autograde</strong><span>{engine.VERSION} · {label}</span></header>
<main><h1>첫 제출 접수부터 결과 공개까지</h1>
<p>웹 20명과 IDE 제출 경로 20명 · 작업자 2개 · 시험별로 첫 제출과 재제출을 합쳐 80건씩 복원을 확인했습니다.</p>
<dl><div><dt>기본 엔진 · 95백분위</dt><dd>{a:.3f}초</dd></div><div><dt>전용 엔진 · 95백분위</dt><dd>{b:.3f}초</dd></div>
<div><dt>기본 엔진 대비</dt><dd>{change(a, b)}</dd></div></dl>
{table("40건 중 38번째 시간 · 95백분위", "p95")}
{table("가장 오래 걸린 시간", "max")}
<aside><h2>수업에 적용하기 전에</h2>
구간마다 순위가 달라집니다. 각 구간을 합산하지 말고 마지막 행에서 전체 시간을 확인하세요.
장비 사양, 저장 설정과 동시 부하가 달랐는지 확인하세요. 두 번의 측정으로 실제 수업의 응답 시간을 보장할 수 없습니다.
이 화면은 제출 기록과 결과 파일의 일치 여부를 확인하며 발행자 신원은 확인하지 않습니다.</aside></main>
<footer>시험 기록 SHA-256 앞 12자리<span>기본 {ids[0]}</span><span>전용 {ids[1]}</span></footer></body></html>""".encode()


def save(baseline, dedicated, output, pin):
    _require(output.suffix.lower() == ".html" and output.parent.resolve(strict=True) == output.parent
             and not os.path.lexists(output) and all(not output.is_relative_to(p.resolve(strict=True))
                                                     for p in (baseline, dedicated)), OUTPUT)
    page = compare(baseline, dedicated, pin)
    with output.open("xb") as f:
        f.write(page)
        f.flush()
        os.fsync(f.fileno())
    _require(_read(output, 128 << 10) == page, OUTPUT)


def main(pin):
    parser = ArgumentParser(allow_abbrev=False, description="기본·전용 채점 결과 비교 · 오프라인")
    for name in ("baseline", "dedicated", "output"):
        parser.add_argument("--" + name, type=_cli_path, action="append", required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and all(len(v) == 1 for v in vars(args).values())):
        parser.error("일반 계정으로 python3.12 -ISB를 사용하고 경로를 한 번씩만 지정하세요.")
    os.umask(0o077)
    try:
        save(args.baseline[0], args.dedicated[0], args.output[0], pin)
    except (engine.Stop, engine.engine.Failure, KeyError, TypeError, ValueError, OSError, RuntimeError,
            OverflowError) as exc:
        parser.error(OUTPUT if str(exc) == OUTPUT else REVIEW)
    print("두 시험의 접수·채점·공개 시간을 대조했습니다. 작성된 HTML을 여세요.")
