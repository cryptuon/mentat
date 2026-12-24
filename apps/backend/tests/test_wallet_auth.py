"""Wallet challenge issuance and Ed25519 verification (#90).

Uses an in-memory fake store, in-process Ed25519 keys and a fixed clock; no
Redis, database or network access is needed.
"""
import asyncio
from datetime import UTC, datetime, timedelta

import base58
import httpx
import pytest
from fastapi import HTTPException
from nacl.signing import SigningKey

from src.api.v1.auth import get_challenge_store
from src.main import app
from src.schemas.user import WalletChallengeRequest
from src.wallet_auth import (
    RedisChallengeStore,
    WalletChallenge,
    challenge_key,
    issue_wallet_challenge,
    verify_wallet_signature,
)

DOMAIN = "mentat.cryptuon.com"
TTL_SECONDS = 300
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


class FakeChallengeStore:
    """In-memory store with atomic consume; get yields to expose races."""

    def __init__(self):
        self.entries: dict[str, tuple[str, int]] = {}

    async def save(self, key: str, value: str, ttl_seconds: int) -> None:
        self.entries[key] = (value, ttl_seconds)

    async def get(self, key: str) -> str | None:
        await asyncio.sleep(0)
        entry = self.entries.get(key)
        return entry[0] if entry else None

    async def consume(self, key: str) -> bool:
        return self.entries.pop(key, None) is not None


class FakeRedisClient:
    def __init__(self):
        self.values: dict[str, str] = {}
        self.expiries: dict[str, int | None] = {}
        self.closed = False

    async def set(self, key: str, value: str, ex: int | None = None):
        self.values[key] = value
        self.expiries[key] = ex
        return True

    async def get(self, key: str):
        return self.values.get(key)

    async def delete(self, key: str):
        return 1 if self.values.pop(key, None) is not None else 0

    async def aclose(self):
        self.closed = True


def make_wallet() -> tuple[str, SigningKey]:
    signing_key = SigningKey.generate()
    wallet = base58.b58encode(bytes(signing_key.verify_key)).decode("ascii")
    return wallet, signing_key


def sign_message(signing_key: SigningKey, message: str) -> str:
    signature = signing_key.sign(message.encode("utf-8")).signature
    return base58.b58encode(signature).decode("ascii")


async def test_issue_challenge_returns_fresh_nonce_and_exact_message():
    store = FakeChallengeStore()
    wallet, _ = make_wallet()

    first = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )
    second = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )

    assert first.wallet_address == wallet
    assert first.domain == DOMAIN
    assert first.issued_at == NOW
    assert first.expires_at == NOW + timedelta(seconds=TTL_SECONDS)
    assert first.nonce and second.nonce
    assert first.nonce != second.nonce
    assert first.message != second.message
    assert DOMAIN in first.message
    assert wallet in first.message
    assert f"Nonce: {first.nonce}" in first.message
    assert f"Issued At: {first.issued_at.isoformat()}" in first.message
    assert f"Expiration Time: {first.expires_at.isoformat()}" in first.message

    key = challenge_key(first.nonce)
    assert key in store.entries
    assert store.entries[key][1] == TTL_SECONDS
    assert key in store.entries


async def test_valid_signature_verifies_and_consumes_nonce():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )
    signature = sign_message(signing_key, challenge.message)

    verified = await verify_wallet_signature(
        wallet_address=wallet,
        nonce=challenge.nonce,
        signature=signature,
        store=store,
        now=NOW + timedelta(seconds=10),
    )

    assert verified == challenge
    assert store.entries == {}

    with pytest.raises(HTTPException) as exc:
        await verify_wallet_signature(
            wallet_address=wallet,
            nonce=challenge.nonce,
            signature=signature,
            store=store,
            now=NOW + timedelta(seconds=11),
        )
    assert exc.value.status_code == 401


async def test_expired_challenge_is_rejected():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )
    signature = sign_message(signing_key, challenge.message)

    with pytest.raises(HTTPException, match="expired") as exc:
        await verify_wallet_signature(
            wallet_address=wallet,
            nonce=challenge.nonce,
            signature=signature,
            store=store,
            now=NOW + timedelta(seconds=TTL_SECONDS + 1),
        )
    assert exc.value.status_code == 401


