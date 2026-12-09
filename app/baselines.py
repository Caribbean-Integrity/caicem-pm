"""Baselines: save a frozen copy of the plan, then compare the live plan against it.

Variance is in calendar days (the same unit the plan uses):
positive = later than the baseline (slipped), negative = earlier, 0 = on baseline.
"""
from .models import Baseline, BaselineItem, WorkItem, db, leaf_items


def save_baseline(reason=""):
    """Snapshot every plan row's dates and owner. Returns the new Baseline."""
    number = db.session.query(db.func.count(Baseline.id)).scalar()
    baseline = Baseline(number=number, reason=(reason or "").strip()[:300] or None)
    for item in WorkItem.query.order_by(WorkItem.id):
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
