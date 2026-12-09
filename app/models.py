"""Database tables. One class = one table."""
import secrets
from datetime import date, datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """A customer account. Sign-in is with a password, with Google, or both."""
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False)  # always stored lower-case
    name = db.Column(db.String(100))
    password_hash = db.Column(db.String(256))       # empty for Google-only accounts
    google_sub = db.Column(db.String(64), unique=True)  # Google's permanent id for the person
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    reset_sent_at = db.Column(db.DateTime)          # last "forgot password" email, to stop floods
    # Part of the login cookie. Changing it (on a password reset) logs out every other device.
    session_token = db.Column(db.String(32))
    # Subscription, kept up to date from Stripe (app/billing.py). "free", "pro" or "premium".
    plan = db.Column(db.String(20), default="free", nullable=False)
    plan_status = db.Column(db.String(30))          # Stripe's word: active, past_due, canceled...
    plan_renews_at = db.Column(db.DateTime)         # end of the period that's paid for
    plan_cancels = db.Column(db.Boolean, default=False)  # cancelled, but runs to plan_renews_at
    stripe_customer_id = db.Column(db.String(64), unique=True)
    stripe_subscription_id = db.Column(db.String(64))
    locale = db.Column(db.String(5))  # "en" or "es": the language picked with the EN | ES switch
    current_project_id = db.Column(db.Integer)  # the project open right now (app/projects.py)

    def get_id(self):
        if not self.session_token:
            self.new_session_token()
            db.session.commit()
        return f"{self.id}.{self.session_token}"

    def new_session_token(self):
        self.session_token = secrets.token_hex(16)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)

    @property
    def display_name(self):
        return self.name or self.email.split("@")[0]


class UsageMonth(db.Model):
    """How many times an account used Claude in one calendar month, for the plan limits."""
    __table_args__ = (db.UniqueConstraint("user_id", "month"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    month = db.Column(db.String(7), nullable=False)  # "2026-12"
    plans = db.Column(db.Integer, default=0, nullable=False)
    questions = db.Column(db.Integer, default=0, nullable=False)


class ClaudeCall(db.Model):
    """One answer from Claude and what it cost, for the owner's Claude costs page."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)  # empty if nobody was logged in
    at = db.Column(db.DateTime, nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)        # "plans" or "questions"
    model = db.Column(db.String(60), nullable=False)       # the model that answered
    input_tokens = db.Column(db.Integer, default=0, nullable=False)
    output_tokens = db.Column(db.Integer, default=0, nullable=False)
    cost_usd = db.Column(db.Float, default=0, nullable=False)


class LoginFailure(db.Model):
    """One wrong-password attempt, kept for a day, so the login page can slow down guessing."""
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), nullable=False, index=True)
    ip = db.Column(db.String(64), nullable=False, index=True)
    at = db.Column(db.DateTime, nullable=False, index=True)


class Project(db.Model):
    """One of an account's projects. Every plan row, cost, stakeholder, issue and risk belongs
    to one project; the header's project menu picks which one the pages show."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)


class Owned:
    """Added to every table that holds a customer's data: whose row it is, and which project."""
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), index=True)



class WorkItem(Owned, db.Model):
    """Project task page: Milestone > Task > Subtask, all in one table.

    `level` is "milestone", "task" or "subtask"; `parent_id` links a task to its
    milestone and a subtask to its task.
    """
    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(10), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("work_item.id"))
    name = db.Column(db.String(200), nullable=False)
    owner = db.Column(db.String(100))
    start = db.Column(db.Date)
    finish = db.Column(db.Date)
    percent_complete = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default="Not started")
    children = db.relationship("WorkItem", backref=db.backref("parent", remote_side=[id]),
                               cascade="all, delete-orphan", order_by="WorkItem.id")

    def expected_percent(self, today=None):
        """How far along this item should be today if work were spread evenly over its dates."""
        if not (self.start and self.finish):
            return None
        today = today or date.today()
        total = (self.finish - self.start).days
        if total <= 0:
            return 100 if today >= self.finish else 0
        elapsed = (today - self.start).days
        return max(0, min(100, round(elapsed / total * 100)))

    def health(self, today=None):
        """Colour of the completion bar: actual % compared with where the dates say it should be.

        done     = completed (green, full)
        future   = start date not reached yet (grey)
        none     = no dates entered (grey)
        on-track = at or ahead of plan (green)
        at-risk  = up to 15 points behind plan (amber)
        behind   = more than 15 points behind, or past the finish date and not done (red)
        """
        today = today or date.today()
        pct = self.percent_complete or 0
        if self.status == "Completed" or pct >= 100:
            return "done"
        expected = self.expected_percent(today)
        if expected is None:
            return "none"
        if today < self.start:
            return "future"
        if today > self.finish:
            return "behind"
        gap = expected - pct
        if gap <= 0:
            return "on-track"
        return "at-risk" if gap <= 15 else "behind"


