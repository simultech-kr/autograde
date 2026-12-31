"""Explicit end-of-class export for the synthetic Mac session, using the instructor's grants."""
from __future__ import annotations

from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit
from zipfile import ZipFile

if __package__:
    from .trial_receipts import _current, _LIMITS, _member, _read
else:
    from trial_receipts import _current, _LIMITS, _member, _read


_LABELS = {"latest": "최신 제출", "best": "공개 최고점"}


class _Notice(Exception):
    """Only fixed messages reach the guide."""


class _GradeLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and values.get("data-testid") == "semester-scores":
            self.links.append(values.get("href"))


def _query(page, base, policy):
    links = _GradeLinks()
    links.feed(page)
    links.close()
    href, = links.links
    url = urlsplit(href)
    pairs = parse_qsl(url.query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    params = dict(pairs)
    if (href.partition("?")[0] != base + "/grades.csv" or url.fragment or len(href) > 8192
            or not params.get("snapshot") or params != dict(scope="all", policy=policy, snapshot=params["snapshot"])):
        raise ValueError
    return params


def _results(ui, cookies, policy):
    from autograde.platform_service import PlatformBinaryResponse, PlatformFileResponse
    from autograde.semester_check import render

    course = ui.room["course"]
    base = f"/courses/{course}/instructor/semester-results"

    def get(path, query):
        response = ui.room["instructor"].request("GET", base + path, query, cookies)
        if response.status == 409:
            raise _Notice("정산 중 제출 내역이 바뀌었습니다. 점수를 확인한 뒤 다시 저장하세요.")
        if response.status != 200:
            raise _Notice("정산 자료를 가져올 수 없습니다. 성적표·답안 정산을 열어 로그인과 과목 권한을 확인하세요.")
        return response

    params = _query(get("", {"policy": policy}).body, base, policy)
    sheet = get("/grades.csv", params)
    artifact = get("/submissions.zip", params)
    if not isinstance(sheet, PlatformBinaryResponse) or not isinstance(artifact, PlatformFileResponse):
        raise ValueError
    stamp = _current(artifact.path)
    if not (0 < stamp[-1] <= _LIMITS["submissions.zip"] and 0 < len(sheet.body) <= _LIMITS["grades.csv"]):
        raise _Notice("한 번에 저장할 수 있는 크기를 넘었습니다. 정산 화면에서 학생별로 받으세요.")
    payload = _read((artifact.path, stamp))
    digest = sha256(payload).hexdigest()
    if digest != artifact.headers["X-Autograde-SHA256"]:
        raise ValueError
    with ZipFile(BytesIO(payload)) as archive:
        if (len(archive.namelist()) != len(set(archive.namelist()))
                or _member(archive, "grades.csv", len(sheet.body)) != sheet.body):
            raise ValueError
        doc = json.loads(_member(archive, "manifest.json", 4 << 20))
    if (doc["schema"] != "autograde.semester-submissions.v1" or doc["course_key"] != course
            or doc["policy"] != policy):
        raise ValueError
    if doc["review_count"]:
        raise _Notice("채점·공개 대기 또는 점검할 제출이 있습니다. 정산 화면에서 확인한 뒤 다시 저장하세요.")
    count = sum(cell["has_receipt"] for student in doc["students"] for cell in student["cells"])
    if not count:
        raise _Notice("아직 공식 제출한 답안이 없습니다. 학생 화면에서 제출한 뒤 다시 시도하세요.")
    # The third authorized read must still describe exactly the same two files.
    checker = get("/check.html", params)
    expected = render(csv_digest="sha256:" + sha256(sheet.body).hexdigest(), archive_digest="sha256:" + digest,
                      scope="all", policy=policy)
    if not isinstance(checker, PlatformBinaryResponse) or checker.body != expected:
        raise ValueError
    return ({"grades.csv": sheet.body, "submissions.zip": payload, "check.html": checker.body},
            params, len(doc["students"]), count)


def _save(folder, policy, files):
    # This is a private trial directory. Never replace or merge a previous grade export.
    if folder.resolve() != folder or folder.is_symlink():
        raise ValueError
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve(strict=True) != folder:
        raise ValueError
    with tempfile.TemporaryDirectory(dir=folder, prefix=".settlement-") as temp:
        stage = Path(temp) / "verified"
        stage.mkdir(mode=0o700)
        for name, data in files.items():
            file = stage / name
            with os.fdopen(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if _read((file, _current(file))) != data:
                raise OSError
        target = folder / ("Autograde-" + policy + "-" + Path(temp).name.split("-", 1)[1])
        if os.path.lexists(target):
            raise FileExistsError
        stage.rename(target)
        return target


def save_results(ui, policy):
    if policy not in _LABELS:
        return "최신 제출 또는 공개 최고점을 선택하세요."
    try:
        cookies, _ = ui.faculty_context()
        if not cookies:
            raise _Notice("교수자 화면을 열어 로그인 상태를 확인한 뒤 다시 저장하세요.")
        files, params, students, answers = _results(ui, cookies, policy)
        target = _save(ui.downloads, policy, files)
    except _Notice as exc:
        return str(exc)
    except OSError:
        return "저장하지 못했습니다. 다운로드 폴더 권한과 남은 공간을 확인하세요. 수업은 계속 열려 있습니다."
    except Exception:
        return "세 파일을 같은 기준으로 확인하지 못했습니다. 성적표·답안 정산을 열고 다시 시도하세요."

    # A download is evidence of file availability, never evidence of human review.
    if ui.review is not None:
        for name in _LIMITS:
            url = ui.room["base"] + "/semester-results/" + name + "?" + urlencode(params)
            ui.review.pairs.observe(ui.room, cookies, url, target / name)
    return (f"{_LABELS[policy]} 저장 완료 · 학생 {students}명 · 반영 답안 {answers}건\n"
            f"다운로드 → {ui.downloads.name} → {target.name}\n"
            "check.html에서 같은 폴더의 두 파일을 대조하세요. 이후 제출한 답안은 다시 저장해야 합니다.")
