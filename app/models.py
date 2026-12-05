"""Database tables. One class = one table."""
from datetime import date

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


class FinanceEntry(db.Model):
    """Finance page: one status-date snapshot of the project's numbers."""
    id = db.Column(db.Integer, primary_key=True)
    status_date = db.Column(db.Date, default=date.today)
    bac = db.Column(db.Float, nullable=False)  # Budget at Completion
    pv = db.Column(db.Float, nullable=False)   # Planned Value
    ev = db.Column(db.Float, nullable=False)   # Earned Value
    ac = db.Column(db.Float, nullable=False)   # Actual Cost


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


def plan_summary(milestones, today=None):
    """Headline numbers for the top of the Project Plans page.

    Progress is measured on the "leaf" rows (rows with nothing under them), weighted by
    how many days each one lasts, so a 30-day task counts more than a 1-day task.
    """
    leaves, stack = [], list(milestones)
    while stack:
        item = stack.pop()
        if item.children:
            stack.extend(item.children)
        else:
            leaves.append(item)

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
