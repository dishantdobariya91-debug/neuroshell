"""Tests for billing service — plan enforcement, metering, usage."""

from __future__ import annotations
import pytest
from neuroshell.billing.service import BillingService, PLANS, CREDIT_COSTS


@pytest.fixture
def svc():
    return BillingService()


class TestPlans:
    def test_all_plans_defined(self):
        for plan in ("free", "starter", "pro", "enterprise"):
            assert plan in PLANS

    def test_free_plan_has_no_microsoft(self):
        assert PLANS["free"]["microsoft_plugin"] is False

    def test_paid_plans_have_microsoft(self):
        for plan in ("starter", "pro", "enterprise"):
            assert PLANS[plan]["microsoft_plugin"] is True

    def test_enterprise_has_unlimited_executions(self):
        assert PLANS["enterprise"]["monthly_executions"] == -1

    def test_free_plan_price_is_zero(self):
        assert PLANS["free"]["price_usd"] == 0

    def test_credit_costs_defined(self):
        for key in ("execution", "ai_parse", "api_call"):
            assert key in CREDIT_COSTS
            assert CREDIT_COSTS[key] > 0


class TestQuotaCheck:
    @pytest.mark.asyncio
    async def test_quota_ok_when_no_db(self, svc):
        """Without DB, quota check fails open (returns True)."""
        result = await svc.check_quota("any_user")
        assert result is True

    @pytest.mark.asyncio
    async def test_feature_allowed_fails_open(self, svc):
        """Without DB, feature checks fail open."""
        result = await svc.feature_allowed("any_user", "microsoft_plugin")
        assert result is True


class TestUsageSummary:
    @pytest.mark.asyncio
    async def test_summary_returns_dict(self, svc):
        summary = await svc.get_usage_summary("new_user")
        assert isinstance(summary, dict)

    @pytest.mark.asyncio
    async def test_summary_has_required_keys(self, svc):
        summary = await svc.get_usage_summary("new_user")
        # Should have at least plan key (others may vary based on DB availability)
        assert "plan" in summary

    @pytest.mark.asyncio
    async def test_upgrade_unknown_plan_raises(self, svc):
        with pytest.raises(ValueError, match="Unknown plan"):
            await svc.upgrade_plan("user1", "diamond_ultra")


class TestStripeWebhooks:
    @pytest.mark.asyncio
    async def test_unknown_event_does_not_raise(self, svc):
        """Unknown Stripe events should be ignored gracefully."""
        await svc.handle_stripe_webhook("unknown.event.type", {})

    @pytest.mark.asyncio
    async def test_payment_failed_does_not_raise(self, svc):
        await svc.handle_stripe_webhook("invoice.payment_failed", {"customer": "cus_test"})


class TestCreditCosts:
    def test_ms_email_costs_more_than_execution(self):
        assert CREDIT_COSTS["ms_email"] > CREDIT_COSTS["execution"]

    def test_all_costs_positive(self):
        assert all(v > 0 for v in CREDIT_COSTS.values())
