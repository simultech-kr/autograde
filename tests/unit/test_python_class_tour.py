"""The recorded presentation is standalone and reports the actual class measurements."""
import base64
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from scripts import prepare_python_class_tour as tour


def test_offline_class_tour_uses_only_the_five_approved_screens(tmp_path):
    target = tmp_path / '수업 시연.html'
    cmd = [sys.executable, '-IB', str(Path(tour.__file__)), str(target)]
    subprocess.run(cmd, check=True)
    html = target.read_text(encoding='utf-8')
    assert html == tour.document()
    assert 'img-src data:;' in html and 'default-src \'none\'' in html
    assert html.count('<article data-title=') == 6
    assert 'https://' not in html and 'http://' not in html
    images = re.findall(r'<img src="data:image/png;base64,([^"]+)"', html)
    assert len(images) == 5
    for image, name in zip(images, tour.SCREENS, strict=True):
        assert base64.b64decode(image, validate=True) == (tour.FOLDER / name).read_bytes()
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert target.read_text(encoding='utf-8') == html


def test_reported_times_match_both_measured_workloads():
    data = json.loads((tour.FOLDER / 'capacity.json').read_text(), parse_float=Decimal)
    secs = data['gradebook']['seconds']
    assert data['draft']['students'] == data['gradebook']['exported'] == 40
    assert data['draft']['receipts'] == 0 and data['gradebook']['receipts'] == 80
    assert [t['score'] for t in secs] == [60, 100]
    times = [data['draft']['seconds']['save'], *(t[k] for t in secs for k in ('accepted', 'visible'))]
    assert re.findall(r'<td>([0-9.]+)초</td>', tour.document()) == [
        str(record[k].quantize(Decimal('.01'), rounding=ROUND_CEILING))
        for record in times for k in ('p95', 'max')
    ]


def test_unreviewed_file_is_not_bundled(tmp_path, monkeypatch):
    monkeypatch.setattr(tour, 'FOLDER', tmp_path)
    (tmp_path / 'index.html').write_text('<img src="../private.png">')
    with pytest.raises(ValueError, match="Review"):
        tour.document()
