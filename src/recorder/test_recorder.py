
import pytest
from src.recorder.recorder import normalize_url

@pytest.mark.parametrize("url,expected", [
    ("https://example.com", "https://example.com"),
    ("https://example.com/", "https://example.com"),
    ("https://example.com/foo", "https://example.com/foo"),
    ("https://example.com/foo/", "https://example.com/foo"),
    ("https://example.com/#section", "https://example.com"),
    ("https://example.com/?a=1", "https://example.com/?a=1"),
    ("https://example.com/?a=1&b=2", "https://example.com/?a=1&b=2"),
])
def test_normalize_url(url, expected):
    assert normalize_url(url) == expected

def test_is_same_domain():
    from src.recorder.recorder import is_same_domain
    base = "example.com"
    assert is_same_domain("https://example.com/foo", base)
    assert not is_same_domain("https://google.com", base)
    assert not is_same_domain("https://sub.example.com", base)  # Initial design might be strict or allow subdomains?
    # Re-reading design: "domain match". usually netloc == base_domain.
    # If base is example.com, sub.example.com is different netloc.
    # I'll stick to exact match for Sandbox.
