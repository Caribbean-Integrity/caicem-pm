"""Database tables. One class = one table."""
from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class WorkItem(db.Model):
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


class Baseline(db.Model):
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
        return f"Baseline {self.number}"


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


class FinanceSettings(db.Model):
    """Finance page, box 1: the project's money assumptions (one row for now)."""
    id = db.Column(db.Integer, primary_key=True)
    initial_costs = db.Column(db.Float, default=0)      # already spent/committed up front
    expected_benefits = db.Column(db.Float, default=0)  # total value the project returns
    benefit_months = db.Column(db.Integer, default=12)  # over how many months that value arrives
    discount_rate = db.Column(db.Float)                 # % per year, optional (for NPV)
    currency = db.Column(db.String(3), default="$")


class CostLine(db.Model):
    """Optional breakdown of the initial costs (equipment, licences, permits...)."""
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(200), nullable=False)
    amount = db.Column(db.Float, nullable=False)


class OwnerRate(db.Model):
    """Cost per day of each owner named in the Project Plan."""
    id = db.Column(db.Integer, primary_key=True)
    owner = db.Column(db.String(100), unique=True, nullable=False)
    daily_rate = db.Column(db.Float, nullable=False, default=0)


class Expense(db.Model):
    """Finance page, box 3: money actually spent."""
    id = db.Column(db.Integer, primary_key=True)
    spent_on = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.String(200), nullable=False)
    owner = db.Column(db.String(100))
    amount = db.Column(db.Float, nullable=False)


class Stakeholder(db.Model):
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


class RegisterItem(db.Model):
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
