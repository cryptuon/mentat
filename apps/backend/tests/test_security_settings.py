"""Security-related settings and auth guards (no database required)."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from src.config import DEFAULT_DEV_SECRET_KEY, Settings

STRONG_KEY = "a" * 64


def make_settings(**overrides) -> Settings:
    # _env_file=None keeps a developer's local .env from leaking into tests.
    return Settings(_env_file=None, **overrides)


def test_development_defaults_still_work():
    s = make_settings(environment="development")
    assert s.secret_key == DEFAULT_DEV_SECRET_KEY
    assert s.wallet_login_without_signature_allowed is True


@pytest.mark.parametrize("env", ["staging", "production"])
def test_default_secret_key_rejected_outside_development(env):
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_settings(environment=env)


def test_short_secret_key_rejected_in_production():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_settings(environment="production", secret_key="short")


def test_production_with_strong_key_disables_unverified_wallet_login():
    s = make_settings(environment="production", secret_key=STRONG_KEY)
    assert s.wallet_login_without_signature_allowed is False


def test_unverified_wallet_login_cannot_be_forced_on_in_production():
    with pytest.raises(ValidationError, match="ALLOW_UNVERIFIED_WALLET_LOGIN"):
        make_settings(
            environment="production",
            secret_key=STRONG_KEY,
            allow_unverified_wallet_login=True,
        )


def test_unverified_wallet_login_can_be_disabled_in_development():
    s = make_settings(environment="development", allow_unverified_wallet_login=False)
    assert s.wallet_login_without_signature_allowed is False


def test_wallet_login_guard_raises_when_not_allowed():
    from src.api.v1.auth import ensure_unverified_wallet_login_allowed

    s = make_settings(environment="production", secret_key=STRONG_KEY)
    with pytest.raises(HTTPException) as exc:
        ensure_unverified_wallet_login_allowed(s)
    assert exc.value.status_code == 501


def test_wallet_login_guard_passes_in_development():
    from src.api.v1.auth import ensure_unverified_wallet_login_allowed

    ensure_unverified_wallet_login_allowed(make_settings(environment="development"))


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
