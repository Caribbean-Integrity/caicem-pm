"""Finance page calculations: ROI, valuation, cost per day by owner, burndown and earned value.

Everything here is plain Python with no web or database code, so it is easy to test.

How the money model works
-------------------------
* Each owner in the Project Plan has a daily rate. A task costs: owner's rate x task days.
  Only "leaf" rows (rows with nothing under them) are counted, so nothing is counted twice.
* Budget (BAC) = initial costs + all task costs. This is also the total investment for ROI.
* Planned spend over time: initial costs on day one, then each task's daily rate on the
  days it runs.
* Actual spend (AC): initial costs on day one + every expense logged in box 3.
* Earned value (EV): initial costs + each task's cost x its Completion %.

With a baseline
---------------
Pass baseline=<the compute_finance result for the baseline snapshot>. Then the planned
line, planned value (PV), earned value (EV) and the budget (BAC) used by the earned value
indicators all come from the baseline, so changing today's plan can't hide slippage.
EV = baseline initial costs + each task's *baseline* cost x its Completion % today.
Tasks added after the baseline earn nothing against it until a new baseline is saved.
"""
from collections import defaultdict
from datetime import date, timedelta
from math import ceil

from .i18n import tr as _


def _days(item):
    return (item.finish - item.start).days + 1


def _key(task):
    """Matches a task with its baseline copy: the plan row id (or the object itself if unsaved)."""
    row_id = getattr(task, "id", None)
    return row_id if row_id is not None else id(task)


def _div(a, b, digits=2):
    return round(a / b, digits) if b else None


def evm_indicators(bac, pv, ev, ac):
    """Standard earned value management indicators."""
    cpi, spi = _div(ev, ac), _div(ev, pv)
    eac = round(bac / cpi, 2) if cpi else None
    return {
        "cv": round(ev - ac, 2),
        "sv": round(ev - pv, 2),
        "cpi": cpi,
        "spi": spi,
        "eac": eac,
        "etc": round(eac - ac, 2) if eac is not None else None,
        "vac": round(bac - eac, 2) if eac is not None else None,
        "tcpi": _div(bac - ev, bac - ac),
    }


