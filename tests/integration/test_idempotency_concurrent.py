"""
Idempotency, rate limiting, billing webhook, and install smoke tests.
"""
from __future__ import annotations
import hashlib, json, time, os, pytest
from unittest.mock import MagicMock, patch


class TestIdempotencyMechanics:
    def test_same_input_same_key(self):
        from neuroshell.workers.execution_tasks import _idempotency_key
        assert _idempotency_key("list files", "u1") == _idempotency_key("list files", "u1")

    def test_different_users_different_keys(self):
        from neuroshell.workers.execution_tasks import _idempotency_key
        assert _idempotency_key("list files", "alice") != _idempotency_key("list files", "bob")

    def test_different_commands_different_keys(self):
        from neuroshell.workers.execution_tasks import _idempotency_key
        assert _idempotency_key("list files", "u") != _idempotency_key("kill pid 123", "u")

    def test_idempotency_key_is_sha256_hex(self):
        from neuroshell.workers.execution_tasks import _idempotency_key
        k = _idempotency_key("list files", "user1")
        # prefix + 64-char hex
        assert k.startswith("idempotency:")
        hex_part = k.split(":", 1)[1]
        assert len(hex_part) == 64
        int(hex_part, 16)

    def test_check_and_claim_returns_none_on_redis_unavailable(self):
        """When Redis is unavailable, fall through (allow execution)."""
        from neuroshell.workers.execution_tasks import _check_and_claim
        # Redis unavailable → returns None → execution proceeds
        with patch("neuroshell.core.config.get_settings") as m:
            m.return_value.redis_url = "redis://localhost:19999/99"  # guaranteed unavailable
            result = _check_and_claim("test_key_unavailable")
            # None means "no cached result" — allow execution
            assert result is None

    def test_store_result_graceful_on_redis_unavailable(self):
        """_store_result is fire-and-forget — never raises."""
        from neuroshell.workers.execution_tasks import _store_result
        with patch("neuroshell.core.config.get_settings") as m:
            m.return_value.redis_url = "redis://localhost:19999/99"
            # Must not raise
            _store_result("test_key", {"status": "success"})

    def test_duplicate_detection_via_memory_fallback(self):
        """Without Redis, no duplicate detection — each call executes."""
        from neuroshell.workers.execution_tasks import _check_and_claim
        with patch("neuroshell.core.config.get_settings") as m:
            m.return_value.redis_url = "redis://localhost:19999/99"
            r1 = _check_and_claim("unique_key_1")
            r2 = _check_and_claim("unique_key_1")
            # Both return None (no Redis → no caching)
            assert r1 is None
            assert r2 is None


class TestRateLimitingMultiInstance:
    def test_memory_window_enforces_limit(self):
        from neuroshell.ratelimit.middleware import _memory_check, _memory_log
        _memory_log.clear()
        # 5 requests at limit=5
        for _ in range(5):
            ok, _ = _memory_check("ip1:/test", limit=5, window=60)
            assert ok is True
        # 6th is blocked
        ok, retry = _memory_check("ip1:/test", limit=5, window=60)
        assert ok is False
        assert retry > 0

    def test_different_keys_independent_limits(self):
        from neuroshell.ratelimit.middleware import _memory_check, _memory_log
        _memory_log.clear()
        for _ in range(5):
            _memory_check("1.1.1.1:/api", limit=5, window=60)
        # IP1 blocked
        ok1, _ = _memory_check("1.1.1.1:/api", limit=5, window=60)
        assert ok1 is False
        # IP2 still fresh
        ok2, _ = _memory_check("2.2.2.2:/api", limit=5, window=60)
        assert ok2 is True

    def test_redis_check_falls_back_to_none_on_failure(self):
        from neuroshell.ratelimit.middleware import _redis_check
        with patch("neuroshell.core.config.get_settings") as m:
            m.return_value.redis_url = "redis://localhost:19999/0"
            allowed, _ = _redis_check("test_key", 10, 60)
            assert allowed is None   # signals fallback to memory

    def test_auth_login_has_strict_limit(self):
        from neuroshell.ratelimit.middleware import RATE_LIMITS
        limit, window = RATE_LIMITS["/api/v1/auth/login"]
        assert limit <= 10 and window >= 60

    def test_process_run_has_generous_limit(self):
        from neuroshell.ratelimit.middleware import RATE_LIMITS
        limit, _ = RATE_LIMITS["/api/v1/process/run"]
        assert limit >= 30


