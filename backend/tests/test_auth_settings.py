import pytest
from pydantic import ValidationError

from app.settings import Settings


@pytest.mark.parametrize("origins, secure", [
    ("https://app.example.com", False),
    ("http://app.example.com", True),
    ("https://app.example.com/path", True),
    ("*", True),
    ("", True),
])
def test_unsafe_auth_config_is_rejected(origins, secure):
    with pytest.raises(ValidationError):
        Settings(auth_origins=origins, auth_cookie_secure=secure)


def test_auth_origin_allowlist_uses_exact_origins():
    settings = Settings(auth_origins="http://localhost:5173, https://app.example.com", auth_cookie_secure=True)
    assert settings.allowed_auth_origins == {"http://localhost:5173", "https://app.example.com"}
