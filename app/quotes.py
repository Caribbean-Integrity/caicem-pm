"""Thought of the month for the Home page's Caicem PM Methodology block.

The sentences come from the book "Life Projects: Methods, Bioethics, Humanity".
The site picks one automatically from the calendar month, so it changes on the
1st of every month with nobody touching it. To add, remove or reorder sentences,
just edit the QUOTES list. The rotation adapts to however many there are.

Each sentence is wrapped in N_() so it appears in the Spanish translation file
(app/translations/es/LC_MESSAGES/messages.po). If you change a sentence here, update
its Spanish version there too; until then Spanish visitors see the English sentence.
"""
from datetime import date

from .i18n import N_, fdate, tr

BOOK = "Life Projects: Methods, Bioethics, Humanity"

QUOTES = [
    N_("Your life is a finite project, and it can now have a blueprint to be led with structure, "
       "ethics, and human responsibility from beginning to completion."),
    N_("Structure is not control for control’s sake. Properly designed structure protects human "
       "energy, dignity, and meaning."),
    N_("A plan without hope feels like a prison; a plan infused with hope feels like a path."),
    N_("Structure without reflection becomes rigidity; reflection without structure becomes stagnation."),
    N_("Just as music requires rhythm to allow melody, and language requires grammar to allow "
       "expression, life requires structure to allow meaning to emerge."),
    N_("No result is easily maintained if achieved through harm, coercion, or disregard for human agency."),
    N_("A leader guided by Agape corrects without hatred, monitors without oppression, and closes "
       "projects without bitterness."),
    N_("Recognizing life as a temporary endeavor introduces urgency without panic and structure "
       "without rigidity."),
    N_("Planning is how commitment becomes sustainable rather than emotional."),
    N_("Hope transforms tasks from obligations into contributions."),
    N_("Ethical leadership transforms power into stewardship."),
    N_("Motivation, both intrinsic and extrinsic, provides fuel, but only the structure ensures "
       "that fuel is used wisely."),
]


def quote_of_the_month(today=None):
    """The same sentence all month; the next one in the list on the 1st of the following month."""
    today = today or date.today()
    month_number = today.year * 12 + today.month - 1
    return {"text": tr(QUOTES[month_number % len(QUOTES)]), "book": BOOK,
            "month": fdate(today, "month_year")}
