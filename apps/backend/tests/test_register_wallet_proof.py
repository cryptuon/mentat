"""Registration requires a signed wallet challenge (#92).

Runs against in-memory SQLite with in-process Ed25519 keys and an in-memory
challenge store; no Postgres, Redis or network access is needed.
"""
import base58
import httpx
import pytest
from nacl.signing import SigningKey
from tortoise import Tortoise

from src.api.v1.auth import get_challenge_store
from src.main import app
from src.models.user import User
from src.wallet_auth import issue_wallet_challenge

DOMAIN = "mentat.cryptuon.com"
TTL_SECONDS = 300


class FakeChallengeStore:
    def __init__(self):
        self.entries: dict[str, tuple[str, int]] = {}

    async def save(self, key: str, value: str, ttl_seconds: int) -> None:
        self.entries[key] = (value, ttl_seconds)

    async def get(self, key: str) -> str | None:
        entry = self.entries.get(key)
        return entry[0] if entry else None

    async def consume(self, key: str) -> bool:
        return self.entries.pop(key, None) is not None


def make_wallet() -> tuple[str, SigningKey]:
    signing_key = SigningKey.generate()
    wallet = base58.b58encode(bytes(signing_key.verify_key)).decode("ascii")
    return wallet, signing_key


def sign_message(signing_key: SigningKey, message: str) -> str:
    signature = signing_key.sign(message.encode("utf-8")).signature
    return base58.b58encode(signature).decode("ascii")


@pytest.fixture
async def db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": ["src.models.user", "src.models.market", "src.models.curation"]},
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture
async def store():
    return FakeChallengeStore()


@pytest.fixture
async def client(db, store):
    app.dependency_overrides[get_challenge_store] = lambda: store
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def challenge_for(store, wallet, *, ttl_seconds=TTL_SECONDS):
    return await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=ttl_seconds
    )


async def post_register(client, wallet, **fields):
    payload = {"wallet_address": wallet}
    payload.update(fields)
    return await client.post("/api/v1/auth/register", json=payload)


async def test_valid_signed_challenge_registers_and_consumes_nonce(client, store):
    wallet, signing_key = make_wallet()
    challenge = await challenge_for(store, wallet)
    signature = sign_message(signing_key, challenge.message)

    response = await post_register(
        client, wallet, nonce=challenge.nonce, signature=signature
    )

    assert response.status_code == 201, response.text
    assert response.json()["user"]["wallet_address"] == wallet
    assert store.entries == {}
    assert await User.filter(wallet_address=wallet).count() == 1

    replay = await post_register(
        client, wallet, nonce=challenge.nonce, signature=signature
    )
    assert replay.status_code == 401
    assert await User.filter(wallet_address=wallet).count() == 1


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"nonce": "some-nonce"},
        {"signature": "some-signature"},
    ],
)
async def test_missing_verification_credentials_are_401_without_creating_user(
    client, fields
):
    wallet, _ = make_wallet()

    response = await post_register(client, wallet, **fields)

    assert response.status_code == 401
    assert await User.filter(wallet_address=wallet).count() == 0


async def test_email_and_password_registration_still_needs_wallet_proof(client):
    wallet, _ = make_wallet()

    response = await post_register(
        client,
        wallet,
        email="newuser@example.com",
        password="password123",
    )

    assert response.status_code == 401
    assert await User.filter(wallet_address=wallet).count() == 0


async def test_expired_challenge_is_401_without_creating_user(client, store):
    wallet, signing_key = make_wallet()
    challenge = await challenge_for(store, wallet, ttl_seconds=-1)
    signature = sign_message(signing_key, challenge.message)

    response = await post_register(
        client, wallet, nonce=challenge.nonce, signature=signature
    )

    assert response.status_code == 401
    assert "expired" in response.json()["detail"]
    assert await User.filter(wallet_address=wallet).count() == 0


async def test_wrong_wallet_signature_is_401_without_creating_user(client, store):
    wallet, _ = make_wallet()
    _, other_key = make_wallet()
    challenge = await challenge_for(store, wallet)
    signature = sign_message(other_key, challenge.message)

    response = await post_register(
        client, wallet, nonce=challenge.nonce, signature=signature
    )

    assert response.status_code == 401
    assert await User.filter(wallet_address=wallet).count() == 0


async def test_malformed_signature_is_401_without_creating_user(client, store):
    wallet, _ = make_wallet()
    challenge = await challenge_for(store, wallet)

    response = await post_register(
        client, wallet, nonce=challenge.nonce, signature="not base58 0OIl"
    )

    assert response.status_code == 401
    assert await User.filter(wallet_address=wallet).count() == 0


async def test_challenge_is_bound_to_the_wallet(client, store):
    wallet_a, key_a = make_wallet()
    wallet_b, _ = make_wallet()
    challenge = await challenge_for(store, wallet_a)
    signature = sign_message(key_a, challenge.message)

    response = await post_register(
        client, wallet_b, nonce=challenge.nonce, signature=signature
    )

    assert response.status_code == 401
    assert await User.filter(wallet_address=wallet_b).count() == 0
