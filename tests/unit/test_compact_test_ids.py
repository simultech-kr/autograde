"""Exercise pytest's real collection hook without creating large artifacts."""
from hashlib import sha256
import pytest


@pytest.mark.parametrize("data", [b"a" * 1025, b"b" * 1025, "한" * 1025, "\ud800" * 1025])
def test_large_value_is_preserved_but_not_used_in_full_as_an_id(data, request):
    raw = data if isinstance(data, bytes) else data.encode("utf-8", "surrogatepass")
    observed = request.node.callspec.id
    assert len(data) == 1025
    assert observed == f"data-{type(data).__name__}-1025-{sha256(raw).hexdigest()[:12]}"
    assert len(observed) < 48


@pytest.mark.parametrize("example", ["small", b"x" * 1024, pytest.param(b"secret" * 500, id="explicit")])
def test_explicit_ids_and_builtin_short_values_are_unchanged(example, request):
    assert request.node.callspec.id == ("explicit" if len(example) > 1024 else
                                       "small" if isinstance(example, str) else "x" * 1024)
