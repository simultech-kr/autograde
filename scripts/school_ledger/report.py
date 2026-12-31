"""Render a local, read-only supplier snapshot. Do not expose private registry columns."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIELDS = ("order_id", "institution", "edition", "target", "release", "state", "replaces",
          "replaced_by", "dispatch_sha256", "created_at", "updated_at")
EVENT_FIELDS = ("event", "at", "actor", "reason")


def render(rows: list[dict], generated_at: str) -> bytes:
    """Project only report fields. This offline copy has no connection to the live ledger."""
    records = []
    for row in rows:
        projected = {key: row[key] for key in FIELDS}
        projected["history"] = [{key: event[key] for key in EVENT_FIELDS} for event in row["history"]]
        records.append(projected)
    page = (HERE / "report.html").read_text(encoding="utf-8")
    for suffix in ("css", "js"):
        body = (HERE / ("report." + suffix)).read_text(encoding="utf-8").strip()
        pin = b64encode(sha256(body.encode()).digest()).decode("ascii")
        page = page.replace("{{" + suffix + "_pin}}", pin).replace("{{" + suffix + "}}", body)
    data = json.dumps(dict(rows=records, generated_at=generated_at), ensure_ascii=True, separators=(",", ":"))
    return page.replace("{{data}}", escape(data, quote=False)).encode("utf-8")
