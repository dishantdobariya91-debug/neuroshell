"""Tests for token service expiry handling."""

from __future__ import annotations

import time
import pytest
from neuroshell.services.token_service import TokenService
from neuroshell.core.errors import AuthError, TokenExpiredError


class TestCreatePair:
    def test_creates_both_tokens(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        assert "access_token" in pair
        assert "refresh_token" in pair
        assert pair["token_type"] == "bearer"

    def test_access_token_is_jwt(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        parts = pair["access_token"].split(".")
        assert len(parts) == 3  # header.payload.signature


class TestValidateAccessToken:
    def test_valid_access_token_returns_payload(self):
        pair = TokenService.create_pair("user1", "test@test.com")
        payload = TokenService.validate_access_token(pair["access_token"])
        assert payload["sub"] == "user1"
        assert payload["email"] == "test@test.com"

    def test_refresh_token_rejected_as_access(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        with pytest.raises(AuthError, match="Not an access token"):
            TokenService.validate_access_token(pair["refresh_token"])

    def test_garbage_token_raises(self):
        with pytest.raises(AuthError):
            TokenService.validate_access_token("not.a.jwt")


class TestValidateRefreshToken:
    def test_valid_refresh_token_accepted(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        payload = TokenService.validate_refresh_token(pair["refresh_token"])
        assert payload["sub"] == "user1"

    def test_access_token_rejected_as_refresh(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        with pytest.raises(AuthError, match="Not a refresh token"):
            TokenService.validate_refresh_token(pair["access_token"])


class TestExpiry:
    def test_is_expired_false_for_fresh_token(self):
        pair = TokenService.create_pair("user1", "a@b.com")
        assert TokenService.is_expired(pair["access_token"]) is False

    def test_is_expired_true_for_garbage(self):
        assert TokenService.is_expired("not.a.valid.token") is True

    def test_get_expiry_returns_datetime(self):
        from datetime import datetime
        pair   = TokenService.create_pair("user1", "a@b.com")
        expiry = TokenService.get_expiry(pair["access_token"])
        assert isinstance(expiry, datetime)
        assert expiry > datetime.now(expiry.tzinfo)

    def test_get_expiry_none_for_invalid(self):
        assert TokenService.get_expiry("bad.token") is None


class TestHashToken:
    def test_hash_is_64_chars(self):
        h = TokenService.hash_token("some_jwt")
        assert len(h) == 64

    def test_hash_is_deterministic(self):
        h1 = TokenService.hash_token("tok")
        h2 = TokenService.hash_token("tok")
        assert h1 == h2

    def test_different_tokens_different_hashes(self):
        assert TokenService.hash_token("tok1") != TokenService.hash_token("tok2")