class Baseline(Owned, db.Model):
    """A frozen copy of the plan's dates, saved with "Save baseline" (Baseline 0, 1, 2...)."""
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    items = db.relationship("BaselineItem", backref="baseline", cascade="all, delete-orphan",
                            order_by="BaselineItem.id")
    # Finance at the moment the baseline was saved. rates_json is empty for baselines saved
    # before finance baselines existed: those only track dates.
    initial_costs = db.Column(db.Float)
    expected_benefits = db.Column(db.Float)
    benefit_months = db.Column(db.Integer)
    discount_rate = db.Column(db.Float)
    rates_json = db.Column(db.Text)

    @property
    def has_finance(self):
        return self.rates_json is not None

    @property
    def label(self):
        from .i18n import tr
        return tr("Baseline %(n)d", n=self.number)


class BaselineItem(db.Model):
    """One plan row as it was when the baseline was saved. work_item_id is kept even if the
    row is later deleted, so the baseline can show what was removed."""
    id = db.Column(db.Integer, primary_key=True)
    baseline_id = db.Column(db.Integer, db.ForeignKey("baseline.id"), nullable=False)
    work_item_id = db.Column(db.Integer, nullable=False)
    parent_id = db.Column(db.Integer)
    level = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    owner = db.Column(db.String(100))
    start = db.Column(db.Date)
    finish = db.Column(db.Date)


class FinanceSettings(Owned, db.Model):
    """Finance page, box 1: the project's money assumptions (one row per account)."""
    id = db.Column(db.Integer, primary_key=True)
    initial_costs = db.Column(db.Float, default=0)      # already spent/committed up front
    expected_benefits = db.Column(db.Float, default=0)  # total value the project returns
    benefit_months = db.Column(db.Integer, default=12)  # over how many months that value arrives
    discount_rate = db.Column(db.Float)                 # % per year, optional (for NPV)
    currency = db.Column(db.String(3), default="$")


class CostLine(Owned, db.Model):
    """Optional breakdown of the initial costs (equipment, licences, permits...)."""
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(200), nullable=False)
    amount = db.Column(db.Float, nullable=False)


class OwnerRate(Owned, db.Model):
    """Cost per day of each owner named in the Project Plan."""
    id = db.Column(db.Integer, primary_key=True)
    __table_args__ = (db.UniqueConstraint("project_id", "owner"),)  # one rate per owner per project
    owner = db.Column(db.String(100), nullable=False)
    daily_rate = db.Column(db.Float, nullable=False, default=0)


class Expense(Owned, db.Model):
    """Finance page, box 3: money actually spent."""
    id = db.Column(db.Integer, primary_key=True)
    spent_on = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.String(200), nullable=False)
    owner = db.Column(db.String(100))
    amount = db.Column(db.Float, nullable=False)


class Stakeholder(Owned, db.Model):
    """Resource page: power/interest grid. power and interest are 1-10."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(100))
    power = db.Column(db.Integer, nullable=False)
    interest = db.Column(db.Integer, nullable=False)

    @property
    def quadrant(self):
        high_p, high_i = self.power > 5, self.interest > 5
        if high_p and high_i:
            return "Manage closely"
        if high_p:
            return "Keep satisfied"
        if high_i:
            return "Keep informed"
        return "Monitor"


class RegisterItem(Owned, db.Model):
    """Issue page and Risk page share this table; `kind` is "issue" or "risk"."""
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    owner = db.Column(db.String(100))
    probability = db.Column(db.Integer)  # risks: 1-5
    impact = db.Column(db.Integer)       # issues and risks: 1-5
    status = db.Column(db.String(20), default="Open")
    response = db.Column(db.Text)

    @property
    def score(self):
        if self.kind == "risk" and self.probability and self.impact:
            return self.probability * self.impact
        return self.impact


OWNED_MODELS = [WorkItem, Baseline, FinanceSettings, CostLine, OwnerRate, Expense, Stakeholder, RegisterItem]


def claim_unowned_data(user):
    """Give rows saved before accounts existed (no owner) to this user."""
    for model in OWNED_MODELS:
        model.query.filter(model.user_id.is_(None)).update({"user_id": user.id})


def leaf_items(milestones):
    """The rows with nothing under them: these carry the real work, dates and costs."""
    leaves, stack = [], list(milestones)
    while stack:
        item = stack.pop()
        if item.children:
            stack.extend(item.children)
        else:
            leaves.append(item)
    return leaves


def plan_summary(milestones, today=None):
    """Headline numbers for the top of the Project Plans page.

    Progress is measured on the "leaf" rows (rows with nothing under them), weighted by
    how many days each one lasts, so a 30-day task counts more than a 1-day task.
    """
    leaves = leaf_items(milestones)

    def days(i):
        return max(1, (i.finish - i.start).days + 1) if i.start and i.finish else 1

    total_days = sum(days(i) for i in leaves)
    health = [i.health(today) for i in leaves]
    finishes = [m.finish for m in milestones if m.finish]
    return {
        "items": len(leaves),
        "progress": round(sum(days(i) * (i.percent_complete or 0) for i in leaves) / total_days) if leaves else 0,
        "on_track": sum(h in ("on-track", "done") for h in health),
        "at_risk": health.count("at-risk"),
        "behind": health.count("behind"),
        "completed": health.count("done"),
        "finish": max(finishes) if finishes else None,
    }
