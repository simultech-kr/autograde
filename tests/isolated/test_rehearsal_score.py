"""Compare the rehearsal UI with the actual server evaluator, using only synthetic I/O."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from autograde import assignment_admin_grader, semester_results


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "scripts/faculty_tryout/rehearsal_score.js"


def run(expression, *args):
    source = MODULE.read_text(encoding="utf-8") + """
const inputs = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify((() => {
""" + expression + """
})()));
"""
    output = subprocess.run(["node", "-e", source], input=json.dumps(args).encode(), capture_output=True,
                            timeout=10, check=True)
    return json.loads(output.stdout)


def row(stdout, error="", line=None):
    return dict(stdout=stdout, error=error, line=line)


def compare(tmp_path, cases, rows):
    """Pass identical outputs to both evaluators. No Python submission is executed."""
    (tmp_path / "main.py").write_text("pass\n")
    work = tmp_path / "work"
    work.mkdir()

    def runner(path, label, timeout, stdin=b""):
        if label in ("probe", "compile"):
            return 0, b"", None
        result = rows[int(label[4:]) - 1]
        return int(bool(result["error"])), result["stdout"].encode(), None

    config = dict(language="python", mode="direct", tests=cases)
    server = assignment_admin_grader.evaluate(tmp_path, config, work, runner=runner)
    ui = run("return rehearsalScore(...inputs);", cases, rows)
    assert ui["points"] == pytest.approx(server["score"], abs=1e-9)
    assert ui["maximum"] == pytest.approx(server["max_score"], abs=1e-9)
    if sys.version_info >= (3, 12):
        assert (ui["points"], ui["maximum"]) == (server["score"], server["max_score"])
    matches = [server["rubric"][f"case_{i}"]["status"] == "passed" for i in range(1, len(cases) + 1)]
    assert ui["results"] == [dict(result, match=matched) for result, matched in zip(rows, matches, strict=True)]
    assert ui["passed"] == sum(matches)
    return ui


def test_weighted_output_and_runtime_parity(tmp_path):
    outputs = ["한글\n", "1\r\n", "1\n", "x", "  y", "y", "a\n", "", "1\n", "<script>\n"]
    observed = ["한글\r\n", "1\n", "1\r", "x\n", "y", "y ", "a\n\n", "", "1\n", "<script>\n"]
    cases = [dict(weight=i * 0.125, public=i % 2 == 0, input="", output=value)
             for i, value in enumerate(outputs, 1)]
    rows = [row(value) for value in observed]
    rows[8] = row("1\n", "ValueError", 2)
    ui = compare(tmp_path, cases, rows)
    assert ui["passed"] == 4 and ui["points"] == (1 + 2 + 8 + 10) * 0.125


def test_fractional_total_at_case_limit(tmp_path):
    tests = [dict(input="", output="ok", weight=10000.0 if i == 12 else 0.00000001) for i in range(50)]
    observed = [row("ok" if i % 3 else "no") for i in range(50)]
    ui = compare(tmp_path, tests, observed)
    assert ui["maximum"] == 10000.00000049 and ui["passed"] == 33


def test_bicycle_cost_rehearsal(tmp_path):
    source = ROOT / "src/autograde/workshops/python_bicycle/instructor/tests.json"
    cases = json.loads(source.read_bytes())["tests"]
    rows = [row(f"{min(3000, 500 * (max(0, int(case['input']) - 30) // 10))}\n") for case in cases]
    ui = compare(tmp_path, cases, rows)
    assert (ui["points"], ui["maximum"], ui["passed"]) == (60, 100, 3)


def test_best_tie_and_latest_follow_server_selection():
    scores = [60, 100, 100, 60]
    attempts = [dict(points=score, maximum=100, order=i) for i, score in enumerate(scores, 1)]
    receipts = [dict(assignment_key="a", title="demo", assignment_id="a", release_id="r", submission_id=str(i),
                     received_at="now", state="published", receipt_id=str(i), source_digest="s", source_size_bytes=1,
                     rubric_version="v1", max_score=100, version=i, opens_at=None, due_at=None,
                     graded_max=100, score=score, published_at="now", assessment_digest="g", dataset_digest="d",
                     runner_image="im") for i, score in enumerate(scores, 1)]
    projected = semester_results._select_cell({}, semester_results._grading_basis(receipts[0]), receipts, "best")
    best, previous, latest = run("""
const history = inputs[0];
return [rehearsalBest(history), rehearsalBest(history.slice(0, -1)), history.at(-1)];
""", attempts)
    assert best == previous and best["order"] == projected["selected_attempt"] == 3
    assert latest["order"] == projected["submission_count"] == 4 and latest["points"] == projected["latest_score"]


def test_reject_invalid_results_and_incomparable_history():
    assert run("""
const test = {output:'ok', weight:1};
const row = {stdout:'ok', error:'', line:null};
const attempts = [{points:0}, {points:null}, {points:NaN}, {points:110, maximum:100}];
const invalid = [
  [[], []], [[test], []], [Array(51).fill(test), Array(51).fill(row)],
  [[test], [null]], [[test], [{stdout:'ok'}]], [[test], [{...row, line:0}]],
  [[{...test, weight:0}], [row]], [[{...test, weight:NaN}], [row]],
  [[{...test, weight:10001}], [row]], [[{...test, output:4}], [row]]
];
return invalid.every(pair => {
  try { rehearsalScore(...pair); return false; } catch (e) { return e instanceof Error; }
}) && rehearsalBest([]) === null && rehearsalBest(attempts) === attempts[0] &&
  rehearsalBest([{points:9,maximum:10},{points:10,maximum:20}]) === null;
""")
