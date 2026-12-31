"""Write a self-contained summary from the record accepted by classroom.rehearse."""
import json
import os
import re
import sys
from zipfile import ZipFile


def page(template, data):
    # classroom.verify already checks metric names and types. Restrict the remaining
    # variable fields before carrying an offline copy out of the temporary room.
    config = json.loads(template.split(b'id="config">', 1)[1].split(b'</script>', 1)[0])
    slot = b'id="examples">[]</script>'
    if (template.count(slot) != 1 or sorted(data["runs"][0]["checks"]) != config["checks"]
            or not re.fullmatch(r"Ubuntu 24\.04(?:\.\d+)? LTS", data["os"]) or data["arch"] != "x86_64"
            or not re.fullmatch(r"3\.12\.\d{1,3}", data["python"])
            or not re.fullmatch(r"[0-9T+:.Z-]{20,40}", data["started_utc"])):
        raise ValueError("모의 수업 환경과 기록을 확인하세요.")
    payload = json.dumps([data], separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return template.replace(slot, b'id="examples">' + payload.replace("<", r"\u003c").replace(">", r"\u003e").encode()
                            + b"</script>")


def finish(output, data):
    try:
        with ZipFile(sys.argv[0]) as bundle:
            summary = page(bundle.read("START.html"), data)
        dest = output / "RESULT.html"
        if output.resolve(strict=True) != output:
            raise ValueError
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as stream:
            stream.write(summary)
    except (ValueError, KeyError, OSError, TypeError, IndexError) as exc:
        raise ValueError("결과 화면을 만들지 못했습니다. START.html에서 이번 report.json을 여세요.") from exc
    print("모의 수업 통과 · 교수자용 결과 화면 ·", dest)
