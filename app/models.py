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
    children = db.relationship("WorkItem", backref=db.backref("parent", remote_side=[id]),
                               cascade="all, delete-orphan")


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