async def test_wrong_wallet_is_rejected_without_burning_the_challenge():
    store = FakeChallengeStore()
    wallet_a, key_a = make_wallet()
    wallet_b, _ = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet_a, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )
    signature = sign_message(key_a, challenge.message)

    with pytest.raises(HTTPException, match="does not match") as exc:
        await verify_wallet_signature(
            wallet_address=wallet_b,
            nonce=challenge.nonce,
            signature=signature,
            store=store,
            now=NOW,
        )
    assert exc.value.status_code == 401

    verified = await verify_wallet_signature(
        wallet_address=wallet_a,
        nonce=challenge.nonce,
        signature=signature,
        store=store,
        now=NOW,
    )
    assert verified.wallet_address == wallet_a


async def test_unknown_nonce_is_rejected():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()

    with pytest.raises(HTTPException) as exc:
        await verify_wallet_signature(
            wallet_address=wallet,
            nonce="unknown-nonce",
            signature=sign_message(signing_key, "anything"),
            store=store,
            now=NOW,
        )
    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    "bad_signature",
    [
        "not base58 0OIl",
        base58.b58encode(b"too-short").decode("ascii"),
        base58.b58encode(b"\x00" * 64).decode("ascii"),
    ],
)
async def test_malformed_or_invalid_signatures_are_rejected(bad_signature: str):
    store = FakeChallengeStore()
    wallet, _ = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )

    with pytest.raises(HTTPException) as exc:
        await verify_wallet_signature(
            wallet_address=wallet,
            nonce=challenge.nonce,
            signature=bad_signature,
            store=store,
            now=NOW,
        )
    assert exc.value.status_code == 401


async def test_signature_for_another_message_or_key_is_rejected():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()
    _, other_key = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )

    for signature in (
        sign_message(signing_key, "some other message"),
        sign_message(other_key, challenge.message),
    ):
        with pytest.raises(HTTPException, match="Invalid wallet signature") as exc:
            await verify_wallet_signature(
                wallet_address=wallet,
                nonce=challenge.nonce,
                signature=signature,
                store=store,
                now=NOW,
            )
        assert exc.value.status_code == 401


async def test_malformed_wallet_address_is_rejected():
    store = FakeChallengeStore()
    wallet = "0" * 44  # '0' is not in the base58 alphabet
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )

    with pytest.raises(HTTPException, match="Malformed wallet address") as exc:
        await verify_wallet_signature(
            wallet_address=wallet,
            nonce=challenge.nonce,
            signature=base58.b58encode(b"\x00" * 64).decode("ascii"),
            store=store,
            now=NOW,
        )
    assert exc.value.status_code == 401


async def test_concurrent_verification_allows_only_one_success():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()
    challenge = await issue_wallet_challenge(
        wallet, store=store, domain=DOMAIN, ttl_seconds=TTL_SECONDS, now=NOW
    )
    signature = sign_message(signing_key, challenge.message)

    results = await asyncio.gather(
        *(
            verify_wallet_signature(
                wallet_address=wallet,
                nonce=challenge.nonce,
                signature=signature,
                store=store,
                now=NOW,
            )
            for _ in range(2)
        ),
        return_exceptions=True,
    )

    successes = [result for result in results if isinstance(result, WalletChallenge)]
    failures = [result for result in results if isinstance(result, HTTPException)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].status_code == 401


async def test_redis_challenge_store_sets_ttl_and_consumes_atomically():
    client = FakeRedisClient()
    store = RedisChallengeStore("redis://localhost:6379/0", client=client)

    await store.save("key", "value", 120)
    assert await store.get("key") == "value"
    assert client.expiries["key"] == 120
    assert await store.consume("key") is True
    assert await store.consume("key") is False
    assert await store.get("key") is None

    await store.close()
    assert client.closed


async def test_challenge_endpoint_issues_a_verifiable_challenge():
    store = FakeChallengeStore()
    wallet, signing_key = make_wallet()
    app.dependency_overrides[get_challenge_store] = lambda: store
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/auth/challenge", json={"wallet_address": wallet}
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["wallet_address"] == wallet
    assert body["domain"] == DOMAIN
    assert body["nonce"]
    assert wallet in body["message"]
    assert f"Nonce: {body['nonce']}" in body["message"]
    issued_at = datetime.fromisoformat(body["issued_at"])
    expires_at = datetime.fromisoformat(body["expires_at"])
    assert expires_at - issued_at == timedelta(seconds=TTL_SECONDS)
    assert challenge_key(body["nonce"]) in store.entries

    signature = sign_message(signing_key, body["message"])
    verified = await verify_wallet_signature(
        wallet_address=wallet,
        nonce=body["nonce"],
        signature=signature,
        store=store,
    )
    assert verified.wallet_address == wallet


def test_challenge_request_validates_wallet_length():
    with pytest.raises(ValueError):
        WalletChallengeRequest(wallet_address="too-short")