def compute_finance(settings, cost_lines, rates, leaves, expenses, today=None, baseline=None):
    """Work out every number on the Finance page.

    settings   - FinanceSettings row (or None)
    cost_lines - CostLine rows (optional breakdown of the initial costs)
    rates      - {owner name: daily rate}
    leaves     - leaf WorkItems from the Project Plan
    expenses   - Expense rows
    baseline   - optional compute_finance() result for a saved baseline (see the top of this file)
    """
    today = today or date.today()
    benefits = (settings.expected_benefits or 0) if settings else 0
    months = max(1, (settings.benefit_months or 12)) if settings else 12
    discount = settings.discount_rate if settings else None

    breakdown_total = round(sum(c.amount for c in cost_lines), 2)
    initial = (settings.initial_costs or 0) if settings else 0
    if not initial and breakdown_total:
        initial = breakdown_total  # only the breakdown was filled in
    warnings = []
    if cost_lines and initial and abs(initial - breakdown_total) > 0.005:
        warnings.append(_("The cost breakdown adds up to %(total)s, but initial costs are %(initial)s.",
                          total=f"{breakdown_total:,.2f}", initial=f"{initial:,.2f}"))

    # ---- Task costs, grouped by owner --------------------------------------
    owners = defaultdict(lambda: {"tasks": 0, "days": 0, "planned": 0.0, "earned": 0.0})
    costed = []  # (task, daily rate)
    task_cost = {}  # plan row id -> planned cost
    missing_rate, missing_dates = set(), 0
    for t in leaves:
        if not (t.start and t.finish) or t.finish < t.start:
            missing_dates += 1
            continue
        who = (t.owner or "").strip() or "(no owner)"
        rate = rates.get(who)
        if rate is None:
            missing_rate.add(who)
            rate = 0.0
        planned = rate * _days(t)
        o = owners[who]
        o["tasks"] += 1
        o["days"] += _days(t)
        o["planned"] += planned
        o["earned"] += planned * (t.percent_complete or 0) / 100
        costed.append((t, rate))
        task_cost[_key(t)] = planned
    if missing_rate:
        warnings.append(_("No daily rate yet for: %(owners)s.", owners=", ".join(sorted(missing_rate))))
    if missing_dates:
        warnings.append(_("%(n)d plan row(s) have no start/finish dates, so they aren't costed.", n=missing_dates))

    labour = round(sum(o["planned"] for o in owners.values()), 2)
    bac = round(initial + labour, 2)

    # ---- ROI & valuation ---------------------------------------------------
    start = min((t.start for t, _ in costed), default=today)
    finish = max((t.finish for t, _ in costed), default=today)
    project_months = max(1, ceil(((finish - start).days + 1) / 30.4))
    net = round(benefits - bac, 2)
    monthly_benefit = benefits / months if benefits else 0
    npv = None
    if discount is not None and bac:
        # Costs counted today; benefits arrive evenly each month after the project finishes.
        r = (1 + discount / 100) ** (1 / 12) - 1
        npv = round(sum(monthly_benefit / (1 + r) ** (project_months + m)
                        for m in range(1, months + 1)) - bac, 2)
    roi = {
        "investment": bac,
        "benefits": round(benefits, 2),
        "net": net,
        "roi_pct": _div(net * 100, bac, 1),
        "bcr": _div(benefits, bac),
        "payback_months": _div(bac, monthly_benefit, 1) if monthly_benefit else None,
        "npv": npv,
        "project_months": project_months,
    }

    # ---- Day-by-day planned and actual spend (for the burndown) ------------
    planned_by_day = defaultdict(float)
    for t, rate in costed:
        for i in range(_days(t)):
            planned_by_day[t.start + timedelta(days=i)] += rate
    own_plan = {"initial": initial, "bac": bac, "by_day": planned_by_day,
                "task_cost": task_cost, "start": start, "finish": finish}
    # The plan everything is measured against: the baseline's if one is given, else today's.
    plan = baseline["_plan"] if baseline else own_plan

    s_start = min(start, plan["start"])
    actual_by_day = defaultdict(float)
    for e in expenses:
        actual_by_day[max(e.spent_on, s_start)] += e.amount

    series, planned_cum, actual_cum = [], plan["initial"], initial
    last_day = max(finish, plan["finish"], min(today, max((e.spent_on for e in expenses), default=today)))
    d = s_start
    while d <= last_day:
        planned_cum += plan["by_day"].get(d, 0)
        actual_cum += actual_by_day.get(d, 0)
        series.append({
            "date": d.isoformat(),
            "planned": round(plan["bac"] - planned_cum, 2),
            "actual": round(plan["bac"] - actual_cum, 2) if d <= today else None,
        })
        d += timedelta(days=1)

    # ---- Earned value today ------------------------------------------------
    if today < plan["start"]:
        pv = plan["initial"]
    elif today > plan["finish"]:
        pv = plan["bac"]
    else:
        pv = plan["initial"] + sum(v for day, v in plan["by_day"].items() if day <= today)
    ac = initial + sum(e.amount for e in expenses if e.spent_on <= today)
    ev = plan["initial"] + sum(plan["task_cost"].get(_key(t), 0) * (t.percent_complete or 0) / 100
                               for t, _ in costed)
    pv, ac, ev = round(pv, 2), round(ac, 2), round(ev, 2)

    elapsed = max(0, (min(today, finish) - start).days + 1) if today >= start else 0
    per_day = {
        "planned_today": round(sum(r for t, r in costed if t.start <= today <= t.finish), 2),
        "planned_avg": _div(labour, (finish - start).days + 1) if costed else None,
        "actual_avg": _div(ac - initial, elapsed) if elapsed else None,
        "earned_avg": _div(ev - initial, elapsed) if elapsed else None,
    }

    owner_rows = [{
        "owner": who, "rate": rates.get(who), "tasks": o["tasks"], "days": o["days"],
        "planned": round(o["planned"], 2), "earned": round(o["earned"], 2),
        "earned_pct": _div(o["earned"] * 100, o["planned"], 0),
    } for who, o in sorted(owners.items())]

    return {
        "initial": round(initial, 2),
        "breakdown_total": breakdown_total,
        "labour": labour,
        "bac": bac,
        "roi": roi,
        "owners": owner_rows,
        "per_day": per_day,
        "plan_bac": plan["bac"],  # the budget progress is measured against (baseline or today's)
        "evm": {"pv": pv, "ev": ev, "ac": ac, **evm_indicators(plan["bac"], pv, ev, ac)},
        "series": series,
        "today": today.isoformat(),
        "start": start, "finish": finish,
        "remaining": {"budget": round(plan["bac"] - ac, 2), "work": round(plan["bac"] - ev, 2)},
        "warnings": warnings,
        "_plan": own_plan,
    }
