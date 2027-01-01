from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest

from kimoko.core import clock
from kimoko.core.security.action_tokens import (
    ActionPurpose,
    ActionTokens,
    InvalidActionTokenError,
)

KEY_A = b"a" * 32
KEY_B = b"b" * 32
T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
ORG = UUID("0193a1b2-0000-7000-8000-000000000001")
USER = UUID("0193a1b2-0000-7000-8000-000000000002")
DATA = {"page_id": "p1", "draft_hash": "d" * 64}
TTL = timedelta(minutes=15)


def _issue(tokens: ActionTokens) -> str:
    token, _ = tokens.issue(
        ActionPurpose.ARCHIVE, organization_id=ORG, user_id=USER, data=DATA, ttl=TTL
    )
    return token


def _verify(tokens: ActionTokens, token: str, **kw: UUID) -> object:
    args = {"organization_id": ORG, "user_id": USER, **kw}
    return tokens.verify(token, ActionPurpose.ARCHIVE, **args)


def test_round_trip_returns_what_was_bound():
    tokens = ActionTokens([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        token, expires = tokens.issue(
            ActionPurpose.ARCHIVE, organization_id=ORG, user_id=USER, data=DATA, ttl=TTL
        )
        claims = tokens.verify(token, ActionPurpose.ARCHIVE, organization_id=ORG, user_id=USER)
    assert expires == T0 + TTL
    assert claims.data == DATA
    assert claims.expires_at == T0 + TTL
    assert claims.issued_at == T0


def test_expired_token_is_refused():
    tokens = ActionTokens([KEY_A])
    frozen = clock.FrozenClock(T0)
    with clock.use_clock(frozen):
        token = _issue(tokens)
        frozen.advance(TTL + timedelta(seconds=1))
        with pytest.raises(InvalidActionTokenError):
            _verify(tokens, token)


def test_still_valid_at_the_last_second():
    tokens = ActionTokens([KEY_A])
    frozen = clock.FrozenClock(T0)
    with clock.use_clock(frozen):
        token = _issue(tokens)
        frozen.advance(TTL)
        _verify(tokens, token)


def test_other_user_or_organisation_is_refused():
    tokens = ActionTokens([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        token = _issue(tokens)
        with pytest.raises(InvalidActionTokenError):
            _verify(tokens, token, user_id=ORG)
        with pytest.raises(InvalidActionTokenError):
            _verify(tokens, token, organization_id=USER)


def test_rotation_accepts_the_previous_key_only_when_still_listed():
    with clock.use_clock(clock.FrozenClock(T0)):
        old = _issue(ActionTokens([KEY_A]))
        _verify(ActionTokens([KEY_B, KEY_A]), old)
        with pytest.raises(InvalidActionTokenError):
            _verify(ActionTokens([KEY_B]), old)


def test_tampered_or_garbage_token_is_refused():
    tokens = ActionTokens([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        token = _issue(tokens)
        head, body, signature = token.split(".")
        for bad in ("garbage", "", f"{head}.{body}.{signature[:-2]}AA", f"{head}.{body}."):
            with pytest.raises(InvalidActionTokenError):
                _verify(tokens, bad)


def test_unsigned_and_other_algorithm_tokens_are_refused():
    tokens = ActionTokens([KEY_A])
    claims = {"iss": "kimoko-action", "purpose": "archive", "org": str(ORG), "uid": str(USER),
              "iat": int(T0.timestamp()), "exp": int(T0.timestamp()) + 600}  # fmt: skip
    with clock.use_clock(clock.FrozenClock(T0)):
        for forged in (
            jwt.encode(claims, None, algorithm="none"),
            jwt.encode(claims, KEY_A * 2, algorithm="HS512"),
            jwt.encode(claims, KEY_A, algorithm="HS256"),  # no `kid`
        ):
            with pytest.raises(InvalidActionTokenError):
                _verify(tokens, forged)


def test_other_purpose_is_refused():
    tokens = ActionTokens([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        token = _issue(tokens)
        claims = jwt.decode(token, options={"verify_signature": False})
        assert claims["purpose"] == "archive"
        forged = jwt.encode(
            {**claims, "purpose": "withdraw"},
            KEY_A,
            algorithm="HS256",
            headers=jwt.get_unverified_header(token),
        )
        with pytest.raises(InvalidActionTokenError):
            _verify(tokens, forged)


def test_token_holds_identifiers_only():
    tokens = ActionTokens([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        claims = jwt.decode(_issue(tokens), options={"verify_signature": False})
    assert set(claims) == {"iss", "purpose", "org", "uid", "iat", "exp", *DATA}


def test_reserved_names_and_weak_keys_are_refused():
    with pytest.raises(ValueError, match="at least 32"):
        ActionTokens([b"short"])
    with pytest.raises(ValueError, match="At least one"):
        ActionTokens([])
    with pytest.raises(ValueError, match="invalid action token data"):
        ActionTokens([KEY_A]).issue(
            ActionPurpose.ARCHIVE,
            organization_id=ORG,
            user_id=USER,
            data={"uid": "x"},
            ttl=TTL,
        )


def test_the_subject_is_read_before_the_signature_and_never_from_a_malformed_token():
    assert ActionTokens.subject(_issue(ActionTokens([KEY_A]))) == (ORG, USER)
    for token in ("", "a.b.c", jwt.encode({"org": "x"}, KEY_A, algorithm="HS256")):
        with pytest.raises(InvalidActionTokenError):
            ActionTokens.subject(token)
