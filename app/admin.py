"""Owner-only pages. Only the emails in ADMIN_EMAILS (in .env) can open them; for everyone
else they don't exist (404)."""
from collections import defaultdict
from datetime import date, datetime
from functools import wraps

from flask import Blueprint, abort, current_app, render_template, request
from flask_login import current_user

from .billing import PLANS, is_comped, plan_key
from .models import ClaudeCall, User, db

bp = Blueprint("admin", __name__)


def is_admin(user):
    if not getattr(user, "is_authenticated", False):
        return False
    emails = {e.strip().lower() for e in current_app.config.get("ADMIN_EMAILS", "").split(",") if e.strip()}
    return user.email.lower() in emails


def admin_only(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not is_admin(current_user):
            abort(404)
        return view(*args, **kwargs)
    return wrapper


def _month_bounds(month):
    """"2026-12" -> (Dec 1 2026, Jan 1 2027)."""
    year, mon = (int(x) for x in month.split("-"))
    start = datetime(year, mon, 1)
    end = datetime(year + (mon == 12), mon % 12 + 1, 1)
    return start, end


@bp.get("/admin/claude-costs")
@admin_only
def claude_costs():
    this_month = date.today().strftime("%Y-%m")
    months = sorted({c.at.strftime("%Y-%m") for c in db.session.query(ClaudeCall.at)} | {this_month},
                    reverse=True)
    month = request.args.get("month", this_month)
    if month not in months:
        month = this_month
    start, end = _month_bounds(month)
    calls = ClaudeCall.query.filter(ClaudeCall.at >= start, ClaudeCall.at < end).all()

    rows = defaultdict(lambda: {"plans": 0, "questions": 0, "tokens_in": 0, "tokens_out": 0, "cost": 0.0})
    for c in calls:
        r = rows[c.user_id]
        r[c.kind] = r.get(c.kind, 0) + 1
        r["tokens_in"] += c.input_tokens
        r["tokens_out"] += c.output_tokens
        r["cost"] += c.cost_usd
    users = {u.id: u for u in User.query.filter(User.id.in_([k for k in rows if k])).all()}
    accounts = []
    for user_id, r in rows.items():
        user = users.get(user_id)
        key = plan_key(user) if user else None
        comped = bool(user) and is_comped(user)
        price = float(PLANS[key]["price"]) if key and not comped else 0.0  # what they actually pay
        accounts.append(dict(r, user=user, plan=PLANS[key]["name"] if key else None, comped=comped, price=price,
                             share=(100 * r["cost"] / price) if price else None))
    accounts.sort(key=lambda a: a["cost"], reverse=True)
    total = dict(cost=sum(a["cost"] for a in accounts), plans=sum(a["plans"] for a in accounts),
                 questions=sum(a["questions"] for a in accounts),
                 tokens_in=sum(a["tokens_in"] for a in accounts),
                 tokens_out=sum(a["tokens_out"] for a in accounts))
    by_model = defaultdict(float)
    for c in calls:
        by_model[c.model] += c.cost_usd
    return render_template("admin_costs.html", accounts=accounts, total=total, month=month,
                           months=months, month_start=start.date(), by_model=sorted(by_model.items()),
                           calls=len(calls))


def init_admin(app):
    app.register_blueprint(bp)

    @app.context_processor
    def admin_helpers():
        return {"is_admin": is_admin(current_user)}
