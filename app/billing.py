"""Plans, monthly Claude limits and Stripe subscriptions.

How paying works:
1. "Continue to secure payment" sends the customer to Stripe's own checkout page (we never see
   card numbers).
2. Stripe sends them back to /billing/success, and also tells us in the background through the
   webhook (/billing/webhook) whenever a subscription starts, renews, changes or is cancelled.
3. "Manage billing" opens Stripe's customer portal: change card, switch plan, cancel, invoices.

Needs STRIPE_SECRET_KEY, STRIPE_PRICE_PRO and STRIPE_PRICE_PREMIUM in .env, plus
STRIPE_WEBHOOK_SECRET for the background updates (README.md, "Payments with Stripe").
"""
import json
from datetime import date, datetime
from functools import wraps

import stripe
from flask import (Blueprint, current_app, flash, jsonify, redirect, render_template, request,
                   url_for)
from flask_babel import gettext as _, lazy_gettext as _l
from flask_login import current_user, login_required

from .i18n import current_language, fdate
from .models import UsageMonth, User, db

bp = Blueprint("billing", __name__)

# Pricing lives here (also shown on the Home and upgrade pages) so it can be changed in one place.
# "limits" = Claude uses per month. Free has none, so a free user never costs us anything.
# "projects" = how many projects the account can have at once.
PLANS = {
    "free": {"name": _l("Free"), "price": "0", "period": _l("forever"),
             "blurb": _l("Organise your projects by hand, at no cost."),
             "limits": {"plans": 0, "questions": 0}, "projects": 1,
             "includes": [_l("1 project"), _l("Project Plans with live progress bars"), _l("Issue and Risk registers"),
                          _l("Stakeholder power / interest grid")]},
    "pro": {"name": "Pro", "price": "4.99", "period": _l("per month"),
            "blurb": _l("Let Claude draft plans and coach you through people, issues and risks."),
            "limits": {"plans": 10, "questions": 200}, "projects": 5,
            "includes": [_l("Everything in Free"), _l("Up to 5 projects"), _l("Generate Plan with Claude: 10 plans a month"),
                         _l("Claude coaches: 200 questions a month"), _l("People, issue & risk guidance")]},
    "premium": {"name": "Premium", "price": "9.99", "period": _l("per month"),
                "blurb": _l("See your project's value, keep every dollar in check and track the baseline."),
                "limits": {"plans": 30, "questions": 300}, "projects": 20,
                "includes": [_l("Everything in Pro, with higher limits:"), _l("Up to 20 projects"), _l("Generate Plan: 30 plans a month"),
                             _l("Claude coaches: 300 questions a month"), _l("Finance: ROI, payback & valuation"),
                             _l("Cost per day by owner & expense log"), _l("Budget burndown & earned value"),
                             _l("Baselines: planned vs actual variances"), _l("PDF reports")]},
}

# Which plans unlock each feature, and what to call it in messages.
FEATURES = {
    "claude": (("pro", "premium"), "Claude"),
    "finance": (("premium",), _l("Finance")),
    "baselines": (("premium",), _l("Baselines")),
    "pdf": (("premium",), _l("PDF reports")),
}
LIMIT_WORDS = {"plans": _l("Generate Plan uses"), "questions": _l("Claude coach questions")}
# Stripe statuses that still count as paid. past_due = a payment failed and Stripe is retrying.
PAID_STATUSES = {"active", "trialing", "past_due"}


def init_billing(app):
    app.register_blueprint(bp)
    from flask_wtf.csrf import CSRFProtect
    csrf = app.extensions.get("csrf") or CSRFProtect(app)
    csrf.exempt(webhook)  # Stripe can't send our form token; its signature is checked instead

    @app.context_processor
    def plan_helpers():
        return {"my_plan": plan_key(current_user), "can": lambda f: can(current_user, f),
                "uses_left": lambda kind: uses_left(current_user, kind)}


# ---- Who has what ---------------------------------------------------------------
def is_comped(user):
    """You and your team: accounts listed in FREE_PREMIUM_EMAILS get Premium without paying."""
    emails = {e.strip().lower() for e in current_app.config.get("FREE_PREMIUM_EMAILS", "").split(",")}
    return bool(user.email) and user.email.lower() in emails - {""}


def plan_key(user):
    if not getattr(user, "is_authenticated", False):
        return "free"
    if is_comped(user):
        return "premium"
    if user.plan in ("pro", "premium") and user.plan_status in PAID_STATUSES:
        return user.plan
    return "free"


def can(user, feature):
    return plan_key(user) in FEATURES[feature][0]


def this_month(today=None):
    return (today or date.today()).strftime("%Y-%m")


def _usage(user):
    return UsageMonth.query.filter_by(user_id=user.id, month=this_month()).first()


