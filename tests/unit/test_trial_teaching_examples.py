"""Cross-check the public teaching board against the three student-facing rules."""
from itertools import groupby, permutations, product, takewhile
import json
from pathlib import Path
import random
import re
import shutil
import subprocess

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "scripts/portal_trial/teaching_examples.js"
HARNESS = """
const requests = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const results = requests.map(([topic, raw]) => {
  try {
    return simulate(topic, raw);
  } catch (error) {
    return {error: error.message};
  }
});
process.stdout.write(JSON.stringify(results));
"""


def simulate(requests):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed to run the teaching board")
    # The command contains only the checked-in lesson script and test harness.
    # All inputs, including malformed examples, are data on stdin.
    output = subprocess.check_output(
        [node, "-e", SOURCE.read_text(encoding="utf-8") + "\n" + HARNESS],
        input=json.dumps(requests).encode(), timeout=20)
    return json.loads(output)


def check_steps(result, expected, active, raw):
    assert result.get("answer") == expected, (raw, result)
    assert [step["active"] for step in result["steps"]] == active, raw
    assert result["feedback"].strip()
    for step in result["steps"]:
        assert step["headline"].strip() and step["detail"].strip()
        assert 2 <= len(step["values"]) <= 3
        for label, value in step["values"]:
            assert label.strip() and value.strip()


def values(step):
    return [value for _, value in step["values"]]


def test_bike_every_minute_of_the_day():
    inputs = [("bike", str(n)) for n in range(1, 1441)]
    for (_, raw), result in zip(inputs, simulate(inputs), strict=True):
        # Each threshold crossed adds 500, up to six thresholds.
        fee = 500 * sum(int(raw) > threshold for threshold in range(30, 90, 10))
        check_steps(result, str(fee), [0] * 4, raw)
        extra = max(int(raw) - 30, 0)
        full, rest = divmod(extra, 10)
        blocks = (extra + 9) // 10
        assert list(map(values, result["steps"])) == [
            [f"{raw}분", f"{extra}분"],
            [f"{extra}분", f"{full}구간", f"{rest}분"],
            [str(full), str(blocks - full), str(blocks)],
            [f"{blocks * 500:,}원", "3,000원", f"{fee:,}원"],
        ], raw


def test_signal_streaks_at_threshold_and_resets():
    records = [(0,), (70,), (100,) * 12, (0,) * 12, (75, 80, 20, 99),
               (69, 70, 71, 65, 0, 72, 88, 99, 100, 60, 70, 100)]
    records.extend(product((69, 70), repeat=7))
    inputs = [("signal", separator.join(map(str, scores)))
              for separator in (" ", ",", ", ") for scores in records]
    for (_, raw), result in zip(inputs, simulate(inputs), strict=True):
        readings = list(map(int, raw.replace(",", " ").split()))
        runs = groupby(readings, key=lambda reading: reading >= 70)
        longest = max((len(list(run)) for success, run in runs if success), default=0)
        check_steps(result, str(longest), list(range(len(readings))), raw)
        for i, step in enumerate(result["steps"]):
            prefix = readings[:i + 1]
            current = len(list(takewhile(lambda x: x >= 70, reversed(prefix))))
            streaks = groupby(prefix, key=lambda x: x >= 70)
            best = max((len(list(g)) for ok, g in streaks if ok), default=0)
            assert values(step) == [str(readings[i]), f"{current}초", f"{best}초"], (raw, i)


def test_votes_tie_order_and_separated_entries():
    rng = random.Random(177)
    ballots = [[("Z", 10)] * 10, [("B", 3), ("C", 3), ("A", 3)]]
    ballots.extend(permutations([("C", 3), ("A", 5), ("C", 2)]))
    for size in range(1, 11):
        for _ in range(12):
            ballots.append([(rng.choice("AJQZ"), rng.randint(1, 10)) for _ in range(size)])
    for separator in (", ", "\n"):
        inputs = [("votes", separator.join(f"{key} {n}" for key, n in votes)) for votes in ballots]
        for votes, (_, raw), result in zip(ballots, inputs, simulate(inputs), strict=True):
            codes = {key for key, _ in votes}
            # Lexicographic minimum implements most points, then earliest letter.
            negative, winner = min((-sum(n for key, n in votes if key == code), code) for code in codes)
            check_steps(result, f"{winner} {-negative}", [*range(len(votes)), -1], raw)
            for i, (letter, score) in enumerate(votes):
                prior = sum(n for key, n in votes[:i] if key == letter)
                assert values(result["steps"][i]) == [f"{prior}점", f"{score}점", f"{prior + score}점"]
            assert values(result["steps"][-1]) == [str(len(codes)), f"{-negative}점", winner]


def test_invalid_examples_never_show_a_result_or_echo_markup():
    markup = "<img src=x>"
    invalid = {
        "bike": ["0", "-1", "1441", "10.5", "4e2", "0x20", "31분", "３１", "1 2"],
        "signal": ["-1", "101", "0.5", "7e1", "７０", "70,,71", "70;71", " ".join(["70"] * 13)],
        "votes": ["a 1", "AA 1", "A 0", "A 11", "A 1.5", "A １", "A", "A 3 B 2",
                  "A 3,,B 2", "A 3, B", ",".join(["A 1"] * 11)],
    }
    inputs = [(topic, raw) for topic, cases in invalid.items() for raw in ["", "   ", markup, *cases]]
    for request, result in zip(inputs, simulate(inputs), strict=True):
        assert set(result) == {"error"}, (request, result)
        assert re.search("[가-힣]", result["error"]) and markup not in result["error"]
