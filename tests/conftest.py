"""Keep large synthetic file bodies out of collected test names and JUnit XML."""
from hashlib import sha256


def pytest_make_parametrize_id(config, val, argname):
    # Explicit ids still take priority. Avoid even formatting the payload:
    # some of these parameters simulate a complete 25 MiB upload.
    if type(val) not in (bytes, str) or len(val) <= 1024:
        return None
    payload = val if type(val) is bytes else val.encode("utf-8", "surrogatepass")
    return f"{argname}-{type(val).__name__}-{len(val)}-{sha256(payload).hexdigest()[:12]}"