def uses_left(user, kind):
    used = getattr(_usage(user), kind, 0) if getattr(user, "is_authenticated", False) else 0
    return max(0, PLANS[plan_key(user)]["limits"][kind] - used)


def record_use(user, kind):
    row = _usage(user)
    if row is None:
        row = UsageMonth(user_id=user.id, month=this_month(), plans=0, questions=0)
        db.session.add(row)
    setattr(row, kind, getattr(row, kind) + 1)
    db.session.commit()


def _next_month_start(today=None):
    t = today or date.today()
    return date(t.year + (t.month == 12), t.month % 12 + 1, 1)


def claude_blocked(user, kind):
    """Why this account can't use Claude right now, or None if it can. kind: plans | questions."""
    if not can(user, "claude"):
        return _("Claude is part of the Pro and Premium plans.")
    if uses_left(user, kind) <= 0:
        key = plan_key(user)
        limit = PLANS[key]["limits"][kind]
        msg = _("You've used all %(limit)d %(what)s for this month. They reset on %(date)s.",
                limit=limit, what=LIMIT_WORDS[kind], date=fdate(_next_month_start(), "month_day"))
        if key == "pro":
            msg += " " + _("Premium gives you %(n)d a month.", n=PLANS["premium"]["limits"][kind])
        return msg
    return None


def requires(feature):
    """Route decorator: send accounts without the feature to the upgrade page."""
    plans, label = FEATURES[feature]

    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            if not can(current_user, feature):
                target = url_for("main.upgrade", plan_key=plans[0])
                if request.is_json or request.method not in ("GET", "POST"):
                    return {"error": _("%(feature)s is part of %(plan)s.", feature=label, plan=PLANS[plans[0]]["name"]),
                            "upgrade": target}, 402
                flash(_("%(feature)s is part of the %(plan)s plan.", feature=label, plan=PLANS[plans[0]]["name"]))
                return redirect(target)
            return view(*args, **kwargs)
        return inner
    return wrap


# ---- Stripe ---------------------------------------------------------------------
def stripe_ready():
    cfg = current_app.config
    return bool(cfg.get("STRIPE_SECRET_KEY") and cfg.get("STRIPE_PRICE_PRO") and cfg.get("STRIPE_PRICE_PREMIUM"))


def _stripe():
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
    return stripe


def _plain(obj):
    return obj.to_dict() if hasattr(obj, "to_dict") else obj


def _stripe_locale():
    """Stripe's pages in the site's language: Latin American Spanish, or the browser's choice."""
    return "es-419" if current_language() == "es" else "auto"


def _plan_for_price(price_id):
    cfg = current_app.config
    return {cfg.get("STRIPE_PRICE_PRO"): "pro", cfg.get("STRIPE_PRICE_PREMIUM"): "premium"}.get(price_id)


def _link(endpoint, **values):
    site = current_app.config.get("SITE_URL")
    return site + url_for(endpoint, **values) if site else url_for(endpoint, _external=True, **values)


def apply_subscription(user, sub):
    """Copy a Stripe subscription onto the account. `sub` is a plain dict from Stripe."""
    if (user.stripe_subscription_id and sub["id"] != user.stripe_subscription_id
            and sub.get("status") not in PAID_STATUSES and user.plan_status in PAID_STATUSES):
        return  # an old, finished subscription: don't let it overwrite the current one
    items = (sub.get("items") or {}).get("data") or [{}]
    item = items[0]
    plan = _plan_for_price((item.get("price") or {}).get("id")) or (sub.get("metadata") or {}).get("plan")
    period_end = item.get("current_period_end") or sub.get("current_period_end")
    user.stripe_subscription_id = sub["id"]
    if sub.get("customer"):
        user.stripe_customer_id = sub["customer"] if isinstance(sub["customer"], str) else sub["customer"]["id"]
    user.plan_status = sub.get("status")
    user.plan = plan if plan in ("pro", "premium") and user.plan_status in PAID_STATUSES else "free"
    user.plan_renews_at = datetime.fromtimestamp(period_end) if period_end else None
    user.plan_cancels = bool(sub.get("cancel_at_period_end") or sub.get("cancel_at"))
    db.session.commit()


def refresh_from_stripe(user):
    """Ask Stripe for the latest state of the account's subscription."""
    if not (stripe_ready() and user.stripe_subscription_id):
        return
    try:
        apply_subscription(user, _plain(_stripe().Subscription.retrieve(user.stripe_subscription_id)))
    except stripe.StripeError:
        current_app.logger.exception("Couldn't refresh the subscription from Stripe")


@bp.get("/account/plan")
@login_required
def account():
    refresh_from_stripe(current_user)
    usage = _usage(current_user)
    return render_template("account.html", plan=PLANS[plan_key(current_user)], key=plan_key(current_user),
                           comped=is_comped(current_user), used=usage, stripe_ready=stripe_ready(),
                           next_reset=_next_month_start())