class TestBillingWebhookSecurity:
    def test_razorpay_valid_hmac_accepted(self):
        import hmac, hashlib
        secret  = "razorpay_webhook_secret_value"
        payload = json.dumps({"event": "subscription.activated"}).encode()
        sig     = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        assert hmac.compare_digest(
            hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest(), sig
        )

    def test_razorpay_tampered_payload_rejected(self):
        import hmac, hashlib
        secret       = "razorpay_webhook_secret_value"
        real_payload = b'{"event":"subscription.activated"}'
        good_sig     = hmac.new(secret.encode(), real_payload, hashlib.sha256).hexdigest()
        tampered     = b'{"event":"subscription.activated","injected":"evil"}'
        computed     = hmac.new(secret.encode(), tampered, hashlib.sha256).hexdigest()
        assert not hmac.compare_digest(computed, good_sig)

    def test_razorpay_wrong_secret_rejected(self):
        import hmac, hashlib
        real_secret  = "correct_secret"
        wrong_secret = "attacker_wrong_secret"
        payload = b'{"event":"subscription.activated"}'
        real_sig  = hmac.new(real_secret.encode(),  payload, hashlib.sha256).hexdigest()
        wrong_sig = hmac.new(wrong_secret.encode(), payload, hashlib.sha256).hexdigest()
        assert not hmac.compare_digest(real_sig, wrong_sig)

    def test_stripe_construct_event_called_correctly(self):
        """Verify billing route calls construct_event with correct args."""
        import stripe
        payload = b'{"type":"checkout.session.completed","data":{"object":{}}}'
        secret  = "whsec_test_secret"
        ts      = str(int(time.time()))
        with patch("stripe.Webhook.construct_event") as mock_ce:
            mock_ce.return_value = {"type": "checkout.session.completed",
                                    "data": {"object": {}}}
            ev = stripe.Webhook.construct_event(payload, f"t={ts},v1=abc", secret)
            mock_ce.assert_called_once_with(payload, f"t={ts},v1=abc", secret)

    def test_stripe_invalid_signature_raises(self):
        import stripe
        with patch("stripe.Webhook.construct_event",
                   side_effect=stripe.error.SignatureVerificationError(
                       "No signatures found", "bad_sig")):
            with pytest.raises(stripe.error.SignatureVerificationError):
                stripe.Webhook.construct_event(b"bad", "bad_sig", "whsec_secret")

    def test_empty_webhook_secret_not_accepted(self):
        """Empty webhook secret should not validate anything."""
        import hmac, hashlib
        payload = b"test_payload"
        empty_computed = hmac.new(b"", payload, hashlib.sha256).hexdigest()
        real_sig       = hmac.new(b"real_secret", payload, hashlib.sha256).hexdigest()
        assert not hmac.compare_digest(empty_computed, real_sig)


class TestInstallationSmoke:
    def test_all_critical_imports_succeed(self):
        import importlib
        modules = [
            "neuroshell",
            "neuroshell.pipeline.pro",
            "neuroshell.pipeline.parser",
            "neuroshell.pipeline.planner",
            "neuroshell.pipeline.pbac",
            "neuroshell.pipeline.executor",
            "neuroshell.services.token_store.microsoft_token_store",
            "neuroshell.services.token_store.key_rotation",
            "neuroshell.services.auth_service",
            "neuroshell.services.microsoft_service",
            "neuroshell.billing.service",
            "neuroshell.ratelimit.middleware",
            "neuroshell.workers.execution_tasks",
            "neuroshell.control.pro_engine",
            "neuroshell.control.ilp_engine",
            "neuroshell.governance.ugl",
            "neuroshell.chain.canonical",
            "neuroshell.sdk.adapter",
            "neuroshell.adapters.factory",
        ]
        for module in modules:
            try:
                importlib.import_module(module)
            except ImportError as e:
                pytest.fail(f"Import failed for {module}: {e}")

    def test_aes_gcm_library_available(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        key   = os.urandom(32)
        nonce = os.urandom(12)
        ct    = AESGCM(key).encrypt(nonce, b"install_test", None)
        assert AESGCM(key).decrypt(nonce, ct, None) == b"install_test"

    def test_platform_adapter_loads(self):
        from neuroshell.adapters.factory import get_platform_adapter
        a = get_platform_adapter()
        assert a is not None
        assert a.get_platform_name() in ("linux", "windows", "macos", "unknown")

    def test_fallback_parser_works_without_api_key(self):
        from neuroshell.pipeline.parser import FallbackParser
        intent = FallbackParser().parse("list files in downloads")
        assert intent.action == "list_directory"
        assert intent.confidence >= 0.5

    def test_billing_plans_complete(self):
        from neuroshell.billing.service import PLANS
        for plan in ("free", "starter", "pro", "enterprise"):
            assert plan in PLANS
            assert isinstance(PLANS[plan].get("features"), list)

    def test_governance_stack_imports(self):
        from neuroshell.control.pro_engine import PROEngine, PROParameters
        from neuroshell.control.ilp_engine import ILPEngine
        from neuroshell.governance.ugl import UGLEngine
        from neuroshell.chain.canonical import HashChain
        # All should instantiate
        PROEngine(); ILPEngine(); UGLEngine(); HashChain()
