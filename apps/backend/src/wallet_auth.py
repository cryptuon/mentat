"""Shared Solana wallet challenge and Ed25519 signature verification (#90)."""
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

import base58
from fastapi import HTTPException, status
from nacl.signing import VerifyKey
from redis import asyncio as aioredis

CHALLENGE_KEY_PREFIX = "wallet_challenge:"
SIGNATURE_LENGTH = 64
PUBLIC_KEY_LENGTH = 32


@dataclass(frozen=True)
class WalletChallenge:
    """A short-lived challenge message bound to one wallet."""

    wallet_address: str
    nonce: str
    domain: str
    message: str
    issued_at: datetime
    expires_at: datetime


class ChallengeStore(Protocol):
    """Key-value store with TTL and an atomic single-use consume."""

    async def save(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def get(self, key: str) -> str | None: ...

    async def consume(self, key: str) -> bool: ...


class RedisChallengeStore:
    """Redis-backed challenge store using key TTL and atomic DEL for single use."""

    def __init__(self, redis_url: str, client=None) -> None:
        self._redis_url = redis_url
        self._client = client

    def _get_client(self):
        if self._client is None:
            self._client = aioredis.from_url(
                self._redis_url, encoding="utf-8", decode_responses=True
            )
        return self._client

    async def save(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._get_client().set(key, value, ex=ttl_seconds)

    async def get(self, key: str) -> str | None:
        return await self._get_client().get(key)

    async def consume(self, key: str) -> bool:
        return bool(await self._get_client().delete(key))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def challenge_key(nonce: str) -> str:
    """Build the store key for a challenge nonce."""
    return f"{CHALLENGE_KEY_PREFIX}{nonce}"


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _auth_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _build_challenge_message(
    *,
    domain: str,
    wallet_address: str,
    nonce: str,
    issued_at: datetime,
    expires_at: datetime,
) -> str:
    return (
        f"{domain} wants you to sign in with your Solana account:\n"
        f"{wallet_address}\n\n"
        "Sign this message to authenticate with Mentat Protocol.\n\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {issued_at.isoformat()}\n"
        f"Expiration Time: {expires_at.isoformat()}"
    )


def _serialize_challenge(challenge: WalletChallenge) -> str:
    return json.dumps(
        {
            "wallet_address": challenge.wallet_address,
            "nonce": challenge.nonce,
            "domain": challenge.domain,
            "message": challenge.message,
            "issued_at": challenge.issued_at.isoformat(),
            "expires_at": challenge.expires_at.isoformat(),
        }
    )


def _deserialize_challenge(raw: str) -> WalletChallenge:
    try:
        data = json.loads(raw)
        return WalletChallenge(
            wallet_address=str(data["wallet_address"]),
            nonce=str(data["nonce"]),
            domain=str(data["domain"]),
            message=str(data["message"]),
            issued_at=datetime.fromisoformat(data["issued_at"]),
            expires_at=datetime.fromisoformat(data["expires_at"]),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise _auth_error("Malformed wallet challenge") from exc


def _decode_base58(value: str, expected_length: int, label: str) -> bytes:
    try:
        raw = base58.b58decode(value)
    except Exception as exc:
        raise _auth_error(f"Malformed {label}") from exc
    if len(raw) != expected_length:
        raise _auth_error(f"Malformed {label}")
    return raw


async def issue_wallet_challenge(
    wallet_address: str,
    *,
    store: ChallengeStore,
    domain: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> WalletChallenge:
    """Create and store a fresh single-use sign-in challenge for a wallet."""
    issued_at = _as_utc(now)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    nonce = secrets.token_urlsafe(32)
    message = _build_challenge_message(
        domain=domain,
        wallet_address=wallet_address,
        nonce=nonce,
        issued_at=issued_at,
        expires_at=expires_at,
    )
    challenge = WalletChallenge(
        wallet_address=wallet_address,
        nonce=nonce,
        domain=domain,
        message=message,
        issued_at=issued_at,
        expires_at=expires_at,
    )
    await store.save(challenge_key(nonce), _serialize_challenge(challenge), ttl_seconds)
    return challenge


async def verify_wallet_signature(
    *,
    wallet_address: str,
    nonce: str | None,
    signature: str | None,
    store: ChallengeStore,
    now: datetime | None = None,
) -> WalletChallenge:
    """Verify a base58 Ed25519 signature against the stored challenge.

    Raises an HTTP 401 for unknown, expired, wrong-wallet, replayed or
    malformed challenges/signatures. A successful verification consumes the
    nonce atomically, so a concurrent or later replay fails.
    """
    if not nonce or not signature:
        raise _auth_error("Wallet signature verification required")
    key = challenge_key(nonce)
    raw = await store.get(key)
    if raw is None:
        raise _auth_error("Wallet challenge not found or expired")
    challenge = _deserialize_challenge(raw)
    if challenge.nonce != nonce:
        raise _auth_error("Malformed wallet challenge")
    if challenge.wallet_address != wallet_address:
        raise _auth_error("Wallet address does not match challenge")
    if _as_utc(now) >= challenge.expires_at:
        raise _auth_error("Wallet challenge has expired")

    signature_bytes = _decode_base58(signature, SIGNATURE_LENGTH, "signature")
    public_key_bytes = _decode_base58(wallet_address, PUBLIC_KEY_LENGTH, "wallet address")
    try:
        VerifyKey(public_key_bytes).verify(
            challenge.message.encode("utf-8"),
            signature_bytes,
        )
    except Exception as exc:
        raise _auth_error("Invalid wallet signature") from exc

    if not await store.consume(key):
        raise _auth_error("Wallet challenge has already been used")
    return challenge
