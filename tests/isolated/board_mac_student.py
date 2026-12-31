"""Two disposable seats in one Mac IDE, using the instructor's Python addition exercise."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

import test_python_mac_desktop as desktop
from test_mac_seat_turnover import check_terminal, workbench


READ = "x, y = map(int, input().split())\n"
STARTER = ("# 계산식을 완성하세요.\n" + READ).encode()
ANSWERS = {100: "print(x + y)", 60: "print(abs(x + y))", 0: "print(0)"}


def _submit(page, editor, entry, score, previous, best, output, name):
    source = READ + ANSWERS[score] + "\n"
    desktop._edit(page, editor, source)
    page.keyboard.press("Meta+s")
    desktop._until(page, lambda: entry.read_text().strip() == source.strip(), "addition saved", seconds=10)
    page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()
    labels = ["이번 제출 점수"]
    values = [f"{score} / 100점"]
    if best is not None:
        labels.append("이전 제출 중 최고점")
        values.append(f"{best} / 100점")
    desktop._until(page, lambda: desktop._visible(page, "[data-action=submit]:enabled"), "submission ready")
    receipt = desktop._publish(page, values, previous)
    # Match the cropped public fields exactly, as in installed_mac_seat._compare.
    # Never save the whole IDE, student folder, receipt or claim code.
    card = desktop._until(page, lambda: desktop._visible(page, ".result .scores"), "score fields")
    assert card.locator("dt").all_inner_texts() == labels
    assert card.locator("dd").all_inner_texts() == values
    assert card.inner_text().split() == " ".join(a + " " + b for a, b in zip(labels, values)).split()
    raw = card.screenshot(timeout=10_000)
    with (output / name).open("xb") as stream:
        stream.write(raw)
    assert (output / name).read_bytes() == raw
    return receipt, sha256(raw).hexdigest()


def exercise(pw, bundle, web, api, ca, host, output, issue, observe):
    """Obtain each disposable code on demand and compare every submission with the live portal."""
    if not __debug__ or sys.platform != "darwin" or os.geteuid() == 0 or ca is None:
        raise ValueError("A local HTTPS trial on a Mac desktop with assertions enabled is required")
    resources = bundle / "Contents/Resources"
    manifest = json.loads((resources / "autograde/bundle.json").read_bytes())
    assert manifest["extensionVersion"] == "0.5.42"
    host.mkdir(mode=0o700)
    marker = host / "previous"
    marker.write_text("original host marker")
    seat = Path(tempfile.mkdtemp(prefix="agui-", dir="/private/tmp"))
    identity = seat.stat()
    home = None
    receipts = set()
    results = []
    try:
        for label, student, scores in (("A", "0012701", (100, 60, 0)), ("B", "0012702", (100,))):
            with workbench(pw, resources, seat, host, web, api, ca=ca) as page:
                entry, editor = desktop._receive(page, seat, lambda: issue(student), starter_token="input().split()")
                workspace = seat / "current/workspace"
                assert entry.resolve() == entry and entry.is_relative_to(workspace / student)
                assert entry.read_bytes() == STARTER
                assert not os.path.lexists(workspace / ("0012701" if label == "B" else "0012702"))
                home = check_terminal(page, seat, home)
                observe(student, "accepted", None, None, None)
                previous = best = None
                for score in scores:
                    name = f"score-{len(results) + 1}.png"
                    receipt, pin = _submit(page, editor, entry, score, previous, best, output, name)
                    assert receipt and receipt not in receipts
                    receipts.add(receipt)
                    observe(student, "graded", receipt, score, best)
                    results.append(dict(seat=label, score=score, previous_best=best, capture=name, sha256=pin))
                    previous = receipt
                    best = score if best is None else max(best, score)
            assert not any(seat.iterdir()) and not os.path.lexists(home)
            assert marker.read_text() == "original host marker"
            print("IDE verified and seat cleared · " + label, flush=True)
    finally:
        # On a failed exit keep any non-empty trial for separate review.
        if seat.resolve() == seat and os.path.samestat(identity, seat.lstat()) and not any(seat.iterdir()):
            seat.rmdir()
    assert len(receipts) == 4 and not os.path.lexists(seat)
    return dict(gui_sessions=2, integrated_zsh=2, empty_on_exit=2, fresh_starter=True,
                previous_path_absent=True, unique_receipts=len(receipts), results=results)
