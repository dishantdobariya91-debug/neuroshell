"""Tests for billing service."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from neuroshell.billing.service import BillingService, PLANS


class TestPlans:
    def test_all_required_plans_exist(self):
        for plan in ["free", "starter", "pro", "enterprise"]:
            assert plan in PLANS

    def test_free_plan_has_limits(self):
        free = PLANS["free"]
        assert free["monthly_executions"] > 0
        assert free["api_access"] is False
        assert free["microsoft_plugin"] is False

    def test_paid_plans_have_more_executions(self):
        assert PLANS["starter"]["monthly_executions"] > PLANS["free"]["monthly_executions"]
        assert PLANS["pro"]["monthly_executions"] > PLANS["starter"]["monthly_executions"]

    def test_enterprise_is_unlimited(self):
        assert PLANS["enterprise"]["monthly_executions"] == -1

    def test_all_plans_have_required_fields(self):
        required = ["display_name","monthly_executions","monthly_credits",
                    "ai_parse","microsoft_plugin","api_access","price_usd"]
        for name, plan in PLANS.items():
            for field in required:
                assert field in plan, f"Plan '{name}' missing field '{field}'"


class TestQuotaCheck:
    @pytest.mark.asyncio
    async def test_quota_allowed_within_limit(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free", "executions_this_month": 50}):
            result = await svc.check_quota("user1")
        assert result is True  # 50 < 100 (free limit)

    @pytest.mark.asyncio
    async def test_quota_blocked_at_limit(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free", "executions_this_month": 100}):
            result = await svc.check_quota("user1")
        assert result is False

    @pytest.mark.asyncio
    async def test_enterprise_never_blocked(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "enterprise", "executions_this_month": 999999}):
            result = await svc.check_quota("user1")
        assert result is True

    @pytest.mark.asyncio
    async def test_db_error_fails_open(self):
        """On DB error, quota check should fail open (allow execution)."""
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          side_effect=Exception("DB down")):
            result = await svc.check_quota("user1")
        assert result is True


class TestFeatureGating:
    @pytest.mark.asyncio
    async def test_microsoft_blocked_on_free(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free"}):
            result = await svc.feature_allowed("user1", "microsoft_plugin")
        assert result is False

    @pytest.mark.asyncio
    async def test_microsoft_allowed_on_starter(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "starter"}):
            result = await svc.feature_allowed("user1", "microsoft_plugin")
        assert result is True

    @pytest.mark.asyncio
    async def test_api_access_blocked_on_free(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free"}):
            result = await svc.feature_allowed("user1", "api_access")
        assert result is False


class TestUsageSummary:
    @pytest.mark.asyncio
    async def test_usage_summary_contains_required_fields(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free", "executions_this_month": 10,
                                        "credits": 90, "status": "active"}):
            summary = await svc.get_usage_summary("user1")
        for field in ["plan","display_name","executions_used","executions_limit",
                      "credits_remaining","microsoft_enabled","api_access"]:
            assert field in summary, f"Missing field: {field}"

    @pytest.mark.asyncio
    async def test_percent_used_calculated_correctly(self):
        svc = BillingService()
        with patch.object(svc, "_get_subscription", new_callable=AsyncMock,
                          return_value={"plan": "free", "executions_this_month": 50,
                                        "credits": 50, "status": "active"}):
            summary = await svc.get_usage_summary("user1")
        assert summary["percent_used"] == 50.0


class TestStripeWebhook:
    @pytest.mark.asyncio
    async def test_webhook_subscription_updated(self):
        svc = BillingService()
        with patch.object(svc, "_update_subscription_by_stripe_id", new_callable=AsyncMock):
            await svc.handle_stripe_webhook(
                "customer.subscription.updated",
                {"customer": "cus_123", "items": {"data": [{"plan": {"nickname": "Pro"}}]}}
            )

    @pytest.mark.asyncio
    async def test_webhook_subscription_cancelled(self):
        svc = BillingService()
        with patch.object(svc, "_downgrade_by_stripe_id", new_callable=AsyncMock):
            await svc.handle_stripe_webhook(
                "customer.subscription.deleted",
                {"customer": "cus_123"}
            )

    @pytest.mark.asyncio
    async def test_unknown_webhook_event_is_safe(self):
        svc = BillingService()
        # Should not raise
        await svc.handle_stripe_webhook("unknown.event.type", {})
