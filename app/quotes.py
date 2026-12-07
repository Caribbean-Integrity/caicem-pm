"""Thought of the month for the Home page's Caicem PM Methodology block.

The sentences come from the book "Life Projects: Methods, Bioethics, Humanity".
The site picks one automatically from the calendar month, so it changes on the
1st of every month with nobody touching it. To add, remove or reorder sentences,
just edit the QUOTES list. The rotation adapts to however many there are.
"""
from datetime import date

BOOK = "Life Projects: Methods, Bioethics, Humanity"

QUOTES = [
    "Your life is a finite project, and it can now have a blueprint to be led with structure, "
    "ethics, and human responsibility from beginning to completion.",
    "Structure is not control for control’s sake. Properly designed structure protects human "
    "energy, dignity, and meaning.",
    "A plan without hope feels like a prison; a plan infused with hope feels like a path.",
    "Structure without reflection becomes rigidity; reflection without structure becomes stagnation.",
    "Just as music requires rhythm to allow melody, and language requires grammar to allow "
    "expression, life requires structure to allow meaning to emerge.",
    "No result is easily maintained if achieved through harm, coercion, or disregard for human agency.",
    "A leader guided by Agape corrects without hatred, monitors without oppression, and closes "
    "projects without bitterness.",
    "Recognizing life as a temporary endeavor introduces urgency without panic and structure "
    "without rigidity.",
    "Planning is how commitment becomes sustainable rather than emotional.",
    "Hope transforms tasks from obligations into contributions.",
    "Ethical leadership transforms power into stewardship.",
    "Motivation, both intrinsic and extrinsic, provides fuel, but only the structure ensures "
    "that fuel is used wisely.",
]


def quote_of_the_month(today=None):
    """The same sentence all month; the next one in the list on the 1st of the following month."""
    today = today or date.today()
    month_number = today.year * 12 + today.month - 1
    return {"text": QUOTES[month_number % len(QUOTES)], "book": BOOK,
            "month": today.strftime("%B %Y")}
