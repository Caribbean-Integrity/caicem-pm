"""One route per page. Each page = the blocks from the MVP design."""
from datetime import date, datetime, timedelta

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from flask_babel import gettext as _
from flask_login import current_user

from .baselines import baseline_finance, compare, finance_variance, save_baseline
from .quotes import quote_of_the_month
from .billing import PLANS, claude_blocked, record_use, requires, stripe_ready
from .claude_client import ClaudeError, ask_claude, generate_plan
from .finance import compute_finance
from .i18n import LANGUAGES
from .projects import in_project, owner_fields
from .models import (Baseline, CostLine, Expense, FinanceSettings, OwnerRate, RegisterItem, Stakeholder,
                     WorkItem, db, leaf_items, plan_summary)

bp = Blueprint("main", __name__)

# Pages anyone can see. Everything else needs an account.
PUBLIC_PAGES = {"main.home", "main.upgrade", "main.robots_txt", "main.sitemap_xml", "main.healthz",
                "main.privacy", "main.terms"}


@bp.before_request
def require_login():
    if request.endpoint in PUBLIC_PAGES or current_user.is_authenticated:
        return None
    if request.method != "GET" or request.is_json:
        return {"error": _("Please log in again.")}, 401
    return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))


def mine(model):
    """Only the rows of the signed-in user's open project."""
    return in_project(model)


def _mine_or_404(model, item_id):
    """One of the open project's rows, or "not found" (also for other people's rows)."""
    return mine(model).filter_by(id=item_id).first_or_404()


def _date(value):
    return date.fromisoformat(value) if value else None


def _get(model, raw_id):
    """Look up one of the signed-in user's rows by id, or None when there's no such row."""
    item_id = _int(raw_id)
    return mine(model).filter_by(id=item_id).first() if item_id is not None else None


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# 1. Home page ---------------------------------------------------------------
@bp.route("/")
def home():
    return render_template("home.html", plans=PLANS, quote=quote_of_the_month())


def site_url():
    """The site's public address (SITE_URL in .env), or the address this request came in on."""
    return current_app.config.get("SITE_URL") or request.url_root.rstrip("/")


@bp.app_context_processor
def seo_helpers():
    return {"site_url": site_url}


# Privacy Policy and Terms of Service. The text is in app/templates/legal/, one file per
# language. Change LEGAL_UPDATED whenever the text changes.
LEGAL_UPDATED = date(2026, 12, 10)


@bp.get("/privacy")
def privacy():
    return render_template("legal.html", doc="privacy", heading=_("Privacy Policy"), updated=LEGAL_UPDATED)


@bp.get("/terms")
def terms():
    return render_template("legal.html", doc="terms", heading=_("Terms of Service"), updated=LEGAL_UPDATED)


@bp.get("/healthz")
def healthz():
    """Render calls this every few seconds to check the site is up and can reach the database."""
    db.session.execute(db.text("SELECT 1"))
    return {"ok": True}


