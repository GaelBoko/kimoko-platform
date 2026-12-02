"""Access-token validation (SECURITY_MODEL.md §4.3, SEC-01, H-26): keys generated in the test,
key set served by an in-memory transport, time frozen through core.clock."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import (
    JwksUnavailableError,
    TokenSettings,
    TokenVerifier,
    bearer_token,
    has_second_factor,
)

ISSUER = "https://auth.kimoko.localhost/realms/kimoko"
AUDIENCE = "kimoko-api"
JWKS_URL = "http://keycloak:8080/realms/kimoko/protocol/openid-connect/certs"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
RSA_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EC_KEY = ec.generate_private_key(ec.SECP256R1())


def _jwk(private_key: Any, kid: str, alg: str, **extra: str) -> dict[str, Any]:
    algorithm = RSAAlgorithm if alg.startswith("RS") else ECAlgorithm
    jwk = algorithm.to_jwk(private_key.public_key(), as_dict=True)
    return {**jwk, "kid": kid, "alg": alg, "use": "sig", **extra}


class FakeKeycloak:
    """Serves a mutable key set and counts the requests."""

    def __init__(self) -> None:
        self.keys = [_jwk(RSA_KEY, "rsa-1", "RS256"), _jwk(EC_KEY, "ec-1", "ES256")]
        self.requests = 0
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == JWKS_URL
        self.requests += 1
        if self.down:
            return httpx.Response(503)
        return httpx.Response(200, json={"keys": self.keys})


@pytest.fixture
def frozen() -> Iterator[clock.FrozenClock]:
    with clock.use_clock(clock.FrozenClock(NOW)) as frozen:
        assert isinstance(frozen, clock.FrozenClock)
        yield frozen


@pytest.fixture
def keycloak() -> FakeKeycloak:
    return FakeKeycloak()


@pytest.fixture
def verifier(keycloak: FakeKeycloak) -> TokenVerifier:
    http = httpx.AsyncClient(transport=httpx.MockTransport(keycloak.handler))
    settings = TokenSettings(
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url=JWKS_URL,
        jwks_cache_seconds=300,
        mfa_acr_values=frozenset({"mfa"}),
    )
    return TokenVerifier(settings, http)


def _token(key: Any = RSA_KEY, kid: str = "rsa-1", alg: str = "RS256", **overrides: Any) -> str:
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": [AUDIENCE, "account"],
        "sub": "f3b1c2d4-subject",
        "exp": int((NOW + timedelta(minutes=5)).timestamp()),
        "iat": int(NOW.timestamp()),
        "email": "auteur@example.org",
        "name": "Auteur Fictif",
        "locale": "fr",
        "acr": "1",
    }
    claims.update(overrides)
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


async def _rejected(verifier: TokenVerifier, token: str) -> None:
    with pytest.raises(KimokoError) as excinfo:
        await verifier.verify(token)
    assert excinfo.value.code is ErrorCode.UNAUTHENTICATED


async def test_valid_rs256_and_es256_tokens(frozen, verifier: TokenVerifier):
    token = await verifier.verify(_token())
    assert token.subject == "f3b1c2d4-subject"
    assert (token.email, token.display_name, token.locale) == (
        "auteur@example.org",
        "Auteur Fictif",
        "fr",
    )
    assert token.mfa is False
    assert (await verifier.verify(_token(EC_KEY, "ec-1", "ES256"))).subject == "f3b1c2d4-subject"


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://evil.example.org/realms/kimoko"},
        {"aud": "another-client"},
        {"sub": None},
        {"sub": ""},
        {"exp": None},
        {"exp": int((NOW - timedelta(seconds=31)).timestamp())},
        {"nbf": int((NOW + timedelta(seconds=31)).timestamp())},
    ],
    ids=["issuer", "audience", "no-subject", "empty-subject", "no-exp", "expired", "nbf"],
)
async def test_claims_are_checked(frozen, verifier: TokenVerifier, overrides: dict[str, Any]):
    await _rejected(verifier, _token(**overrides))


async def test_clock_skew_of_thirty_seconds(frozen, verifier: TokenVerifier):
    await verifier.verify(_token(exp=int((NOW - timedelta(seconds=29)).timestamp())))
    await verifier.verify(_token(nbf=int((NOW + timedelta(seconds=29)).timestamp())))


async def test_signature_algorithm_and_key_are_checked(frozen, verifier: TokenVerifier):
    await _rejected(verifier, _token(RSA_OTHER))  # signed by a key outside the set
    await _rejected(verifier, "not-a-jwt")
    # `none`, HMAC with the public key as secret, alg/key mismatch.
    unsigned = jwt.encode({"sub": "x"}, None, algorithm="none", headers={"kid": "rsa-1"})
    await _rejected(verifier, unsigned)
    public_modulus = _jwk(RSA_KEY, "rsa-1", "RS256")["n"]  # public value used as HMAC secret
    await _rejected(verifier, _token(public_modulus, "rsa-1", "HS256"))
    await _rejected(verifier, _token(EC_KEY, "rsa-1", "ES256"))
    await _rejected(verifier, _token(RSA_KEY, "", "RS256"))


async def test_encryption_and_foreign_keys_are_ignored(frozen, keycloak: FakeKeycloak):
    keycloak.keys = [
        _jwk(RSA_KEY, "enc-1", "RSA-OAEP", use="enc"),
        _jwk(RSA_KEY, "rs512", "RS512"),
        _jwk(RSA_KEY, "rsa-1", "RS256"),
    ]
    http = httpx.AsyncClient(transport=httpx.MockTransport(keycloak.handler))
    settings = TokenSettings(ISSUER, AUDIENCE, JWKS_URL, 300, frozenset({"mfa"}))
    verifier = TokenVerifier(settings, http)
    await verifier.verify(_token())
    await _rejected(verifier, _token(RSA_KEY, "enc-1", "RS256"))


async def test_key_rotation_reloads_once(frozen, keycloak: FakeKeycloak, verifier: TokenVerifier):
    await verifier.verify(_token())
    assert keycloak.requests == 1
    # Keycloak rotates: the new kid is unknown to the cache, one reload finds it.
    keycloak.keys.append(_jwk(RSA_OTHER, "rsa-2", "RS256"))
    frozen.advance(timedelta(seconds=31))
    await verifier.verify(_token(RSA_OTHER, "rsa-2"))
    assert keycloak.requests == 2
    # Random kids do not hammer Keycloak: no reload within the minimum interval.
    for kid in ("x1", "x2", "x3"):
        await _rejected(verifier, _token(RSA_OTHER, kid))
    assert keycloak.requests == 2


async def test_cache_expiry_and_outage(frozen, keycloak: FakeKeycloak, verifier: TokenVerifier):
    long_lived = _token(exp=int((NOW + timedelta(hours=1)).timestamp()))
    await verifier.verify(long_lived)
    frozen.advance(timedelta(seconds=301))
    keycloak.down = True
    # Stale keys keep serving during an outage rather than failing every request.
    await verifier.verify(long_lived)
    assert keycloak.requests == 2
    # No new attempt before the minimum interval, then one.
    await verifier.verify(long_lived)
    assert keycloak.requests == 2
    frozen.advance(timedelta(seconds=30))
    await verifier.verify(long_lived)
    assert keycloak.requests == 3
    with pytest.raises(JwksUnavailableError):
        await verifier.ensure_keys()


async def test_no_key_at_all_is_service_unavailable(
    frozen, keycloak: FakeKeycloak, verifier: TokenVerifier
):
    keycloak.down = True
    with pytest.raises(KimokoError) as excinfo:
        await verifier.verify(_token())
    assert excinfo.value.code is ErrorCode.SERVICE_UNAVAILABLE


@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        ({"acr": "mfa"}, True),
        ({"acr": "1"}, False),
        ({"acr": "0", "amr": ["pwd"]}, False),
        ({"amr": ["pwd", "otp"]}, True),
        ({"amr": ["hwk"]}, True),
        ({"amr": "otp"}, False),  # amr is a list (RFC 8176)
        ({}, False),
    ],
)
def test_second_factor(claims: dict[str, Any], expected: bool):
    assert has_second_factor(claims, frozenset({"mfa"})) is expected


async def test_mfa_flag_from_token(frozen, verifier: TokenVerifier):
    assert (await verifier.verify(_token(acr="mfa"))).mfa is True
    assert (await verifier.verify(_token(amr=["pwd", "otp"]))).mfa is True


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer ", "Token abc"])
def test_bearer_header_is_required(header: str | None):
    with pytest.raises(KimokoError) as excinfo:
        bearer_token(header)
    assert excinfo.value.code is ErrorCode.UNAUTHENTICATED


def test_bearer_token_is_extracted():
    assert bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"
    assert bearer_token("bearer abc") == "abc"
