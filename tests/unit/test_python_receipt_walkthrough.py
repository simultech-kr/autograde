"""Offline teaching material may embed only the reviewed synthetic screen set."""
import base64
import hashlib
from pathlib import Path
import re
import runpy

import pytest


builder = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                             'examples/python-workshop/build_receipt_walkthrough.py'))


@pytest.mark.parametrize("lesson", [False, True], ids=["receipt", "lesson"])
def test_offline_receipt_tour_verifies_captures_and_script(tmp_path, lesson):
    manifest = []
    for name in sorted(builder['LESSON_CAPTURES' if lesson else 'CAPTURES']):
        image = tmp_path / f'{name}.png'
        data = b'\x89PNG\r\n\x1a\n' + name.encode()
        image.write_bytes(data)
        manifest.append(f'{hashlib.sha256(data).hexdigest()}  {image.name}\n')
    pin = hashlib.sha256(''.join(manifest).encode()).hexdigest()
    def render(folder, expected):
        return builder['render'](folder, expected, lesson=lesson)

    page = render(tmp_path, pin).decode()
    assert render(tmp_path, pin).decode() == page
    assert '{{' not in page and 'http://' not in page and 'https://' not in page
    assert page.count('src="data:image/png;base64,') == len(manifest) == (4 if lesson else 9)
    assert page.count('<article') == (4 if lesson else 5) and '대기 29건' not in page
    if lesson:
        assert '이전 최고 60점' in page and '실행 전 점검 실패' in page
    script, = re.findall(r'<script>(.*?)</script>', page, flags=re.S)
    trusted = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert "default-src 'none'" in page and f"script-src 'sha256-{trusted}'" in page
    with pytest.raises(ValueError):
        render(tmp_path, '0' * 64)
    image.write_bytes(data + b'unreviewed')
    with pytest.raises(ValueError):
        render(tmp_path, pin)
    image.unlink()
    with pytest.raises(ValueError):
        render(tmp_path, pin)
