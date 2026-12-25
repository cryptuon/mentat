"""Security-related settings and auth guards (no database required)."""
import pytest
from pydantic import ValidationError

from src.config import DEFAULT_DEV_SECRET_KEY, Settings

STRONG_KEY = "a" * 64


def make_settings(**overrides) -> Settings:
    # _env_file=None keeps a developer's local .env from leaking into tests.
    return Settings(_env_file=None, **overrides)


def test_development_defaults_still_work():
    s = make_settings(environment="development")
    assert s.secret_key == DEFAULT_DEV_SECRET_KEY


@pytest.mark.parametrize("env", ["staging", "production"])
def test_default_secret_key_rejected_outside_development(env):
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_settings(environment=env)


def test_short_secret_key_rejected_in_production():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_settings(environment="production", secret_key="short")


def test_unverified_wallet_login_setting_is_removed():
    assert "allow_unverified_wallet_login" not in Settings.model_fields
    assert not hasattr(Settings, "wallet_login_without_signature_allowed")


def test_password_hash_roundtrip():
    from src.middleware.auth import get_password_hash, verify_password

    hashed = get_password_hash("correct horse battery staple")
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong", hashed)


def test_app_imports_and_registers_routes():
    from src.main import app

    paths = set(app.openapi()["paths"])
    assert "/health" in paths
    assert "/api/v1/auth/login" in paths
