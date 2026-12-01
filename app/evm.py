"""Earned Value Management math. Pure functions, no web code, easy to test."""


def _div(a, b):
    return round(a / b, 2) if b else None


def calculate_evm(bac, pv, ev, ac):
    cpi = _div(ev, ac)
    spi = _div(ev, pv)
    eac = round(bac / cpi, 2) if cpi else None
    return {
        "CV (Cost Variance)": round(ev - ac, 2),
        "SV (Schedule Variance)": round(ev - pv, 2),
        "CPI (Cost Performance Index)": cpi,
        "SPI (Schedule Performance Index)": spi,
        "EAC (Estimate at Completion)": eac,
        "ETC (Estimate to Complete)": round(eac - ac, 2) if eac is not None else None,
        "VAC (Variance at Completion)": round(bac - eac, 2) if eac is not None else None,
        "TCPI (To-Complete Performance Index)": _div(bac - ev, bac - ac),
        "% Complete": round(ev / bac * 100, 1) if bac else None,
    }