@bp.post("/billing/checkout/<plan_key_>")
@login_required
def checkout(plan_key_):
    if plan_key_ not in ("pro", "premium"):
        return redirect(url_for("main.home", _anchor="plans"))
    if not stripe_ready():
        flash(_("Payments aren't set up yet: add the Stripe keys to the .env file (see README.md)."))
        return redirect(url_for("main.upgrade", plan_key=plan_key_))
    user = current_user
    # Already paying: switching plans or cancelling happens in Stripe's billing portal.
    if user.stripe_subscription_id and user.plan_status in PAID_STATUSES and user.stripe_customer_id:
        return portal()
    price = current_app.config["STRIPE_PRICE_PRO" if plan_key_ == "pro" else "STRIPE_PRICE_PREMIUM"]
    meta = {"user_id": str(user.id), "plan": plan_key_}
    params = dict(
        mode="subscription",
        line_items=[{"price": price, "quantity": 1}],
        client_reference_id=str(user.id),
        metadata=meta,
        subscription_data={"metadata": meta},
        allow_promotion_codes=True,
        locale=_stripe_locale(),
        success_url=_link("billing.success") + "?session_id={CHECKOUT_SESSION_ID}",
        cancel_url=_link("main.upgrade", plan_key=plan_key_),
    )
    if user.stripe_customer_id:
        params["customer"] = user.stripe_customer_id
    else:
        params["customer_email"] = user.email
    try:
        session = _stripe().checkout.Session.create(**params)
    except stripe.StripeError:
        current_app.logger.exception("Stripe checkout failed")
        flash(_("We couldn't open the secure payment page. Please try again in a minute."))
        return redirect(url_for("main.upgrade", plan_key=plan_key_))
    return redirect(session.url, 303)


@bp.get("/billing/success")
@login_required
def success():
    session_id = request.args.get("session_id", "")
    if stripe_ready() and session_id.startswith("cs_"):
        try:
            s = _plain(_stripe().checkout.Session.retrieve(session_id, expand=["subscription"]))
        except stripe.StripeError:
            s = {}
        if s.get("client_reference_id") == str(current_user.id) and isinstance(s.get("subscription"), dict):
            apply_subscription(current_user, s["subscription"])
    key = plan_key(current_user)
    if key != "free":
        flash(_("Welcome to %(plan)s! Thank you for subscribing.", plan=PLANS[key]["name"]))
    else:
        flash(_("Thanks! Your payment is being confirmed. This page will show your new plan in a moment."))
    return redirect(url_for("billing.account"))


@bp.post("/billing/portal")
@login_required
def portal():
    if not (stripe_ready() and current_user.stripe_customer_id):
        flash(_("There's no billing to manage yet."))
        return redirect(url_for("billing.account"))
    try:
        session = _stripe().billing_portal.Session.create(customer=current_user.stripe_customer_id,
                                                          return_url=_link("billing.account"),
                                                          locale=_stripe_locale())
    except stripe.StripeError:
        current_app.logger.exception("Stripe billing portal failed")
        flash(_("We couldn't open the billing page. Please try again in a minute."))
        return redirect(url_for("billing.account"))
    return redirect(session.url, 303)


@bp.post("/billing/webhook")
def webhook():
    """Stripe tells us here when a subscription starts, renews, changes or ends."""
    secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not (secret and stripe_ready()):
        return jsonify(error="webhook not set up"), 400
    payload = request.get_data()
    try:
        stripe.Webhook.construct_event(payload, request.headers.get("Stripe-Signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError):
        return jsonify(error="bad signature"), 400

    event = json.loads(payload)
    obj = event["data"]["object"]
    kind = event["type"]
    user = None
    if kind == "checkout.session.completed" and obj.get("mode") == "subscription":
        ref = obj.get("client_reference_id")
        user = db.session.get(User, int(ref)) if ref and ref.isdigit() else None
        sub_id = obj.get("subscription")
    elif kind.startswith("customer.subscription."):
        user = User.query.filter_by(stripe_customer_id=obj.get("customer")).first()
        ref = (obj.get("metadata") or {}).get("user_id", "")
        if user is None and ref.isdigit():
            user = db.session.get(User, int(ref))
        sub_id = obj.get("id")
    else:
        return jsonify(received=True)

    if user and sub_id:
        # Fetch the latest state rather than trusting the order events arrive in.
        try:
            apply_subscription(user, _plain(_stripe().Subscription.retrieve(sub_id)))
        except stripe.StripeError:
            current_app.logger.exception("Couldn't read the subscription from Stripe")
            return jsonify(error="try again"), 500  # Stripe retries later
    return jsonify(received=True)