# For search engines: which pages to list, and where the list is.
@bp.get("/robots.txt")
def robots_txt():
    private = ["/plans", "/finance", "/resources", "/issues", "/risks", "/projects", "/account",
               "/admin", "/billing", "/healthz", "/login", "/signup", "/forgot-password", "/reset-password", "/language", "/offline"]
    lines = ["User-agent: *"] + [f"Disallow: {p}" for p in private]
    lines += ["", f"Sitemap: {site_url()}/sitemap.xml", ""]
    return Response("\n".join(lines), mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap_xml():
    base = site_url()
    pages = [("/", "1.0"), ("/upgrade/pro", "0.6"), ("/upgrade/premium", "0.6"),
             ("/privacy", "0.3"), ("/terms", "0.3")]
    return Response(render_template("sitemap.xml", base=base, pages=pages, languages=LANGUAGES),
                    mimetype="application/xml")


@bp.get("/upgrade")
@bp.get("/upgrade/<plan_key>")
def upgrade(plan_key="premium"):
    if plan_key not in ("pro", "premium"):
        abort(404)
    return render_template("upgrade.html", plan=PLANS[plan_key], key=plan_key,
                           stripe_ready=stripe_ready())


# 2. Project Plans page ------------------------------------------------------
STATUSES = ["Not started", "In Progress", "Completed"]
CHILD_LEVEL = {None: "milestone", "milestone": "task", "task": "subtask"}


@bp.get("/tasks")
def tasks_old_link():
    return redirect(url_for("main.plans"))


def _plans_context():
    milestones = mine(WorkItem).filter_by(level="milestone").order_by(WorkItem.id).all()
    baselines, current = _baselines()
    return dict(milestones=milestones, statuses=STATUSES, today=date.today().isoformat(),
                summary=plan_summary(milestones), baselines=baselines, current_baseline=current,
                bl=compare(milestones, current), baseline_page="plans")


@bp.get("/plans")
def plans():
    return render_template("plans.html", **_plans_context())


@bp.get("/plans/report")
@requires("pdf")
def plans_report():
    """Print-ready project status report: plan, timeline, baseline, open issues and top risks."""
    ctx = _plans_context()
    items = [i for i in _walk(ctx["milestones"]) if i.start and i.finish]
    span_start = min((i.start for i in items), default=None)
    span_end = max((i.finish for i in items), default=None)
    registers = mine(RegisterItem).all()
    issues = sorted((i for i in registers if i.kind == "issue" and i.status != "Closed"),
                    key=lambda i: i.score or 0, reverse=True)
    risks = sorted((i for i in registers if i.kind == "risk" and i.status != "Closed"),
                   key=lambda i: i.score or 0, reverse=True)
    return render_template("reports/plan_report.html", **ctx, span_start=span_start, span_end=span_end,
                           span_days=((span_end - span_start).days + 1) if items else 0,
                           issues=issues[:8], risks=risks[:8], more_issues=max(0, len(issues) - 8),
                           more_risks=max(0, len(risks) - 8), generated=datetime.now(),
                           today_date=date.today())


def _walk(items):
    for item in items:
        yield item
        yield from _walk(item.children)


def _baselines():
    """All baselines (newest first) and the one to compare with: the one picked in the
    drop-down (?baseline=<id>), the latest by default, or none (?baseline=none)."""
    baselines = mine(Baseline).order_by(Baseline.number.desc()).all()
    chosen = request.args.get("baseline")
    if chosen == "none":
        return baselines, None
    return baselines, _get(Baseline, chosen) or (baselines[0] if baselines else None)


@bp.post("/plans/baseline")
@requires("baselines")
def save_plan_baseline():
    if not mine(WorkItem).first():
        flash(_("Add some rows to your plan before saving a baseline."))
        return redirect(url_for("main.plans"))
    baseline = save_baseline(current_user, request.form.get("reason"))
    flash(_("%(label)s saved. Dates and finance are now compared against it.", label=baseline.label))
    page = "main.finance" if request.form.get("next") == "finance" else "main.plans"
    return redirect(url_for(page, baseline=baseline.id))


# The name a new blank row starts with, in the visitor's language.
NEW_ROW_NAMES = {"milestone": lambda: _("New milestone"), "task": lambda: _("New task"),
                 "subtask": lambda: _("New subtask")}


@bp.post("/plans/add")
def add_plan_row():
    """Adds a blank row: a milestone, or a child under the row whose + was clicked."""
    parent = _get(WorkItem, request.form.get("parent_id"))
    level = CHILD_LEVEL.get(parent.level if parent else None)
    if level:
        db.session.add(WorkItem(**owner_fields(), level=level, parent=parent, name=NEW_ROW_NAMES[level](),
                                percent_complete=0, status="Not started"))
        db.session.commit()
    return redirect(url_for("main.plans"))


def _build_rows(spec, level, project_start, child_key=None, child_level=None):
    """Turn one item from Claude's plan (and its children) into WorkItem rows with real dates."""
    offset = max(0, _int(spec.get("start_offset_days"), 0))
    duration = max(1, _int(spec.get("duration_days"), 1))
    item = WorkItem(**owner_fields(), level=level, name=(spec.get("name") or f"New {level}")[:200],
                    owner=(spec.get("owner") or "")[:100] or None,
                    start=project_start + timedelta(days=offset),
                    finish=project_start + timedelta(days=offset + duration - 1),
                    percent_complete=0, status="Not started")
    if child_key:
        grandchild = {"task": ("subtasks", "subtask")}.get(child_level, (None, None))
        item.children = [_build_rows(c, child_level, project_start, *grandchild)
                         for c in spec.get(child_key) or []]
        if item.children:  # make the parent span all of its children
            item.start = min(item.start, *(c.start for c in item.children))
            item.finish = max(item.finish, *(c.finish for c in item.children))
    return item


@bp.post("/plans/generate")
def generate_plan_rows():
    """Asks Claude for a plan from the user's description and adds it to the sheet."""
    data = request.get_json(force=True)
    description = (data.get("description") or "").strip()
    if len(description) < 20:
        return {"error": _("Please describe your project in at least a sentence or two.")}, 400
    if len(description) > 4000:
        return {"error": _("Please keep the description under 4,000 characters.")}, 400
    try:
        project_start = _date(data.get("start")) or date.today()
    except ValueError:
        return {"error": _("Invalid start date.")}, 400

    blocked = claude_blocked(current_user, "plans")
    if blocked:
        return {"error": blocked, "upgrade": url_for("main.upgrade", plan_key="premium")}, 402
    try:
        milestones = generate_plan(description)
    except ClaudeError as e:
        return {"error": str(e)}, 502
    record_use(current_user, "plans")

    rows = [_build_rows(m, "milestone", project_start, "tasks", "task") for m in milestones]
    db.session.add_all(rows)
    db.session.commit()
    return {"milestones": len(rows)}


@bp.patch("/plans/<int:item_id>")
def update_plan_row(item_id):
    """Saves one edited cell (sent by the page's JavaScript) and returns the new bar state."""
    item = _mine_or_404(WorkItem, item_id)
    data = request.get_json(force=True)
    field, value = data.get("field"), data.get("value")

    if field == "name":
        item.name = (value or "").strip() or item.name  # a row can't have an empty name
    elif field == "owner":
        item.owner = (value or "").strip() or None
    elif field in ("start", "finish"):
        try:
            setattr(item, field, _date(value))
        except ValueError:
            return {"error": _("Invalid date")}, 400
    elif field == "percent_complete":
        item.percent_complete = max(0, min(100, _int(value, 0)))
        if item.percent_complete == 100:
            item.status = "Completed"
        elif item.percent_complete > 0 and item.status == "Not started":
            item.status = "In Progress"
        elif item.status == "Completed":
            item.status = "In Progress"
    elif field == "status" and value in STATUSES:
        item.status = value
        if value == "Completed":
            item.percent_complete = 100
        elif value == "Not started":
            item.percent_complete = 0
        elif item.percent_complete == 100:
            item.percent_complete = 90
    else:
        return {"error": "Unknown field"}, 400

    db.session.commit()
    return {"percent_complete": item.percent_complete, "status": item.status,
            "expected": item.expected_percent(), "health": item.health()}


@bp.post("/plans/<int:item_id>/delete")
def delete_plan_row(item_id):
    db.session.delete(_mine_or_404(WorkItem, item_id))
    db.session.commit()
    return redirect(url_for("main.plans"))


# 3. Finance page ------------------------------------------------------------
@bp.app_template_filter("money")
def money(value, cur="$", decimals=0):
    """1234.5 -> "$1,235";  -800 -> "-$800";  None -> "—"."""
    if value is None:
        return "—"
    sign = "-" if value < 0 else ""
    return f"{sign}{cur}{abs(value):,.{decimals}f}"


def _float(value, default=None):
    try:
        return float(str(value).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return default


def _finance_settings():
    settings = mine(FinanceSettings).first()
    if settings is None:
        settings = FinanceSettings(**owner_fields(), initial_costs=0, expected_benefits=0,
                                   benefit_months=12)
        db.session.add(settings)
    return settings


@bp.get("/finance")
@requires("finance")
def finance():
    return render_template("finance.html", **_finance_context())


@bp.get("/finance/report")
@requires("finance")
@requires("pdf")
def finance_report():
    """Print-ready finance report: ROI, budget, earned value, burndown and expenses."""
    return render_template("reports/finance_report.html", **_finance_context(), generated=datetime.now())


def _finance_context():
    leaves = leaf_items(mine(WorkItem).filter_by(level="milestone").all())
    rates = {r.owner: r.daily_rate for r in mine(OwnerRate)}
    settings = mine(FinanceSettings).first()
    cost_lines = mine(CostLine).order_by(CostLine.id).all()
    expenses = mine(Expense).order_by(Expense.spent_on.desc(), Expense.id.desc()).all()
    # Every owner named in the plan gets a rate box, plus any owner who already has a rate.
    owners = sorted({(t.owner or "").strip() for t in leaves if (t.owner or "").strip()} | set(rates))
    baselines, current = _baselines()
    base = baseline_finance(current)
    results = compute_finance(settings, cost_lines, rates, leaves, expenses, baseline=base)
    return dict(settings=settings, cost_lines=cost_lines, owners=owners,
                rates=rates, expenses=expenses, r=results, today=date.today().isoformat(),
                cur=(settings.currency if settings else "$"),
                baselines=baselines, current_baseline=current, baseline_page="finance",
                base=base, variance=finance_variance(base, results) if base else None)


@bp.post("/finance/roi")
@requires("finance")
def save_roi_inputs():
    """Box 1: initial costs, optional cost breakdown, expected benefits, owner daily rates."""
    f = request.form
    s = _finance_settings()
    s.initial_costs = max(0, _float(f.get("initial_costs"), 0))
    s.expected_benefits = max(0, _float(f.get("expected_benefits"), 0))
    s.benefit_months = max(1, min(600, _int(f.get("benefit_months"), 12)))
    s.discount_rate = _float(f.get("discount_rate"))

    mine(CostLine).delete()
    for desc, amount in zip(f.getlist("line_description"), f.getlist("line_amount")):
        amount = _float(amount)
        if desc.strip() and amount is not None:
            db.session.add(CostLine(**owner_fields(), description=desc.strip()[:200], amount=amount))

    for owner, rate in zip(f.getlist("rate_owner"), f.getlist("rate_value")):
        rate = _float(rate)
        row = mine(OwnerRate).filter_by(owner=owner).first()
        if rate is None:
            if row:
                db.session.delete(row)
        elif row:
            row.daily_rate = max(0, rate)
        else:
            db.session.add(OwnerRate(**owner_fields(), owner=owner[:100], daily_rate=max(0, rate)))

    db.session.commit()
    return redirect(url_for("main.finance") + "#roi-results")


@bp.post("/finance/expenses")
@requires("finance")
def add_expense():
    """Box 3: log money actually spent."""
    f = request.form
    amount = _float(f.get("amount"))
    if amount is not None and f.get("description", "").strip():
        try:
            spent_on = _date(f.get("spent_on")) or date.today()
        except ValueError:
            spent_on = date.today()
        db.session.add(Expense(**owner_fields(), spent_on=spent_on, description=f["description"].strip()[:200],
                               owner=(f.get("owner") or "").strip()[:100] or None, amount=amount))
        db.session.commit()
    return redirect(url_for("main.finance") + "#expenses")


@bp.post("/finance/expenses/<int:expense_id>/delete")
@requires("finance")
def delete_expense(expense_id):
    db.session.delete(_mine_or_404(Expense, expense_id))
    db.session.commit()
    return redirect(url_for("main.finance") + "#expenses")


def _ask(coach, question, context):
    """One Claude coach question, within the plan's monthly limit."""
    blocked = claude_blocked(current_user, "questions")
    if blocked:
        return blocked
    try:
        answer = ask_claude(coach, question, context)
    except ClaudeError as e:
        return str(e)
    record_use(current_user, "questions")
    return answer


# 4. Resource page -----------------------------------------------------------
@bp.route("/resources", methods=["GET", "POST"])
def resources():
    answer = question = None
    if request.method == "POST":
        f = request.form
        if f.get("form") == "ask":
            question = f["question"]
            answer = _ask("people", question, f.get("context", ""))
        else:
            db.session.add(Stakeholder(
                **owner_fields(), name=f["name"], role=f.get("role"),
                power=_int(f["power"], 5), interest=_int(f["interest"], 5),
            ))
            db.session.commit()
            return redirect(url_for("main.resources"))

    stakeholders = mine(Stakeholder).order_by(Stakeholder.id).all()
    grid = {q: [s for s in stakeholders if s.quadrant == q] for q in QUADRANTS}
    return render_template("resources.html", grid=grid, stakeholders=stakeholders,
                           answer=answer, question=question)


QUADRANTS = ["Keep satisfied", "Manage closely", "Monitor", "Keep informed"]


def _score_1_to(value, top):
    """A 1..top score typed in a cell. Empty is allowed (None); anything else is an error."""
    if value in (None, ""):
        return None
    number = _int(value)
    if number is None or not 1 <= number <= top:
        raise ValueError
    return number


def _text(value, limit=None):
    value = (value or "").strip()
    return (value[:limit] if limit else value) or None


@bp.patch("/stakeholders/<int:item_id>")
def update_stakeholder(item_id):
    """Saves one edited cell of the stakeholder list and returns the person's quadrant."""
    person = _mine_or_404(Stakeholder, item_id)
    data = request.get_json(force=True)
    field, value = data.get("field"), data.get("value")
    if field == "name":
        person.name = _text(value, 100) or person.name  # a stakeholder can't have an empty name
    elif field == "role":
        person.role = _text(value, 100)
    elif field in ("power", "interest"):
        try:
            number = _score_1_to(value, 10)
        except ValueError:
            number = None
        if number is None:
            return {"error": _("Use a number from 1 to 10.")}, 400
        setattr(person, field, number)
    else:
        return {"error": "Unknown field"}, 400
    db.session.commit()
    return {"name": person.name, "quadrant": person.quadrant}


@bp.post("/stakeholders/<int:item_id>/delete")
def delete_stakeholder(item_id):
    db.session.delete(_mine_or_404(Stakeholder, item_id))
    db.session.commit()
    return redirect(url_for("main.resources") + "#stakeholders")


# 5 & 6. Issue and Risk pages (same layout, different kind) -------------------
def _register_page(kind):
    answer = question = None
    if request.method == "POST":
        f = request.form
        if f.get("form") == "ask":
            question = f["question"]
            item = _get(RegisterItem, f.get("item_id"))
            context = f"{item.title}: {item.description or ''}" if item else ""
            answer = _ask(kind, question, context)
        else:
            db.session.add(RegisterItem(
                **owner_fields(), kind=kind, title=f["title"], description=f.get("description"),
                owner=f.get("owner"), probability=_int(f.get("probability")),
                impact=_int(f.get("impact")), status=f.get("status", "Open"),
                response=f.get("response"),
            ))
            db.session.commit()
            return redirect(url_for(f"main.{kind}s"))

    items = mine(RegisterItem).filter_by(kind=kind).all()
    items.sort(key=lambda i: i.score or 0, reverse=True)
    return render_template("register.html", kind=kind, items=items, statuses=REGISTER_STATUSES,
                           answer=answer, question=question)


@bp.route("/issues", methods=["GET", "POST"])
def issues():
    return _register_page("issue")


@bp.route("/risks", methods=["GET", "POST"])
def risks():
    return _register_page("risk")


REGISTER_STATUSES = ["Open", "In progress", "Closed"]


@bp.patch("/register/<int:item_id>")
def update_register_item(item_id):
    """Saves one edited cell of the issue or risk register and returns the new score."""
    item = _mine_or_404(RegisterItem, item_id)
    data = request.get_json(force=True)
    field, value = data.get("field"), data.get("value")
    if field == "title":
        item.title = _text(value, 200) or item.title  # a row can't have an empty title
    elif field in ("description", "response"):
        setattr(item, field, _text(value))
    elif field == "owner":
        item.owner = _text(value, 100)
    elif field == "impact" or (field == "probability" and item.kind == "risk"):
        try:
            setattr(item, field, _score_1_to(value, 5))
        except ValueError:
            return {"error": _("Use a number from 1 to 5.")}, 400
    elif field == "status" and value in REGISTER_STATUSES:
        item.status = value
    else:
        return {"error": "Unknown field"}, 400
    db.session.commit()
    return {"title": item.title, "score": item.score, "status": item.status}


@bp.post("/register/<int:item_id>/delete")
def delete_register_item(item_id):
    item = _mine_or_404(RegisterItem, item_id)
    kind = item.kind
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for(f"main.{kind}s"))
