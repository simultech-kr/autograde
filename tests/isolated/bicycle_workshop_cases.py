"""Offline professor workshop fixtures for 25 free minutes, 15-minute blocks and a 4,200 cap.

Run with Python 3.12 -ISB. The test-only runner accepts the immutable synthetic
examples below, never a CLI argument, downloaded code or a student submission.
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


_CORRECT = """def rental_fee(minutes):
    extra_minutes = max(0, minutes - 25)
    blocks = (extra_minutes + 14) // 15
    return min(blocks * 700, 4200)


minutes = int(input())
print(rental_fee(minutes))
"""
_FLOOR = _CORRECT.replace("(extra_minutes + 14) // 15", "extra_minutes // 15")
_OUTPUT = "print(rental_fee(minutes))"

# Order matters: the two partial answers at 80 have different hidden failures,
# and after a score of 100 the student can submit a worse answer.
# Bits are independent expectations, in the exported instructor test order.
_FIXTURES = (
    ("floor", _FLOOR, "11001", None),
    ("first-minute-only", _FLOOR.replace("blocks = extra_minutes // 15",
                                        "blocks = 1 if extra_minutes == 1 else extra_minutes // 15"), "11101", None),
    ("correct", _CORRECT, "11111", None),
    ("no-cap", _CORRECT.replace("min(blocks * 700, 4200)", "blocks * 700"), "11110", None),
    ("extra-block", _CORRECT.replace("(extra_minutes + 14) // 15", "extra_minutes // 15 + 1"), "00111", None),
    ("forgot-free", _CORRECT.replace("max(0, minutes - 25)", "minutes"), "00001", None),
    ("floor-no-cap", _FLOOR.replace("min(blocks * 700, 4200)", "blocks * 700"), "11000", None),
    ("prompt", _CORRECT.replace("input()", 'input("대여 시간: ")'), "00000", None),
    ("currency", _CORRECT.replace(_OUTPUT, 'print(rental_fee(minutes), "원")'), "00000", None),
    ("trailing-space", _CORRECT.replace(_OUTPUT, 'print(rental_fee(minutes), end=" \\n")'), "00000", None),
    ("extra-newline", _CORRECT + "print()\n", "00000", None),
    ("missing-newline", _CORRECT.replace(_OUTPUT, 'print(rental_fee(minutes), end="")'), "00000", None),
    ("crlf", _CORRECT.replace(_OUTPUT, 'print(rental_fee(minutes), end="\\r\\n")'), "11111", None),
    ("empty-output", _CORRECT.replace(_OUTPUT, "rental_fee(minutes)"), "00000", None),
    ("invalid-utf8", 'import sys\nsys.stdout.buffer.write(b"\\xff\\n")\n', "00000", None),
    ("missing-colon", _CORRECT.replace("rental_fee(minutes):", "rental_fee(minutes)"), "00000", "SyntaxError"),
    ("bad-number", _CORRECT.replace("int(input())", 'int(input() + "분")'), "00000", "ValueError"),
    ("conditional-error", _CORRECT.replace("    blocks =", "    if extra_minutes % 15:\n"
                                          "        return ceil(extra_minutes / 15) * 700\n"
                                          "    blocks ="), "11001", "NameError"),
    ("correct-again", "from math import ceil\nminutes = int(input())\n"
                      "print(min(4200, 700 * ceil(max(0, minutes - 25) / 15)))\n", "11111", None),
)

CASES = [dict(name=name, source=source, score=20 * bits.count("1"), passed=[bit == "1" for bit in bits],
              **({"error": error} if error else {}))
         for name, source, bits, error in _FIXTURES]


def self_check():
    """Exercise the server's real direct-mode comparison with trusted fixture stdout."""
    if not __debug__:
        raise RuntimeError("Run the checks without -O")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    try:
        from autograde.assignment_admin_grader import evaluate
        from autograde.python_tariff import Tariff
    finally:
        sys.path.pop(0)
    lesson = Tariff(25, 15, 700, 4200).lesson()
    assert lesson["negative.py"] == _FLOOR and lesson["solution.py"] == _CORRECT
    tests = lesson["tests.json"]["tests"]
    assert [(t["input"], t["output"], t["weight"], t["public"]) for t in tests] == [
        ("25\n", "0\n", 20, True), ("55\n", "1400\n", 20, True), ("26\n", "700\n", 20, True),
        ("71\n", "2800\n", 20, False), ("220\n", "4200\n", 20, False),
    ]
    config = dict(language="python", mode="direct", tests=tests)
    assert len({row["name"] for row in CASES}) == len(_FIXTURES)
    for row, (name, program, _, error) in zip(CASES, _FIXTURES, strict=True):
        assert row["name"] == name and row["source"] == program and row.get("error") == error
        observed = []
        with TemporaryDirectory(prefix="ag-workshop-") as directory:
            work = Path(directory)
            source = work / "submission"
            source.mkdir()
            (source / "main.py").write_text(program, encoding="utf-8")

            def fixture_runner(path, label, timeout, stdin=b""):
                if label == "probe":
                    assert path.read_bytes() == b"pass\n"
                    return 0, b"", None
                assert path == source / "main.py"
                if label == "compile":
                    try:
                        compile(program, "main.py", "exec")
                    except SyntaxError as exc:
                        observed.append(type(exc).__name__)
                        return 1, b"", None
                    return 0, b"", None
                # A fresh isolated interpreter for every test. Only the literal
                # trusted fixture is run; never evaluate the contents of path.
                result = subprocess.run([sys.executable, "-ISB", "-c", program], cwd=work, env={},
                                        input=stdin, capture_output=True, timeout=timeout)
                if result.returncode:
                    observed.append(result.stderr.decode().splitlines()[-1].partition(":")[0])
                return result.returncode, result.stdout, None

            result = evaluate(source, config, work, runner=fixture_runner, python_details={})
        actual = [result["rubric"][f"case_{i}"]["status"] for i in range(1, 6)]
        assert result["max_score"] == 100 and result["score"] == row["score"], (name, result["score"])
        expected_failure = "blocked" if error == "SyntaxError" else "failed"
        assert actual == ["passed" if passed else expected_failure for passed in row["passed"]], (name, actual)
        assert set(observed) == ({error} if error else set()), (name, observed)
    return len(CASES)


if __name__ == "__main__":
    print(f"PASS {self_check()} fixed bicycle programs against the Autograde direct-mode grader")
