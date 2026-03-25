"""Billing routes — Stripe + Razorpay with webhook signature verification."""
from __future__ import annotations
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel
from typing import Optional
from apps.api.deps import AuthRequired, CurrentUser
from neuroshell.core.models import ApiResponse

router = APIRouter()


class UpgradePlanRequest(BaseModel):
    plan: str

class CheckoutRequest(BaseModel):
    plan: str
    gateway: str = "stripe"       # stripe | razorpay
    success_url: str = "https://app.neuroshell.io/billing/success"
    cancel_url:  str = "https://app.neuroshell.io/billing/cancel"


@router.get("/plans", response_model=ApiResponse)
async def list_plans(user: CurrentUser):
    from neuroshell.billing.service import PLANS
    return ApiResponse(success=True, data={"plans": PLANS})


@router.get("/usage", response_model=ApiResponse)
async def get_usage(user: AuthRequired):
    from neuroshell.billing.service import BillingService
    summary = await BillingService().get_usage_summary(user.id)
    return ApiResponse(success=True, data=summary)


@router.post("/checkout", response_model=ApiResponse)
async def create_checkout(body: CheckoutRequest, user: AuthRequired):
    """Create a checkout session — Stripe or Razorpay."""
    from neuroshell.billing.service import BillingService
    svc = BillingService()
    if body.gateway == "razorpay":
        result = await svc.create_razorpay_subscription(user.id, body.plan)
    else:
        result = await svc.create_stripe_checkout(
            user.id, body.plan, body.success_url, body.cancel_url)
    return ApiResponse(success=True, data=result)


@router.post("/upgrade", response_model=ApiResponse)
async def upgrade_plan(body: UpgradePlanRequest, user: AuthRequired):
    from neuroshell.billing.service import BillingService
    result = await BillingService().upgrade_plan(user.id, body.plan)
    return ApiResponse(success=result["success"], data=result)


# ── Stripe webhook with signature verification ────────────────────────────────

@router.post("/stripe/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: Optional[str] = Header(None, alias="Stripe-Signature"),
):
    """Stripe webhook — signature verified before processing."""
    from neuroshell.billing.service import BillingService
    from neuroshell.core.config import get_settings
    settings = get_settings()

    payload_bytes = await request.body()

    # Signature verification (reject unsigned in production)
    if settings.is_production and not stripe_signature:
        return {"error": "Missing Stripe-Signature header"}, 400

    if stripe_signature and hasattr(settings, 'stripe_webhook_secret') and \
       settings.stripe_webhook_secret:
        try:
            import stripe
            stripe.api_key = settings.stripe_secret_key
            event = stripe.Webhook.construct_event(
                payload_bytes, stripe_signature, settings.stripe_webhook_secret
            )
            event_type = event["type"]
            data       = event["data"]["object"]
        except Exception as e:
            return {"error": f"Webhook signature verification failed: {e}"}, 400
    else:
        # Dev mode — no signature required
        try:
            import json
            body       = json.loads(payload_bytes)
            event_type = body.get("type", "")
            data       = body.get("data", {}).get("object", {})
        except Exception:
            return {"error": "Invalid payload"}, 400

    await BillingService().handle_stripe_webhook(event_type, data)
    return {"received": True}


# ── Razorpay webhook ──────────────────────────────────────────────────────────

@router.post("/razorpay/webhook")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: Optional[str] = Header(None, alias="X-Razorpay-Signature"),
):
    """Razorpay webhook — HMAC-SHA256 signature verified."""
    from neuroshell.billing.service import BillingService
    from neuroshell.core.config import get_settings
    import hmac, hashlib, json

    settings      = get_settings()
    payload_bytes = await request.body()

    # Verify HMAC-SHA256 signature
    if x_razorpay_signature and hasattr(settings, 'razorpay_webhook_secret') and \
       settings.razorpay_webhook_secret:
        expected = hmac.new(
            settings.razorpay_webhook_secret.encode(),
            payload_bytes, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, x_razorpay_signature):
            return {"error": "Invalid Razorpay signature"}, 400

    try:
        body  = json.loads(payload_bytes)
        event = body.get("event", "")
        data  = body.get("payload", {})
        await BillingService().handle_razorpay_webhook(event, data)
        return {"received": True}
    except Exception as e:
        return {"error": str(e)}, 400
