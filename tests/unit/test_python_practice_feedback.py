"""Keep the offline first-difference coordinates aligned with the official Python grader."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import shutil
import subprocess

import pytest

from autograde.assignment_admin_grader import _python_output_hint


feedback = run_path(str(Path(__file__).resolve().parents[2] / "scripts/python_practice_feedback.py"))


def _results(pairs):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the student page feedback tests")
    raw = feedback["SCRIPT"].read_bytes().replace(b"\r\n", b"\n")
    assert sha256(raw).hexdigest() == feedback["FEEDBACK"]
    hooks = r"""
const window = {addEventListener() {}};
const normalized = text => text.replace(/\r\n/g,"\n");
const trailing = text => text.length - text.replace(/\n+$/,"").length;
"""
    calls = "const pairs = " + json.dumps(pairs, ensure_ascii=True) + r""";
console.log(JSON.stringify(pairs.map(([stdout,output]) =>
  difference({output, hint:"not-public"}, {stdout}))));
"""
    run = subprocess.run([node, "-"], input=(hooks + raw.decode("utf-8") + calls).encode("utf-8"),
                         timeout=10, capture_output=True, check=True)
    return json.loads(run.stdout)


def _public_pairs():
    phrases = [
        ("", "e"),
        ("hello\n", ""),
        ("0", "0\n"),
        ("0\n", "0"),
        ("0\n\n", "0\n"),
        ("a\r\nB\n", "a\nb\n"),
        ("<img src='secret'>", "<script>alert()"),
        ("가" * 409 + "!" + "가" * 10 + "\n", "가" * 420 + "\n"),
        ("🎉김\n1\n", "🎉김\n2\n"),
        ("가🎉12음\n", "가🎉12끝\n"),
        ("Xa\u0301b", "Xa\u0301c"),
        ("A \n", "A\t\n"),
        ("abc\n\nx", "abc\nx"),
        ("1\n2\n", "1\n\n2\n"),
        ("1\r2", "1\n2"),
        ("🧑‍💻\tX", "🧑‍💻\tY"),
        (" " * 7999 + "a", " " * 7999 + "b"),
    ]
    labels = ("x", "X", "1", "0", "①", "!", "가", "🍉", "\t", " ", "\n", "\r", "\f",
              "\u00a0", "\u200b", "\x00")
    phrases += [("앞🎓\r\n행" + a, "앞🎓\n행" + b) for a in labels for b in labels if a != b]
    return phrases


def test_coordinates_match_first_public_python_difference_including_unicode_and_crlf():
    phrases = _public_pairs()
    output = _results(phrases)
    assert len(output) == len(phrases)
    for (actual, wanted), result in zip(phrases, output, strict=True):
        expected = _python_output_hint(actual.encode(), wanted.encode()).split(".", 1)[0] + "."
        assert result["label"] == expected
        assert "secret" not in result["label"] + result["advice"]
        assert "not-public" not in result["label"] + result["advice"]
        assert "alert" not in result["label"] + result["advice"]
    assert output[7]["offset"] == 409 and output[7]["column"] == 410


def test_public_portal_and_offline_practice_have_the_same_labels_offsets_and_advice():
    node = shutil.which("node")
    if not node or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 24:
        pytest.skip("Run this parity test with the Node.js 24+ web toolchain")
    module = Path(__file__).resolve().parents[2] / "web/src/features/student/publicOutput.ts"
    pairs = _public_pairs() + [
        ("값: 3\n", "3\n"), ("12.0\n", "12\n"), ("", ""), ("가\n", "가\r\n"),
        ("hello", "Hello"), ("3\t4\n", "3 4\n"), ("0\n\n", "0\n"), ("1", "12"),
    ]
    script = """
        import {comparePublicOutput} from %s;
        const pairs = %s;
        console.log(JSON.stringify(pairs.map(([actual, expected]) => comparePublicOutput(expected,actual))));
    """ % (json.dumps(module.as_uri()), json.dumps(pairs))
    actual = json.loads(subprocess.check_output([node, "--input-type=module", "-"], input=script.encode(), timeout=10))
    for portal, offline in zip(actual, _results(pairs), strict=True):
        if offline:
            assert portal.pop("line") > 0
            assert portal == offline
        else:
            assert portal is None


def test_guidance_is_specific_and_normalized_equal_output_does_not_report_a_difference():
    cases = [
        ("x\n", "x\r\n", ""),
        ("", "", ""),
        ("a", "a", ""),
        ("0 \n", "0\n", "공백"),
        ("A\tB\n", "A B\n", "탭"),
        ("Abc\n", "abc\n", "대소문자가 다릅니다"),
        ("12.0\n", "12\n", "소수점"),
        ("1\n", "12\n", "정수 값"),
        ("0", "0\n", "마지막 줄바꿈"),
        ("0\n\n", "0\n", "추가 줄바꿈"),
        ("값: 3\n", "3\n", "안내 문구"),
        ("가", "가\n나", "출력이 부족합니다"),
        ("가\n나", "가\n", "불필요한 출력"),
        ("가\n나", "가", "불필요한 출력"),
        ("가\n", "가\n나", "출력이 부족합니다"),
        ("", "값", "출력이 없습니다"),
        ("값", "", "출력이 없어야 합니다"),
    ]
    results = _results([(a, b) for a, b, _ in cases])
    for (_, _, message), result in zip(cases, results, strict=True):
        if message:
            assert message in result["advice"]
        else:
            assert result == ""


@pytest.mark.parametrize("blob", [None, "", b"", b"<html>secret", b"<script>bad()</script>", b"PK\x03\x04"])
def test_unreviewed_page_or_instructor_data_cannot_be_transformed(blob):
    with pytest.raises(ValueError, match="학생용 연습 화면"):
        feedback["enhance"](blob)
    with pytest.raises(ValueError, match="학생용 연습 화면"):
        feedback["enhance_shell"](blob, b"")
