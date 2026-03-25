"""Tests for the rate limiting middleware."""
from __future__ import annotations
import pytest
from neuroshell.ratelimit.middleware import RateLimitMiddleware, RATE_LIMITS


class MockRequest:
    def __init__(self, path: str, ip: str = "127.0.0.1"):
        self.url    = type("URL", (), {"path": path})()
        self.client = type("Client", (), {"host": ip})()


class TestRateLimitConfig:
    def test_auth_login_has_strict_limit(self):
        limit, window = RATE_LIMITS["/api/v1/auth/login"]
        assert limit <= 10
        assert window >= 60

    def test_default_limit_exists(self):
        limit, window = RATE_LIMITS["default"]
        assert limit > 0 and window > 0

    def test_register_stricter_than_default(self):
        reg_limit, _ = RATE_LIMITS["/api/v1/auth/register"]
        def_limit, _ = RATE_LIMITS["default"]
        assert reg_limit < def_limit

    def test_password_reset_has_strict_limit(self):
        key   = "/api/v1/auth/password/reset"
        limit = RATE_LIMITS[key][0]
        assert limit <= 5


class TestMiddlewareMethods:
    def test_make_key_includes_ip_and_path(self):
        mw  = RateLimitMiddleware(app=None)
        key = mw._make_key(MockRequest("/api/v1/auth/login", "10.0.0.1"))
        assert "10.0.0.1" in key
        assert "/api/v1/auth/login" in key

    def test_different_ips_different_keys(self):
        mw = RateLimitMiddleware(app=None)
        k1 = mw._make_key(MockRequest("/api/test", ip="1.1.1.1"))
        k2 = mw._make_key(MockRequest("/api/test", ip="2.2.2.2"))
        assert k1 != k2

    def test_get_limit_auth_login(self):
        mw = RateLimitMiddleware(app=None)
        limit, window = mw._get_limit("/api/v1/auth/login")
        assert limit == RATE_LIMITS["/api/v1/auth/login"][0]

    def test_get_limit_unknown_path_returns_default(self):
        mw = RateLimitMiddleware(app=None)
        limit, _ = mw._get_limit("/api/v1/some/unknown/path")
        assert limit == RATE_LIMITS["default"][0]

    def test_get_limit_process_run(self):
        mw = RateLimitMiddleware(app=None)
        limit, _ = mw._get_limit("/api/v1/process/run")
        assert limit == RATE_LIMITS["/api/v1/process/run"][0]


class TestMemoryFallback:
    def test_memory_check_allows_within_limit(self):
        from neuroshell.ratelimit.middleware import _memory_check, _memory_log
        _memory_log.clear()
        for _ in range(5):
            allowed, _ = _memory_check("test_key_123", limit=10, window=60)
            assert allowed is True

    def test_memory_check_blocks_over_limit(self):
        from neuroshell.ratelimit.middleware import _memory_check, _memory_log
        _memory_log.clear()
        for _ in range(10):
            _memory_check("test_key_over", limit=10, window=60)
        allowed, retry_after = _memory_check("test_key_over", limit=10, window=60)
        assert allowed is False
        assert retry_after > 0

    def test_memory_check_window_slides(self):
        import time
        from neuroshell.ratelimit.middleware import _memory_check, _memory_log
        _memory_log.clear()
        # Fill up
        for _ in range(3):
            _memory_check("slide_key", limit=3, window=1)
        # Should be blocked
        allowed, _ = _memory_check("slide_key", limit=3, window=1)
        assert allowed is False
        # Wait for window to slide
        time.sleep(1.1)
        allowed, _ = _memory_check("slide_key", limit=3, window=1)
        assert allowed is True
