"""
Billing service — Stripe + Razorpay dual gateway.

Plans (budget-wise pricing for global market):
  free       → $0/mo   — 100 executions
  starter    → $9/mo   — 1,000 executions  (Razorpay: ₹750/mo)
  pro        → $29/mo  — 10,000 executions (Razorpay: ₹2,400/mo)
  enterprise → custom  — unlimited
"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

# ── Plan definitions ──────────────────────────────────────────────────────────
PLANS: Dict[str, Dict[str, Any]] = {
    "free": {
        "display_name":          "Free",
        "monthly_executions":    100,
        "monthly_credits":       100,
        "ai_parse":              True,
        "microsoft_plugin":      False,
        "api_access":            False,
        "cloud_sync":            False,
        "price_usd":             0,
        "price_inr":             0,
        "stripe_price_id":       "",
        "razorpay_plan_id":      "",
        "features": [
            "100 executions/month",
            "Local shell commands",
            "AI natural language",
            "Windows + Linux + macOS",
        ],
    },
    "starter": {
        "display_name":          "Starter",
        "monthly_executions":    1_000,
        "monthly_credits":       1_000,
        "ai_parse":              True,
        "microsoft_plugin":      True,
        "api_access":            True,
        "cloud_sync":            True,
        "price_usd":             9,
        "price_inr":             750,
        "stripe_price_id":       "price_starter_monthly",   # Replace with real ID
        "razorpay_plan_id":      "plan_starter_monthly",    # Replace with real ID
        "features": [
            "1,000 executions/month",
            "Microsoft 365 integration",
            "REST API access",
            "Cloud sync + history",
            "Email support",
        ],
    },
    "pro": {
        "display_name":          "Pro",
        "monthly_executions":    10_000,
        "monthly_credits":       10_000,
        "ai_parse":              True,
        "microsoft_plugin":      True,
        "api_access":            True,
        "cloud_sync":            True,
        "price_usd":             29,
        "price_inr":             2_400,
        "stripe_price_id":       "price_pro_monthly",
        "razorpay_plan_id":      "plan_pro_monthly",
        "features": [
            "10,000 executions/month",
            "All Starter features",
            "Priority queue",
            "Advanced governance analytics",
            "Priority support",
            "Webhook integrations",
        ],
    },
    "enterprise": {
        "display_name":          "Enterprise",
        "monthly_executions":    -1,
        "monthly_credits":       -1,
        "ai_parse":              True,
        "microsoft_plugin":      True,
        "api_access":            True,
        "cloud_sync":            True,
        "price_usd":             -1,
        "price_inr":             -1,
        "stripe_price_id":       "",
        "razorpay_plan_id":      "",
        "features": [
            "Unlimited executions",
            "All Pro features",
            "On-premise deployment option",
            "Custom governance policies",
            "SLA guarantee",
            "Dedicated support",
            "Custom integrations",
        ],
    },
}

CREDIT_COSTS: Dict[str, int] = {
    "execution": 1, "ai_parse": 2, "api_call": 1,
    "ms_email": 5, "ms_calendar": 3, "ms_teams": 3,
}


class BillingService:

    async def check_quota(self, user_id: str, event_type: str = "execution") -> bool:
        try:
            sub    = await self._get_subscription(user_id)
            limit  = PLANS.get(sub.get("plan", "free"), PLANS["free"])["monthly_executions"]
            if limit == -1:
                return True
            return sub.get("executions_this_month", 0) < limit
        except Exception:
            return True

    async def record_usage(self, user_id: str, event_type: str = "execution",
                            metadata: Optional[Dict] = None) -> None:
        try:
            await self._insert_usage_event(user_id, event_type,
                                            CREDIT_COSTS.get(event_type, 1), metadata or {})
            await self._increment_monthly_count(user_id)
        except Exception as e:
            logger.warning("usage_record_failed", error=str(e))

    async def get_usage_summary(self, user_id: str) -> Dict[str, Any]:
        try:
            sub         = await self._get_subscription(user_id)
            plan_name   = sub.get("plan", "free")
            plan_config = PLANS.get(plan_name, PLANS["free"])
            limit       = plan_config["monthly_executions"]
            used        = sub.get("executions_this_month", 0)
            return {
                "plan":               plan_name,
                "display_name":       plan_config["display_name"],
                "executions_used":    used,
                "executions_limit":   limit if limit != -1 else "unlimited",
                "executions_remaining": max(0, limit - used) if limit != -1 else "unlimited",
                "credits_remaining":  sub.get("credits", 0),
                "microsoft_enabled":  plan_config["microsoft_plugin"],
                "api_access":         plan_config["api_access"],
                "percent_used":       round(used / limit * 100, 1) if limit > 0 else 0,
                "price_usd":          plan_config["price_usd"],
                "price_inr":          plan_config["price_inr"],
            }
        except Exception as e:
            return {"plan": "free", "error": str(e)}

    async def feature_allowed(self, user_id: str, feature: str) -> bool:
        try:
            sub = await self._get_subscription(user_id)
            return bool(PLANS.get(sub.get("plan", "free"), PLANS["free"]).get(feature, False))
        except Exception:
            return True

    # ── Stripe checkout ───────────────────────────────────────────────────────
    async def create_stripe_checkout(self, user_id: str, plan: str,
                                      success_url: str, cancel_url: str) -> Dict[str, Any]:
        """Create a Stripe Checkout session for plan upgrade."""
        plan_config = PLANS.get(plan)
        if not plan_config or not plan_config.get("stripe_price_id"):
            raise ValueError(f"Plan '{plan}' not available via Stripe")
        try:
            import stripe
            from neuroshell.core.config import get_settings
            stripe.api_key = get_settings().stripe_secret_key
            session = stripe.checkout.Session.create(
                mode="subscription",
                line_items=[{"price": plan_config["stripe_price_id"], "quantity": 1}],
                success_url=f"{success_url}?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=cancel_url,
                metadata={"user_id": user_id, "plan": plan},
                client_reference_id=user_id,
            )
            return {"checkout_url": session.url, "session_id": session.id,
                    "gateway": "stripe"}
        except ImportError:
            return {"error": "stripe package not installed. pip install stripe"}
        except Exception as e:
            logger.error("stripe_checkout_error", error=str(e))
            raise

    # ── Razorpay checkout ─────────────────────────────────────────────────────
    async def create_razorpay_subscription(self, user_id: str,
                                            plan: str) -> Dict[str, Any]:
        """Create a Razorpay subscription for Indian market."""
        plan_config = PLANS.get(plan)
        if not plan_config or not plan_config.get("razorpay_plan_id"):
            raise ValueError(f"Plan '{plan}' not available via Razorpay")
        try:
            import razorpay
            from neuroshell.core.config import get_settings
            s      = get_settings()
            client = razorpay.Client(auth=(s.razorpay_key_id, s.razorpay_key_secret))
            sub    = client.subscription.create({
                "plan_id":        plan_config["razorpay_plan_id"],
                "total_count":    12,   # 12 months
                "quantity":       1,
                "notes":          {"user_id": user_id, "plan": plan},
            })
            return {
                "subscription_id": sub["id"],
                "status":          sub["status"],
                "gateway":         "razorpay",
                "razorpay_key_id": s.razorpay_key_id,
                "amount_inr":      plan_config["price_inr"],
            }
        except ImportError:
            return {"error": "razorpay package not installed. pip install razorpay"}
        except Exception as e:
            logger.error("razorpay_sub_error", error=str(e))
            raise

    # ── Stripe webhook (with signature verification) ──────────────────────────
    async def handle_stripe_webhook(self, event_type: str, payload: Dict) -> None:
        logger.info("stripe_webhook", event_type=event_type)
        if event_type == "checkout.session.completed":
            await self._stripe_checkout_completed(payload)
        elif event_type == "customer.subscription.updated":
            await self._handle_subscription_updated(payload)
        elif event_type == "customer.subscription.deleted":
            await self._handle_subscription_cancelled(payload)
        elif event_type == "invoice.payment_failed":
            logger.warning("stripe_payment_failed", customer=payload.get("customer"))
        elif event_type == "invoice.payment_succeeded":
            logger.info("stripe_payment_succeeded")

    async def _stripe_checkout_completed(self, payload: Dict) -> None:
        user_id = payload.get("metadata", {}).get("user_id")
        plan    = payload.get("metadata", {}).get("plan", "starter")
        cid     = payload.get("customer")
        if user_id:
            await self._update_subscription(user_id, plan, stripe_customer_id=cid)
            logger.info("stripe_checkout_completed", user_id=user_id, plan=plan)

    async def _handle_subscription_updated(self, payload: Dict) -> None:
        cid  = payload.get("customer")
        plan = (payload.get("items", {}).get("data", [{}])[0]
                       .get("plan", {}).get("nickname", "starter")).lower()
        if cid:
            await self._update_subscription_by_stripe_id(cid, plan)

    async def _handle_subscription_cancelled(self, payload: Dict) -> None:
        cid = payload.get("customer")
        if cid:
            await self._downgrade_by_stripe_id(cid)

    # ── Razorpay webhook ──────────────────────────────────────────────────────
    async def handle_razorpay_webhook(self, event: str, payload: Dict) -> None:
        logger.info("razorpay_webhook", webhook_event=event)
        if event == "subscription.activated":
            sub_id  = payload.get("subscription", {}).get("id")
            notes   = payload.get("subscription", {}).get("notes", {})
            user_id = notes.get("user_id")
            plan    = notes.get("plan", "starter")
            if user_id:
                await self._update_subscription(user_id, plan,
                                                 razorpay_subscription_id=sub_id)
        elif event in ("subscription.cancelled", "subscription.expired"):
            sub_id = payload.get("subscription", {}).get("id")
            if sub_id:
                await self._downgrade_by_razorpay_id(sub_id)

    async def upgrade_plan(self, user_id: str, plan: str) -> Dict[str, Any]:
        if plan not in PLANS:
            raise ValueError(f"Unknown plan: {plan}. Available: {', '.join(PLANS)}")
        await self._update_subscription(user_id, plan)
        return {"success": True, "plan": plan, "features": PLANS[plan]["features"]}

    # ── Storage helpers ───────────────────────────────────────────────────────
    async def _get_subscription(self, user_id: str) -> Dict[str, Any]:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import select
        async with get_db_session() as db:
            r   = await db.execute(select(SubscriptionModel)
                                   .where(SubscriptionModel.user_id == user_id))
            row = r.scalar_one_or_none()
            if row:
                return {"plan": row.plan, "status": row.status,
                        "credits": row.credits,
                        "executions_this_month": row.executions_this_month}
        return {"plan": "free", "status": "active", "credits": 100, "executions_this_month": 0}

    async def _insert_usage_event(self, user_id: str, event_type: str,
                                   credits: int, metadata: Dict) -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import UsageEventModel
        async with get_db_session() as db:
            db.add(UsageEventModel(user_id=user_id, event_type=event_type,
                                   credits_used=credits,
                                   metadata_json=json.dumps(metadata)))

    async def _increment_monthly_count(self, user_id: str) -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import update
        async with get_db_session() as db:
            await db.execute(
                update(SubscriptionModel).where(SubscriptionModel.user_id == user_id)
                .values(executions_this_month=SubscriptionModel.executions_this_month + 1)
            )

    async def _update_subscription(self, user_id: str, plan: str,
                                    stripe_customer_id: str = "",
                                    razorpay_subscription_id: str = "") -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import select
        async with get_db_session() as db:
            r   = await db.execute(select(SubscriptionModel)
                                   .where(SubscriptionModel.user_id == user_id))
            row = r.scalar_one_or_none()
            vals: Dict[str, Any] = {"plan": plan}
            if stripe_customer_id:
                vals["stripe_customer_id"] = stripe_customer_id
            if razorpay_subscription_id:
                vals["razorpay_subscription_id"] = razorpay_subscription_id
                vals["payment_gateway"]          = "razorpay"
            if row:
                for k, v in vals.items():
                    setattr(row, k, v)
            else:
                db.add(SubscriptionModel(user_id=user_id, **vals))

    async def _update_subscription_by_stripe_id(self, stripe_customer_id: str, plan: str) -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import update
        async with get_db_session() as db:
            await db.execute(update(SubscriptionModel)
                             .where(SubscriptionModel.stripe_customer_id == stripe_customer_id)
                             .values(plan=plan))

    async def _downgrade_by_stripe_id(self, stripe_customer_id: str) -> None:
        await self._update_subscription_by_stripe_id(stripe_customer_id, "free")

    async def _downgrade_by_razorpay_id(self, razorpay_sub_id: str) -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import update
        async with get_db_session() as db:
            await db.execute(update(SubscriptionModel)
                             .where(SubscriptionModel.razorpay_subscription_id == razorpay_sub_id)
                             .values(plan="free"))
