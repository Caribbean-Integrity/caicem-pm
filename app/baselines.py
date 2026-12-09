"""Baselines: save a frozen copy of the plan, then compare the live plan against it.

Variance is in calendar days (the same unit the plan uses):
positive = later than the baseline (slipped), negative = earlier, 0 = on baseline.
"""
import json
from types import SimpleNamespace

from .finance import compute_finance
from .models import Baseline, BaselineItem, CostLine, FinanceSettings, OwnerRate, WorkItem, db, leaf_items
from .i18n import tr as _l


def save_baseline(user, reason=""):
    """Snapshot every plan row of the user's open project and their finance inputs. Returns the new Baseline."""
    from .projects import in_project, owner_fields

    def mine(model):
        return in_project(model, user)

    number = mine(Baseline).count()
    baseline = Baseline(**owner_fields(user), number=number, reason=(reason or "").strip()[:300] or None)
    # Finance snapshot: the same inputs the Finance page uses today.
    fs = mine(FinanceSettings).first()
    initial = (fs.initial_costs or 0) if fs else 0
    if not initial:
        initial = sum(c.amount for c in mine(CostLine))  # only the breakdown was filled in
    baseline.initial_costs = initial
    baseline.expected_benefits = (fs.expected_benefits or 0) if fs else 0
    baseline.benefit_months = (fs.benefit_months or 12) if fs else 12
    baseline.discount_rate = fs.discount_rate if fs else None
    baseline.rates_json = json.dumps({r.owner: r.daily_rate for r in mine(OwnerRate)})
    for item in mine(WorkItem).order_by(WorkItem.id):
        baseline.items.append(BaselineItem(
            work_item_id=item.id, parent_id=item.parent_id, level=item.level, name=item.name,
            owner=item.owner, start=item.start, finish=item.finish))
    db.session.add(baseline)
    db.session.commit()
    return baseline


def _days(later, earlier):
    return (later - earlier).days if later and earlier else None


def compare(milestones, baseline):
    """How the live plan differs from a baseline.

    Returns rows {work_item_id: {start, finish, start_var, finish_var}}, the ids of rows that
    are new since the baseline, the rows removed since it, and summary numbers for the tiles.
    """
    if baseline is None:
        return None
    snap = {b.work_item_id: b for b in baseline.items}
    live = {}
    stack = list(milestones)
    while stack:
        item = stack.pop()
        live[item.id] = item
        stack.extend(item.children)

    rows = {}
    for item_id, item in live.items():
        b = snap.get(item_id)
        if b:
            rows[item_id] = {"start": b.start, "finish": b.finish,
                             "start_var": _days(item.start, b.start),
                             "finish_var": _days(item.finish, b.finish)}
    new_ids = set(live) - set(snap)
    # List a removed row only once: skip it if its parent was removed too.
    gone = set(snap) - set(live)
    removed = [b for b in baseline.items if b.work_item_id in gone and b.parent_id not in gone]

    leaves = [i for i in leaf_items(milestones) if i.id in rows]
    slipped = sum(1 for i in leaves if (rows[i.id]["finish_var"] or 0) > 0)
    ahead = sum(1 for i in leaves if (rows[i.id]["finish_var"] or 0) < 0)
    base_finish = max((b.finish for b in baseline.items if b.finish), default=None)
    live_finish = max((i.finish for i in live.values() if i.finish), default=None)
    return {
        "baseline": baseline, "rows": rows, "new_ids": new_ids, "removed": removed,
        "summary": {"baseline_finish": base_finish, "finish_var": _days(live_finish, base_finish),
                    "compared": len(leaves), "slipped": slipped, "ahead": ahead,
                    "added": len(new_ids), "removed": len(removed)},
    }


def baseline_finance(baseline, today=None):
    """The Finance page numbers as they were when the baseline was saved (None if it has none)."""
    if baseline is None or not baseline.has_finance:
        return None
    parents = {b.parent_id for b in baseline.items}
    leaves = [SimpleNamespace(id=b.work_item_id, owner=b.owner, start=b.start, finish=b.finish,
                              percent_complete=0)
              for b in baseline.items if b.work_item_id not in parents]
    settings = SimpleNamespace(initial_costs=baseline.initial_costs,
                               expected_benefits=baseline.expected_benefits,
                               benefit_months=baseline.benefit_months,
                               discount_rate=baseline.discount_rate)
    return compute_finance(settings, [], json.loads(baseline.rates_json), leaves, [], today)


def finance_variance(base, now):
    """Rows for the "Baseline vs now" table. better: which direction is good news."""
    def row(label, b, n, kind, better):
        diff = None if b is None or n is None else round(n - b, 2)
        good = None if not diff else (diff > 0) == (better == "higher")
        return {"label": label, "base": b, "now": n, "diff": diff, "kind": kind, "good": good}

    b_roi, n_roi = base["roi"], now["roi"]
    return [
        row(_l("Total budget (BAC)"), base["bac"], now["bac"], "money", "lower"),
        row(_l("Initial incurred costs"), base["initial"], now["initial"], "money", "lower"),
        row(_l("Task costs (owner rate × days)"), base["labour"], now["labour"], "money", "lower"),
        row(_l("Expected benefits"), b_roi["benefits"], n_roi["benefits"], "money", "higher"),
        row(_l("Net benefit"), b_roi["net"], n_roi["net"], "money", "higher"),
        row(_l("Return on investment"), b_roi["roi_pct"], n_roi["roi_pct"], "pct", "higher"),
        row(_l("Value today (NPV)"), b_roi["npv"], n_roi["npv"], "money", "higher"),
        row(_l("Payback period"), b_roi["payback_months"], n_roi["payback_months"], "months", "lower"),
    ]
