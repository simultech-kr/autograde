"""Read a single inner kit from the verified installer, without retaining a second media tree."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZIP_STORED

from scripts.build_cohort_receiving import _read
from scripts.portal_intake import catalog


def issued(media, number, name):
    pins = catalog.expected(number)
    listing = catalog.reference(f"compact{number}/SHA256SUMS").decode("ascii")
    compact = {n: pin for pin, n in (r.split("  ") for r in listing.splitlines()) if n.endswith(".zip")}
    if name not in compact:
        raise ValueError("Unknown installation archive")
    outer = name.replace("Compact-", f"Server-{catalog.version(number)}-")
    raw = _read(catalog.source(media, outer, number), 160 << 20)
    if sha256(raw).hexdigest() != pins[outer]:
        raise ValueError("Installer digest mismatch")
    with ZipFile(BytesIO(raw)) as wrapper:
        if (wrapper.namelist().count(name) != 1 or wrapper.getinfo(name).compress_type != ZIP_STORED
                or wrapper.getinfo(name).file_size > 160 << 20):
            raise ValueError("Unexpected Compact entry")
        data = wrapper.read(name)
    if sha256(data).hexdigest() != compact[name]:
        raise ValueError("Compact digest mismatch")
    return data
