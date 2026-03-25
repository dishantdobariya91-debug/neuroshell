"""Tests for billing service — Stripe + Razorpay + plan definitions."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch
from neuroshell.billing.service import BillingService, PLANS, CREDIT_COSTS


class TestPlanDefinitions:
    def test_all_four_plans_defined(self):
        for p in ("free", "starter", "pro", "enterprise"):
            assert p in PLANS

    def test_free_plan_zero_cost(self):
        assert PLANS["free"]["price_usd"] == 0
        assert PLANS["free"]["price_inr"] == 0

    def test_free_plan_no_microsoft(self):
        assert PLANS["free"]["microsoft_plugin"] is False

    def test_paid_plans_have_microsoft(self):
        for p in ("starter", "pro", "enterprise"):
            assert PLANS[p]["microsoft_plugin"] is True

    def test_paid_plans_have_inr_price(self):
        for p in ("starter", "pro"):
            assert PLANS[p]["price_inr"] > 0

    def test_enterprise_unlimited(self):
        assert PLANS["enterprise"]["monthly_executions"] == -1

    def test_plans_have_features_list(self):
        for name, plan in PLANS.items():
            assert isinstance(plan.get("features"), list) and len(plan["features"]) > 0

    def test_starter_cheaper_than_pro(self):
        assert PLANS["starter"]["price_usd"] < PLANS["pro"]["price_usd"]

    def test_stripe_price_id_present_for_paid_plans(self):
        for p in ("starter", "pro"):
            assert "stripe_price_id" in PLANS[p]

    def test_razorpay_plan_id_present_for_paid_plans(self):
        for p in ("starter", "pro"):
            assert "razorpay_plan_id" in PLANS[p]


class TestCreditCosts:
    def test_all_costs_positive(self):
        assert all(v > 0 for v in CREDIT_COSTS.values())

    def test_ms_operations_cost_more(self):
        assert CREDIT_COSTS["ms_email"] > CREDIT_COSTS["execution"]

    def test_ai_parse_costs_more(self):
        assert CREDIT_COSTS["ai_parse"] > CREDIT_COSTS["execution"]


class TestUpgradePlan:
    @pytest.mark.asyncio
    async def test_upgrade_valid_plan_succeeds(self):
        svc = BillingService()
        with patch.object(svc, '_update_subscription', new_callable=AsyncMock):
            result = await svc.upgrade_plan("user1", "pro")
        assert result["success"] is True
        assert result["plan"] == "pro"

    @pytest.mark.asyncio
    async def test_upgrade_includes_features(self):
        svc = BillingService()
        with patch.object(svc, '_update_subscription', new_callable=AsyncMock):
            result = await svc.upgrade_plan("user1", "starter")
        assert isinstance(result.get("features"), list) and len(result["features"]) > 0

    @pytest.mark.asyncio
    async def test_upgrade_invalid_plan_raises(self):
        with pytest.raises(ValueError, match="Unknown plan"):
            await BillingService().upgrade_plan("user1", "platinum_ultra")


class TestQuotaCheck:
    @pytest.mark.asyncio
    async def test_quota_ok_without_db(self):
        assert await BillingService().check_quota("any") is True

    @pytest.mark.asyncio
    async def test_usage_summary_returns_dict(self):
        summary = await BillingService().get_usage_summary("new_user")
        assert isinstance(summary, dict) and "plan" in summary


class TestStripeWebhook:
    @pytest.mark.asyncio
    async def test_unknown_event_does_not_raise(self):
        await BillingService().handle_stripe_webhook("unknown.event", {})

    @pytest.mark.asyncio
    async def test_checkout_completed_handled(self):
        svc = BillingService()
        with patch.object(svc, '_update_subscription', new_callable=AsyncMock):
            await svc.handle_stripe_webhook(
                "checkout.session.completed",
                {"metadata": {"user_id": "u1", "plan": "starter"}, "customer": "cus_test"}
            )


class TestRazorpayWebhook:
    @pytest.mark.asyncio
    async def test_subscription_activated_handled(self):
        svc = BillingService()
        with patch.object(svc, '_update_subscription', new_callable=AsyncMock):
            await svc.handle_razorpay_webhook(
                "subscription.activated",
                {"subscription": {"id": "sub_xyz", "notes": {"user_id": "u1", "plan": "pro"}}}
            )

    @pytest.mark.asyncio
    async def test_unknown_event_does_not_raise(self):
        await BillingService().handle_razorpay_webhook("unknown.event", {})
